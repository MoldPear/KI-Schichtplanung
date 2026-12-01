# Berichte und historische Prüfnachweise

Die aktuelle Bedienungsanleitung steht in der [Projekt-README](../README.md).
Die drei Bestände heißen Ursprünglicher Personalbestand (173 Mitarbeitende),
Angepasster Personalbestand (173 Mitarbeitende) und Erweiterter Personalbestand
(199 Mitarbeitende). Ältere Kürzel sind einmal unter
[Technische Zuordnung](../README.md#technische-zuordnung) erklärt.

Für die datierte breite Regression vom 30.11.2026 gilt der
[abschließende Testbericht](../docs/regression_release_20261130.md) mit seinen
Auslassungen. Die späteren gezielten Prognose-/Diagrammtests ersetzen keine
Gesamtsuite. Bei dieser Dokumentationsprüfung wurden keine Tests neu ausgeführt.
Ältere Menü-, Datei- und Git-Angaben beschreiben den damaligen Stand.

Einordnung aktualisiert am 01.12.2026; die folgende Liste enthält historische Nachweise. Alle Nachfragewerte und Planungsergebnisse sind
synthetisch. Das Nachfragewachstum bleibt eine synthetische Annahme.

| Ablage | Einordnung |
|---|---|
| [test_results.md](test_results.md) | Historischer Stand vom 13.11.2026: zweimal 221/221 Tests bestanden; kein aktueller Gesamtteststand. |
| [F04-Diagnose](../docs/f04_solver_diagnosis.md) | Standby-Nachweis, sechs kontrollierte Wiederholungen und Einschätzung zu Phase 4. Lokale Einzelprotokolle unter `data/processed/f04_diagnosis_20261113T190909Z/`. |
| `maintenance_tests.xml` | **HISTORISCHER TESTSTAND:** 217/218 bestanden; enthält den anschließend untersuchten Standby-Ausreißer. Unverändert erhalten. |
| `maintenance_before_tests.xml` | Historischer Nachweis der sechs vor der Korrektur reproduzierten Fehler. |
| `maintenance_targeted_tests.xml` | Nachweis der gezielten Nachprüfung der korrigierten Tests. |
| `phase2/` | Modellkennzahlen und Prognosen mit den neuen Bestellzahlen. Durch diese Wartung nicht neu trainiert. |
| `staffing_review/`, `capacity_sensitivity/` | Mit den neuen Bestellzahlen berechnete Bedarfs- und Sensitivitätsanalysen. Unverändert erhalten. |
| `phase3/` | **VERALTETER ERGEBNISSTAND.** Frühere Nachfrage und früheres Regelprofil; nur historische Referenz. Siehe `phase3/STALE.md`. |
| `phase3_2/` | Gespeicherter Teilplan mit den neuen Bestellzahlen. Planungskennzahlen weiterhin gültig für diesen dokumentierten Lauf; enthaltene alte Teststände sind historische Nachweise. |
| `phase3_3/` | Separates synthetisches Tagesbetriebsszenario mit den neuen Bestellzahlen. Kein Ersatz für Phase 3.2; enthaltene alte Teststände sind historische Nachweise. |
| `demand_refresh/` | **ABGESCHLOSSENER HISTORISCHER AUSTAUSCHBERICHT.** Die dortigen 211 bestandenen und sechs fehlgeschlagenen Tests beschreiben den Stand vor der Testwartung. Sie sind nicht der aktuelle Gesamt-Teststand. |
| `validation.*`, `reconciliation*`, `investigation.*`, `pdf_pages.csv` | Quellenprüfung des gespeicherten Imports; kein Nachweis, dass alle fachlichen Quellprobleme gelöst sind. |

Frühere Berichte, XML-Dateien und Protokolle bleiben unverändert als Nachweise
erhalten. Ein neuer grüner Testlauf beseitigt weder Besetzungslücken noch die
bekannten historischen Datenprobleme. Die dokumentierten Modell- und
Planungskennzahlen wurden bei dieser Wartung nicht verbessert oder umgerechnet.

Die vollständige Begründung der Testkorrekturen steht in
[docs/test_maintenance.md](../docs/test_maintenance.md).

Dieser Index und `test_results.md` sind bewusst gepflegte Dokumentation.
Automatische Ausgaben in den übrigen Berichtsdateien werden nicht versehentlich
mit Git veröffentlicht. Manche Integrationstests benötigen sie trotzdem lokal.

Für Start, Planverwaltung und Krankheitsausfall gilt die aktuelle Projektanleitung. Optionale lokale Trainings- und Prüfexporte sind nicht mit den erforderlichen Demo-Dateien und Referenzplänen gleichzusetzen.
