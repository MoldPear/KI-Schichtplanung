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

1. Python **3.12 für Windows mit 64 Bit** von [python.org](https://www.python.org/downloads/windows/)
   installieren. Die Installation für das eigene Benutzerkonto genügt; den
   Python-Launcher mit installieren. Prüfen lässt sich die Version mit
   `py -3.12 --version`.
2. Repository vollständig klonen oder den vollständigen Projektordner laden.
   Eine ZIP-Datei vollständig entpacken. Eine `.venv` von einem anderen Rechner
   nicht übernehmen; die lokale Umgebung wird neu angelegt.
3. Den Ordner `KI Schichtplanung` öffnen.
4. `Start.bat` doppelklicken.
5. Beim ersten Start die Einrichtung abwarten. Die Anwendung öffnet sich im
   Browser auf `http://127.0.0.1:8501` oder einem freien Port bis 8511.
6. Das Konsolenfenster während der Nutzung geöffnet lassen. Zum Beenden dort
   `Strg+C` drücken.

Der Starter erstellt `.venv`, installiert die exakt festgehaltenen Versionen aus
`requirements-lock.txt`, prüft notwendige Dateien, Prüfsummen, Paketabhängigkeiten,
Anwendungsimporte und die drei Personalbestände. Er importiert keine Rohdaten,
trainiert kein Modell und startet keine Wochenplanung.

Auf einem neuen Rechner sind keine eigenen Rohimporte oder Trainingsläufe nötig.
Modelle, Demo-Datenbanken, Planarchive und ihre Manifeste müssen als
zusammengehöriger Projektstand vorhanden sein. Fehlen Dateien, den vollständigen
Stand beziehen, statt einzelne Modelle oder Referenzpläne zu ersetzen.

Bei einem Startfehler die Meldung im Konsolenfenster lesen. Bei Paketfehlern
Internetzugang beziehungsweise Firmenproxy prüfen und erneut starten. Meldet der
Starter eine inkompatible oder beschädigte `.venv`, diese umbenennen und
`Start.bat` erneut ausführen. Er löscht die Umgebung nicht automatisch. Ohne
gefundenes Python kann `KI_PLAN_PYTHON` auf die vollständige `python.exe`-Datei
einer Python-3.12-Installation mit 64 Bit gesetzt werden. Für eine reine
Startprüfung ohne Browser und Server in der Eingabeaufforderung `Start.bat --check`
ausführen; bei belegten Standardports beispielsweise `Start.bat --port 8512`.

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

| Bezeichnung in dieser Anleitung | Tatsächliche Personalbasis |
|---|---|
| Ursprünglicher Personalbestand (173 Mitarbeitende) | Ursprüngliche synthetische Profile und Verfügbarkeiten. |
| Angepasster Personalbestand (173 Mitarbeitende) | Dieselben 173 Personen mit angepassten Profilen, dokumentierter Reserve und Zeitgutschriften. An den geprüften Wochenkontext für 23.–29.11.2026 gebunden. |
| Erweiterter Personalbestand (199 Mitarbeitende) | 173 vorhandene und 26 zusätzliche synthetische Testkräfte sowie weitere dokumentierte Demo-Annahmen. |

Die Szenarien unterscheiden sich in Personalbestand und dokumentierten
Verfügbarkeits-, Qualifikations-, Vertrags- und Wochenannahmen. Ein Vergleich
zwischen Szenarien ist deshalb kein isolierter Leistungsvergleich des
Optimierungsverfahrens. Die Originaldaten und Referenzpläne werden durch die
Oberfläche nicht verändert.

### Technische Zuordnung

Die technischen Kennungen bleiben unverändert: **Original173** (`original173`)
bezeichnet den **Ursprünglichen Personalbestand (173 Mitarbeitende)**,
**C10-173**, teils kurz **C10** (`c10_173`), den **Angepassten Personalbestand
(173 Mitarbeitende)** und **Demo199** (`demo199`) den **Erweiterten Personalbestand
(199 Mitarbeitende)**. Sie werden noch in Dateinamen, Tests, Exportnamen,
Startmeldungen, voreingestellten Plannamen und gespeicherten Planlisten verwendet.
Die Szenarioauswahl zeigt derzeit noch „Originalbestand – 173 Mitarbeitende“
beziehungsweise die angepasste und erweiterte Variante mit Gedankenstrich statt
Klammern. Diese reine Dokumentationsänderung benennt die Oberfläche nicht um.
In älteren technischen Versuchsberichten können solche Kürzel außerdem konkrete
datierte Experimentstände bezeichnen; deren Ergebnisse gelten nur für die dort
genannten Eingaben, nicht automatisch für den aktuellen Plan.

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

In **Schichtplanung** unter **Planungsszenario** den Personalbestand und unter
**Ausführung** die gewünschte Art wählen. In diesem Bereich steht die
Szenarioauswahl im Hauptbereich. Auf anderen Seiten steht sie in der Seitenleiste;
die **Nachfrageprognose** übernimmt den zuletzt gewählten Bestand ohne eigene
Szenarioauswahl.

- **Neuen Plan berechnen** führt die bestehende Wochenplanung mit den gewählten
  Eingaben aus. Wochenbeginn wählen und **Wochenplan erstellen** drücken. Beim
  Angepassten Personalbestand (173 Mitarbeitende) ist die Woche
  23.–29.11.2026 festgelegt. Weitere unterstützte Parameter stehen unter
  **Einstellungen**. Der Lauf kann mehrere Minuten dauern; währenddessen sind
  Navigation und Eingaben gesperrt. Den Tab nicht neu laden oder schließen.
- **Schnell-Demo** lädt einen vorhandenen Plan und prüft Daten, Szenario,
  Nachfrage, Regeln und Planwoche erneut; es wird dabei keine neue
  Wochenoptimierung gestartet. Anschließend **Schnell-Demo laden** drücken.

Für den Ursprünglichen Personalbestand (173 Mitarbeitende) und den Angepassten
Personalbestand (173 Mitarbeitende) liegen geprüfte Referenzpläne für
23.–29.11.2026 unter `data/demo/reference_plans/`. Der Erweiterte Personalbestand
(199 Mitarbeitende) verwendet den
gesondert archivierten und unabhängig nachgeprüften Plan
`data/processed/saved_plans/demo199_2026-11-23.pkl`. Sein Manifest liegt daneben.
Für diesen Ausgangsplan sind 100 % rechnerische Personalabdeckung bei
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
   ersetzen, zum Beispiel `Erweiterter Personalbestand (199 Mitarbeitende) – 23.11.2026`.
4. **Planvorschlag speichern** wählen.
5. In **Plan anpassen & Ausfälle** den Plan unter **Meine gespeicherten
   Schichtpläne** auswählen. Dieselbe Auswahl steht beim Besetzen offener
   Schichten und bei der Krankheits-Neuplanung zur Verfügung.
6. Nach einem Neustart zuerst denselben Personalbestand auswählen, dann
   **Plan anpassen & Ausfälle** öffnen und den gespeicherten Namen wählen.
   **Aktueller Wochenplan** bezeichnet den aktuellen Sitzungsplan; zum
   Wiederöffnen einer gespeicherten Fassung deren Namen auswählen. Eine erneute
   Wochenberechnung ist dafür nicht nötig. Bei geänderten Eingaben kann die
   Anwendung einen veralteten Plan ablehnen; dann den passenden Projektstand
   verwenden oder einen neuen Plan erstellen.

Gespeichert werden der vollständige Wochen- und Szenariokontext, Personal- und
Bedarfseingaben, Planergebnis, Herkunft, Änderungsverlauf und Speicherstatus.
Wer in **Schichtplanung** denselben Ausgangsplan unter verschiedenen Namen
speichert, erhält eigenständige Einträge. Wiederholtes Speichern mit demselben
Namen und Inhalt erzeugt keinen weiteren Eintrag. Beim Bearbeiten einer bereits
gespeicherten Fassung kann eine reine Umbenennung dagegen den vorhandenen Eintrag
aktualisieren. Eine inhaltlich geänderte Fassung wird als eigene Version
aufbewahrt. Das Speichern ist **keine betriebliche Freigabe**.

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

Unter **Plan anpassen & Ausfälle** zwischen **Offene Schicht besetzen** und
**Krankheitsausfall bearbeiten** wählen. Änderungen an einer manuellen
Arbeitsversion anschließend mit **Name des Schichtplans** und
**Planvorschlag speichern** dauerhaft sichern.

Die Krankheits-Neuplanung übernimmt den ausgewählten Wochenplan, die betroffenen
Personen und Zeiträume. Sie vergleicht den Plan vor dem Ausfall, ohne Ersatz und
nach der Neuplanung. Neue Einsätze und geänderte Dienste werden getrennt
ausgewiesen. Neuplanungsergebnisse sind Vorschläge; eine Mitarbeiterzustimmung
oder betriebliche Freigabe wird nicht automatisch angenommen. Gespeicherte
Krankheitsvorschläge bleiben von der Liste der ausdrücklich gespeicherten
Wochenpläne getrennt.

Für einen Krankheitsausfall:

1. Denselben Personalbestand und unter **Meine gespeicherten Schichtpläne** den
   gewünschten Ausgangsplan auswählen. Der aktuelle oder ausgewählte gespeicherte
   Plan wird automatisch geladen. **Andere Planversion öffnen** ist nur für
   weitere Arbeitsversionen nötig; dort kann **Ausgangsplan laden** erscheinen.
2. **Ein Personalausfall** oder **Mehrere gleichzeitige Ausfälle** wählen und
   die betroffenen Personen auswählen.
3. **Meldedatum** und **Meldezeit**, **Ausfall ab Datum** und **Ausfall ab Uhrzeit**
   sowie **Ausfall bis Datum** und **Ausfall bis Uhrzeit** kontrollieren.
   Bei einem Ausfall über Mitternacht das Enddatum
   auf den Folgetag setzen. Es muss tatsächlich ein geplanter Arbeitsanteil
   betroffen sein; Pausen zählen nicht als ausfallende Arbeitszeit.
4. **Ausfall-Neuplanung starten** drücken und den Vergleich vor Ausfall,
   ohne Ersatz und nach Neuplanung prüfen. Bereits zuvor offene Bedarfe werden
   von zusätzlichen Krankheitslücken unterschieden.
5. Die vorgeschlagenen Dienste einschließlich Rollen und Pausen prüfen.
   Ein Vorschlag kann bestehende Dienste ändern, ohne eine neue Person
   einzuplanen. Vollständige Abdeckung ist nicht für jeden Ausfall garantiert.

Ein Vorschlag wird nicht automatisch zum neuen Ausgangsplan oder betrieblich
freigegeben. **Planvorschlag speichern** sichert ein geprüftes
Neuplanungsergebnis getrennt von **Meine gespeicherten Schichtpläne**. Frühere
Krankheitsvorschläge werden dort nicht als zusätzliche Wochenpläne angeboten.
Im Ergebnisbereich öffnet **Technische Nachweise und Exporte öffnen** die
Nachweisansicht mit JSON-/CSV-Downloads und gegebenenfalls **Gespeicherten
Vorschlag einsehen**. Das Einsehen übernimmt den Vorschlag nicht als Ausgangsplan.

## Dateien und Datenherkunft

- `models/demand_production.joblib` – vorhandenes Prognosemodell für den Betrieb.
- `models/demand_evaluation.joblib` – vorhandenes, getrenntes Evaluationsmodell.
- `data/demo/planning.sqlite`, `data/demo/c10.sqlite` – normalisierte synthetische
  Demo-Datenbanken.
- `data/demo/manifest.json` – SHA-256-Prüfsummen für Demo-Datenbanken und Modelle.
- `data/demo/reference_plans/` – Referenzpläne der beiden Personalbestände mit 173 Mitarbeitenden und Manifest.
- `data/processed/saved_plans/` – geprüfter Plan für den Erweiterten Personalbestand (199 Mitarbeitende) und Prüfsummenmanifest.
- `config/` und `experiments/controlled_20261119/reusable_weeks/` – Regeln,
  Szenarioannahmen und datierter Wochenkontext des Angepassten Personalbestands (173 Mitarbeitende).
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
