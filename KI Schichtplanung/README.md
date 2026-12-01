# KI-gestützte Personal- und Schichtplanung

[Zur Repository-Übersicht](../README.md)

Die lokale Streamlit-Anwendung unterstützt die Wochenplanung für vier
synthetische Restaurants. Ein Random Forest schätzt Bestellungen. Eine getrennte
Bedarfsrechnung leitet daraus benötigte Personalstunden ab. Die bestehende
globale Heuristik und CP-SAT suchen regelkonforme Schichtzuweisungen.
Filialleitungen können Ergebnisse prüfen, Pläne speichern, einzelne Dienste
anpassen und Krankheitsausfälle neu planen.

**Die Daten sind synthetisch. Die Anwendung erteilt keine betriebliche,
arbeitsrechtliche oder organisatorische Freigabe.** Alle Änderungen sind
Vorschläge, bis die zuständigen Personen und der Betrieb sie geprüft und
bestätigt haben.

## Schnellstart unter Windows

Voraussetzungen: Windows, Python **3.12 mit 64 Bit**, Schreibrechte im
Projektordner und beim ersten Start Internetzugang für die Pakete.

1. Repository vollständig klonen oder den vollständigen Projektordner laden.
2. Den Ordner `KI Schichtplanung` öffnen.
3. `Start.bat` doppelklicken.
4. Beim ersten Start die Einrichtung abwarten. Die Anwendung öffnet sich im
   Browser auf `http://127.0.0.1:8501` oder einem freien Port bis 8511.
5. Das Konsolenfenster während der Nutzung geöffnet lassen. Zum Beenden dort
   `Strg+C` drücken.

Der Starter erstellt `.venv`, installiert die exakt festgehaltenen Versionen aus
`requirements-lock.txt`, prüft notwendige Dateien, Prüfsummen, Paketabhängigkeiten,
Anwendungsimporte und die drei Personalbestände. Er importiert keine Rohdaten,
trainiert kein Modell und startet keine Wochenplanung.

### Manueller Start

Mit einer passenden Python-3.12-Umgebung im Projektordner:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m streamlit run app.py
```

Für Tests:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Die geprüfte Laufzeit ist Python 3.12, 64 Bit. Die Modelle benötigen
`scikit-learn==1.9.1`; die Lockdatei enthält alle Laufzeit- und Testabhängigkeiten.

## Die fünf Bereiche

1. **Dashboard** – Szenario, passende Planwoche, Abdeckung und Restaurants im Überblick.
2. **Daten & Personal** – Mitarbeiter, historische Dienste, Bestellzahlen und Datenqualität.
3. **Nachfrageprognose** – Bestellungen und daraus abgeleiteter Personalbedarf.
4. **Schichtplanung** – Wochenplan neu berechnen oder einen geprüften Schnell-Demo-Plan laden.
5. **Plan anpassen & Ausfälle** – gespeicherte Pläne öffnen, offene Schichten besetzen oder eine Krankmeldung neu planen.

Die Nachfrageprognose liefert **Gesamtbestellungen je Vierstundenfenster**, keine
punktgenauen Bestellraten. Ein gemeinsames Liniendiagramm verbindet diese Werte
für die vier Restaurants mit festen Farben und einer Legende unter der Grafik.
Die Linien stellen keine kontinuierlichen Bestelleingänge dar; es werden keine
zusätzlichen stündlichen oder viertelstündlichen Bestellwerte erzeugt.
Nord ist 24/7 geöffnet, Ost 06:00–02:00, Mitte 07:00–23:00 und Süd 07:00–01:00 Uhr.
Tooltips nennen das genaue Vierstundenfenster und seine geöffneten Stunden;
Tabelle/CSV nennen zusätzlich die genauen Öffnungs- und Schließanteile.
Ein positives Fenster 00:00–04:00 bei Ost betrifft ausschließlich 00:00–02:00;
bei Süd ausschließlich 00:00–01:00. Vollständig geschlossene Fenster sind null.

Der separat dargestellte Personalbedarf ist eine Kapazitätsannahme: aufgerundete
Bestellungen / (Produktivität × offene Stunden), mindestens die Mindestbesetzung
bei Öffnung. Ein gemeinsames Stufendiagramm zeigt den Bedarf konstant im offenen
Fensteranteil und null während der Schließzeit. Stufen wechseln an den bekannten
Fenster-, Öffnungs- und Schließgrenzen; es werden keine Zwischenwerte interpoliert.
Beide Diagramme beschriften die Zeitachse mit Tagen. Auch die Planungsweg-Grafik verbindet keine Besetzungswerte
über geschlossene Abschnitte hinweg.

Die Öffnungszeitenprüfung vom 01.12.2026 ergab ein **Darstellungsproblem, keinen
Berechnungsfehler** im vorhandenen Vierstundenraster: Modellmerkmale, Nullsetzung,
Teilfenster und Bedarfsraster berücksichtigen die genannten Öffnungszeiten bereits.
Es wurden weder Prognose-/Bedarfswerte noch Training, historische synthetische
Bestellungen, Referenzpläne, Personalstammdaten oder Suchverfahren verändert.
Die geprüften Referenzpläne behalten damit ihre bisherige Berechnungsgrundlage.
Gezielte Regression: `tests/test_forecast_opening_hours.py`.

Die normale automatische Planung plant alle vier Restaurants gemeinsam. Der
Filialfilter ändert die Ansicht, nicht den Optimierungsumfang.

## Restaurants und Personalszenarien

Die vier Filialen heißen **Restaurant Nord (F01)**, **Restaurant Ost (F02)**,
**Restaurant Mitte (F03)** und **Restaurant Süd (F04)**.

| Sichtbarer Name | Technische Auswahl | Tatsächliche Personalbasis |
|---|---|---|
| Originalbestand – 173 Mitarbeitende | `original173` | Ursprüngliche synthetische Profile und Verfügbarkeiten aus `data/demo/planning.sqlite`. |
| Angepasster Personalbestand – 173 Mitarbeitende | `c10_173` | Separate C10-Version derselben 173 Personen. Für die geprüfte Woche ab 23.11.2026 gelten angepasste Profile, dokumentierte Reserve-/Zeitgutschriften und ein datierter Randwochenkontext aus `data/demo/c10.sqlite` und `experiments/controlled_20261119/reusable_weeks/context_23.json`. |
| Erweiterter Personalbestand – 199 Mitarbeitende | `demo199` | 173 vorhandene und 26 synthetische Testkräfte mit dokumentierten Demo-Annahmen aus `config/demo199.json`. |

Die Szenarien unterscheiden sich in Personalbestand und dokumentierten
Verfügbarkeits-, Qualifikations-, Vertrags- und Wochenannahmen. Ein Vergleich
zwischen Szenarien ist deshalb kein isolierter Leistungsvergleich des
Optimierungsverfahrens. Die Originaldaten und Referenzpläne werden durch die
Oberfläche nicht verändert.

## Von der Nachfrage zum Dienstplan

```text
Historische synthetische Bestellmuster
  → Random Forest: Bestellungen je Restaurant und Vierstundenfenster
  → Bedarfsrechnung: Personalbedarf nach Produktivität und Öffnungszeiten
  → Dienstplanung: zulässige Dienste mit globaler Heuristik und CP-SAT
  → unabhängige Ergebnisprüfung: Abdeckung, Pflichtrollen und Personalregeln
```

Random Forest prognostiziert **Bestellungen**, keine Mitarbeitenden. Die
Personalbedarfsrechnung verwendet standardmäßig sechs Bestellungen je
Mitarbeiterstunde und eine Mindestbesetzung von zwei Personen während der
Öffnungszeiten. Die Oberfläche kann unterstützte Einstellungen für
Bedarfsmethode, Produktivität und Mindestbesetzung anbieten. Kasse, Küche,
Verfügbarkeit, Qualifikationen, Abwesenheiten, Arbeitszeitgrenzen, Pausen und
Ruhezeiten werden anschließend nach den implementierten Regeln geprüft.

Die globale Heuristik erstellt und verbessert zulässige Startpläne. CP-SAT sucht
anschließend nach besseren Kombinationen unter den hinterlegten Bedingungen.
Ein Greedy-Plan wird in unterstützten Abläufen als Vergleich oder Rückfallplan
verwendet; er ist kein Nachweis eines Optimums. Begrenzte Suchzeiten und
synthetische Daten erlauben keine Zusage wirtschaftlicher oder rechtlicher
Optimalität.

## Wochenplan und Schnell-Demos

In **Schichtplanung** das Personalszenario und die Ausführungsart wählen:

- **Neuen Plan berechnen** führt die bestehende Wochenplanung mit den gewählten
  Eingaben aus. Der Lauf kann mehrere Minuten dauern.
- **Schnell-Demo** lädt einen vorhandenen Plan und prüft Daten, Szenario,
  Nachfrage, Regeln und Planwoche erneut; es wird dabei keine neue
  Wochenoptimierung gestartet.

Für Original173 und C10-173 liegen geprüfte Referenzpläne für
23.–29.11.2026 unter `data/demo/reference_plans/`. Demo199 verwendet den
gesondert archivierten und unabhängig nachgeprüften Plan
`data/processed/saved_plans/demo199_2026-11-23.pkl`. Sein Manifest liegt daneben.
Für diesen Demo199-Ausgangsplan sind 100 % rechnerische Personalabdeckung bei
4.214 benötigten Personalstunden nachgeprüft. Das ist keine Garantie für andere
Wochen oder Änderungen.

Die Dateien der Schnell-Demos und ihre Manifeste müssen gemeinsam im Git-Stand
vorliegen. `Start.bat` prüft Modelle und Demo-Datenbanken; die Schnell-Demo-Loader
prüfen die zugehörigen Planarchive und Eingaben.

Nach dem Laden oder Erstellen zeigt die Anwendung Abdeckung, offene Stunden,
Personalkosten, Regelprüfungen, Wochenplan und Engpassübersicht. Der Excel-Export
enthält den Wochenplan und den Konfliktbericht.

## Eigene Pläne speichern und wieder öffnen

1. In **Schichtplanung** einen Plan erstellen oder eine Schnell-Demo laden.
2. Ergebnisse, offene Besetzungen und Wochenplan prüfen.
3. Unter **Name des Schichtplans** einen Namen eingeben oder den Vorschlag
   übernehmen, zum Beispiel `Schichtplan Demo199 – 23.11.2026`.
4. **Planvorschlag speichern** wählen.
5. In **Plan anpassen & Ausfälle** den Plan unter **Meine gespeicherten
   Schichtpläne** auswählen. Dieselbe Auswahl steht beim Besetzen offener
   Schichten und bei der Krankheits-Neuplanung zur Verfügung.

Gespeichert werden der vollständige Wochen- und Szenariokontext, Personal- und
Bedarfseingaben, Planergebnis, Herkunft, Änderungsverlauf und Speicherstatus.
Unterschiedlich benannte Pl?ne bleiben auch bei identischem Inhalt eigenst?ndig gespeichert. Wiederholtes Speichern mit demselben Namen und Inhalt erzeugt keinen weiteren Eintrag. Eine geänderte Fassung wird als eigene
Version aufbewahrt. Das Speichern ist **keine betriebliche Freigabe**.

Persönliche Planversionen werden lokal in
`data/processed/manual_workspaces.sqlite` gespeichert. Diese Datenbank wird
durch `.gitignore` ausgeschlossen und nicht mit GitHub synchronisiert. Ein
GitHub-Clone enthält die Projekt-Schnell-Demos, aber keine persönlichen
Planversionen eines anderen Rechners. SQLite-Arbeitsdatenbank und persönliche
Pläne sollten für einen Rechnerwechsel gesondert gesichert werden.

## Manuelle Bearbeitung und Krankheitsausfall

Die manuelle Bearbeitung zeigt zuerst offene Personalbedarfe. Für den gewählten
Engpass werden nur nach den bestehenden Regeln geeignete Mitarbeitende und
Dienste angeboten. Vor dem Übernehmen werden Auswirkungen und Personalregeln
erneut geprüft. Dienste können außerdem ersetzt oder entfernt werden.

Die Krankheits-Neuplanung übernimmt den ausgewählten Wochenplan, die betroffenen
Personen und Zeiträume. Sie vergleicht den Plan vor dem Ausfall, ohne Ersatz und
nach der Neuplanung. Neue Einsätze und geänderte Dienste werden getrennt
ausgewiesen. Neuplanungsergebnisse sind Vorschläge; eine Mitarbeiterzustimmung
oder betriebliche Freigabe wird nicht automatisch angenommen. Gespeicherte
Krankheitsvorschläge bleiben von der Liste der ausdrücklich gespeicherten
Wochenpläne getrennt.

## Dateien und Datenherkunft

- `models/demand_production.joblib` – vorhandenes Prognosemodell für den Betrieb.
- `models/demand_evaluation.joblib` – vorhandenes, getrenntes Evaluationsmodell.
- `data/demo/planning.sqlite`, `data/demo/c10.sqlite` – normalisierte synthetische
  Demo-Datenbanken.
- `data/demo/manifest.json` – SHA-256-Prüfsummen für Demo-Datenbanken und Modelle.
- `data/demo/reference_plans/` – Original173-/C10-Referenzpläne und Manifest.
- `data/processed/saved_plans/` – geprüfter Demo199-Plan und Prüfsummenmanifest.
- `config/` und `experiments/controlled_20261119/reusable_weeks/` – Regeln,
  Szenarioannahmen und datierter C10-Wochenkontext.
- `reports/` und `docs/` – historische Metriken und technische Nachweise.

Die synthetischen Demo-Datenbanken enthalten keine vollständigen Rohimport-,
Quarantäne- oder PDF-Prüfarchive. Leere Demo-Audit-Tabellen sind daher kein
Nachweis, dass der frühere Rohimport fehlerfrei war. Die Evaluation und ihre
technischen Nachweise bleiben im Projekt erhalten; sie gehören nicht zu den
fünf normalen Hauptbereichen.

## Tests und Projektprüfung

Gezielte Tests für Benutzeroberfläche, Szenarien, Planversionen, Exporte und
Krankheits-Neuplanung:

```powershell
.venv\Scripts\python.exe -m pytest tests/test_manual_planning.py tests/test_plan_source_defaults.py tests/test_presentation_cleanup.py -q
```

Vollständige Suite:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Einige Integrations- und End-to-End-Tests führen echte Solverläufe aus und können
deshalb deutlich länger dauern als reine UI- oder Speicherprüfungen. Der
Windows-Starter prüft Installation und erforderliche Dateien mit:

```powershell
.venv\Scripts\python.exe scripts\start_app.py --check
```

## Grenzen

- Die Daten und Zusatzprofile sind synthetisch; reale Nachfrage und betriebliche
  Verfügbarkeit können abweichen.
- Prognosen sind Schätzungen. Spätere Zeiträume können als Simulation
  fortgeschrieben sein.
- Eine rechnerische Vollabdeckung ist kein Nachweis, dass kurzfristige
  Änderungen organisatorisch bestätigt sind.
- Die Anwendung ersetzt keine arbeitsrechtliche Prüfung, Mitarbeiterzustimmung,
  fachliche Kontrolle oder betriebliche Freigabe.
- Weder eine wirtschaftliche noch eine globale mathematische Optimalität wird
  garantiert.
