"""Quelleninventar und nachvollziehbarer Bericht über echte Planungskonflikte."""
from restaurant_planning.paths import planning_database
from collections import Counter
import json
import sqlite3
from restaurant_planning.pipeline import ROOT
from .problem import load_employees
from .domain import load_policy


def document():
    output=ROOT/'reports/phase3'; output.mkdir(exist_ok=True)
    employees=load_employees(planning_database())
    with sqlite3.connect(planning_database()) as db:
        rules=[json.loads(r[0]) for r in db.execute("SELECT attributes FROM reference_data WHERE category='Regeln'")]
    inventory=dict(source_rules=rules,employee_count=len(employees),
        detail_counts=dict(Counter({category:sum(len(e.details.get(category,[])) for e in employees.values()) for category in
            ['Qualifikationen','Verfügbarkeit','Schulzeiten','Standortwechsel','Abwesenheiten','Abrufvereinbarungen','Abruf-Referenzfenster']})),
        qualifications='Niveau 1: Unter Anleitung; 2: Eigenständig; 3: Anleiten/Trainieren. Szenario verlangt mindestens Niveau 2.',
        mobility='R09 kennzeichnet Fahrtzeiten ausdrücklich als Simulationsannahmen. Keine bestätigten Wechsel übernommen.',
        policy=load_policy())
    (output/'rule_inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2),encoding='utf-8')
    import pandas as pd
    table=pd.read_csv(output/'benchmark.csv') if (output/'benchmark.csv').exists() else pd.DataFrame()
    single=json.loads((output/'single_F03/cp_sat/result.json').read_text(encoding='utf-8'))
    all_sites=json.loads((output/'all_restaurants/cp_sat/result.json').read_text(encoding='utf-8'))
    columns=['scenario','method','status','preparation_seconds','seconds','coverage_ratio']
    table_lines=['| '+' | '.join(columns)+' |','|'+'|'.join(['---']*len(columns))+'|']
    for _,row in table.iterrows():
        table_lines.append('| '+' | '.join(f'{row[c]:.3f}' if isinstance(row[c],float) else str(row[c]) for c in columns)+' |')
    lines=['# Phase 3 – CP-SAT-Schichtplanung','',
        'Implementiert im bestehenden Projekt. Rohdaten bleiben unverändert. Pläne, Szenarioparameter und Konflikte stehen separat unter reports/phase3.',
        '', '## Ergebnis mit den echten importierten synthetischen Stammdaten', '',
        'Planwoche: 16.11.–22.11.2026. Bedarfsmethode: Random Forest, 20 Bestellungen pro Mitarbeiterstunde, harte Mindestbesetzung 2, je eine eigenständig qualifizierte Person für Kasse und Küche. Gleiche Kandidaten und Restriktionen bei CP-SAT und Baseline.',
        '',*table_lines,'',
        f"F03: {len(single['conflicts'])} lokale Konfliktbefunde. Alle vier Restaurants: {len(all_sites['conflicts'])} Befunde (ein Intervall kann mehrere Befunde besitzen).", 
        'F01: Kein Verfügbarkeitsfenster reicht über 02:00 hinaus bzw. beginnt vor 06:00; der 24/7-Öffnungsannahme fehlt deshalb eine Nachtbesetzung. F03: unter anderem am 18.11. ab 19:30 keine verfügbare eigenständige Küchenbesetzung; bis 23:00 fehlt auch die zweite Person.',
        'Daher wird für diese Daten und dieses Regelprofil kein vollständiger Wochenplan ausgegeben. Es gibt keinen automatisch freigegebenen Beispieldienstplan aus den Echtdaten. Konflikt-Excel-Dateien sind keine fertigen Pläne. Einschränkungen wurden nicht zur Erzeugung eines scheinbar vollständigen Plans gelockert.',
        'Die ausgegebene Abdeckung von 0 % bezeichnet den fehlenden vollständigen Plan. Sie beweist nicht, dass keine Teilbesetzung möglich wäre. Regelverstöße bleiben ohne ausgegebenen Plan unbewertet (null statt vermeintlich 0). Kosten 0 bedeuten hier ebenfalls keine ausgegebenen Dienste.',
        'Die planfreie lokale Machbarkeitsprüfung ist ein zwingender Vorfilter. Unlösbarkeit aufgrund fehlender Kandidaten kann ohne Suchlauf bewiesen werden; für gekoppelte Stunden-/Ruhezeitkonflikte wird CP-SAT ausgeführt. Baseline-Scheitern ohne solchen Beweis ist lediglich ein Greedy-Scheitern.',
        '', '## Funktionsweise', '',
        '1. Betriebsmodell und Datenfingerabdruck prüfen. Die Prognose wird ab bekanntem Stichtag 01.11. rekursiv bis zur Planwoche erstellt. Nur vollständige zukünftige Montag–Sonntag-Wochen innerhalb des bestehenden 31-Tage-Horizonts sind erlaubt.',
        '2. Hypothetischen Personalbedarf aus Phase 2 in jede geöffnete Viertelstunde übertragen. Teilöffnungen werden aus den importierten Öffnungszeitenannahmen erkannt; geschlossene Abschnitte verlangen kein Personal.',
        '3. Schichtvorlagen: 3, 4, 6 und 8 Netto-Stunden; 8h erhalten 30 Minuten Pause an zwei möglichen festen Positionen. Starts im 30-Minuten-Raster. Nur im gesamten Anwesenheitsintervall geöffnete Standorte. Explizit erlaubte 1-/2h-Randfragmente am Wochenbeginn sind im Schlüssel als edge gekennzeichnet; für Abrufarbeit gilt trotzdem die vertragliche Mindesteinsatzdauer.',
        '4. Nur zulässige Mitarbeiter-/Schicht-/Rollen-Kandidaten erzeugen. Pro Variable x ist eine Person einer ganzen Schicht und genau einer Rolle zugeteilt. Qualifikationen werden nicht mehrfach für zwei Rollen gezählt. Pausen decken keine Nachfrage ab.',
        '5. CP-SAT optimiert zuerst die verbleibende Prognoseunterdeckung bei zwingenden Mindest-/Rollenanforderungen. Danach wird die gefundene Unterdeckung nicht verschlechtert und ein gewichtetes Sekundärziel optimiert. Ein Thread, Seed 42, konfigurierbares Zeitlimit; FEASIBLE bedeutet keinen Optimalitätsbeweis. UNKNOWN ist keine bewiesene Unlösbarkeit.',
        '6. Unabhängiger Audit vor Ausgabe. Fehler im Audit verhindern die Ausgabe. Baseline verwendet dieselben Filter, Budgets und Auditregeln; sie weist chronologisch geeignete Personen mit großem Deckungsgewinn, geringer Sollauslastung und niedrigen Löhnen zu, ohne Backtracking.',
        '', '## Hard Constraints', '',
        '- Aktiver Vertrag, Vertragsbeginn/-ende, explizite Wochenverfügbarkeit, grundsätzliche Wochenend-/Nachtbereitschaft, genehmigte Abwesenheiten und zusätzliche Szenariosperren.',
        '- Aktive Rollenqualifikation mindestens Stufe 2, harte Mindestbesetzung und getrennte Rollenbesetzung je geöffneter Viertelstunde.',
        '- Keine Doppelzuweisung/Überlappung; Ruhezeit in UTC; zusätzlich konservativ mindestens 24h zwischen Schichtstarts. Wochen-/Tagesbudgets ohne Pausen, Flex-Obergrenzen und Abruf-Maximalstunden. Standardprofil verwendet keine Arbeitszeitverlängerung und keine Ruhezeitverkürzung.',
        '- Pausenlänge und maximale kontinuierliche Arbeit; keine Pausenbesetzung. Höchstens sechs berührte Arbeitstage für Erwachsene; bei Sonntagsarbeit innerhalb der Woche ein freier 35h-Block als konservative Verbindung aus Ersatzruhetag und Standardruhezeit.',
        '- Abrufarbeit: gültige Vereinbarung, Referenzfenster, individuelle Mindesteinsatzdauer und Ankündigungsfrist aus Quelle. Keine pauschalen Ersatzwerte bei fehlender Vereinbarung.',
        '- Minderjährige standardmäßig gesperrt: individuelle Schul-/Jugendschutzfreigaben fehlen. Optionaler explizit bestätigter Testpfad mit 8h/40h, 12h Ruhe, fünf Tagen, 06–20 Uhr, ohne Wochenend-/Feiertagsausnahmen, abgestuften Pausen und vollständiger Schultagssperre. Unterrichtstage werden vorsorglich auch bei anderen Beschäftigten gesperrt.',
        '- Standortwechsel nur mit zusätzlicher Bestätigung zu Person, Route, Mobilität, Verfügbarkeit und Reisezeit. Theoretische Quelldaten reichen nicht aus. Reisezeit wird zusätzlich zum Ruheabstand berücksichtigt. Im Standardprofil keine Standortwechsel.',
        '- Lokale mehrdeutige/nicht existierende Zeitpunkte werden abgewiesen. Eindeutige Nachtschichten über Mitternacht werden über tatsächliche UTC-Minuten gerechnet; Herbstnacht kann dadurch das Tageslimit überschreiten.',
        '', '## Soft Constraints', '',
        'Prognosebedarf oberhalb der Mindest-/Rollenbesetzung ist das primäre Ziel. Sekundär: Abweichung von vereinbarten Wochenstunden, Überstunden, Streuung relativer Vertragsauslastung, erkannte Früh-/Spätpräferenzen, Standortwechsel, modellierte Bruttolohnkosten und Änderungen zu vorhandenen Schlüsseln.',
        'Standardmäßig sind Wochenstunden Sollziele, keine zwingend zu verplanenden Mindeststunden. Unterplanung wird pro Person ausgewiesen und gilt nicht als erfüllter Vertrag. Der Schalter enforce_contract_minimum macht die vorhandenen Flex-Untergrenzen zwingend; bei Unlösbarkeit entsteht kein Plan. Vergütungs-/Beschäftigungspflichten sind damit nicht abschließend rechtlich bewertet.',
        'Kosten umfassen nur Bruttostundenlohn × Nettoeinsatzzeit. Pausen gelten für diese Kostenannahme als unbezahlt. Nacht-/Sonntagszuschläge, Arbeitgeberbeiträge, Wegevergütung und tarifliche Besonderheiten fehlen. Freitextpräferenzen werden nur für erkannte Früh-/Mittags- bzw. Spätwünsche ausgewertet; übriger Text bleibt Prüfhinweis.',
        '', '## Noch nicht freigegeben bzw. nicht implementiert', '',
        'Kein individuell bestätigtes Tarif-/Rechtsprofil, keine bestätigten realen Öffnungszeiten, keine Bundesländer/Feiertagskalender, keine Jahres-Sonntagshistorie oder Arbeitszeit anderer Arbeitgeber. Vor-/Folgewoche und Monatsentgeltbudgets sind unvollständig. Minijob-Entgeltgrenze und tatsächliche Schul-/Ausbildungsanrechnung können ohne diese Daten nicht vollständig geprüft werden. Minderjährige bleiben deshalb regulär ausgeschlossen.',
        'Keine rechtsverbindliche Produktionsfreigabe. Auch ein vom Modell zulässiger Plan trägt legally_released=false. Die Regelparameter und Primärquellen stehen in config/planning.json; Quellenprüfung ist keine individuelle arbeitsrechtliche Freigabe.',
        'Die Kandidatenraster begrenzen den Suchraum. Allgemeine minutengenaue Schichtgestaltung, geteilte Dienste, Mehrwochen-Ausgleich, dynamische Rollenwechsel innerhalb einer Schicht und tarifliche Ausnahmen sind nicht implementiert. Eine Unlösbarkeit ist immer relativ zu den dokumentierten Vorlagen und Regeln zu lesen.',
        '', '## Vorbereitung Phase 4', '',
        'PlanningContext enthält zusätzliche Nichtverfügbarkeitsintervalle, vorhandene Zuweisungsschlüssel und feste Randdienste. Der Kandidatenfilter kann Personen sperren, das Sekundärziel bestraft Änderungen. Kein Ausfallsimulator und keine automatische personenbezogene Ausfallannahme implementiert. Rollierende Mehrwochenkonten und Einfrieren kompletter laufender Pläne müssen in Phase 4 ergänzt werden.',
        '', '## Tests und Beispielszenario', '',
        'Isolierte Tests führen CP-SAT und Baseline auch auf einem tatsächlich lösbaren vollständigen Testproblem aus. Diese Prüffälle sind ausdrücklich keine zusätzlichen Personal-/Nachfrage-Rohdaten und werden nicht als Restaurant-Dienstplan ausgegeben. Sie prüfen u. a. Qualifikation, Rollenexklusivität, Wochenbudgets, Ruhe, Pausen, Nacht/DST, Abwesenheit, Abrufarbeit, Mobilität, Minderjährige, Sonntag, strikte Vertragsminima und Excel-Roundtrip.',
        '', '## Start', '',
        'python -m restaurant_planning.optimization.service --start 2026-11-16',
        'Streamlit: Ansicht Automatische Schichtplanung; Restaurant wählen, Montag wählen, RF/Durchschnitt wählen, Button drücken. Ergebnis oder genaue Konflikte sowie Excel-Download erscheinen.',
        '', '## Primärquellen', '',
        '[ArbZG §3](https://www.gesetze-im-internet.de/arbzg/__3.html), [§4](https://www.gesetze-im-internet.de/arbzg/__4.html), [§5](https://www.gesetze-im-internet.de/arbzg/__5.html), [§11](https://www.gesetze-im-internet.de/arbzg/__11.html).',
        '[JArbSchG](https://www.gesetze-im-internet.de/jarbschg/BJNR009650976.html), [Arbeit auf Abruf](https://www.gesetze-im-internet.de/tzbfg/__12.html).',
        '[Google OR-Tools Employee Scheduling](https://developers.google.com/optimization/scheduling/employee_scheduling).']
    (output/'planning_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
