# Demo-Dateien für einen frischen Clone

Diese normalisierten, synthetischen Dateien ermöglichen den Start ohne lokalen
Rohdatenimport. Die Originaldatenbanken, Trainingsdateien und Rohimporte werden
nicht verändert.

| Datei | Inhalt und Zweck |
|---|---|
| `planning.sqlite` | Nachfrage, Originalbestand mit 173 Personen, historische Dienste und Filialdaten |
| `c10.sqlite` | Separate C10-Version des Personalbestands mit 173 Personen |
| `manifest.json` | SHA-256-Prüfsummen der beiden Datenbanken und der beiden Modelle |
| `reference_plans/original173.json.gz` | Geprüfte Schnell-Demo für 23.–29.11.2026 |
| `reference_plans/c10_173.json.gz` | Geprüfte C10-Schnell-Demo für dieselbe Woche |
| `reference_plans/manifest.json` | Prüfsummen, Szenario-, Eingabe- und Audit-Metadaten der Referenzpläne |
| `../../data/processed/saved_plans/demo199_2026-11-23.pkl` | Gesondert archivierter Demo199-Plan für dieselbe Woche; unabhängig validiert |
| `../../data/processed/saved_plans/manifest.json` | Prüfsumme und Kerndaten des Demo199-Archivs |
| `../../models/demand_production.joblib` | Vorhandenes Modell für Prognose und Planung |
| `../../models/demand_evaluation.joblib` | Vorhandenes Modell für die zeitlich getrennte Evaluation |

Die Modelle wurden nicht neu trainiert. Ihr Datenfingerabdruck muss zur
Bestell- und Öffnungszeitenbasis passen. `scikit-learn==1.9.1` ist für die
vorhandenen Modellartefakte festgehalten; alle Paketversionen stehen in
`../../requirements-lock.txt`.

Die Oberfläche verwendet lokale Importdatenbanken, wenn sie vorhanden sind,
sonst die Demo-Kopien. Dateiwege werden relativ zum Projektordner aufgelöst.
Der angepasste Personalbestand nutzt `config/` und den dokumentierten
C10-Wochenkontext. Die Demo-Datenbanken enthalten keine vollständigen
Rohimport-, Quarantäne- oder PDF-Prüfarchive. Leere Demo-Audit-Tabellen sind
kein Beleg für einen fehlerfreien historischen Import.

Die Schnell-Demo-Loader prüfen ihre Archive und Szenarioeingaben. Sie führen
keine neue Wochenoptimierung aus. Ein Demo-Ergebnis ist keine betriebliche
Freigabe. Persönlich gespeicherte Pläne liegen separat in der lokal ignorierten
`data/processed/manual_workspaces.sqlite` und werden nicht mit diesem Demo-Paket
oder GitHub synchronisiert.

Alle angegebenen Projektdateien sind durch gezielte Git-Ausnahmen freigegeben;
sonstige Inhalte in `data/processed/` bleiben ausgeschlossen. Die Startprüfung
kontrolliert Datenbank-/Modellprüfsummen und die Anwendungsimporte.
