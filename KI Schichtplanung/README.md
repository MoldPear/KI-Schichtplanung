# KI Schichtplanung für vier Restaurants

[Repository-Übersicht](../README.md)

Ein Prototyp für die datenbasierte Wochenplanung: Die Anwendung
prognostiziert Bestellzahlen für vier Restaurants, leitet daraus Personalbedarf
ab und sucht passende Schichtzuweisungen. Sie unterstützt manuelle Änderungen
und die Neuplanung bei Krankheit. Ergebnisse, offene Stellen und Regelprüfungen
sind in einer lokalen Streamlit-Oberfläche einsehbar.

**Daten und betriebliche Annahmen sind synthetisch.** Ein berechneter oder im
Prototyp freigegebener Plan ist keine fachliche oder rechtliche Betriebsfreigabe.

## 1. Installation und Start

Voraussetzungen: **Windows, Python 3.12 mit 64 Bit**, ein beschreibbarer
Projektordner und beim ersten Start Internetzugang für die Python-Pakete.
[Python für Windows](https://www.python.org/downloads/windows/) kann ohne
Administratorrechte für das eigene Benutzerkonto installiert werden.

### Schnellstart

1. Den vollständigen Projektstand herunterladen und gegebenenfalls entpacken.
   Bei einem ZIP-Download zunächst
   **Alle extrahieren** wählen.
2. Den Ordner **KI Schichtplanung** öffnen, in dem `app.py` liegt.
3. **`Start.bat` doppelklicken.** Beim ersten Start werden `.venv` und die
   Paketinstallation eingerichtet. Das kann einige Minuten dauern.
4. Die Anwendung öffnet sich im Standardbrowser. Die Adresse steht auch im
   Konsolenfenster, normalerweise `http://127.0.0.1:8501`.
5. Zum Beenden im Konsolenfenster **Strg+C** drücken. Das Fenster während der
   Nutzung geöffnet lassen.

Der Starter wechselt selbst in den Projektordner und unterstützt Pfade mit
Leerzeichen. Er verwendet eine gültige `.venv` erneut. Nur fehlende oder von
`requirements-lock.txt` abweichende Paketversionen lösen eine Installation aus.
Er prüft Modelle, Demo-Dateien, Paketkonsistenz, UI-Importe und die drei
Personalbestände. Er führt weder Datenimport noch Training oder Planberechnung
aus. Eine Aktivierung der Umgebung oder Änderung der PowerShell-Richtlinie ist
nicht erforderlich.

Ist Port 8501 belegt, wählt der Starter einen freien Port bis einschließlich
8511. Bestehende Anwendungen werden nicht beendet. Der Server ist ausschließlich
über `127.0.0.1` auf dem eigenen Rechner erreichbar.

## 2. Projektziel und Technologien

Bestellungen schwanken nach Restaurant, Wochentag und Tageszeit. Ein geeigneter
Schichtplan muss diesen Bedarf mit Verträgen, Verfügbarkeiten, Qualifikationen,
Pausen und Ruhezeiten zusammenbringen. Krankheit kann zusätzliche Lücken
erzeugen. Das Projekt untersucht diese Aufgaben für die vier synthetischen
Restaurants `F01` bis `F04`.

Die Software trennt **Nachfrageprognose**, **Bedarfsrechnung** und
**Schichtzuweisung**. Das lernende Modell prognostiziert Bestellungen; es lernt
keine vermeintlich optimale Personalbesetzung aus alten Dienstplänen.
Historische Pläne dienen der Darstellung und dem Vergleich.

| Technologie | Aufgabe |
|---|---|
| Python | Datenverarbeitung, Modellaufrufe, Planungslogik und Tests |
| Streamlit | Lokale Oberfläche mit Szenariowahl, Diagrammen und Downloads |
| pandas / NumPy | Verarbeitung von Nachfrage-, Personal- und Zeitdaten |
| scikit-learn / Random Forest | Regression für Bestellungen je Restaurant und Vierstundenfenster |
| Globale Heuristik | Aufbau mehrerer Startpläne und wiederholte Verbesserung der Zuweisungen |
| Google OR-Tools / CP-SAT | Constraint Programming für zulässige Schichtkombinationen und Ausfallreparatur |
| SQLite | Normalisierte Datenbasis und getrennte Speicherung manueller Arbeitsversionen |
| openpyxl / PyMuPDF | Excel-Verarbeitung, Planexport und historische PDF-Nachweise |
| pytest / Streamlit AppTest | Fach-, Integrations- und Oberflächentests |

Die genaue Paketversionierung steht in [requirements-lock.txt](requirements-lock.txt).
Die vorhandenen Modelle benötigen insbesondere `scikit-learn==1.9.1`. Die
Lockdatei enthält auch die Testwerkzeuge. Der Starter nutzt die hier geprüfte
Laufzeit **Python 3.12, 64 Bit**. Obwohl die Projektmetadaten Python ab 3.11
nennen, verlangen einzelne festgehaltene Abhängigkeiten mindestens 3.12.

## 3. Vom Bestellvolumen zum Schichtplan

```mermaid
flowchart TD
    A[Synthetische Bestellungen und Personalquellen] --> B[Geprüfte SQLite-Datenbasis]
    B --> C[Random Forest: Bestellprognose]
    C --> D[Kapazitätsformel: Personalbedarf]
    B --> E[Zulässige Mitarbeiter-Schicht-Rollen-Kandidaten]
    D --> F[Globale Heuristik und CP-SAT]
    E --> F
    F --> G[Unabhängige Prüfung, Wochenplan und Excel]
    G --> H[Manuelle Arbeitsversion oder Krankheits-Neuplanung]
```

### Datenaufbereitung und Prognose

Die Importpipeline liest Excel-Quellen und historische PDF-Nachweise, prüft IDs,
Zeiten und Beziehungen und dokumentiert Konflikte. Excel ist die maßgebliche
historische Schichtquelle; PDF-Darstellungen derselben Dienste werden nicht
doppelt gezählt. Die mitgelieferte Demo benötigt keinen erneuten Import.

Der Random Forest verwendet Kalendermerkmale, Restaurant, angenommene
Öffnungszeiten und verzögerte Bestellwerte nach 7, 14, 21 und 28 Tagen. Im
Prognosezeitraum unbekannte Vorwerte werden rekursiv durch eigene Vorhersagen
ersetzt. Spätere tatsächliche Bestellungen werden dabei nicht nachgeladen.

Die Evaluation trennt die Zeiträume: Training bis August 2026, Modellauswahl
anhand September, abschließender Test im Oktober. Das davon getrennte
Betriebsmodell verwendet Daten bis 31.10.2026 und hat den festen
Prognosestichtag **01.11.2026**. Gespeicherte Modellgüte auf synthetischen Daten
belegt keine reale Prognoseleistung.

### Bedarf und zulässige Dienste

Die Bedarfsformel ist vom Modell getrennt. Bei geöffnetem Restaurant gilt:

```text
benötigte Personen = max(Mindestbesetzung,
                         aufrunden(prognostizierte Bestellungen /
                                   (Bestellungen je Mitarbeiterstunde × Öffnungsstunden)))
```

Geschlossene Fenster haben Bedarf null. Standardannahmen sind **6 Bestellungen
je Mitarbeiterstunde**, **mindestens 2 Personen** und die konfigurierten
Pflichtrollen Kasse und Küche. Die Produktivität ist hypothetisch. Der Bedarf
eines Vierstundenfensters wird während der geöffneten Anteile auf ein
15-Minuten-Raster übertragen.

Die Kandidatenerzeugung kombiniert Personen, Dienste einschließlich Pausen und
Rollen. Sie berücksichtigt unter anderem Qualifikationen, Verfügbarkeit,
Vertragsgrenzen, Schulzeiten, Arbeitszeitprofile und bekannte Randdienste.
Eine Person zählt je Zeitintervall nicht gleichzeitig als Kasse und Küche.

### Hybride Planung und unabhängige Prüfung

Alle drei Szenarien verwenden im automatischen Modus denselben C10-Planungspfad.
„C10“ bezeichnet hier auch das interne Regel-/Suchverfahren; die Auswahl des
Personalbestands erfolgt davon getrennt.

1. Die globale Greedy-Heuristik bewertet den zusätzlichen Deckungsbeitrag
   zulässiger Kandidaten und erzeugt mehrere Startpläne.
2. Wiederholter teilweiser Neuaufbau und Rollenverbesserungen entwickeln sie weiter.
3. CP-SAT verbessert Schichtkombinationen unter den hinterlegten Bedingungen.
   Ohne bestätigte Filialmobilität wird je Restaurant gesucht; bei bestätigter
   Mobilität werden gekoppelte Gruppen betrachtet.
4. Je nach Suchpfad folgen weitere Reparaturen offener Besetzung. Demo199 kann
   zusätzlich Wochenmuster und verschobene Dienste untersuchen.
5. Unabhängige Prüfungen kontrollieren Personalregeln und rekonstruieren die
   tatsächliche Besetzung. Danach entstehen Kennzahlen und Export.

Zielgrößen umfassen Personalabdeckung, Rollenbesetzung sowie gewichtete Kosten,
Vertragsabweichungen und weitere weiche Ziele. Begrenzte Suchbudgets und teils
begrenzte Kandidatenmengen liefern keinen allgemeinen Nachweis globaler
Optimalität. Teilpläne weisen offene Personalstunden, Mindestbesetzungs- und
Rollenlücken aus. Personalregeln werden dafür nicht stillschweigend gelockert.

## 4. Die drei Personalszenarien

| Szenario | Personalbasis und Annahmen | Wochenwahl |
|---|---|---|
| **Original173** | 173 ursprüngliche synthetische Profile; keine zusätzliche Reserve oder Zeitgutschrift | Montag frei wählbar; Vergangenheit als simulierte Testwoche |
| **Angepasstes C10** (`c10_173`) | Dieselben 173 Personen mit separater C10-Version: 96 angepasste Profile, 57 Stunden gehaltene Reserve, 110,25 Stunden Zeitgutschriften und bekannter Randwochenkontext | Fest **23.–29.11.2026**; Random Forest, Produktivität 6, Mindestbesetzung 2, weiche Vertragsuntergrenzen |
| **Demo199** | 173 bestehende und 26 zusätzliche Testkräfte; vorhandene Konfiguration mit dokumentierten Änderungen an Qualifikationen, Verfügbarkeiten und weiteren Annahmen | Montag frei wählbar; Wochenvorlage wird ausdrücklich umdatiert |

Die Auswahl ändert die verwendete Planungsbasis, nicht die Originalstammdaten.
Eingaben und Ergebnisse werden nach Szenario getrennt gehalten. Gehaltene Reserve
zählt nicht automatisch als besetzter Bedarf. Demo199 verwendet in der
vorbelegten Demo zwingende Vertragsuntergrenzen; Original173 und angepasstes C10
behandeln diese standardmäßig als Sollziele.

Das Dashboard zeigt gespeicherte Referenzmessungen für 23.–29.11.2026 mit
79,91 %, 90,56 % und 100 % Personalabdeckung. Sie sind **keine Ergebnisse des
aktuellen Laufs** und keine Zusage vollständiger Besetzung. Tatsächliche
Abdeckung und Laufzeit stehen im neu berechneten Ergebnis.

## 5. Bedienungsanleitung

Die Seitenleiste bietet Dashboard, Mitarbeitende, historische Schichtpläne,
Bestellzahlen, Nachfrageprognose, automatische Schichtplanung, manuelle Anpassung,
Ausfall-Neuplanung, Evaluation und Datenqualität. Das Planungsszenario wird im
Hauptbereich gewählt. Der Restaurantfilter dient der Ansicht; die normale
automatische Wochenplanung plant gemeinsam für alle vier Restaurants.

### Wochenplan berechnen

1. **Automatische Schichtplanung** öffnen und Personalbestand auswählen.
2. Für einen reproduzierbaren Test **Testwoche mit simuliertem Planungszeitpunkt wiederholen**
   aktivieren und **23.11.2026** wählen. Bei angepasstem C10 sind Woche und
   Einstellungen fest vorgegeben.
3. Im normalen automatischen Modus **Neuen Plan berechnen** als Ausführung wählen,
   Einstellungen prüfen und den gleichnamigen Startknopf drücken.
4. Den Fortschrittsbereich abwarten. Echte Berechnungen können mehrere Minuten
   dauern; insbesondere Demo199 führt zusätzliche Suchen aus.
5. Wochenplan, Abdeckung, Engpässe und unabhängige Prüfung ansehen. Der
   Excel-Download enthält Plan und Konfliktbericht.

Die **erweiterte Planung** unter Original173 enthält die bisherigen Einstellungen
und die separate C10-Vorschau. Für die reguläre Wochenplanung genügt der automatische
Modus.

**Schnell-Demo (Referenzplan):** Der Code unterstützt optional geprüfte gespeicherte
Pläne unter `data/demo/reference_plans/`. Im aktuellen Arbeitsstand fehlen deren
Manifest und die drei `.json.gz`-Dateien. Die Auswahl erklärt die fehlenden
Dateien und berechnet keinen Ersatzplan. Für eine neue Planung **Neuen Plan berechnen**
verwenden. Es werden keine Referenzpläne erfunden.

### Plan manuell anpassen

1. Nach einer Berechnung **Manuelle Anpassung** öffnen und den letzten Plan oder
   eine gespeicherte Arbeitsversion wählen.
2. Einen offenen Personalbedarf auswählen oder einen Dienst direkt bearbeiten.
3. Dienst hinzufügen, ersetzen oder entfernen. Neue Dienste stammen aus dem
   vorhandenen Kandidatenraum mit Person, Zeit, Rolle und Pause.
4. Vorschau und Kennzahlen prüfen, Auswirkungen bestätigen und
   **Änderung übernehmen** drücken. Eine Begründung ist optional.
5. Bei Bedarf **Arbeitsversion speichern** wählen. Das Protokoll enthält
   vorherigen/neuen Dienst, Zeitpunkt und Begründung.

Der automatische Ausgangsplan bleibt erhalten. **Freigabe im Prototyp** prüft
den gesamten Plan erneut: Personalfehler, offene Mindestbesetzung oder Pflichtrollen
sperren sie; offener Prognosebedarf erfordert eine ausdrückliche Bestätigung.
Jede weitere Änderung hebt die Freigabe auf. Planansicht und Excel-Export erlauben
die Wahl zwischen Ausgangsplan und Arbeitsversion. Bestätigte Randdienste sind
gegen manuelle Änderungen geschützt.

### Krankheit simulieren

1. **Ausfall-Neuplanung** öffnen. Einen aktuellen Plan, eine manuelle Arbeitsversion
   oder unter Original173 den gespeicherten Phase-3.2-Beispielplan auswählen und
   **Ausgangsplan laden** drücken.
2. Meldezeitpunkt, Beginn und Ende des Ausfalls festlegen. Einzelne oder mehrere
   gleichzeitig ausgefallene Personen sind auswählbar.
3. Bei Bedarf zugesagte Dienste zusätzlich schützen und Randwochenkontext
   berücksichtigen.
4. **Ausfall simulieren und Ersatz suchen** starten.
5. Besetzung vor Ausfall, ohne Ersatz und nach Neuplanung sowie geänderte Dienste
   und verbleibende Lücken vergleichen.

Begonnene und abgeschlossene Dienste bleiben geschützt. Krankheitsbetroffene
Arbeitsanteile zählen nicht als Besetzung. Die Suche unterscheidet ursprüngliche
Lücken von zusätzlichen Ausfalllücken und prüft das Ergebnis erneut. Die
verbesserte Suche `stable_v2` ist vorbelegt; `legacy_v1` bleibt zum Vergleich
wählbar. Die Simulation überschreibt ihren Ausgangsplan nicht.

## 6. Ordnerstruktur und Architektur

```text
KI Schichtplanung/
├── Start.bat                  Windows-Einstieg per Doppelklick
├── app.py                     Streamlit-Einstieg; bindet src ein
├── scripts/start_app.py       Umgebungsaufbau, Startprüfung und Serverstart
├── requirements-lock.txt      Festgehaltene Paketversionen
├── pyproject.toml             Paketmetadaten und pytest-Konfiguration
├── .streamlit/                Server- und Darstellungseinstellungen
├── config/                    Regelprofil und Demo199-Konfiguration
├── src/restaurant_planning/
│   ├── importers/             Excel- und PDF-Parser
│   ├── forecasting/           Merkmale, Prognose und Training/Evaluation
│   ├── optimization/          Kandidaten, Heuristiken, CP-SAT und Prüfungen
│   ├── ui/                    Streamlit-Ansichten und Sitzungszustand
│   ├── models/                Fachliche Zeitverarbeitung, keine ML-Artefakte
│   └── analysis/              Stunden- und Sensitivitätsanalysen
├── data/demo/                 Normalisierte Demo-Datenbanken
├── data/raw/                  Synthetische Originalquellen, soweit mitgeliefert
├── data/processed/            Optionale lokale Importdaten und Arbeitsversionen
├── models/                    Zwei trainierte Random-Forest-Dateien
├── experiments/               Datierte Szenarioeingaben und Entwicklungsnachweise
├── reports/                   Gespeicherte Auswertungen und Beispielplan
├── tests/                     Automatisierte Tests
└── docs/                      Vertiefende Dokumentation
```

| Modul unter `src/restaurant_planning/` | Zuständigkeit |
|---|---|
| `pipeline.py`, `storage.py`, `validation.py` | Importablauf, SQLite-Schema und Datenqualität |
| `paths.py` | Projektpfade und Auswahl lokaler Datenbanken bzw. Demo-Fallback |
| `forecasting/data.py`, `model.py` | Nachfrageprüfung, Fingerprint, Merkmale und rekursive Prognose |
| `forecasting/training.py` | Zeitliche Evaluation und getrennte Modellartefakte; kein Training beim Start |
| `capacity.py` | Umrechnung der Bestellprognose in hypothetischen Personalbedarf |
| `optimization/domain.py`, `problem.py`, `eligibility.py` | Fachobjekte, Viertelstundenbedarf, Kandidaten und personenbezogene Zulässigkeit |
| `optimization/scenarios.py` | Vorbereitung und Berechnung der drei Personalbestände |
| `optimization/c10_week_search.py` | Globale Startheuristik, iterative Verbesserung und CP-SAT-Wochensuche |
| `optimization/partial.py`, `solver.py` | Optimierungsmodelle, bisheriger Planungsweg, Teilpläne und Ergebnisaufbereitung |
| `optimization/c10_rules.py`, `c10_audit.py`, `week_context.py` | Ressourcenregeln, unabhängige Prüfung und Randwochenkontext |
| `optimization/replanning.py`, `replan_search.py`, `replan_audit.py` | Ausfallvorbereitung, Ersatzsuche und Reparaturprüfung |
| `optimization/service.py`, `replan_service.py` | Verbindung von Prognose und Planung, gespeicherte Pläne und Exporte |
| `ui/dashboard.py`, `planning.py`, `replanning.py` | Navigation, Wochenplanung und Ausfallsimulation |
| `ui/manual.py`, `manual_state.py` | Bearbeitung, Protokoll, lokale Speicherung und Freigabe |
| `ui/forecast.py`, `evaluation.py`, `views.py` | Prognose, gespeicherte Evaluation und Datenansichten |
| `ui/state.py`, `progress.py`, `plan_display.py` | Szenariogetrennter Zustand, Hintergrundberechnung und Plananzeige/Export |

Empfohlener Leseweg: `app.py` → `ui/dashboard.py` → `ui/planning.py` →
`optimization/scenarios.py` → `c10_week_search.py`. Für die Nachfrageseite folgen
`forecasting/model.py` und `capacity.py`. Ältere Phasenbezeichnungen stehen für
Entwicklungsstände und bezeichnen nicht automatisch den aktuellen Standardpfad.

## 7. Datenquellen und benötigte Dateien

Die ursprünglichen synthetischen Quellen umfassen Bestellzahlen von November
2025 bis Oktober 2026, Personalstammdaten und historische Excel-/PDF-Schichtpläne.
Nicht alle lokalen Roh-, Backup- und Prüfdateien werden mitgeliefert. Der normale
Start verwendet die vorbereiteten normalisierten Daten und Modellartefakte.

| Erforderliche Datei | Zweck |
|---|---|
| `data/demo/planning.sqlite` | Nachfrage, Original173 und normalisierte Historie |
| `data/demo/c10.sqlite` | Datenbasis mit separater angepasster C10-Version |
| `data/demo/manifest.json` | SHA-256-Prüfsummen der beiden Datenbanken und Modelle |
| `models/demand_production.joblib` | Betriebsmodell mit Historie, Merkmalen, Stichtag und Datenfingerprint |
| `models/demand_evaluation.joblib` | Separates Evaluationsmodell, trainiert bis August 2026 |
| `config/planning.json` | Regelprofil, Kapazität, Gewichte und Freigabehindernisse |
| `config/demo199.json` | Vorhandene Personalprofile und Annahmen für Demo199 |
| `experiments/controlled_20261119/reusable_weeks/context_23.json` | Datierter C10-Wochenkontext mit Reserve und Zeitgutschriften |
| `reports/phase2/`, `reports/phase5/evaluation_20261118/` | Mitgelieferte Prognose-/Evaluationsansichten |
| `reports/phase3_2/cp_sat/result.json` | Beispiel-Ausgangsplan für Ausfallsimulationen |

`paths.py` bevorzugt eine vorhandene lokale `data/processed/planning.sqlite` und
die bisherige lokale C10-Testdatenbank. Fehlen diese, werden die Demo-Datenbanken
verwendet. Das ist der normale Fall in einer neuen Projektkopie. Modelle und Nachfrage
müssen zusammenpassen; ihr Fingerprint wird geprüft. Kein Neutraining ist nötig.

Manuelle Versionen liegen getrennt von den Personaldatenbanken in
`data/processed/manual_workspaces.sqlite`. Diese Datei enthält anwendungseigene
lokale Python-Snapshots und ist kein Importformat für fremde Dateien.
Nicht gespeicherte Pläne und Eingaben liegen im Streamlit-Sitzungszustand und
können beim Sitzungsende verloren gehen. Excel-Dateien lädt der Browser herunter.

## 8. Startoptionen und Fehlerbehebung

Die Einrichtung erfolgt wie unter [Installation und Start](#1-installation-und-start)
beschrieben über `Start.bat`. Die folgenden PowerShell-Befehle werden aus dem
Projektordner neben `app.py` ausgeführt und verwenden denselben Starter.
Eine zusätzliche Installation mit `pip install -e` ist für Oberfläche und pytest
nicht nötig: `app.py` und die Testkonfiguration binden `src` ein.

Der Starter erkennt zuerst die Projektumgebung, dann einen ausdrücklich
vorgegebenen Interpreter, `py -3.12`, `python` im Suchpfad oder die übliche
Python-3.12-Benutzerinstallation. Eine andere Installation kann so angegeben werden:

```powershell
$env:KI_PLAN_PYTHON = 'C:\Pfad mit Leerzeichen\Python312\python.exe'
.\Start.bat
```

Zusätzliche Startoptionen:

```powershell
.\Start.bat --check                 # Voraussetzungen prüfen, keinen Server starten
.\Start.bat --port 8504             # Bestimmten lokalen Port verwenden
.\Start.bat --no-browser            # Server starten, Browser selbst öffnen
```

| Startproblem | Vorgehen |
|---|---|
| Python fehlt oder falsche Version | Python 3.12 mit 64 Bit installieren oder Interpreter vorgeben |
| Paketinstallation schlägt fehl | Internet-/Proxyverbindung und pip-Meldung prüfen; erneut starten |
| `.venv` beschädigt oder nach Verschieben ungültig | Anwendung beenden, `.venv` umbenennen und den Starter eine neue Umgebung erstellen lassen |
| Datei fehlt oder Prüfsumme stimmt nicht | Vollständigen zusammengehörigen Projektstand wiederherstellen; kein ersatzweises Neutraining |
| `ModuleNotFoundError` für Projektmodul | Vollständigen Quellordner `src` einschließlich aller UI-Hilfsmodule übernehmen |
| Browser öffnet sich nicht | Die im Konsolenfenster angezeigte Adresse manuell aufrufen |
| Berechnung dauert länger | Fortschrittsanzeige abwarten; Suchbudget und gesamte Laufzeit sind verschieden |

## 9. Automatisierte Tests

Nach dem ersten erfolgreichen Start sind die Testwerkzeuge bereits installiert.
Die Befehle gelten aus dem Projektordner. Demo-Smoke-Tests ohne erneuten Import
oder Training prüfen Modelle, alle Szenarien und Ansichten, UI-Importe, manuelle
Arbeitsversionen und den Windows-Starter:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_clone_demo.py tests/test_ui_imports_and_tables.py tests/test_manual_planning.py tests/test_start_app.py
```

Gezielte Fach- und Integrationstests für Planung und Krankheit:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_optimization.py tests/test_replanning.py tests/test_three_scenarios.py tests/test_c10_streamlit.py
```

Ein umfangreicher UI-Ablauf mit echten Planberechnungen und Ausfallreparaturen
für alle drei Szenarien steht zusätzlich zur Verfügung:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_dual_scenarios_e2e.py
.\.venv\Scripts\python.exe -m pytest -q
```

Die letzte Zeile startet die gesamte historische Suite. Sie benötigt zusätzlich
lokale Rohdaten, Importdatenbanken, ältere Auswertungen und Backup-Nachweise,
die nicht vollständig in einer neuen Projektkopie enthalten sind. Der Starter erzeugt
sie nicht. Die oben abgegrenzten Demo-Tests prüfen die mitgelieferten Daten und Funktionen.
Echte Planungs- und Reparaturläufe können deutlich länger als Starttests dauern.

Mit `--junitxml=...` und einem neuen Ausgabepfad lässt sich ein maschinenlesbarer
Nachweis speichern. Alte Berichte sind datierte Nachweise, keine automatisch
aktuellen Testzahlen. Die jetzige Prüfung dokumentiert
[docs/submission_start_check.md](docs/submission_start_check.md).

## 10. Einschränkungen der betrieblichen Nutzung

- Personal- und Bestelldaten sind synthetisch. Öffnungszeiten, Nachfragewachstum,
  Produktivität und Szenariofreigaben sind Modellannahmen.
- Der Prognosestichtag ist fest. Die separate Tagesprognose verwendet maximal
  31 Tage; die Wochenplanung schreibt darüber hinaus Modellwerte rekursiv fort
  und kennzeichnet dies als Simulation. Neue Wochen sind keine durch neue
  Beobachtungen aktualisierte Prognose.
- Vollständiger bestätigter Nachbarwochenkontext und individuelle fachliche/
  rechtliche Freigaben fehlen. Bekannte Randdienste werden geprüft; fehlende
  Angaben werden nicht erfunden.
- Das Regelprofil bildet ausgewählte Personal-, Pausen- und Arbeitszeitbedingungen
  ab, keine vollständige gesetzliche oder tarifliche Prüfung.
- Teilpläne können Mindestbesetzungs- oder Rollenlücken enthalten. Auch vollständige
  Deckung und Prototyp-Freigabe ersetzen keine reale Einsatzfreigabe.
- Nominale Plankosten verwenden Bruttostundenlohn und Nettoeinsatzzeit, keine
  vollständigen Arbeitgeberkosten oder Entgeltfortzahlungsberechnung.
- Solverstatus und Optimalitätsnachweise gelten für das konkrete begrenzte Modell.
  Laufzeiten hängen von Rechner, Kandidatenraum und Szenario ab.
- Die lokale Einzelrechner-Demo hat keine Benutzerverwaltung und kein
  Mehrbenutzer-Freigabeverfahren; sie ist nicht als öffentlicher Dienst vorbereitet.

## 11. Weitergabe und vertiefende Dokumentation

Den vollständigen aktuellen Stand einschließlich `Start.bat`, `scripts/start_app.py`,
aller UI-Hilfsmodule, Konfigurationen, Demo-Datenbanken, beiden Modellen und
kuratierten Ansichtsberichten weitergeben. `.venv`, Caches, lokale Arbeitsversionen
und zusätzliche Laufarchive müssen nicht mitgegeben werden. Verzeichnisstruktur
beibehalten; Git LFS ist für die mitgelieferten Dateien nicht erforderlich.

**Zum aktuellen Git-Stand:** Mehrere für die Oberfläche benötigte Hilfsdateien
aus den letzten Reparaturen sind noch unversioniert. Ein Clone des alten HEAD
enthält diese Ergänzungen nicht. Für eine vollständige Veröffentlichung müssen
sie zusammen mit dem Starter im Repository enthalten sein.

Weiterführend: [Architektur](docs/architecture.md),
[Personalszenarien](docs/dual_scenarios.md),
[C10-Integration](docs/c10_integration.md),
[Krankheits-Neuplanung](docs/phase4.md),
[Auswertungen](reports/README.md),
[manuelle UI-Reparatur](docs/manual_state_repair.md),
[Startprüfung](docs/submission_start_check.md).
