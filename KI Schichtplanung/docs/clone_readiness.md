Aktueller Freigabestand: **A. Bereit fuer GitHub** nach abschliessender Regression. Siehe [Fehleranalyse und Testnachweis](regression_release_20261130.md). Fruehere Fehlerzahlen unten dokumentieren Zwischenstaende und sind abgeschlossen.

# Clone- und Startpruefung

Pruefstand: 30.11.2026. Dieser Bericht beschreibt den lokalen Arbeitsstand. Es wurden kein Commit und kein Push ausgefuehrt.

## Start und Dateien

- Windows-Start: `Start.bat` verwendet relative Projektpfade und erwartet Python 3.12, 64 Bit. Beim ersten Start ist Internetzugang fuer die in `requirements-lock.txt` festgelegten Pakete erforderlich.
- Lokaler Startcheck: `.venv\Scripts\python.exe scripts\start_app.py --check` erfolgreich. Geprueft werden notwendige Dateien, SHA-256-Manifeste, Anwendungsimporte, Modell-/Daten-Fingerprints und Personalstaerken 173/173/199.
- Clone-Kopie: 357 aktuell versionierte oder nicht ignorierte Projektdateien wurden in die lokale Pruefkopie `../.cache/clone-review` gespiegelt. `check_files()` und `check_application()` liefen dort mit der vorhandenen Python-3.12-Pruefumgebung erfolgreich. Das prueft den vorbereiteten Dateisatz, ist aber kein Download von GitHub.
- Die Demo199-Referenzdatei und ihr Manifest bestehen die Pruefsummenpruefung. Die Original173- und C10-Referenzplana archive und Manifeste sind ebenfalls erforderlich.
- Der Quellcode verwendet keine fest verdrahteten `E:\`- oder `C:\Users`-Pfade fuer den normalen Start.

## Plan-Speicherung und Git

Eigene gespeicherte Schichtplaene werden in der lokalen SQLite-Datei `data/processed/manual_workspaces.sqlite` gespeichert. Diese Datei ist absichtlich ignoriert und bleibt nach einem Neustart auf demselben Rechner erhalten. Sie wird nicht durch GitHub zwischen Rechnern synchronisiert.

Die Git-Ausnahmen geben ausschliesslich den geprueften Demo199-Plan und sein Manifest aus `data/processed/saved_plans/` frei. Personalisierte Arbeitsversionen, Krankheitsvorschlaege, Cache-Dateien, virtuelle Umgebungen und lokale Geheimnisdateien bleiben ausgeschlossen.

Die Referenzarchive, Demo199-Datei, Manifestdateien und mehrere neue UI-Module sowie Tests sind im aktuellen Arbeitsverzeichnis noch nicht in Git erfasst. Ein echter GitHub-Clone ist daher erst nach Aufnahme und Veroeffentlichung dieser Projektdateien gleichwertig mit dem geprueften lokalen Stand.

## Tests

- Gezielt: Planbenennung, Umbenennung ohne Duplikate, persistentes Wiederoeffnen, Arbeitsversionen, manuelle Bearbeitung, gespeicherte Referenzuebergabe und aktuelle Prognoseansicht bestanden.
- Breite Regression: 417 Tests bestanden, danach stoppte `pytest --maxfail=1` an einer veralteten Erwartung eines alten Hinweissatzes. Die Erwartung wurde an den aktuellen Text angepasst; der betroffene Test und 22 weitere gezielte Plan-/UI-Tests bestanden anschliessend.
- Nicht in der breiten Regression ausgefuehrt: `tests/test_dual_scenarios_e2e.py` (mehrere echte, lang laufende Wochenoptimierungen) und `tests/test_c10_streamlit.py` (veraltete Entwicklungsnavigation, die in der normalen Oberflaeche bewusst entfernt ist). Die Inhalte der Dateien und ihre Tests wurden nicht geloescht.
- `git diff --check` ist sauber. Keine Modelle, Originaldaten oder Referenzplanaenderungen wurden vorgenommen.

## Vor GitHub-Veroeffentlichung

1. Geaenderte README-, Quellcode- und Testdateien pruefen.
2. Die benoetigten neuen UI-Module, Schnell-Demo-Archive, Manifeste und zugehoerigen Regressionstests gezielt mit Git aufnehmen.
3. Sicherstellen, dass `manual_workspaces.sqlite`, `plan_proposals.sqlite`, `.env`, `.venv` und Cachedateien ausgeschlossen bleiben.
4. Auf einem frisch geklonten Stand `Start.bat --check` und die gezielten Bedien-/Speichertests ausfuehren.


## Finaler Nachlauf der Planverwaltung

Unterschiedlich benannte Kopien identischer Plaene besitzen jetzt eigene persistente IDs. Wiederholtes Speichern derselben benannten Fassung wird dedupliziert. Bestehende gespeicherte Fassungen koennen bei ausdruecklicher Aktualisierung ueber ihre ID adressiert werden. Speicherbestaetigungen entstehen direkt unter dem Speicherbutton und werden nicht fuer spaetere Seitenaufrufe zwischengespeichert. Die frueheren Krankheitsvorschlaege sind aus der Oberflaeche entfernt; ihre Daten bleiben lokal erhalten.

Aktueller breiter Lauf: 587 bestanden, 10 fehlgeschlagen (870,99 Sekunden). Ausgeschlossen waren die drei langen Wochenoptimierungs-E2E-Faelle sowie die beiden alten C10-Streamlit-Faelle. Der C10-Eingabevalidierungstest wurde danach auf den direkten technischen Planungspfad angepasst und bestand. Die Starttest-Fixture wurde um die Pflichtmanifeste ergaenzt; dieser Test und der manuelle Speichertest bestanden danach. Die uebrigen UI-Regressionen sind noch nicht abschliessend geklaert. Ein Nachlauf der Fehler wurde beendet, als er einen laengeren Berechnungspfad ausfuehrte. Keine vollstaendig gruene Gesamtsuite behauptet.

Gezielt am aktuellen Stand: 34 manuelle/Presentation-Tests, drei reale Demo-Speicherfaelle sowie 15 kombinierte Speicher-/Manual-Tests bestanden (teilweise wiederholte Testfaelle, nicht addieren). Drei Namen pro Szenario, eigene IDs, Doppel-Speichern, Wiedereroeffnen mit leerem Sitzungszustand und Isolation wurden mit temporaeren SQLite-Dateien geprueft.

Die isolierte Kopie aus fuer Git vorgesehenen Dateien besteht Startdatei-, Import-, Modell- und Datenpruefungen. Ihr echter Streamlit-Server antwortete auf den Health-Endpunkt mit `ok`; drei reale Demo-Speichertests bestanden in der separaten vorhandenen Python-Pruefumgebung. Keine neue Paketinstallation und kein Browser-End-to-End-Test durchgefuehrt. Ein echter Download von GitHub wurde nicht durchgefuehrt.

Dieser Zwischenstand ist durch den abschliessenden Nachlauf ersetzt: 599 Tests bestanden, keine Fehler; echter C10-Nachlauf und Demo199-Praesentationsablauf zusaetzlich bestanden. Einzelheiten und Auslassungen siehe regression_release_20261130.md. Freigabe A: bereit fuer GitHub. Kein Commit oder Push.
