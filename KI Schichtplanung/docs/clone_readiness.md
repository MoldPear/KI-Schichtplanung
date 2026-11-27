# Start nach einem frischen Clone

Prüfung vom 27.11.2026. Keine Commits und kein Push; dieser Bericht beschreibt
den vorbereiteten lokalen Arbeitsstand. Ein Clone des bisherigen GitHub-Stands
erhält die neuen, noch unversionierten Dateien erst nach ihrer Veröffentlichung.

## Ausgangslage und übernommene Vorarbeit

Der lokale HEAD und die vorhandene Remote-Tracking-Referenz `origin/main`
standen bei `b811c2f`. Die schreibgeschützte Abfrage mit
`git ls-remote origin refs/heads/main` bestätigte denselben aktuellen GitHub-Stand
`b811c2f287f7640f642c12e1689645cffb73123e`.
Die Anwendung erwartete bisher lokale Importdatenbanken,
Modelle und Berichte, die durch `.gitignore` ausgeschlossen waren.
Der unterbrochene Auftrag hatte bereits zwei bereinigte Demo-Datenbanken,
ein Prüfsummenmanifest, gezielte Git-Ausnahmen und einen Datenbankpfad-Fallback
vorbereitet. Diese Eingaben wurden übernommen und nicht erneut erzeugt.
Die separate Python-3.12-Umgebung `.cache/clone-env` existierte ebenfalls,
war aber noch unvollständig installiert und enthielt keine Systempakete.
Ihre Installation wurde anhand der vorhandenen Versionsliste vervollständigt.

## Für Streamlit benötigte Dateien

| Dateien | Verwendung |
|---|---|
| `models/demand_production.joblib` | Betriebsprognose, neue Pläne und Neuplanung |
| `models/demand_evaluation.joblib` | Eingefrorenes Evaluationsmodell und Prüfbarkeit |
| `data/demo/planning.sqlite` | Original173, Nachfrage, Historie und Referenzdaten |
| `data/demo/c10.sqlite` | Dieselbe Grundlage mit separater vorhandener C10-Version |
| `config/planning.json`, `config/demo199.json` | Bestehende Regeln und 199er-Personalvorlage |
| `experiments/controlled_20261119/reusable_weeks/context_23.json` | Datierter C10-Wochenkontext |
| `reports/phase2/metadata.json`, `metrics.csv`, `evaluation_predictions.csv`, `feature_importance.csv`, `staffing_vs_historical_plan.csv`, `analysis/*` | Prognosequalität, Diagramme und historische Vergleiche |
| `reports/phase5/evaluation_20261118/` mit den ausdrücklich freigegebenen CSV-/JSON-/PNG-/Markdown-Dateien | Gespeicherte Evaluation einschließlich Downloads |
| `reports/phase3_2/cp_sat/result.json` | Gespeicherter historischer Beispielplan für die bisherige Neuplanungsansicht |

Modelle, Demo-Datenbanken und die genannten Berichte fehlten im versionierten
Stand. Die Konfigurationen und der C10-Wochenkontext waren bereits versioniert.
Die vollständige Liste freigegebener Berichtsdateien steht in `.gitignore`.
Neue Szenarioplane werden frisch berechnet; der historische Beispielplan ist
kein Solver-Startplan der drei Personalszenarien.

Die vier Modell-/Datenbank-Binärdateien benötigen zusammen 31.863.268 Bytes;
die größte Datei hat 13.209.600 Bytes. Normales Git genügt, ohne LFS oder
externen Download. Weitere Rohdaten, Original-Importdatenbanken, zusätzliche Modelle,
Backups, weitere Laufartefakte und Geheimnisdateien bleiben ausgeschlossen.
Die neuen Demo-Ausnahmen sind auf vier benannte Dateien begrenzt.

Drei synthetische Original-Excel-Dateien für Bestellungen, Personal und
historische Schichtpläne waren bereits versioniert. Sie bleiben unverändert
im Index; `.gitignore` blendet bereits erfasste Dateien nicht aus. Es wurden
keine zusätzlichen Original-Rohdateien oder PDF-/ZIP-Archive freigegeben.

## Änderungen und Grenzen

`restaurant_planning.paths` leitet die Pfade von der Quelldatei ab und bevorzugt
vorhandene lokale Importdatenbanken. Ohne diese Dateien werden die Demo-Kopien
verwendet. Streamlit, Szenarioberechnung und das Laden des gespeicherten Plans
verwenden diesen gemeinsamen Fallback. Die verbleibenden expliziten Pfade zu
`data/raw` und `data/processed` gehören zu Import-, Trainings- und historischen
Auswertungsskripten, die ihre vollständigen lokalen Quellen benötigen. Auch
diese Pfade sind relativ zum Projekt, nicht zu einem persönlichen Laufwerk.
Benutzerdefinierte Pfade in den erweiterten Funktionen bleiben explizite Eingaben.

Die RF-Modelle wurden nicht neu trainiert oder geändert. `scikit-learn==1.9.1`
ist in `pyproject.toml` an die vorhandene Serialisierung gebunden. Die Installation
verwendet `requirements-lock.txt`. Regeln, Personalannahmen und Solververfahren
bleiben unverändert. Die README erklärt Installation, Start und die drei Modi.

Die synthetischen Demo-Datenbanken enthalten normalisierte Fachdaten mit
anonymisierten Quellpfaden. Rohimport-Zeilen, Fehler-/Quarantäneprotokolle,
historische Importbeobachtungen und PDF-Prüfseiten sind absichtlich ausgelassen.
Die Datenqualitätsansicht erklärt diese Einschränkung ausdrücklich. Vollständige
historische Import- und Reproduktionsprüfungen brauchen weiterhin das lokale
Archiv. Das beeinträchtigt die normale Streamlit-Nutzung nicht.

## Prüfung

Der Clone-Ersatz unter `.cache/clone-review` enthält ausschließlich den aktuellen
Inhalt versionierter Dateien und neuer, durch Git nicht ignorierter Dateien.
Die drei bereits versionierten Excel-Quellen sind enthalten. Weitere Rohdaten,
`data/processed`, die lokale C10-Testdatenbank und die alte virtuelle Umgebung
wurden nicht kopiert. Ein separates Git-Verzeichnis ermöglicht
auch die Prüfung der Ausschlussregeln. Das ist ein Test des vorbereiteten
Arbeitsstands, kein neuer Download von GitHub.

- Separate Python-3.12.14-Umgebung mit `include-system-site-packages = false`;
  Installation der Versionsliste und editierbare Installation der Clone-Kopie.
- `pip check`: keine inkonsistenten Paketabhängigkeiten.
- Beide Demo-Datenbanken: `PRAGMA integrity_check` erfolgreich; keine absoluten
  Windows-Pfade in den Datenbankzellen.
- Direkter Tabellenvergleich mit den vorhandenen lokalen Datenbanken:
  `branches`, `employees`, `employee_details`, `reference_data`,
  `historical_entries` und `demand` sind jeweils exakt gleich; zusätzlich ist
  `personnel_versions` in der C10-Kopie exakt gleich.
- Beide vorhandenen RF-Modelle passen zum Nachfrage-Fingerprint; Modellladen
  ohne `InconsistentVersionWarning`, Prognose mit 168 nichtleeren Wochenfenstern.
- Erster Clone-Smoke-Lauf: **9 bestanden**, 140,68 Sekunden. Er prüft Eingaben,
  sämtliche Ansichten aller drei Modi, beide Modelle und den Beispielplan.
- Nach den letzten Änderungen: **3 Seitentests bestanden** (alle 27 Ansichten
  der drei Szenarien), 10,67 Sekunden; aktualisierte Git-Ausschlussregeln:
  **1 bestanden**, 0,08 Sekunden. Auch unbekannte Dateien im Demo-Ordner bleiben
  ausgeschlossen, während die vier ausdrücklich erlaubten Dateien sichtbar sind.
- Tatsächlicher Streamlit-Server aus einem anderen Arbeitsverzeichnis:
  Health-Endpunkt `ok`, Startseite HTTP 200; danach kontrolliert beendet.
- Abschlussprüfung der SHA-256-Werte von 96 geschützten Original-/Modell-/
  Konfigurationsdateien: keine Änderung.
- Breite lokale Regression mit dem vorhandenen historischen Archiv:
  **398 bestanden**, 1.151,91 Sekunden (19:11 Minuten), keine Fehler.
  Befehl: `.venv/Scripts/python.exe -m pytest -q
  --ignore=tests/test_dual_scenarios_e2e.py
  --junitxml=../.cache/local_regression.xml`.
  Die drei vollständigen Bedienabläufe aus der ausgeschlossenen Datei werden
  separat in der Clone-Umgebung ausgeführt.

- Vollständige Clone-Bedienabläufe: **3 bestanden**, 1.851,82 Sekunden
  (30:51 Minuten), keine Fehler. Befehl in der Clone-Kopie:
  `python -m pytest -q tests/test_dual_scenarios_e2e.py`.
  Alle drei verwenden echte Solver, frisch berechnete Pläne, unabhängige
  Besetzungs-/Vertragsprüfungen, Excel-Export, einen tatsächlich betroffenen
  Dienst bei Krankheit, Reparatur-Audits und getrennte Zustände bei
  Szenariowechseln. Keine gespeicherten Referenzpläne als Solver-Eingabe.
- Abschließender Vergleich von 101 für die Anwendung relevanten Dateien
  zwischen Arbeitsstand und getesteter Clone-Kopie: keine Unterschiede.
  Das Demo-Prüfsummenmanifest stimmt weiterhin. `git diff --check` meldet
  keine Whitespace-Fehler. HEAD bleibt bei `b811c2f`; kein Commit oder Push.

Die 398 lokalen Tests und die drei separaten Bedienabläufe decken damit alle
**401 Testfälle** der aktuellen Suite ab. Die zusätzlichen Smoke-/Seitenläufe
sind Wiederholungsprüfungen der Bereitstellung und werden nicht dazuaddiert.
Die XML-Nachweise liegen lokal unter `.cache/local_regression.xml`,
`.cache/clone_e2e.xml`, `.cache/clone_smoke_initial.xml`,
`.cache/clone_pages_final.xml` und `.cache/clone_git_final.xml`.

### Tatsächliche neue Pläne für 23.–29.11.2026

| Szenario | Personen | Bedarfsdeckung | Planstatus | Planung (s) | Ersatzsuche (s) |
|---|---:|---:|---|---:|---:|
| Original173 | 173 | 79,95 % | Gültiger Teilplan mit Lücken | 115,73 | 9,48 |
| Angepasstes C10 | 173 | 90,57 % | Gültiger Teilplan mit Lücken | 130,66 | 13,54 |
| Demo199 | 199 | 100,00 % | Vollständiger Plan | 1.366,03 | 14,13 |

Alle drei Reparatur-Audits sind fehlerfrei, und die Eingabedateien blieben
unverändert. Die neuen Deckungswerte dürfen von historischen Referenzwerten
abweichen: Die Suche arbeitet mit Zeitbudgets. Die vorhandenen Referenzangaben
im Dashboard wurden deshalb nicht überschrieben. Ein Teilplan mit Lücken ist
ein ausgewiesenes Ergebnis, kein Fehler beim Start oder beim Datenzugriff.

Der vorbereitete Stand startet nach Installation vollständig als Streamlit-Demo
und unterstützt alle drei Personalszenarien einschließlich Export und Neuplanung.
Für Gruppenmitglieder gilt das nach Veröffentlichung aller vorbereiteten Dateien.
Der bisherige GitHub-Stand wurde ausdrücklich unverändert gelassen.
