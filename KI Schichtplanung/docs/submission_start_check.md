# Abgabe- und Startprüfung

**Historischer Installationsnachweis vom 29.11.2026.** Die damals fehlenden
optionalen Planarchive und unversionierten UI-Dateien beschreiben den damaligen
Ausgangspunkt. Im inzwischen geprüften Projektstand sind die Schnell-Demos
vorhanden. Für eine neue Installation gelten die [aktuelle Projektanleitung](../README.md#schnellstart-unter-windows)
und die [Demo-Dateiliste](../data/demo/README.md). Dieser Bericht belegt eine
damalige frische Projektkopie, keine neue Installation bei der Dokumentationsprüfung.

Geprüft am 29.11.2026 unter Windows mit Python 3.12.14, 64 Bit.
Ausgangspunkt ist HEAD `9d3c8db` einschließlich der bereits vor dieser Aufgabe
vorhandenen, noch unversionierten UI-Reparaturen.

## Änderungen

- `README.md` vollständig auf Grundlage der tatsächlichen Einstiegspunkte,
  Prognose-, Szenario-, Planungs-, Neuplanungs- und UI-Module überarbeitet.
  Aktuelle Funktionen, synthetische Annahmen und Grenzen sind getrennt erklärt.
  Fehlende optionale Referenzplan-Dateien werden ausdrücklich benannt.
- `Start.bat` als Einstieg neben `app.py` ergänzt. Alle Projekt- und
  Interpreterpfade werden mit Anführungszeichen behandelt. Der Starter wechselt
  selbst das Arbeitsverzeichnis und benötigt keine Administratorrechte.
- `scripts/start_app.py` ergänzt: vorhandene Projektumgebung verwenden oder
  `.venv` erstellen; Lockversionen prüfen und bei Abweichungen mit pip
  installieren; Paketkonsistenz, Dateien, Prüfsummen, Modell-/Datenfingerprints,
  sämtliche UI-Importe einschließlich verzögerter Imports und die Bestände
  173/173/199 prüfen; anschließend Streamlit lokal starten.
- Die bestehende Lockdatei bleibt unverändert. Ihr UTF-8-BOM wird berücksichtigt.
  Für die geprüfte Paketkombination verwendet der Starter Python 3.12 mit 64 Bit.
  Die aktuelle Projektumgebung ist die erste Wahl, danach folgen ein optional
  über `KI_PLAN_PYTHON` vorgegebener Interpreter, `py -3.12`, `python` und die
  übliche Python-3.12-Benutzerinstallation.
- `tests/test_start_app.py` enthält elf gezielte Startertests. Es wird im normalen
  Testlauf keine neue Umgebung mit Paketdownloads erstellt.

Der normale Start übergibt `--server.headless false`, sodass Streamlit den
Standardbrowser öffnet. Automatisierte Serverprüfungen verwendeten
`--no-browser`, um keine Browserfenster zu öffnen. Der Serverstart und seine
HTTP-Endpunkte wurden tatsächlich geprüft; das sichtbare Öffnen eines
Browserfensters wurde nicht separat automatisiert.

## Tatsächlich ausgeführte Prüfungen

| Prüfung | Ergebnis |
|---|---|
| `Start.bat --check` im vorhandenen Projekt | Erfolgreich; vorhandene Umgebung wiederverwendet, keine Paketinstallation |
| Start aus anderem Arbeitsverzeichnis | Erfolgreich über `cmd.exe`; Projektpfad mit Leerzeichen |
| Fehlendes Python | Verständliche Fehlermeldung, Exitcode 1; keine `.venv` erzeugt |
| Unvollständiger Projektordner | Fehlender Bootstrap wird vor Python-Suche angezeigt |
| Fehlende Modelle/Projektdateien | Abbruch vor Umgebungsaufbau mit Dateiliste |
| Veränderte Modell-Prüfsumme | Abbruch mit Hinweis auf die betroffene Datei |
| Beschädigte `.venv` | Verständlicher Hinweis zum Umbenennen; vorhandene Dateien bleiben erhalten |
| Belegter ausdrücklich gewählter Port | Abbruch mit Hinweis auf einen anderen Port |
| Echter Serverstart via `Start.bat --no-browser --port 8504` | Health-Endpunkt HTTP 200 mit `ok`; Startseite HTTP 200 |
| Frische Abgabekopie ohne `.venv` | `.venv` durch den Starter erfolgreich erstellt; alle 64 Lock-Pakete installiert |
| Zweiter Start in dieser Kopie mit `PIP_NO_INDEX=1` | Erfolgreich ohne Installation; vorhandene Umgebung wiederverwendet |
| Echter Server der frischen Kopie auf Port 8505 | Health-Endpunkt HTTP 200 mit `ok`; Startseite HTTP 200 |
| Szenarioaufbau | Ursprünglicher Personalbestand (173 Mitarbeitende): 173, Angepasster Personalbestand (173 Mitarbeitende): 173, Erweiterter Personalbestand (199 Mitarbeitende): 199; Kandidaten und Bedarfe vorhanden |
| Sämtliche Streamlit-Ansichten | In allen drei Szenarien ohne App-Fehler gerendert |
| Modelle | Beide vorhandenen Modelle ladbar; Manifest und Datenfingerprints passend |
| Eingabeintegrität | 15 erfasste Daten-, Modell- und Konfigurationsdateien ohne SHA-256-Abweichung |

Der erste Netzwerkversuch zur Paketinstallation wurde von der Sandbox blockiert.
Nach Freigabe des Downloadversuchs gelang die Installation aus der unveränderten
Lockdatei. Die Fehlermeldung des Starters bei einer gescheiterten Installation
wurde dabei ebenfalls beobachtet. Es wurden keine Paketversionen ersetzt,
keine Modelle neu trainiert und kein Datenimport ausgeführt.

## Umfang der frischen Kopie

Die separate Testkopie lag unter einem Pfad mit Leerzeichen und Umlaut:
`.cache/Abgabe frisch/Prüfung KI Schichtplanung`.
Sie enthielt 188 verteilbare Dateien des aktuellen Arbeitsstands: Anwendungscode,
Starter, Tests, Konfigurationen, Demo-Datenbanken, Modelle und Ansichtsberichte.
Der benötigte Wochenkontext des Angepassten Personalbestands (173 Mitarbeitende) `context_23.json` wurde mitgeführt. Lokale Rohdaten,
weitere Entwicklungsarchive, lokale Importdatenbanken und die bestehende
Projekt-`.venv` wurden nicht übernommen. Die Anwendung musste deshalb die
versionierten Demo-Datenbanken verwenden.

Dies war eine **Abgabekopie des Arbeitsstands**, kein unveränderter Clone des
alten HEAD. Das ist wesentlich: Die zuvor reparierten UI-Hilfsdateien sind im
Arbeitsverzeichnis vorhanden, aber noch nicht im alten Commit enthalten.
Ein unveränderter Clone dieses HEAD würde die bekannten fehlenden Module nicht
mitbringen. Die Testkopien und ihre zusätzliche `.venv` wurden nach der Prüfung
entfernt; die ursprüngliche Projektumgebung bleibt erhalten.

## Testnachweise

Der in der README angegebene Demo-Smoke-Test wurde zweimal ausgeführt:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_clone_demo.py tests/test_ui_imports_and_tables.py tests/test_manual_planning.py tests/test_start_app.py
```

- Arbeitsprojekt: **35 bestanden**, 0 fehlgeschlagen, 0 übersprungen,
  Laufzeit 82,65 Sekunden.
- Frisch installierte Abgabekopie: **35 bestanden**, 0 fehlgeschlagen,
  0 übersprungen, Laufzeit 67,06 Sekunden.
- Der vorangestellte separate Starterlauf bestand ebenfalls mit 11 Tests.
  Diese elf Fälle sind im 35er-Smoke-Test enthalten und werden nicht zusätzlich
  als unabhängige Tests gezählt.

Lokale XML-Nachweise liegen unter `.cache/submission_smoke_original.xml`,
`.cache/submission_smoke_fresh.xml` und `.cache/submission_starter_tests.xml`.
Die Tests prüfen auch manuelle Bearbeitungen, Freigabesperren, Speicherung,
Excel-Export und eine kleine echte Ausfallreparatur. Die gesamte historische
Suite und lange vollständige Planberechnungen wurden für diese reine
Start-/Dokumentationsänderung nicht erneut ausgeführt. Frühere gezielte
Planungs- und Reparaturnachweise stehen in
[manual_state_repair.md](manual_state_repair.md).

## Unveränderte Bereiche und Weitergabe

Keine Änderungen an Optimierungsalgorithmen, Personalstammdaten, Regelprofilen,
Lockdatei oder trainierten Modellen. Die bereits vorliegenden UI-Reparaturen
wurden weder entfernt noch überschrieben. Kein Commit, kein Push und keine
Änderung am Git-Index.

Für die tatsächliche Weitergabe müssen Starter, Bootstrap und die bisher noch
unversionierten UI-Hilfsdateien Bestandteil des vollständigen Abgabestands sein.
Virtuelle Umgebungen, Caches und lokale Arbeitsversionen gehören nicht ins
Abgabepaket. Zum damaligen Prüfzeitpunkt fehlten optionale Schnell-Demo-Referenzpläne. Für den heutigen Dateisatz gilt die aktuelle Demo-Dateiliste.
