# Phase 5 – Systematische Evaluation

**Historischer Auswertungsbericht vom 18.11.2026.** „Aktuell“ und „neue Läufe“
beziehen sich im folgenden Originalbericht auf diesen Zeitpunkt, nicht auf den
heutigen Projektstand. Für Start und Bedienung gilt die
[Projektanleitung](../../../README.md); bei dieser Dokumentationsprüfung wurde
keine Evaluation wiederholt.

Auswertung des bestehenden Prototyps für vier Restaurants mit den aktuellen synthetischen Daten. Alle nachfolgenden Messwerte stammen aus neuen Läufen. Frühere Berichte, Modelle, Rohdaten und Regeln wurden nicht überschrieben.

## Was wurde verglichen?

- Prognose: gespeicherter Random Forest gegen den vorhandenen historischen Durchschnitt je Filiale, Wochentag und 4h-Fenster.
- Wochenplanung: bestehendes CP-SAT-Verfahren gegen Greedy auf demselben RF-Bedarf, denselben Mitarbeitenden, Schichtvorlagen und Regeln.
- Krankheit: einfache Ersatzsuche gegen CP-SAT stable_v2 für M0001, M0136 und gleichzeitig M0136/M0138/M0139.

## 1. Prognosequalität ohne Datenleck

Training: November 2025 bis August 2026. Die ersten 28 Tage dienen dem Aufbau der Lags. Validierung: September 2026. Test: Oktober 2026. Verwendet wird ausschließlich demand_evaluation.joblib (Trainingsstand 31.08.), nicht das auf späteren Daten trainierte Betriebsmodell. Es wurde kein Modell neu trainiert. Die bestehende Parameterauswahl erfolgte anhand des September-MAE. Der Oktober dient weiterhin ausschließlich der Evaluation; seine wiederholte Berechnung wählt keine neuen Parameter.

Jede Monatsprognose erhält nur vor dem Monatsanfang abgeschlossene Beobachtungen. September ist am 01.10. bekannte Historie. Innerhalb des Monats werden unbekannte Lags rekursiv durch Prognosen ersetzt. Ein Merge mit den Ist-Zielwerten erfolgt erst nach der Prognose.

MAE und RMSE: Bestellungen je Filiale und 4h-Fenster, einschließlich geschlossener Nullfenster. All ist über alle Fenster gewichtet; es ist kein Fehler einer aggregierten Tages- oder Filialsummenprognose. Drei Laufzeitwiederholungen erzeugen keine zusätzlichen unabhängigen Testdaten.

| split | branch_id | rf_mae | mean_mae | mae_improvement_percent | rf_rmse | mean_rmse |
|---|---|---|---|---|---|---|
| validation | All | 12.96 | 18.32 | 29.27 | 19.47 | 25.32 |
| validation | F01 | 14.68 | 19.13 | 23.26 | 22.08 | 25.16 |
| validation | F02 | 12.24 | 21.08 | 41.94 | 17.2 | 29.12 |
| validation | F03 | 15.73 | 19.65 | 19.98 | 23.04 | 27.01 |
| validation | F04 | 9.18 | 13.41 | 31.56 | 14.21 | 18.8 |
| test | All | 10.4 | 25.13 | 58.61 | 15.34 | 32.92 |
| test | F01 | 12.92 | 27.72 | 53.38 | 17.9 | 34.58 |
| test | F02 | 11.06 | 27.9 | 60.35 | 16.84 | 36.34 |
| test | F03 | 9.64 | 25.81 | 62.67 | 13.94 | 34.28 |
| test | F04 | 8.0 | 19.1 | 58.15 | 11.97 | 25.35 |

![Prognosefehler im Oktober](forecast_errors.png)

Die Bestellzahlen sind synthetisch. Auch der Nachfrageanstieg wurde modelliert. Ein Vorteil auf diesen Daten ist ein Demonstrationsergebnis und kein Nachweis für reale Restaurants.

## 2. Automatische Wochenplanung

Testwoche: 16.–22.11.2026. Rekonstruierter Planungszeitpunkt: 11.11.2026, 12:00 Uhr, Europe/Berlin. Beide Verfahren verwenden denselben prognostizierten Bedarf und unveränderte Personalregeln. Es wird das bestehende Teilplanverfahren verwendet, ohne Öffnungszeiten oder Verfügbarkeiten zu lockern. Die Woche ist ein Demonstrationsszenario nach dem historischen Datenende; reale Nachfrage oder optimale Dienstplanlabels für diese Woche fehlen.

Mittelwerte über die Wiederholungen; vollständige Einzelwerte und Streuungen stehen in planning_runs.csv und planning_summary.csv.

| branch_id | method | required_staff_hours_mean | covered_staff_hours_mean | coverage_ratio_mean | uncovered_staff_hours_mean | wage_cost_eur_mean |
|---|---|---|---|---|---|---|
| All | cp_sat | 4198.0 | 2934.0 | 0.7 | 1264.0 | 51277.35 |
| All | greedy | 4198.0 | 2902.5 | 0.69 | 1295.5 | 51236.3 |
| F01 | cp_sat | 1252.0 | 856.0 | 0.68 | 396.0 | 15537.05 |
| F01 | greedy | 1252.0 | 854.0 | 0.68 | 398.0 | 15537.05 |
| F02 | cp_sat | 1192.0 | 794.5 | 0.67 | 397.5 | 13612.62 |
| F02 | greedy | 1192.0 | 789.0 | 0.66 | 403.0 | 13584.83 |
| F03 | cp_sat | 937.0 | 707.5 | 0.76 | 229.5 | 11833.02 |
| F03 | greedy | 937.0 | 698.5 | 0.75 | 238.5 | 11840.65 |
| F04 | cp_sat | 817.0 | 576.0 | 0.71 | 241.0 | 10294.65 |
| F04 | greedy | 817.0 | 561.0 | 0.69 | 256.0 | 10273.77 |

![Abdeckung nach Restaurant](planning_coverage.png)

## 3. Krankheit und Ersatzplanung

Alle Ausfälle werden am 18.11.2026, 10:00 Uhr gemeldet; Krankheit von 18.11., 12:00 Uhr bis 19.11., 12:00 Uhr. Die Einzelfälle haben keine zusätzlichen Zukunftszusagen. Der Mehrfachausfall übernimmt die bestehende ausdrückliche Schutzzusage. Alle Methoden starten vom selben gespeicherten Phase-3.2-CP-SAT-Plan, nicht von den wechselnden neuen Phase-5-Wochenplänen.

| scenario | method | original_uncovered_hours_mean | outage_added_gap_hours_mean | outage_restored_hours_mean | additional_gap_hours_mean | original_gap_improvement_hours_mean | changed_assignments_mean | wage_cost_eur_mean |
|---|---|---|---|---|---|---|---|---|
| M0001 | greedy_repair | 1263.5 | 4.5 | 0.0 | 4.5 | 0.0 | 0.0 | 51277.35 |
| M0001 | stable_v2 | 1263.5 | 4.5 | 1.0 | 3.5 | 0.0 | 6.0 | 51272.85 |
| M0136 | greedy_repair | 1263.5 | 3.0 | 1.5 | 1.5 | 0.0 | 1.0 | 51325.35 |
| M0136 | stable_v2 | 1263.5 | 3.0 | 2.5 | 0.5 | 1.0 | 4.0 | 51261.35 |
| multiple | greedy_repair | 1263.5 | 11.0 | 2.0 | 9.0 | 0.0 | 2.0 | 51371.1 |
| multiple | stable_v2 | 1263.5 | 11.0 | 6.5 | 4.5 | 1.0 | 10.0 | 51387.1 |

Echte Ausfallwiederherstellung = zusätzliche Lücke unmittelbar nach Ausfall minus verbleibende zusätzliche Lücke. restored_hours kann zusätzlich die Verbesserung alter Lücken enthalten und wird deshalb nicht als reine Ausfallwiederherstellung ausgegeben. Zuweisungsänderungen zählen entfernte plus hinzugefügte Person/Dienst/Rolle-Zuweisungen; eine Verschiebung zählt üblicherweise zweimal. Krankheitsbedingt entfallene Arbeitsanteile werden separat erfasst.

![Wiederherstellung bei Krankheit](illness_restoration.png)

## 4. Faire Zeit- und Kostenmessung

Alle Verfahren laufen nacheinander auf derselben Maschine mit einem nativen Thread; CP-SAT verwendet einen Worker und Seed 42. Die Reihenfolge wechselt zwischen Wiederholungen. Angegeben sind Mittelwert, Stichproben-Standardabweichung (ddof=1), Minimum und Maximum. Die Streuung beschreibt Rechnerlast und zeitbegrenzte Suche, keine statistische Sicherheit für neue Restaurants. Es gibt keinen pauschalen Signifikanz- oder Kausalitätsnachweis.

Wochenplanung: unverändert 30 Solver-Sekunden je Filiale (55/15/30 Prozent für die drei Ziele) plus bis zu 20 Sekunden Nachbarschaftssuche je Filiale, wenn diese aktiviert wird: maximal 200 konfigurierte Solversekunden für vier Filialen. Ausfallplanung stable_v2: insgesamt 30 Solver-Sekunden über alle drei Phasen. Greedy ist eine Heuristik ohne Solver-Zeitbudget. Modellbau, Startplan, Auswertung und Prüfungen kommen zum Solverbudget hinzu.

Gemessene Verfahrenszeit ist die vollständige Methodenlaufzeit inklusive eigener, frisch berechneter Greedy-Startlösung bei CP-SAT und interner Nachprüfung. Gemeinsame Daten-/Problemvorbereitung sowie Export und erneute Exportprüfung werden getrennt und nicht einer Methode zugerechnet. Die vier Filialen werden gemeinsam aufgerufen; die Gesamtzeit wird nicht fälschlich jeder Filiale zugeschrieben. Ergänzende isolierte Laufzeitmessungen je Filiale stehen im zusätzlichen Abschnitt unten.

| method | repetitions | seconds_mean | seconds_std | seconds_min | seconds_max |
|---|---|---|---|---|---|
| cp_sat | 3 | 262.75 | 1.49 | 261.75 | 264.46 |
| greedy | 3 | 20.05 | 0.52 | 19.55 | 20.6 |

| split | method | repetitions | seconds_mean | seconds_std | seconds_min | seconds_max |
|---|---|---|---|---|---|---|
| test | historical_mean | 3 | 0.24 | 0.04 | 0.21 | 0.29 |
| test | random_forest | 3 | 0.58 | 0.03 | 0.56 | 0.62 |
| validation | historical_mean | 3 | 0.25 | 0.04 | 0.21 | 0.28 |
| validation | random_forest | 3 | 0.56 | 0.01 | 0.55 | 0.57 |

| scenario | method | seconds_mean | seconds_std | seconds_min | seconds_max |
|---|---|---|---|---|---|
| M0001 | greedy_repair | 4.73 | 0.44 | 4.45 | 5.23 |
| M0001 | stable_v2 | 31.84 | 0.79 | 31.33 | 32.76 |
| M0136 | greedy_repair | 4.8 | 0.56 | 4.47 | 5.44 |
| M0136 | stable_v2 | 39.88 | 0.95 | 39.3 | 40.99 |
| multiple | greedy_repair | 5.56 | 0.24 | 5.28 | 5.71 |
| multiple | stable_v2 | 42.36 | 0.2 | 42.23 | 42.59 |

![Verfahrenszeiten und Streuung](runtime.png)

Kosten sind ausschließlich nominaler Bruttostundenlohn × geplante Nettoarbeitszeit, bei beiden Methoden identisch berechnet. Keine Arbeitgeberbeiträge, Zuschläge, Anreise oder Entgeltfortzahlung. Ausfallkosten bezeichnen den gesamten verbleibenden Wochenplan. Niedrigere Kosten bei schlechterer Abdeckung sind kein Effizienznachweis. Kosten werden gemeinsam mit Abdeckung und Änderungen bewertet; sie sind nachrangige Ziele und keine zugesicherte globale Kostenminimierung.

## 5. Unabhängige Prüfung und Solverstatus

Jeder Plan wird mit den vorhandenen unabhängigen Prüffunktionen bewertet, nach JSON-Export erneut eingelesen und nochmals geprüft. Bei der Wochenplanung werden zusätzlich sämtliche Kennzahlen und die Viertelstundendeckung aus dem gespeicherten Plan neu berechnet. Eine Personalregelverletzung bricht die Evaluation ab. Offene Mindestbesetzungs- und Pflichtrollenstunden werden getrennt von Personalregelverletzungen ausgewiesen. Null Personalregelverletzungen bedeutet daher keine vollständige Betriebsbesetzung. Die überlappenden Mindest-/Rollenlücken werden nicht zu Personalstunden addiert.

| branch_id | method | repeat | personnel_rule_violations | unmet_minimum_hours | unmet_role_hours | status | solver_status |
|---|---|---|---|---|---|---|---|
| F01 | greedy | 1 | 0 | 81.0 | 100.0 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F02 | greedy | 1 | 0 | 29.5 | 46.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F03 | greedy | 1 | 0 | 17.5 | 21.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F04 | greedy | 1 | 0 | 20.0 | 35.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| All | greedy | 1 | 0 | 148.0 | 203.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F01 | cp_sat | 1 | 0 | 81.0 | 100.0 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F02 | cp_sat | 1 | 0 | 29.5 | 46.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F03 | cp_sat | 1 | 0 | 17.0 | 21.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F04 | cp_sat | 1 | 0 | 21.5 | 33.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| All | cp_sat | 1 | 0 | 149.0 | 201.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F01 | cp_sat | 2 | 0 | 81.0 | 100.0 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F02 | cp_sat | 2 | 0 | 29.5 | 46.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F03 | cp_sat | 2 | 0 | 17.0 | 21.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F04 | cp_sat | 2 | 0 | 21.5 | 33.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| All | cp_sat | 2 | 0 | 149.0 | 201.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F01 | greedy | 2 | 0 | 81.0 | 100.0 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F02 | greedy | 2 | 0 | 29.5 | 46.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F03 | greedy | 2 | 0 | 17.5 | 21.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F04 | greedy | 2 | 0 | 20.0 | 35.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| All | greedy | 2 | 0 | 148.0 | 203.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F01 | greedy | 3 | 0 | 81.0 | 100.0 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F02 | greedy | 3 | 0 | 29.5 | 46.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F03 | greedy | 3 | 0 | 17.5 | 21.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F04 | greedy | 3 | 0 | 20.0 | 35.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| All | greedy | 3 | 0 | 148.0 | 203.5 | PARTIAL_NOT_RELEASABLE | NOT_APPLICABLE |
| F01 | cp_sat | 3 | 0 | 81.0 | 100.0 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F02 | cp_sat | 3 | 0 | 29.5 | 46.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F03 | cp_sat | 3 | 0 | 17.0 | 21.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| F04 | cp_sat | 3 | 0 | 21.5 | 33.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |
| All | cp_sat | 3 | 0 | 149.0 | 201.5 | PARTIAL_NOT_RELEASABLE | FEASIBLE |

| scenario | method | repeat | solver_status | primary_optimality_proven | assignment_changes_optimality_proven | lexicographic_optimality_proven |
|---|---|---|---|---|---|---|
| M0001 | greedy_repair | 1 | NOT_USED | False | False | False |
| M0001 | stable_v2 | 1 | OPTIMAL | True | True | True |
| M0001 | stable_v2 | 2 | OPTIMAL | True | True | True |
| M0001 | greedy_repair | 2 | NOT_USED | False | False | False |
| M0001 | greedy_repair | 3 | NOT_USED | False | False | False |
| M0001 | stable_v2 | 3 | OPTIMAL | True | True | True |
| M0136 | greedy_repair | 1 | NOT_USED | False | False | False |
| M0136 | stable_v2 | 1 | FEASIBLE | True | True | False |
| M0136 | stable_v2 | 2 | FEASIBLE | True | True | False |
| M0136 | greedy_repair | 2 | NOT_USED | False | False | False |
| M0136 | greedy_repair | 3 | NOT_USED | False | False | False |
| M0136 | stable_v2 | 3 | FEASIBLE | True | True | False |
| multiple | greedy_repair | 1 | NOT_USED | False | False | False |
| multiple | stable_v2 | 1 | FEASIBLE | True | True | False |
| multiple | stable_v2 | 2 | FEASIBLE | True | True | False |
| multiple | greedy_repair | 2 | NOT_USED | False | False | False |
| multiple | greedy_repair | 3 | NOT_USED | False | False | False |
| multiple | stable_v2 | 3 | FEASIBLE | True | True | False |

FEASIBLE bedeutet zulässig im geprüften Kontext, ohne vollständigen Optimalitätsnachweis. OPTIMAL wird bei stable_v2 nur für nachgewiesene Optimalität aller drei Phasen ausgegeben. Bei der Wochenplanung werden die lokalen Phasen und Nachbarschaftssuchen im vollständigen Export erhalten; ein lokales letztes OPTIMAL wird nicht als globales Wochenoptimum umgedeutet. Alle Pläne bleiben legally_released=false. Unvollständige Pläne heißen PARTIAL_NOT_RELEASABLE.

## 6. Wann ist das Verfahren besser, gleich gut oder schlechter?

- Prognose All: RF ist beim MAE besser; Veränderung gegenüber Durchschnitt +58.61 % Verbesserung. RMSE: 15.34 gegenüber 32.92.
- Prognose F01: RF ist beim MAE besser; Veränderung gegenüber Durchschnitt +53.38 % Verbesserung. RMSE: 17.90 gegenüber 34.58.
- Prognose F02: RF ist beim MAE besser; Veränderung gegenüber Durchschnitt +60.35 % Verbesserung. RMSE: 16.84 gegenüber 36.34.
- Prognose F03: RF ist beim MAE besser; Veränderung gegenüber Durchschnitt +62.67 % Verbesserung. RMSE: 13.94 gegenüber 34.28.
- Prognose F04: RF ist beim MAE besser; Veränderung gegenüber Durchschnitt +58.15 % Verbesserung. RMSE: 11.97 gegenüber 25.35.
- Wochenplanung All: CP-SAT deckt im Mittel +31.50 Personalstunden mehr ab; nominale Kostenänderung +41.05 EUR. Gleich gute Abdeckung liegt bei 0 Stunden Differenz vor.
- Wochenplanung F01: CP-SAT deckt im Mittel +2.00 Personalstunden mehr ab; nominale Kostenänderung +0.00 EUR. Gleich gute Abdeckung liegt bei 0 Stunden Differenz vor.
- Wochenplanung F02: CP-SAT deckt im Mittel +5.50 Personalstunden mehr ab; nominale Kostenänderung +27.79 EUR. Gleich gute Abdeckung liegt bei 0 Stunden Differenz vor.
- Wochenplanung F03: CP-SAT deckt im Mittel +9.00 Personalstunden mehr ab; nominale Kostenänderung -7.63 EUR. Gleich gute Abdeckung liegt bei 0 Stunden Differenz vor.
- Wochenplanung F04: CP-SAT deckt im Mittel +15.00 Personalstunden mehr ab; nominale Kostenänderung +20.88 EUR. Gleich gute Abdeckung liegt bei 0 Stunden Differenz vor.
- Krankheit M0001: stable_v2 gewinnt im Mittel +1.00 echte Ausfallstunden; Änderungen 6.00 statt 0.00; Kostenänderung -4.50 EUR.
- Krankheit M0136: stable_v2 gewinnt im Mittel +1.00 echte Ausfallstunden; Änderungen 4.00 statt 1.00; Kostenänderung -64.00 EUR.
- Krankheit multiple: stable_v2 gewinnt im Mittel +4.50 echte Ausfallstunden; Änderungen 10.00 statt 2.00; Kostenänderung +16.00 EUR.

Gleiche Bedarfsdeckung kann einen Gleichstand im Hauptziel bedeuten, trotz anderer Kosten, Laufzeiten oder Zuweisungen. CP-SAT benötigt zusätzliche Suchzeit. Mehr Wiederherstellung kann mehr Eingriffe und höhere Kosten verlangen. Die Ergebnisdateien zeigen die Einzelwerte; Mittelwerte sind keine konkret freigebbaren Dienstpläne.

## 7. Grenzen und Projektabschluss

- Nur ein synthetisches Jahr und eine Planwoche: keine externe oder mehrjährige Validierung. Nachfragewachstum wurde modelliert.
- Produktivität von 6 Bestellungen je Mitarbeiterstunde, Öffnungsannahmen und Rollenbedarf sind hypothetisch und betrieblich nicht validiert.
- Bestehende Personal- und Rollenlücken bleiben sichtbar. Das System kann fehlende Verfügbarkeit oder Qualifikation nicht erfinden.
- Vollständige bestätigte Vor- und Folgewochen fehlen; Ruhezeiten und Wochenkonten sind nur im bekannten Kontext prüfbar.
- Suchraum besteht aus vorhandenen Schichtvorlagen. Optimalität gilt nur im jeweiligen Modell und bei vorhandenem Nachweis.
- Für den Abschluss: vollständige Testsuite und Integrität prüfen; Ergebnisse fachlich erläutern; echte Betriebsdaten, Produktivität, Öffnungs-/Rollenbedarf sowie Nachbarwochen validieren; fehlende Besetzung klären. Reale Einsatzfreigabe erfordert zusätzlich bestätigten betrieblichen Kontext.

## Reproduktion und Dateien

Aus dem Projektordner: `$env:PYTHONHASHSEED="0"; .\.venv\Scripts\python.exe scripts/run_phase5.py --repeats 3 --output reports/phase5/neuer_lauf`.
Für jeden Lauf einen neuen Ordner wählen. Kein Import, Training oder Überschreiben bestehender Ergebnisse. manifest.json dokumentiert Versionen, Quellcodehashes, gemeinsame Vorbereitungszeit, Regeln und Abschlussstatus. protected_inputs.json und der Integritätsabgleich sichern vorhandene Daten/Modelle/Regeln/Berichte. planning/ und illness/ enthalten Einzelpläne, rohe Solverdiagnosen und Exportprüfungen. CSV-Dateien enthalten Einzelmessungen und Zusammenfassungen. Ein separater quality_assurance.json-Nachweis ergänzt den vollständigen Testlauf.

Die Einzelmessung je Filiale wird nach dem Hauptlauf mit `scripts/measure_phase5_branches.py --output <Laufordner>` ergänzt. Die originalen `metrics.seconds` in den JSON-Plänen behalten die Zeitdefinition der bestehenden Funktionen. Für faire Laufzeitvergleiche sind die separat gemessenen `seconds` der CSV-Tabellen maßgeblich; sie enthalten bei CP-SAT auch den frisch berechneten Greedy-Startplan.

## Ergänzende Einzelmessung je Filiale

Zusätzlich zum gemeinsamen Vier-Filialen-Aufruf wurden beide bestehenden Planer für jede Filiale separat mit denselben lokalen Mitarbeitenden, Bedarf, Regeln und Zeitbudgets jeweils dreimal ausgeführt. Die fehlende bestätigte Mobilität erlaubt diese getrennte Betrachtung. Jede Verfahrenszeit umfasst den eigenen frischen Greedy-Startplan, Modellaufbau und interne Prüfung. Export und gemeinsame Vorbereitung sind ausgeschlossen. Alle Pläne wurden nach dem Export erneut unabhängig geprüft. Diese isolierten Zeiten werden untereinander verglichen und ersetzen keine anteilige Zuordnung der Gesamtzeit. Abweichende zeitbegrenzte Suchergebnisse sind in den Einzel-CSV-Dateien sichtbar.

| branch_id | method | seconds_mean | seconds_std | seconds_min | seconds_max | covered_staff_hours_mean | wage_cost_eur_mean |
|---|---|---|---|---|---|---|---|
| F01 | cp_sat | 72.18 | 0.88 | 71.55 | 73.19 | 856.0 | 15537.05 |
| F01 | greedy | 7.46 | 0.16 | 7.35 | 7.65 | 854.0 | 15537.05 |
| F02 | cp_sat | 68.92 | 0.56 | 68.28 | 69.34 | 794.5 | 13612.62 |
| F02 | greedy | 5.81 | 0.07 | 5.73 | 5.86 | 789.0 | 13584.83 |
| F03 | cp_sat | 64.61 | 0.47 | 64.08 | 64.94 | 707.17 | 11833.02 |
| F03 | greedy | 5.36 | 0.18 | 5.17 | 5.53 | 698.5 | 11840.65 |
| F04 | cp_sat | 60.53 | 0.33 | 60.21 | 60.86 | 576.0 | 10294.65 |
| F04 | greedy | 1.87 | 0.15 | 1.74 | 2.03 | 561.0 | 10273.77 |

## Zielkonflikte der Wochenplanung

CP-SAT verändert gegenüber Greedy die gedeckten Bedarfsstunden um +31.50 h, die offenen Mindestbesetzungsstunden um +1.00 h und die offenen Pflichtrollenstunden um -2.00 h (Mittelwerte). Ein positives Vorzeichen bei offenen Stunden bedeutet eine Verschlechterung, bei gedeckten Stunden eine Verbesserung. Das bestehende Teilplanmodell priorisiert Bedarfsdeckung vor Rollenlücken und nachrangigen Zielen; eine bessere Kopfzahl bedeutet deshalb nicht automatisch bessere Mindest- oder Rollenbesetzung. Die durchschnittliche gemeinsame Laufzeit beträgt 262.75 s für CP-SAT und 20.05 s für Greedy. Der Deckungsgewinn ist gegen diese zusätzliche Laufzeit, verbleibende Betriebsdefizite und nominale Kosten abzuwägen.

## Abschließende Qualitätssicherung

Vollständige Testsuite: **281 bestanden, 0 fehlgeschlagen, 0 Fehler, 0 übersprungen**; 634.25 Sekunden. Überwachter Prozess: Exitcode 0, kein Timeout, keine erkannte Unterbrechung. Alle 510 vor Phase 5 vorhandenen geschützten Dateien sind hashgleich. Die bei den Messungen verwendeten Python-Dateien sowie die im Testprozess erfassten Quellen und Tests sind unverändert. Nachweise: [quality_assurance.json](quality_assurance.json), [JUnit](../../../data/processed/phase5_checks_20261118/full_1/tests.xml).
