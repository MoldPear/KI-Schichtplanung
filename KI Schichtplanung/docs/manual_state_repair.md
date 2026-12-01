# Streamlit-Start und manuelle Planbearbeitung

**Historischer Implementierungs- und Testbericht.** Die unten beschriebenen
fehlenden Module und damaligen Freigabefunktionen sind keine aktuelle
Bedienanleitung. Benennen, ausdrücklich speichern und nach Sitzungsende
wieder öffnen erfolgt heute über den [Speicherablauf](../README.md#eigene-pläne-speichern-und-wieder-öffnen).
Krankheitsvorschläge bleiben von benannten Wochenplänen getrennt. Das Speichern
stellt keine betriebliche Freigabe dar.

## Ursache und Ausgangszustand

Geprüfter HEAD: `9d3c8db59f2942dce245c247ccb6d7d80048c0a0`
(„Design Update und Einführung manueller Plananpassungen nach Planerstellung“).
Vor Beginn gab es keine Änderungen an versionierten Dateien, aber bereits 13
unversionierte Hilfsdateien aus einer früheren UI-Reparatur. Diese bleiben erhalten.

Der letzte Commit ergänzt die Imports und Aufrufe für manuelle Arbeitsversionen
in `planning.py`, `replanning.py` und `dashboard.py` sowie die Funktionsbeschreibung
in der README. Die Implementierungen `ui/manual_state.py` und `ui/manual.py`
fehlen dagegen im Commit und im Arbeitsverzeichnis. `git log --all` für beide
Pfade findet keine frühere Version. Die Dateisuche einschließlich ignorierter
Dateien findet ebenfalls keine Implementierung. `git check-ignore` zeigt für
beide Pfade keine Ausschlussregel. In der verfügbaren Historie gibt es daher
keinen Beleg für eine Löschung oder Umbenennung; die neue Funktion wurde
unvollständig versioniert.

Der tatsächliche Import in diesem Checkout lautet `from .manual_state import
for_plan`, nicht `from_plan`. Er referenziert eine benötigte Zustandsverwaltung;
das Entfernen des Imports würde die neue Planbearbeitung und ihre Anbindung an
Ansicht, Excel-Export und Ausfall-Neuplanung beschädigen.

## Ergänzte Implementierung

- `ui/manual_state.py`: szenariogetrennte Arbeitsversionen, Erhalt des automatischen
  Ausgangsplans und des vollständigen Kandidatenraums, Vorschau, Hinzufügen,
  Ersetzen und Entfernen von Diensten, Änderungsprotokoll mit Zeitpunkt,
  vorherigem/neuem Dienst und Begründung sowie Freigabe und Exportmetadaten.
- `ui/manual.py`: die bereits im Dashboard verlinkte Ansicht mit Auswahl offener
  Besetzungen oder direkter Dienstbearbeitung, Auswahl vorhandener Kandidaten
  einschließlich Zeit, Rolle und Pausen, Vergleich der Auswirkungen und
  ausdrücklicher Bestätigung vor Übernahme. Bestätigungen werden beim Wechsel
  der vorgeschlagenen Änderung zurückgesetzt.
- Speicherung und Laden erfolgen in einer separaten lokalen Datei
  `data/processed/manual_workspaces.sqlite`; Personal- und Demo-Datenbanken werden
  dafür nicht verändert. Die Datei speichert nur anwendungseigene lokale
  Python-Snapshots und ist kein Importformat für fremde Dateien.
- Die bestehenden unabhängigen Personalprüfungen und Auswertungsfunktionen werden
  wiederverwendet. Bestätigte Randdienste sind gegen manuelle Änderungen geschützt.
  Mindestbesetzungs- und Rollenlücken sperren die Freigabe; offener Prognosebedarf
  erfordert eine ausdrückliche Bestätigung. Jede spätere Änderung hebt die
  Freigabe auf. Eine Prototyp-Freigabe ist weiterhin keine rechtliche Freigabe.
- Gespeicherte Versionen bleiben ihrem Szenario, ihrer Woche und ihrem
  Ausgangsplan zugeordnet. Die bestehenden Schnittstellen zur Planansicht und
  Ausfall-Neuplanung sind implementiert, einschließlich Laden nach Sitzungsende.

Die fehlenden Originaldateien waren nicht wiederherstellbar; die Implementierung
wurde anhand der vorhandenen Aufrufer und der im letzten Commit dokumentierten
Funktionalität rekonstruiert. Es wurden keine bestehenden Funktionen entfernt
und keine Optimierungsalgorithmen, Personalstammdaten oder Modelle geändert.

## Prüfung

- 118 Regressionstests in `test_ui_imports_and_tables.py`, `test_ui.py`,
  `test_dual_scenarios_ui.py`, `test_optimization.py`, `test_replanning.py` und
  `test_clone_demo.py` bestanden, ohne übersprungene Tests. Darunter alle
  navigierbaren Ansichten in allen drei Szenarien und der AST-basierte Test
  sämtlicher UI-Module einschließlich verzögerter Imports und importierter Namen.
- Zehn neue Tests in `tests/test_manual_planning.py` bestanden: Bearbeitungen,
  Vorschau/Bestätigung/Protokoll, Unveränderlichkeit des Ausgangsplans,
  ungültige Dienste, Randdienstschutz, Freigabesperren, lokale Speicherung und
  erneutes Laden, Szenariogrenzen, Excel-Metadaten, echte Krankheitsreparatur
  aus einer gespeicherten Arbeitsversion, UI-Bearbeitung und Übergabe an die
  Neuplanung, Wochenabgrenzung der Kennzahlen und Zeitgutschriften im angepassten Personalbestand. Auch ein
  echtes vorbereitetes Planungsproblem mit angepasstem Personalbestand mit 173 Personen, Kandidatenraum, Reserve und
  Randwochenkontext lässt sich unverändert speichern und wieder laden.
- Der abschließende gemeinsame Import-/Arbeitsversionslauf besteht mit 16 Tests.
  Nachweise: `.cache/manual_repair_regression.xml`,
  `.cache/manual_repair_targeted.xml`, `.cache/manual_repair_final.xml`.
- Weitere 23 Integrationstests in `test_three_scenarios.py`,
  `test_c10_streamlit.py`, `test_replan_search.py`, `test_phase4_integration.py`
  und `test_git_hygiene.py` bestanden ohne übersprungene Tests (409,91 Sekunden).
  Sie prüfen die echte Planung mit angepasstem Personalbestand mit anschließender Ausfall-Neuplanung in
  Standard- und Vorschauansicht, Szenariowechsel, Suchstrategien und echte
  Einzel-/Mehrfachausfälle aus dem gespeicherten Originalplan. Die unabhängigen
  Reparaturprüfungen bestehen; vorhandene Ausgangslücken werden nicht verdeckt.
  Nachweis: `.cache/manual_repair_integration.xml`.
  Insgesamt bestehen damit 151 unterschiedliche gezielte Tests; der abschließende
  16er-Lauf enthält sechs bereits im 118er-Lauf erfasste Import-/UI-Tests.
- Streamlit wurde mit der Projekt-`.venv` auf `127.0.0.1:8503` gestartet.
  `/_stcore/health`: HTTP 200, Inhalt `ok`; `/`: HTTP 200.
  Zusätzlich wurden alle UI-Module mit `compileall` geprüft.
- Die 15 erfassten Dateien unter `data/raw`, `data/demo`, `models`, `config`
  sowie die lokale Planungsdatenbank zeigen nach den Tests keine
  SHA-256-Abweichung. Die Demo-/Modellmanifest-Prüfung besteht ebenfalls.

Kein Commit, kein Push und keine Änderung am Git-Index. Die neuen Dateien und
die bereits vorher unversionierten Hilfsdateien sind weiterhin unversioniert;
sie müssen bei einer späteren Veröffentlichung gemeinsam berücksichtigt werden.
