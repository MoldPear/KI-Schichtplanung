"""Phase-3.2-Bericht und erneute Prüfung der tatsächlich gespeicherten Pläne."""
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib
import json
import os
import xml.etree.ElementTree as ET
import pandas as pd
from restaurant_planning.pipeline import ROOT
from .domain import Assignment,Shift
from .partial import validate_assignments,finish
from .solver import indices
from .service import prepare,save_result,week_rows
from .diagnostics import slot_flags,matching_size,compress_intervals


def read_assignments(payload):
    items=[]
    for row in payload['plan']:
        breaks=tuple(tuple(datetime.fromisoformat(t) for t in pair.split(' – ')) for pair in row['breaks'].split('; ') if pair)
        key=row['shift_key'].split('|',1)[1].rsplit('|',1)[0]
        s=Shift(key,row['branch_id'],datetime.fromisoformat(row['start']),datetime.fromisoformat(row['end']),breaks)
        items.append(Assignment(row['employee_id'],s,row['role']))
    return items


def table(frame):
    data=frame.copy()
    for c in data.select_dtypes('number'): data[c]=data[c].round(2)
    return '\n'.join(['| '+' | '.join(data.columns)+' |','|'+'|'.join(['---']*len(data.columns))+'|',
        *['| '+' | '.join(str(v).replace('|','/') for v in row)+' |' for row in data.itertuples(index=False,name=None)]])


def document(problem=None,output=None):
    output=Path(output or ROOT/'reports/phase3_2'); output.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((ROOT/'reports/phase3_2/immutable_inputs.json').read_text(encoding='utf-8'))
    integrity={p:hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in manifest.items()}
    if not all(integrity.values()): raise RuntimeError('Unveränderliche Eingabe geändert')
    problem=problem or prepare('2026-11-16',['F01','F02','F03','F04'],now=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin')))
    results={}; audit=[]
    for method in ['greedy','cp_sat']:
        payload=json.loads((output/method/'result.json').read_text(encoding='utf-8'))
        chosen=read_assignments(payload)
        errors=validate_assignments(problem,chosen)
        if errors: raise RuntimeError(f'{method}: {errors[:10]}')
        extras={k:payload[k] for k in ['branch_solver_statistics','coverage_optimality_proven','optimality_scope','warm_start_seconds'] if k in payload}
        result=finish(problem,chosen,method,payload['metrics']['seconds'],extras)
        for metric in ['required_staff_hours','staff_hours','covered_staff_hours','uncovered_staff_hours','employees_scheduled']:
            if abs(result['metrics'][metric]-payload['metrics'][metric])>1e-7: raise RuntimeError(f'Export-Metrik stimmt nicht: {method} {metric}')
        save_result(problem,result,output/method); results[method]=result
        audit.append(dict(method=method,checked_assignments=len(chosen),personnel_violations=errors,
            complete=result['complete'],minimum_deficit_quarters=result['metrics']['unmet_minimum_staff_quarters'],
            mandatory_role_deficit_quarters=result['metrics']['unmet_role_staff_quarters']))
    comparison=pd.DataFrame([dict(method=m,status=r['status'],**r['metrics']) for m,r in results.items()])
    comparison.to_csv(output/'benchmark.csv',index=False)
    cp=results['cp_sat']; cov=pd.DataFrame(cp['coverage']); plan=pd.DataFrame(json.loads((output/'cp_sat/result.json').read_text(encoding='utf-8'))['plan'])
    gain=cp['metrics']['covered_staff_hours']-results['greedy']['metrics']['covered_staff_hours']
    points=(cp['metrics']['coverage_ratio']-results['greedy']['metrics']['coverage_ratio'])*100
    branch_rows=[]
    for branch in sorted(problem['schedule']):
        c=cov[cov.branch_id==branch]; a=plan[plan.branch_id==branch]
        required=(c.required*c.slot_hours).sum(); filled=(c[['required','assigned']].min(axis=1)*c.slot_hours).sum()
        branch_rows.append(dict(Restaurant=branch,Stammpersonal=sum(e.home==branch for e in problem['employees'].values()),
            Eingeplant=a.employee_id.nunique(),Bedarfsstunden=required,Geplante_Nettostunden=a.net_hours.sum(),
            Gedeckte_Bedarfsstunden=filled,Offene_Bedarfsstunden=required-filled,Abdeckung_Prozent=filled/required*100,
            Offene_Mindestbesetzungsstunden=(c.minimum_shortage*c.slot_hours).sum(),
            Offene_Pflichtrollenstunden=(c.role_shortage*c.slot_hours).sum()))
    branches=pd.DataFrame(branch_rows); branches.to_csv(output/'restaurant_comparison.csv',index=False)
    cover,by_employee=indices(problem); details=[]
    for i,slot in enumerate(problem['slots']):
        local=[e for e in problem['employees'].values() if e.home==slot.branch]
        flags={e.id:slot_flags(e,slot,problem['policy'],problem['now']) for e in local}
        advertised={e for e,f in flags.items() if f['explicit_availability']}
        allowed={e for e,f in flags.items() if all(f.values())}
        roles=defaultdict(set)
        for j in cover[i]:
            a=problem['assignments'][j]; roles[a.role].add(a.employee)
        candidate_people=set().union(*roles.values()) if roles else set()
        matched=matching_size(roles,slot.roles)
        row=dict(cp['coverage'][i],source_available=len(advertised),after_personal_gates=len(allowed),
            candidate_people=len(candidate_people),candidate_cashiers=len(roles['KASSE']),candidate_kitchen=len(roles['KUECHE']),
            candidate_matching=matched)
        if not advertised: category='DATENLUECKE_ODER_UNBESTAETIGTE_OEFFNUNG'
        elif len(allowed)<slot.minimum: category='DOKUMENTIERTE_PERSONENFILTER'
        elif matched<sum(slot.roles.values()): category='QUALIFIKATION_ODER_UNBESTAETIGTE_ROLLENANFORDERUNG'
        elif len(candidate_people)<slot.demand: category='ZEITFENSTER_KAPAZITAETSENGPASS'
        elif not row['complete']: category='GEMEINSAME_ZEIT_VERTRAGSGRENZEN_ODER_SUCHLIMIT'
        else: category='ABGEDECKT'
        row['category']=category; details.append(row)
    gaps=compress_intervals([r for r in details if not r['complete']],
        ['required','assigned','shortage','minimum_shortage','role_shortage','unfilled_roles','category',
         'source_available','after_personal_gates','candidate_people','candidate_cashiers','candidate_kitchen','candidate_matching'])
    pd.DataFrame(details).to_csv(output/'slot_diagnostics.csv',index=False)
    pd.DataFrame(gaps).to_csv(output/'uncovered_intervals.csv',index=False)
    people=[]
    selected={a.employee for a in cp['assignments']}
    for e in problem['employees'].values():
        qualified=any(q['qualifikation_code'] in problem['policy']['assignment_roles'] and q['status']=='Aktiv' and q['niveau']>=2 for q in e.details.get('Qualifikationen',[]))
        count=len(by_employee.get(e.id,[]))
        reason=('JUGENDFREIGABE_FEHLT' if e.minor(problem['start'].date()) else
                'KEINE_EIGENSTAENDIGE_EINSATZQUALIFIKATION' if not qualified else
                'KEINE_ZULAESSIGE_SCHICHT_IN_BESTAETIGTEN_ZEITFENSTERN') if not count else 'KANDIDAT'
        people.append(dict(employee_id=e.id,branch_id=e.home,candidates=count,scheduled=e.id in selected,week_result=reason))
    pd.DataFrame(people).to_csv(output/'employee_eligibility.csv',index=False)
    summary=dict(period_start=problem['start'].isoformat(),period_end=problem['end'].isoformat(),
        forecast_origin='2026-11-01',capacity=problem['policy']['orders_per_employee_hour'],
        input_integrity=integrity,audit=audit,restaurants=branch_rows,
        employees_with_candidates=sum(r['candidates']>0 for r in people),excluded_reasons=dict(Counter(r['week_result'] for r in people if not r['candidates'])),
        candidates=len(problem['assignments']),comparison=comparison.to_dict('records'),
        config_sha256=hashlib.sha256((ROOT/'config/planning.json').read_bytes()).hexdigest(),
        original_config_sha256=hashlib.sha256((ROOT/'config/planning_phase3_original.json').read_bytes()).hexdigest(),
        full_plan_disproven_by_local_constraints=any(r['candidate_people']<r['minimum'] or r['candidate_matching']<2 for r in details),
        global_optimality_proven=cp.get('coverage_optimality_proven',False))
    test_file=output/'tests.xml'
    if test_file.exists():
        suite=ET.parse(test_file).getroot().find('testsuite')
        summary['last_saved_test_run']={k:suite.attrib[k] for k in ['tests','failures','errors','skipped','time','timestamp']}
        summary['test_report_sha256']=hashlib.sha256(test_file.read_bytes()).hexdigest()
    t=summary.get('last_saved_test_run')
    test_description=(f"{t['tests']} Tests, {t['failures']} fehlgeschlagen, {t['errors']} Fehler, {t['skipped']} übersprungen; {t['time']} Sekunden. Beginn: {t['timestamp']}." if t else 'Kein JUnit-Bericht vorhanden; pytest ausführen.')
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    plot(output,cov,branches,results)
    week=pd.DataFrame(week_rows(problem,cp)); week.to_csv(output/'weekly_roster.csv',index=False,encoding='utf-8-sig')
    sample=week[week.ID.isin(plan.employee_id.unique()[:5])]
    text=['# Phase 3.2 – Bedarf und automatische Wochenplanung','',
        '**Status: unvollständiger Teilplan, NICHT FREIGABEFÄHIG.** Keine gesetzlichen oder bestätigten persönlichen Einschränkungen werden für zusätzliche Besetzung aufgehoben. Das Ergebnis ist ein Hochschulszenario, keine rechtliche Betriebsfreigabe.',
        '', '## Änderungen und Datenstand','',
        'Bestehendes Projekt, 173 unveränderte Mitarbeitende, 4.410 Vertragsstunden/Woche. Kapazität standardmäßig 6 Bestellungen je produktiver Mitarbeiterstunde; Alternativen 5, 7, 8. Kapazitäten sind hypothetisch und nicht empirisch validiert. Datenfingerabdruck und aktuelle Modelle sind im Eingabemanifest dokumentiert. Das Nachfragewachstum bleibt eine synthetische Annahme.',
        'Vergleich: 16.11.2026 00:00 bis ausschließlich 23.11.2026 00:00 Europe/Berlin. Bedarf und Deckung auf 15-Minuten-Raster, Netto-Arbeitsstunden ohne Pausen, überschüssige Besetzung nicht als Bedarfsdeckung gezählt. Forecast-Stichtag 01.11.2026, rekursive Prognose ausschließlich aus bis zum Stichtag bekannten Beobachtungen. Zielwoche liegt im 31-Tage-Horizont. Keine Zeitumstellung in der Zielwoche.',
        'Schichtdauern werden in UTC gerechnet. Mehrdeutige oder nicht existierende lokale Endpunkte sperren Kandidaten; keine stille Fold-Annahme. Nachtarbeit bleibt an bestätigte Bereitschaft und vollständig dokumentierte Verfügbarkeit gebunden.',
        f"Der Bedarf der konkreten RF-Prognosewoche beträgt {cp['metrics']['required_staff_hours']:.0f} Stunden. Historische Wochenmittel sind eine andere Aggregation. Historische Planstunden sind keine Labels optimaler Besetzung.",
        '', '## Ergebnis je Restaurant','',table(branches),'',
        'Geplante Netto-Stunden können über gedeckten Bedarfsstunden liegen: Schichtvorlagen, Verfügbarkeitsfenster und Pausen erzeugen auch Überschussbesetzung. Diese wird separat ausgewiesen. Mindest- und Rollenlücken überschneiden sich mit Bedarfslücken; sie dürfen nicht addiert werden.',
        f"{summary['employees_with_candidates']} Mitarbeitende besitzen mindestens eine zulässige Schichtoption. Ausschlussgründe der übrigen Personen: {summary['excluded_reasons']}. Nicht jede mögliche Option kann gleichzeitig oder innerhalb der Wochenbudgets eingesetzt werden.",
        '', '## Vergleich unter identischen Regeln und Eingaben','',
        table(comparison[['method','employees_scheduled','staff_hours','covered_staff_hours','uncovered_staff_hours','coverage_ratio','personnel_rule_violations','seconds','absolute_contract_deviation_hours','wage_cost_eur']]),'',
        f'CP-SAT gewinnt {gain:.2f} gedeckte Bedarfsstunden bzw. {points:.2f} Prozentpunkte. Ein großer Effizienzvorteil ist nicht belegt: Die Laufzeit ist höher, die Kosten- und Sollstundenkennzahlen sind nicht durchgehend besser. Deckung hat dabei ausdrücklich Vorrang. Die 133 möglichen Personen werden im gemessenen Beispiel alle genutzt.',
        'Laufzeiten enthalten die jeweilige Such-/Nachprüfungszeit, keine gemeinsame Datenvorbereitung. CP-SAT erhält den zulässigen Baselineplan als Startlösung; dessen Erstellungszeit wird zusätzlich im Ergebnis als warm_start_seconds ausgewiesen. Ein UI-Erstlauf benötigt Vorbereitung, Baseline und CP-SAT. Die gemessene Laufzeit ist hardwareabhängig.',
        'Regelverstöße=0 bezieht sich ausschließlich auf die geprüften Personalregeln. Offene Betriebsanforderungen stehen zusätzlich in den Mindest-/Rollenfehlstunden und sperren die Vollständigkeit. Personalkosten sind modellierter Bruttolohn × Nettozeit, keine tatsächlichen Gesamtkosten: Zuschläge, Arbeitgeberanteile und bezahlte Pausen fehlen.',
        '', '## Rollen, Vorlagen und Optimierungsarchitektur','',
        'problem.py erzeugt den gemeinsamen Kandidatenraum, eligibility.py prüft jede Person/Schicht/Rolle, solver.py enthält die harten Personalregeln. partial.py führt CP-SAT und Baseline für Teilpläne aus. reporting32.py rekonstruiert die gespeicherten Pläne und prüft sie erneut unabhängig vom Optimierungsmodell. service.py verbindet Prognose, Kapazitätsmodul und Excel; die UI zeigt zusätzlich den klassischen Wochenplan.',
        'Pflichtpositionen bleiben KASSE=1 und KUECHE=1 je geöffneter Viertelstunde, Mindestbesetzung 2. Zusätzliche qualifizierte Tätigkeiten SERVICE, GETRAENKE, LOBBY, DRIVE, WARE zählen zur Gesamtbesetzung. Keine Tätigkeit ersetzt ohne vorhandene aktive Qualifikation mindestens Niveau 2 eine Pflichtposition. Pro Schicht genau eine Rolle; keine doppelte Kasse-/Küchenzählung derselben Person. Mehrere nicht obligatorische Tätigkeiten sind deckungsäquivalent, daher nur eine repräsentative Tätigkeit pro Person, wenn keine Pflichtrolle vorhanden ist.',
        'Vorlagen: 3 bis 8 Netto-Stunden in 30-Minuten-Schritten; Starts alle 30 Minuten. Über 6 Stunden explizite Pausenvarianten 30 oder 60 Minuten; ergänzend kurze Schichten mit optionaler Pause, soweit das persönliche Profil es verlangt. Alle Pausen entfallen aus der Abdeckung. Kein Dienst reicht über bestätigte Verfügbarkeiten oder die verwendeten Öffnungszeiten hinaus. Die bisherigen expliziten Wochenanfangsfragmente bleiben erhalten; individuelle Abruf-Mindesteinsatzdauern gelten auch dort.',
        'Binärvariable je zulässigem Person/Schicht/Rolle-Kandidaten. Lexikographisch: (1) prognostizierte Personalunterdeckung minimieren, (2) verbleibende Pflichtrollenlücken minimieren, (3) gewichtete Sollstundenabweichung, Fairness, Überstunden, Kosten, Präferenzen, Wechsel und Änderungen. Frühere Zielwerte werden als Obergrenze festgehalten. Jede weitere Stufe ist zeitbegrenzt; fällt sie aus, bleibt die letzte nachgewiesen zulässige Lösung erhalten.',
        'Ohne bestätigte Mobilität zerfällt das Deckungsproblem exakt in vier unabhängige Restaurants. Sekundäre Fairness wird dann innerhalb der Restaurants optimiert. Bei bestätigter Mobilität wird gemeinsam geplant. Ein Thread, Seed 42, 30 Sekunden Hauptsuche plus insgesamt 20 Sekunden Suchbudget für Gruppen von höchstens acht Mitarbeitenden je Restaurant; zusätzliche Modellaufbau-/Nachprüfungszeit. In den kleinen Nachbarschaften bleiben alle anderen Dienste fest und werden exakt vom Restbedarf abgezogen. Auch diese Suche darf keinen Deckungsvorteil gegen nachrangige Ziele eintauschen. Kein globaler Optimalitätsnachweis im Beispiel; bestes gefundenes Ergebnis, keine Behauptung mathematisch maximaler Deckung. Die lokale Kandidatenprüfung belegt jedoch bereits, dass eine vollständige Besetzung unmöglich ist.',
        '', '## Zwingende Personalregeln und Freigabebedingungen','',
        'Hard Constraints: aktive/gültige Verträge, Flex-Obergrenzen und Abruf-Wochenbudgets; explizite Verfügbarkeiten einschließlich Vortagsfortsetzungen; genehmigte Abwesenheiten und Szenariosperren; Rollenqualifikation; keine Überlappung; tägliche/wochentägliche Budgets, Ruhe und Pausen; persönliche Nacht-/Wochenendbereitschaft; Abrufgültigkeit, Ankündigung, Referenzfenster und Mindesteinsatzdauer. Minderjährige bleiben ohne individuelle Freigaben ausgeschlossen. Standortwechsel bleiben ohne bestätigte Person/Route/Zeit/Verfügbarkeit gesperrt.',
        'Die Mindestbesetzung und Pflichtrollen sind unveränderte zwingende **Freigabebedingungen**. Sie werden im Teilplanmodell als sichtbare Defizite bilanziert, damit nicht die ganze Woche verworfen wird. Ein Defizit erzeugt PARTIAL_NOT_RELEASABLE, niemals COMPLETE oder eine Erfolgsmeldung. Ein vollständiger Dienstplan würde sämtliche Defizite null erfordern.',
        'Gesetzlich begründetes Standardprofil unverändert: Erwachsene 8 Netto-Stunden/Tag, 11 Stunden Ruhe, 30 Minuten Pause bei mehr als 6 Stunden und höchstens 6 Stunden zusammenhängende Arbeit; keine gesetzlichen Ausnahmeregelungen genutzt. Verweise stehen mit Quellen in config/planning.json. Wochenobergrenze 48 Stunden, höchstens sechs berührte Tage, 24 Stunden Abstand zwischen Starts, volle Schultagssperre und Ersatzruheblock innerhalb derselben Woche sind konservative zusätzliche Projektbedingungen bzw. konservative Operationalisierungen, keine behaupteten universellen gesetzlichen Einzelgrenzen. Der 24h-Startabstand bleibt ausdrücklich erhalten.',
        'Wie in Phase 3 sind Vertrags-Sollstunden und Flex-Untergrenzen standardmäßig Planungsziele, keine Zusage der Beschäftigungs- oder Vergütungserfüllung. Obergrenzen sind hart. Der vorhandene strenge Modus enforce_contract_minimum erzwingt sämtliche Flex-Untergrenzen auch für nicht eingesetzte Personen; ist das unmöglich, wird kein gegen diese Grenzen verstoßender Teilplan ausgegeben. Ungeklärte Vertrags-/Tarifauslegung bleibt ein Freigabehindernis.',
        '', '## Verbleibende Engpässe und notwendige Klärungen','',
        'Die vollständigen Defizite pro Tag/Uhrzeit, Kandidatenzahlen und Pflichtrollen stehen in uncovered_intervals.csv; slot_diagnostics.csv enthält auch besetzte Fenster. Ein Zeitfenster ohne bestätigte Verfügbarkeit belegt eine Datenlücke bzw. einen Konflikt mit den Öffnungsannahmen, keinen nachgewiesenen tatsächlichen Personalmangel.',
        'F01: 02:00–06:00 weiterhin keine bestätigte Verfügbarkeit. Die 24/7-Annahme stammt aus FILIALEN_ANNAHMEN des synthetischen Bestellzahlen-Excel. F02: weiterhin Nachtlücken bei angenommener Öffnung 06:00–02:00. F03: weiterhin fehlende eigenständige Küche insbesondere Mittwoch 19:30–23:00 und Sonntag 07:00–10:00, Öffnungsannahme 07:00–23:00. F04: weiterhin Kassen-/Zweitpersonenlücken, Öffnungsannahme 07:00–01:00. Diese Quellenannahmen sind keine bestätigten realen Betriebskalender.',
        'Zwei weitere Erwachsene sind in der ganzen Zielwoche wegen genehmigten Urlaubs nicht einsetzbar: M0085/F02, V0093 vom 17.–20.11. blockiert Mittwoch und Freitag; M0126/F03, V0136 vom 18.–21.11. blockiert Mittwoch und Donnerstag. Die zehn Erwachsenen ohne zugelassene eigenständige Dauertätigkeit sind kein Beleg fehlender sämtlicher Qualifikationen: drei besitzen allein spezielle OPEN- oder BESTAND-Nachweise, aber keine eigenständige durchgängige Betriebstätigkeit des aktuellen Rollenpools. Öffnung/Inventur werden nicht ohne Tätigkeitsdauer- und Aufgabenmodell in allgemeine Bestellkapazität umgedeutet. Ein beaufsichtigter Einsatz auf Niveau 1 benötigt ein bestätigtes Betreuungsmodell und ist weiterhin nicht implementiert.',
        'Benötigte Klärung: tatsächliche Öffnungszeiten je Restaurant/Tag bestätigen; fehlende positive Verfügbarkeiten und Nacht-/Wochenendbereitschaft mit den Personen klären; verpflichtende Positionen fachlich bestätigen; Küchen-/Kassenqualifikationen nur durch tatsächliche Nachweise ergänzen; individuelle Jugend-, Schul-, Tarif- und Mobilitätsregeln bestätigen. Keine dieser Bestätigungen wird automatisch erzeugt. Ob weitere Mitarbeitende nötig sind, lässt sich aus den derzeitigen Daten nicht abschließend ableiten.',
        'Separat gekennzeichnete Tests für Öffnungszeiten und Pflichtrollen sind in Streamlit möglich. Sie verändern nur eine Kopie des Szenarios, keine Rohdaten, Originalkonfiguration oder persönlichen Regeln. Abweichende Öffnungszeiten ändern auch die Prognosemerkmale mit demselben gespeicherten RF; ihre Prognosegüte ist nicht validiert. config/planning_phase3_original.json bewahrt zusätzlich das exakte frühere Profil. Aktuelles Basisszenario ist config/planning.json.',
        '', '## Wochenplan-Auszug','',table(sample),'',
        'Der vollständige Wochenplan aller 173 Stammpersonen steht in cp_sat/plan.xlsx (Wochenübersicht) und weekly_roster.csv; „—“ bedeutet kein geplanter Dienst, keine Verfügbarkeitsbehauptung. Einzeldienste einschließlich genauer Pausen und UTC-Zeiten stehen im Blatt Dienstplan. Teilplanstatus und Vorbehalte stehen im Blatt Hinweise.',
        '', '## Qualität, Grenzen und Phase 4','',
        f'Letzter gespeicherter Gesamttestlauf (tests.xml): {test_description}',
        'audit.json enthält die erneut ausgeführte Prüfung beider exportierten Pläne. summary.json enthält Hashprüfungen aller Rohdateien, beider trainierter Modelle und der importierten SQLite-Datei. Frühere Ergebnisse sind im dokumentierten Austauscharchiv gesichert. reports/phase3 bleibt eine veraltete historische Referenz; staffing_review und capacity_sensitivity werden beim Bestelldatenaustausch ebenfalls neu berechnet. Konfigurations-/Quellcodehashes dokumentieren jeweils den Auswertungsstand.',
        'Tests decken vollständige und unvollständige isolierte Szenarien, manipulierte Ergebnisse, Qualifikationen/Unter-Anleitung, Mindest-/Pflichtrollen, Vertragsgrenzen, Pausen, Überlappung, Ruhe, Abwesenheit, fehlende Verfügbarkeit, Nacht/DST, Mobilität, Kapazität, Wochenexport und die tatsächliche Streamlit-Planberechnung ab. Testfälle erzeugen keine Produktionsmitarbeitenden oder Rohdaten.',
        'Keine individuelle rechtliche Freigabe: Feiertags-/Bundeslandbezug, Jahres-Sonntage, fremde Beschäftigungen, Vor-/Folgewoche, tarifliche Regeln, Monatsentgelt-/Minijobgrenzen und vollständige Schul-/Jugendanrechnung sind nicht ausreichend belegt. Kandidaten beginnen und enden innerhalb der Planwoche; über deren Rand reichende Dienste erfordern zusätzlichen Kontext. locked berücksichtigt bislang Konflikte und Wochenbudget, aber keine vollständigen rollierenden Randwochenkonten oder Übernahme ihrer Besetzung in alle Bedarfsgleichungen. legally_released bleibt auch bei COMPLETE false. Die Bewertung ist auf dokumentierte Regeln und Kandidatenraster beschränkt.',
        'Phase 4 kann technisch auf PlanningContext.unavailable, previous_keys und dem Änderungsziel aufbauen. Nach Ausfällen muss der Kandidatenraum mit den Sperren neu erzeugt werden. Vollständige Randwochenkonten und das Einfrieren bereits laufender Dienste müssen ergänzt werden. Ausfallsimulationen sind als nicht freigabefähige Prototypszenarien möglich; die heutigen Besetzungslücken müssen sichtbar bleiben.',
        '', '## Reproduktion','',
        'Aus dem bestehenden Projekt: `.\\.venv\\Scripts\\python.exe scripts/run_phase32.py`; Tests: `.\\.venv\\Scripts\\python.exe -m pytest -q`; UI: `scripts/start_app.ps1`, Ansicht „Automatische Schichtplanung“. Keine Import- oder Trainingsbefehle erforderlich. Zeitbegrenzte Suchergebnisse können mit Rechenleistung und OR-Tools-Version variieren; gespeicherter Ergebnisplan und Eingabehashes dokumentieren den tatsächlich ausgewerteten Lauf.',
        '', 'Primärquellen des bestehenden Regelprofils: [ArbZG §3](https://www.gesetze-im-internet.de/arbzg/__3.html), [§4](https://www.gesetze-im-internet.de/arbzg/__4.html), [§5](https://www.gesetze-im-internet.de/arbzg/__5.html), [§11](https://www.gesetze-im-internet.de/arbzg/__11.html), [JArbSchG](https://www.gesetze-im-internet.de/jarbschg/BJNR009650976.html), [TzBfG §12](https://www.gesetze-im-internet.de/tzbfg/__12.html), [Google OR-Tools](https://developers.google.com/optimization/scheduling/employee_scheduling).']
    (output/'planning_report.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    (output/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    return summary


def plot(output,cov,branches,results):
    cache=ROOT/'data/processed/.matplotlib'; cache.mkdir(exist_ok=True)
    os.environ.setdefault('MPLCONFIGDIR',str(cache))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(4,1,figsize=(14,10),sharex=True)
    for ax,branch in zip(axes,sorted(cov.branch_id.unique())):
        data=cov[cov.branch_id==branch]
        data=data.assign(timestamp=pd.to_datetime(data.start)).set_index('timestamp')
        grid=pd.date_range(pd.to_datetime(cov.start).min().normalize(),pd.to_datetime(cov.end).max(),freq='15min')
        data=data.reindex(grid)[['required','assigned']].fillna(0)
        x=data.index
        ax.step(x,data.required,label='Hypothetischer RF-Personalbedarf',color='#147D75',linewidth=1,where='post')
        ax.step(x,data.assigned,label='CP-SAT-Planbesetzung',color='#C66B25',linewidth=1,where='post')
        ax.fill_between(x,data.assigned,data.required,where=data.assigned<data.required,color='#E5A3A0',alpha=.4,step='post')
        ax.set_ylabel(branch+' Personen'); ax.grid(alpha=.15)
    axes[0].legend(loc='upper right',ncol=2); axes[-1].set_xlabel('16.–22.11.2026 · Pausen ohne Abdeckung · Original-Öffnungsannahmen')
    fig.suptitle('Teilplan: Bedarf und geplante Besetzung je Restaurant – nicht freigabefähig')
    fig.tight_layout(); fig.savefig(output/'coverage.png',dpi=160); plt.close(fig)


if __name__=='__main__': document()
