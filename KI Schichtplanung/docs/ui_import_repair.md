# Fehlende UI-Module wiederhergestellt

**Historischer Reparaturbericht zum unten genannten Ausgangsstand.**
Die damals fehlenden UI-Module und Planarchive sind keine Beschreibung des
heutigen Projektstands. Heute gibt es fünf Hauptbereiche und geprüfte
Schnell-Demos; siehe [Projektanleitung](../README.md). Alte Menübezeichnungen
und Dateifehler bleiben hier ausschließlich als datierte Fehlernachweise erhalten.

Ausgangsstand: `b469ff0`. `scenario_overview.py` importierte `show_table` aus
`.tables`, aber `tables.py` war weder im Arbeitsordner noch in der Git-Historie
vorhanden. Eine Suche einschließlich ignorierter Dateien fand keine umbenannte
Implementierung. Dasselbe Problem betraf weitere durch die letzten Änderungen
referenzierte Hilfsmodule.

Die gemeinsame Tabellenfunktion in `ui/tables.py` verwendet `st.dataframe`.
DataFrames, benannte Indizes, leere Tabellen und pandas-Styler werden direkt
weitergegeben; Optionen wie Höhe, Breite und Indexsichtbarkeit bleiben erhalten.
Die bestehenden Aufrufe in Prognose, Planung, Neuplanung und Szenariovergleich
können unverändert bleiben.

Die ausgelagerten Dashboard-, Personal-, Historien-, Bestell- und
Datenqualitätsansichten wurden aus dem letzten vollständigen Stand `2ce74f7`
in `ui/views.py` übernommen. Ebenso wurde die vorhandene Evaluationsansicht
als `ui/evaluation_content.py` wiederhergestellt. Sie verwendet weiterhin die
öffentliche Lauf-Auswahl aus `ui/evaluation.py`.

Für die übrigen bereits vorhandenen Aufrufe wurden die fehlenden Schnittstellen
ergänzt: Darstellung von Zahlen und Diagrammen, Stylesheet, Dienstplan- und
Änderungstabellen, Anzeige/Export eines berechneten Plans, Fortschrittsanzeige,
optionale Phasenmessung und Inhaltsprüfsummen für Cache-Revisionen. Es wurden
keine bestehenden Planungsalgorithmen, Regeln, Modelle oder Originaldaten geändert.

## Prüfungen

- Alle lokalen UI-Importe einschließlich verzögerter Imports und der jeweils
  importierten Funktionen werden automatisch geprüft.
- Die neun damals geprüften Teilansichten renderten in allen drei Personalszenarien ohne App-Fehler.
- DataFrame-/Styler-Tests prüfen Werte, benannte Indizes, Hintergrundfarben,
  unveränderte Eingaben und die Weitergabe der Tabellenoptionen.
- Die vorhandenen Tests für Parameter-/Szenariowechsel, Evaluation einschließlich
  leerer Lauf-Auswahl und Krankheits-Neuplanung mit kleinen Testproblemen bestehen.
- Der vorhandene Integrationstest für angepasste Personalprofile berechnet mit begrenztem Testbudget einen
  echten Plan, prüft Excel-Export, Regel-Audit, betroffenen Krankheitsausfall,
  Reparatur-Audit und Zustandswechsel zwischen allen drei Szenarien.
- Modell- und Demo-Prüfsummen aus `data/demo/manifest.json` stimmen unverändert.
- Streamlit wurde auf `127.0.0.1:8502` gestartet: Health-Endpunkt `ok`, HTTP 200.
  Port 8501 war bereits belegt und wurde nicht beendet.

Testnachweise liegen lokal unter `.cache/ui_import_repair_final.xml` und
`.cache/ui_tables_final.xml`. Der erste Lauf enthält noch eine zwischenzeitlich
zu strenge neue Testerwartung für die Markdown-Ausgabe einer Zahl (`42` statt
der von Streamlit verwendeten Codeformatierung). Diese Erwartung wurde korrigiert;
der Nachtest besteht mit 18/18 Tests, die übrigen 54 Fälle des Integrationslaufs
waren erfolgreich.

## Damals fehlende Schnell-Demo-Archive

Die optionalen Dateien `data/demo/reference_plans/manifest.json` und
`original173.json.gz`, `c10_173.json.gz`, `demo199.json.gz` fehlen ebenfalls im
Ausgangsstand. Es wurden keine Referenzpläne erzeugt oder erfunden. Die Auswahl
„Schnell-Demo“ erklärt die fehlenden Dateien nun ausdrücklich. Die normale
Planberechnung bleibt verfügbar. Der optionale Leser prüft bereitgestellte
Referenzpläne anhand von Manifest, Datenfingerprint und bestehenden Personalregeln;
dieser Ladepfad konnte ohne die Dateien nicht mit den tatsächlichen Referenzplänen
getestet werden.

Kein Commit und kein Push. Alle neu wiederhergestellten Hilfsdateien müssen bei
einer späteren Veröffentlichung gemeinsam mitgeführt werden.
