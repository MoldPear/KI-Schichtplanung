"""Lesbarer Bericht zu Daten, Modellannahmen und nicht auflösbaren Engpässen."""
import json
import pandas as pd
from restaurant_planning.pipeline import ROOT


def markdown_table(frame):
    fields=list(frame.columns)
    lines=['| '+' | '.join(fields)+' |','|'+'|'.join(['---']*len(fields))+'|']
    for row in frame.to_dict('records'):
        lines.append('| '+' | '.join(str(row[k]).replace('|','/') for k in fields)+' |')
    return lines


def render(directory=None):
    directory=directory or ROOT/'reports/phase3/diagnostics'
    result=json.loads((directory/'summary.json').read_text(encoding='utf-8'))
    staff=pd.read_csv(directory/'restaurant_summary.csv')
    people=pd.read_csv(directory/'employee_restrictions.csv')
    gaps=pd.read_csv(directory/'bottlenecks_intervals.csv')
    slots=pd.read_csv(directory/'all_open_slots.csv')
    sensitivity=pd.read_csv(directory/'sensitivity_summary.csv')
    sensitivity_display=sensitivity.rename(columns={
        'branch_id':'Restaurant','uncoverable_quarters__current_hard_possible':'Aktuell nicht besetzbare Viertelstunden',
        'uncoverable_quarters__ideal_template_upper_bound_possible':'Auch bei idealen Vorlagen',
        'uncoverable_quarters__additional_roles_upper_bound_possible':'Auch mit weiteren Einsatzrollen',
        'uncoverable_quarters__youth_approval_upper_bound_possible':'Auch bei Jugend-Freigabeobergrenze',
        'zero_available_any_restaurant':'Viertelstunden ohne verfügbare Person filialübergreifend'})
    evidence=json.loads((directory/'source_evidence.json').read_text(encoding='utf-8'))
    columns=['branch_id','staff','adults','minors','employees_with_candidates','excluded_whole_week','contract_hours','contract_hours_with_candidates','forecast_staff_hours']
    display=staff[columns].rename(columns={'branch_id':'Restaurant','staff':'Stammpersonal','adults':'Erwachsene','minors':'Minderjährige',
        'employees_with_candidates':'Mit zulässiger Schichtoption','excluded_whole_week':'Ohne Schichtoption',
        'contract_hours':'Vertragsstunden/Woche','contract_hours_with_candidates':'Vertragsstunden der Kandidaten','forecast_staff_hours':'RF-Bedarfsstunden'})
    # Zusätzliche Fakten zu anderen eigenständigen Skills, keine neue Rollenzuweisung.
    secondary=people[(~people['minor'])&(~people['qualified_kassier'])&(~people['qualified_kitchen'])&people['independent_any_skill']]
    excluded=[]
    for branch in staff.branch_id:
        p=people[people.branch_id==branch]
        excluded.append(dict(Restaurant=branch,Minderjährige=int(p.minor.sum()),
            Erwachsene_ohne_Kasse_Küche=int(((~p.minor)&(~p.qualified_kassier)&(~p.qualified_kitchen)).sum()),
            Davon_andere_eigenständige_Skills=int((secondary.branch_id==branch).sum()),
            Zusätzlich_ohne_Zeitoption=int((p.week_result=='ALLE_ZEITFENSTER_DURCH_KONKRETE_FILTER_GESPERRT').sum())))
    opening=[]
    for row in evidence['opening_sources']:
        opening.append(dict(Restaurant=row['filiale_id'],Von=row['oeffnet_annahme'],Bis=row['schliesst_annahme'],
                            Quelle='Bestellzahlen-Excel / FILIALEN_ANNAHMEN',Bestätigung='synthetische Annahme'))
    gapdisplay=gaps[['branch_id','start','end','advertised_available','available_after_gates','kassier','kitchen','matched_roles','candidate_people','category']].copy()
    gapdisplay['start']=pd.to_datetime(gapdisplay.start).dt.strftime('%d.%m. %H:%M')
    gapdisplay['end']=pd.to_datetime(gapdisplay.end).dt.strftime('%d.%m. %H:%M')
    gapdisplay=gapdisplay.rename(columns={'branch_id':'Restaurant','start':'Von','end':'Bis','advertised_available':'Explizit verfügbar',
        'available_after_gates':'Nach Personenfiltern','kassier':'Kasse ≥2','kitchen':'Küche ≥2','matched_roles':'Verschiedene Rollenpersonen','candidate_people':'Personen in Vorlagen','category':'Einordnung'})
    stage=pd.read_csv(directory/'restriction_funnel.csv')
    relevant=stage[stage.stage.isin(['active_contract','youth_gate','approved_absence','school_day','on_call_reference','on_call_notice'])].copy()
    totals=dict(contract_hours=float(staff.contract_hours.sum()),candidate_contract_hours=float(staff.contract_hours_with_candidates.sum()),
                forecast_hours=float(staff.forecast_staff_hours.sum()),minimum_hours=float(staff.minimum_staff_hours.sum()),
                secondary_qualified_adults=len(secondary))
    lines=['# Ursachenanalyse der nicht erfüllbaren Wochenplanung','',
        '**Ergebnis:** Es gibt keinen Nachweis, dass insgesamt zu wenige Mitarbeitende eingestellt sind. Es gibt nachweisbare zeitliche und qualifikationsbezogene Lücken im aktuellen Daten-/Szenariostand. Die technischen Konfigurationseinschränkungen sind keine alleinige Erklärung: Bei bisheriger 24/7-Annahme für F01 bleibt 02:00–06:00 unbesetzt, weil in allen vier Restaurants zusammen niemand explizit verfügbar ist.',
        '', 'Untersuchte Woche: 16.–22.11.2026. Vergleichszeitpunkt: 11.11.2026, 18:00 Europe/Berlin. RF-Stichtag und Bedarf bleiben identisch zur Phase-3-Auswertung. Rohdaten, Mitarbeitendenzahl und produktives Regelprofil wurden nicht geändert.',
        '', '## 1. Tatsächlich vorhandenes und im jetzigen Modell nutzbares Personal', '',
        *markdown_table(display),'',
        'Alle 173 Personen sind aktiv und ihre Verträge berühren die untersuchte Woche. „Mit Schichtoption“ bedeutet mindestens eine zulässige Mitarbeiter-/Schicht-/Rollen-Kombination, nicht ganzwöchige oder gleichzeitige Verfügbarkeit. Die Vertragsstunden der Kandidaten sind keine garantierte nutzbare Kapazität.',
        f"Insgesamt: {totals['contract_hours']:.0f} Vertragsstunden, davon {totals['candidate_contract_hours']:.0f} bei Personen mit mindestens einer Vorlage. Hypothetischer RF-Bedarf: {totals['forecast_hours']:.0f} Personalstunden, harte Mindestbesetzung: {totals['minimum_hours']:.0f} Stunden. Summenüberschuss löst keine Uhrzeit-/Qualifikationslücke.",
        '', *markdown_table(pd.DataFrame(excluded)), '',
        'Diese Ausschlussaufteilung ist disjunkt: zuerst Minderjährigensperre, danach fehlende eigenständige Kassen-/Küchenqualifikation bei Erwachsenen, danach verbleibende Zeitsperre. Restriktionen können dieselbe Person zusätzlich betreffen; solche Mehrfachbefunde stehen in employee_restrictions.csv und dürfen nicht addiert werden.',
        'Zusätzlich ausgeschlossen ist M0126 (Annika Neubauer, F03): Verfügbarkeit nur Mittwoch und Donnerstag; genehmigter Urlaub V0136 vom 18. bis einschließlich 21.11. blockiert beide möglichen Tage. Kein Konfigurationsfehler und keine pauschale Abwesenheit aller Mitarbeitenden.',
        '', '## 2. Öffnungszeiten und Herkunft', '', *markdown_table(pd.DataFrame(opening)), '',
        'Verwendet wird FILIALEN_ANNAHMEN aus Synthetische_Bestellzahlen_4_Restaurants_12_Monate.xlsx. Die exakten Uhrzeiten stammen nicht aus bestätigten realen Betriebskalendern. F01s Stammdatenbeschreibung „24/7“ stimmt zwar damit überein, die Verfügbarkeit widerspricht aber der abgeleiteten Nachtbesetzung. F02/F04 öffnen über Mitternacht; das wird korrekt ausgewertet. Gleicher Beginn und Schluss bei F01 bedeutet laut Profil 24h, nicht geschlossen.',
        'Für F01 ist daher eine Daten-/Annahmeninkonsistenz belegt, aber nicht bewiesen, welche Seite sachlich falsch ist. Öffnung nicht automatisch verkürzen und Verfügbarkeiten nicht erfinden. Änderungen an einem bestätigten zukünftigen Betriebskalender erfordern eine darauf abgestimmte Prognose-/Bedarfsberechnung.',
        '', '## 3. Fehlende Verfügbarkeiten', '',
        f"Alle 173 Mitarbeitenden haben Einträge: insgesamt 786, jeweils zwei bis sechs Wochentage. Es fehlen {result['missing_employee_weekday_rows']} Mitarbeiter-/Wochentagszeilen gegenüber sieben Tagen pro Person. Niemand wurde wegen eines komplett fehlenden Verfügbarkeitsblatts ausgeschlossen.",
        'Die geprüften Datenwörterbuchzeilen beschreiben positive verfügbare Zeitfenster. Eine ausdrückliche Regel „fehlende Zeile = ganztägig verfügbar“ wurde nicht gefunden. Fehlende Zeilen deshalb als unbestätigt behandeln und nicht automatisch freigeben. Die aktuelle Positivlisten-Auswertung ist für Planung sicher, darf aber nicht als nachgewiesene tatsächliche Unverfügbarkeit bezeichnet werden.',
        'Vortagsfenster mit bis_folgetag=Ja gelten auf dem Folgetag weiter. Ein fehlender Dienstagseintrag verhindert beispielsweise nicht die bestätigte Fortsetzung einer Montagsschicht bis Dienstag 02:00. Explizit angrenzende Zeitfenster werden vereinigt; echte Lücken werden nicht gefüllt.',
        'Es wurden keine Konflikte gefunden, bei denen ein explizites Wochenend-/Nachtfenster durch einen entgegenstehenden grundsätzlichen Wochenend-/Nachtwert blockiert wird. Diese beiden Filter verursachen daher keine versteckten Fehlinterpretationen positiver Zeitfenster in dieser Woche.',
        '', '## 4. Welche konkreten Restriktionen wirken?', '',
        *markdown_table(relevant),'',
        'Die letzte Spalte zählt Betroffene in mindestens einer geöffneten Viertelstunde, auch wenn dort gar kein positives Verfügbarkeitsfenster vorliegt. Sie ist keine Anzahl ganzwöchig ausgeschlossener Personen. Die Überlebenszahl zählt Personen mit wenigstens einem verbleibenden Zeitfenster nach kumulativen Filtern, noch ohne Schicht-/Rollenprüfung.',
        '14 Personen haben mindestens eine genehmigte Abwesenheit, die geöffnete Zeiten dieser Woche berührt (F01 5, F02 3, F03 4, F04 2). Nur M0126 fällt dadurch zusätzlich aus dem vorher sonst rollenfähigen Kandidatenpool. Weitere Ausschlüsse können bereits unter einer anderen Hauptursache gezählt sein. Für alle zwölf Abrufkräfte werden Referenzfenster angewandt; die Ankündigungsfrist ist für diese Planwoche am angegebenen Vergleichszeitpunkt kein Engpass.',
        'Standortwechsel sind nicht pauschal gesetzlich verboten, aber im Datensatz nur theoretisch mit angenommenen Fahrtzeiten beschrieben. Ohne zusätzliche Bestätigung keine filialfremden Zuweisungen. Selbst eine bestätigte allgemeine Mobilität würde F01 02–06 nicht lösen, weil filialübergreifend niemand diese Zeit positiv abdeckt.',
        '', '## 5. Qualifikationen und Mindestbesetzung', '',
        'KASSE=1 und KUECHE=1 je geöffneter Viertelstunde sowie Mindestbesetzung=2 sind hypothetische Projektannahmen. Sie stehen nicht als bestätigtes betriebliches Besetzungssoll in den Stammdaten. Sie sind plausibel als konservatives Testszenario, aber nicht empirisch validiert. Die Rollenanforderungen sind keine gesetzlichen Zahlen.',
        'Qualifikationsstufe 1 bedeutet laut Quelle „unter Anleitung“, Stufe 2 „eigenständig“, Stufe 3 „Anleiten/Trainieren“. Stufe 1 nicht einfach als selbstständig freigeben. Ein Mitarbeiter mit beiden Qualifikationen ist eine Person und kann nicht gleichzeitig als zwei zwingende Rollenpersonen gezählt werden.',
        f"Die Kandidatenerzeugung verwendet nur die Schlüssel der Pflichtrollen. Dadurch werden {totals['secondary_qualified_adults']} Erwachsene mit eigenständigen Fähigkeiten in anderen Bereichen unnötig aus sämtlichen ergänzenden Aufgaben herausgehalten. Das ist eine Modellierungsbeschränkung: zulässige Einsatzrollen und Pflichtbesetzungen müssen getrennt werden. Dies erweitert den allgemeinen Personalpool, ersetzt aber keine fehlende eigenständige Küche/Kasse.",
        'Die pauschale Sperre der 28 Minderjährigen ist eine vorsorgliche Projektentscheidung, kein Nachweis, dass Jugendliche grundsätzlich nicht arbeiten dürfen. R04 beschreibt erfüllte Vollzeitschulpflicht als synthetische Annahme. Individuelle Voraussetzungen und die vollständige Schulzeitanrechnung sind vor einer Freigabe zu prüfen. Die Sensitivitätszählung mit weiterhin eingeschränkten Jugendzeiten beseitigt keinen der aktuellen lokalen Pflichtengpässe.',
        '', '## 6. Schichtvorlagen', '',
        'Aktuell: 3/4/6/8 Netto-Stunden, Starts alle 30 Minuten, lange Schichten mit expliziten Pausen. Die Stammdaten verwenden ebenfalls volle oder halbe Stunden; das Start-Raster schneidet daher keine anders gerasterten Quellanfänge ab.',
        f"Ein relevanter Längen-Mismatch bleibt: {result['template_windows_improvable']} offene Verfügbarkeitssegmente erwachsener Personen könnten mit zusätzlichen halbstündigen Netto-Längen besser genutzt werden. Beispiel 15:30–23:00: aktuell maximal 6 Netto-Stunden; 7 Netto-Stunden plus 30 Minuten Pause passen in dieselbe bestätigte Spanne. Die Summe theoretischer Einzelverbesserungen beträgt {result['sum_hypothetical_extra_net_minutes']/60:.1f} Stunden; sie ist wegen Überschneidungen, Wochenlimits und Pausen **keine** zusätzlich garantierte Wochenkapazität.",
        'Fehlende Nachtübernahmen am Wochenrand sind ein weiterer Modellvorbehalt: F01 Montag 00–02 könnte grundsätzlich durch eine am Sonntag beginnende Schicht gedeckt werden. Der aktuelle Wochenzuschnitt kennt diesen Dienst nicht. Dafür braucht es bestätigte Randdienste und Wochenbudgets, keine erfundene Kurzschicht. Im aktuellen F01-Intervall fehlt allerdings zusätzlich eine zweite passende Rollenperson.',
        'Mindestens 24 Stunden Abstand zwischen Schichtstarts ist eine zusätzliche konservative Projektregel. Ebenso wird die Sonntagsersatzruhe vorsorglich in dieselbe Woche gelegt. Beides ist enger als eine vollständige mehrwöchige Planung. Eine Überarbeitung muss echte Arbeits-/Ruhezeit- und Ausgleichsprüfungen beibehalten. Keine dieser Zusatzregeln erklärt einen lokalen Zeitpunkt mit null verfügbaren Personen.',
        '', '## 7. Tatsächliche Engpässe je Zeitintervall', '',
        'Einordnung: DATENLUECKE_VERFUEGBARKEIT bedeutet weniger als zwei positive Zeitnachweise vor allen Qualifikations-/Jugendfiltern. Erst nach Bestätigung der Öffnungszeiten und Vollständigkeit der Verfügbarkeit ist dies ein belegter tatsächlicher zeitlicher Personalmangel. DATENKONFLIKT_ODER_UNBESTAETIGTE_ANFORDERUNG bezeichnet genügend positive Zeitnachweise, aber nicht erfüllbare Personen-/Rollenvorgaben. Das beweist keinen falschen Rohwert; insbesondere die Rollenvorgaben sind unbestätigte Szenarioanforderungen. Ein reiner Vorlagen-Konfigurationsmangel wäre eine dritte Kategorie; er ist für keines der aktuell unlösbaren Viertelstunden der alleinige Grund. Konkrete Importfehler wurden nicht gefunden.',
        'Die folgende Tabelle umfasst alle zusammengefassten Engpassintervalle. Datumsangaben beziehen sich auf November 2026; ein Ende 23.11. 00:00 liegt am Ende der Planwoche. Rollenpersonen werden mittels eindeutiger Zuordnung gezählt. Personen-IDs und sämtliche Viertelstunden stehen in den CSV-Dateien.',
        '',*markdown_table(gapdisplay),'',
        f"Insgesamt {result['bottleneck_quarters']} nicht lokal erfüllbare Viertelstunden = {result['bottleneck_quarters']/4:.1f} Restaurantstunden. {result['bottleneck_categories']['DATENLUECKE_VERFUEGBARKEIT']/4:.1f} davon haben schon vor Jugend-, Qualifikations- oder Vorlagenfiltern weniger als zwei positive Verfügbarkeitsnachweise. Das ist ein zeitlicher Kapazitätsengpass **falls** Öffnung und Vollständigkeit der Verfügbarkeit bestätigt werden; noch kein Beweis erforderlicher Neueinstellungen.",
        '', '## 8. Können reine Konfigurationskorrekturen den vollständigen Plan ermöglichen?', '',
        *markdown_table(sensitivity_display),'',
        'Alle Zahlen mit Präfix uncoverable_quarters zählen weiterhin nicht besetzbare Viertelstunden, keine erfolgreichen Pläne. Obergrenzen sind bewusst keine Dienstplanfreigaben: sie prüfen nur, ob die bestätigten Personen pro Zeitpunkt überhaupt reichen könnten, ohne Wochenstunden mehrfach zu verplanen.',
        '**Nein, nicht bei unveränderten bisherigen Öffnungs-, Verfügbarkeits- und Pflichtrollenannahmen.** Selbst die optimistische Annahme perfekt passender Vorlagen, zusätzlicher allgemeiner Einsatzrollen oder geklärter Jugendfreigaben beseitigt die 298 lokalen Pflichtengpässe nicht. F01s 28 offene Stunden 02–06 enthalten filialübergreifend keinen einzigen positiven Verfügbarkeitsnachweis. Ein weiterer CP-SAT-Suchlauf mit lediglich günstigeren Kosten, anderen Fairnessgewichten oder mehr Laufzeit kann diese Datenlücke nicht lösen. Falls die Öffnungsannahmen fachlich falsch sind, ist deren bestätigte Korrektur ein anderes Bedarfsszenario, das neu geprüft werden muss; seine Machbarkeit wird hier nicht vorweggenommen.',
        '', '## 9. Notwendige konkrete Änderungen ohne Neueinstellungen', '',
        '1. Öffnungsannahmen je Filiale fachlich bestätigen. Falls real falsch, zukünftigen Betriebskalender versioniert korrigieren und Prognosebedarf passend neu berechnen; Rohdateien unverändert lassen.',
        '2. Fehlende Wochentage ausdrücklich als unbekannt/verfügbar/nicht verfügbar klären. Für F01 bei bestätigtem 24/7-Betrieb konkrete Nachtverfügbarkeiten vorhandener Mitarbeitender 02–06 erheben und bestätigen. Mindestens zwei geeignete Rollenpersonen pro geöffnetem Zeitpunkt benötigt das aktuelle Profil. Ohne solche Zusagen bleibt 24/7 unerfüllbar.',
        '3. Die im Engpassbericht genannten Kassen-/Küchenlücken mit vorhandenen Mitarbeitenden klären: andere bestätigte Einsatzzeiten, nachgewiesene Qualifikationsaktualisierung/Schulung oder bestätigte Mobilität samt Reisezeit und Verfügbarkeit. Keinen Skill hochstufen, bevor er nachgewiesen ist. Für F03 insbesondere Mittwoch 19:30–23:00 und Sonntag 07:00–10:00 Küche; F04 Freitag 07:00–10:00 zweite Person.',
        '4. Tatsächlich erforderliche Rollenanzahl und Mindestbesetzung je Zeitfenster betrieblich bestätigen. Nur sachlich falsche Szenarioannahmen korrigieren; nicht Anforderungen beliebig absenken, um einen Plan zu erhalten.',
        '5. Einsatzrollen von Pflichtrollen trennen; passende Service-/Ausgabe-/Getränkeaufgaben für vorhandene qualifizierte Mitarbeitende ermöglichen. Zusätzliche Netto-Längen 3,5/4,5/5/5,5/6,5/7/7,5 Stunden mit korrekten Pausen und bestätigte Randdienste in den Kandidatenraum aufnehmen.',
        '6. Jugendvoraussetzungen individuell klären und ein vollständiges Jugendschutz-/Schulmodell verwenden. Erst dann betroffene Personen freigeben. Die Nachtlücke 02–06 kann damit nicht geschlossen werden.',
        '7. Arbeitszeit-/Ausgleichskontext vor und nach der Woche ergänzen und das überstrenge 24h-Start-Raster durch eine fachlich geprüfte Arbeitszeitprüfung ersetzen. Gesetzliche Arbeitszeit-, Pausen- und Ruheanforderungen bleiben bestehen.',
        'Danach erneut zunächst lokale Rollen-/Personenabdeckung prüfen, anschließend den vollständigen CP-SAT-Lauf einschließlich Wochenbudgets und Ruhezeiten. Ein vollständiger Plan mit den 173 vorhandenen Personen ist ohne neue positive Angaben derzeit nicht nachweisbar. Zusätzliche synthetische Mitarbeitende würden Datenlücken verdecken und sind durch diese Analyse nicht begründet.',
        '', '## Prüfbelege und Reproduktion', '',
        'python -m restaurant_planning.optimization.diagnostics',
        'Die Diagnose überschreibt nur ihren eigenen Berichtsordner. summary.json dokumentiert Rohdaten- und Profilintegrität. Keine neuen Mitarbeitenden, keine produktiven Regeländerungen, keine gesetzliche Lockerung und kein neuer Plan aus unbestätigten Angaben.',
        'Die alte Statistik rejected_candidates zählt Schicht-/Mitarbeiter-/Rollen-Kombinationen und jeweils nur den ersten Ablehnungsgrund. Sie darf nicht als Anzahl ausgeschlossener Mitarbeitender gelesen werden. Dieser Bericht verwendet eindeutige Mitarbeiter-IDs und unabhängige Ursachen.',
        '', 'Technische Rechtsquellen des unveränderten Profils: [ArbZG §3](https://www.gesetze-im-internet.de/arbzg/__3.html), [§5](https://www.gesetze-im-internet.de/arbzg/__5.html).']
    (directory/'causes_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return totals


if __name__=='__main__': render()
