# Synthetische Demo für einen frischen Clone

Diese normalisierten SQLite-Kopien ersetzen beim App-Start fehlende lokale
Importdatenbanken. Originaldateien werden weder geändert noch neu importiert.

| Datei | Zweck | Größe ungefähr |
|---|---|---|
| `planning.sqlite` | 8.760 Nachfragefenster, Original173, 25.947 historische Einträge und Referenzdaten | 12,4 MB |
| `c10.sqlite` | Dieselbe Basis mit der vorhandenen separaten C10-Personalversion | 13,2 MB |
| `../../models/demand_production.joblib` | Vorhandenes Betriebsmodell für Prognose und Planung | 3,5 MB |
| `../../models/demand_evaluation.joblib` | Vorhandenes Modell für die zeitlich getrennte Evaluation | 2,8 MB |

Die Daten sind synthetisch. Die Demo-Kopien enthalten keine Rohimport-Zeilen,
historischen Importbeobachtungen, Quarantäne, Fehlerprotokolle oder PDF-Prüfseiten.
Quellpfade wurden anonymisiert. Leere Audit-Tabellen besagen deshalb nicht, dass
der ursprüngliche Import keine Auffälligkeiten hatte. Die bestehenden
Import-Zusammenfassungen beschreiben den ursprünglichen vollständigen Import.

Die zwei RF-Dateien wurden unverändert übernommen, nicht neu trainiert.
`manifest.json` enthält die SHA-256-Prüfsummen dieser vier Binärdateien.
Nachfrage und Öffnungszeiten müssen zum im Modell gespeicherten Fingerprint passen.
Die Modelle benötigen die festgehaltene Version `scikit-learn==1.9.1`;
die übrigen getesteten Paketversionen stehen in `../../requirements-lock.txt`.

Die Anwendung verwendet vorhandene lokale `data/processed/planning.sqlite`
beziehungsweise die bisherige C10-Testdatenbank bevorzugt, andernfalls diese Demo.
Die Pfade werden vom Projektverzeichnis abgeleitet, nicht vom Arbeitsverzeichnis.
Demo199 verwendet zusätzlich `config/demo199.json`; C10 benötigt
`experiments/controlled_20261119/reusable_weeks/context_23.json`.
Beide Konfigurationen sind bereits versioniert. Keine der drei Planberechnungen
übernimmt einen gespeicherten Referenzdienstplan als Solver-Ergebnis.

Normales Git genügt: Jede Datei ist kleiner als 14 MB, die vier Binärdateien
zusammen benötigen ungefähr 32 MB. Git LFS und ein externer Download sind nicht
erforderlich. `.gitignore` gibt nur die zwei benannten Modelle und ausgewählte
kleine Ansichtsberichte neu frei. Drei synthetische Excel-Quellen waren bereits
versioniert; weitere Rohdaten und Laufartefakte bleiben lokal.
