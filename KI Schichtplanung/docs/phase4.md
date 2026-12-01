# Phase 4: Ersatz bei kurzfristiger Krankheit

**Aktualisierung 16.11.2026:** Die Standard-Suchstrategie ist jetzt `stable_v2`.
Sie nutzt ein gemeinsames Suchbudget und minimiert Änderungen bereits zusammen
mit den Ausfalllücken. `legacy_v1` erhält die bisherige Vierstufensuche als
Vergleichsvariante. [Aktuelle Strategie und Messungen](phase4_search_strategy.md).
Die nachstehend dokumentierten Mess- und Teststände vom 13.11. beziehen sich
auf die damalige, weiterhin reproduzierbare Variante.

Phase 4 verwendet einen vorhandenen Schichtplan und dieselbe Random-Forest-
Bedarfsprognose. Es werden weder neue Bestellzahlen erfunden noch Modelle neu
trainiert. Das Nachfragewachstum bleibt ausdrücklich eine synthetische Annahme.
Auch Produktivität (Standard: 6 Bestellungen pro Mitarbeiterstunde), Rollen,
Öffnungszeiten und die bestehenden Personalregeln bleiben erhalten.

## Bedienung

Mit **Start.bat** starten. In **Schichtplanung** einen Plan erstellen oder eine
Schnell-Demo laden und bei Bedarf benennen und speichern. Unter **Plan anpassen
& Ausfälle** den Bereich **Krankheitsausfall bearbeiten** öffnen.
Unter **Meine gespeicherten Schichtpläne** den aktuellen oder benannten
gespeicherten Plan auswählen. Dieser wird automatisch geladen; die zusätzliche
Auswahl **Andere Planversion öffnen** ist nur für weitere Arbeitsversionen nötig.
Ein historischer Teilplan wird nicht automatisch als Ausgangsplan verwendet.

Person(en), **Meldedatum**/**Meldezeit**, **Ausfall ab Datum**/**Ausfall ab Uhrzeit**
und **Ausfall bis Datum**/**Ausfall bis Uhrzeit** einstellen.
Zeiten liegen auf dem 15-Minuten-Raster, lokal in Europe/Berlin. Bei einem
Ausfall über Mitternacht das richtige Enddatum wählen. Ein Ausfall darf nicht
vor dem Meldezeitpunkt beginnen und muss geplante Arbeitsanteile betreffen.
Erweiterte Zusagen und Randdienste nur entsprechend tatsächlich vorhandener
Bestätigung angeben.

**Ausfall-Neuplanung starten** erstellt den Vorschlag. Die Ansicht vergleicht
den Ausgangsplan, den Ausfall ohne Ersatz und den Vorschlag. Vorhandene Lücken
bleiben von zusätzlichen Krankheitslücken getrennt. Geänderte Dienste sind
nicht automatisch neue Ersatzpersonen.

**Planvorschlag speichern** sichert den geprüften Ausfallvorschlag separat;
er wird dadurch nicht zum Ausgangsplan und erscheint nicht als zusätzlicher
benannter Wochenplan. **Technische Nachweise und Exporte öffnen** bietet
JSON-/CSV-Downloads und **Vollständigen Prüfbericht lokal speichern**.
Die [vollständige Anleitung](../README.md#manuelle-bearbeitung-und-krankheitsausfall)
beschreibt die heutige Bedienung.

## Historische technische Nachweise

Die nachfolgenden Standardszenarien und Messungen betreffen den dokumentierten
Entwicklungsstand. Sie sind keine automatisch gewählten UI-Ausgangspläne.

## Zwei reproduzierbare Standardszenarien

```powershell
.\.venv\Scripts\python.exe scripts/run_phase4.py
```

Der Befehl erzeugt einen neuen Ordner `reports/phase4/run_<UTC-Zeitstempel>/`.
Optional kann ein eigener neuer Ordner angegeben werden:

```powershell
.\.venv\Scripts\python.exe scripts/run_phase4.py --output reports/phase4/mein_neuer_versuch
```

Beide Standardszenarien beginnen mit exakt demselben gespeicherten CP-SAT-Plan:

1. Eine Person aus F04 fällt vom Mittwoch, 18.11.2026, 12 Uhr, bis Donnerstag,
   19.11.2026, 12 Uhr, aus. Meldung ist Mittwoch um 10 Uhr.
2. Drei Personen aus F04 fallen gleichzeitig im selben Zeitraum aus.

Die Personen werden nachvollziehbar nach aufsteigender ID unter den im Zeitraum
tatsächlich eingesetzten F04-Personen ausgewählt. Es wird kein besonders leicht
lösbarer Fall gesucht. Zusätzlich ist jeweils ein anderer zukünftiger Dienst
ausdrücklich zugesagt. Begonnene Dienste sind unabhängig davon geschützt.

Im Originalexport fehlt ein gespeicherter Bekanntgabezeitpunkt. Der Loader
rekonstruiert dafür den bereits für Phase 3.2 dokumentierten 11.11.2026, 12 Uhr,
Europe/Berlin. Diese Annahme steht in jedem Bericht und betrifft insbesondere
die Ankündigungsfrist bereits bestehender Abrufdienste. Neue Ersatzdienste
müssen die Frist ab dem späteren Ausfall-Meldezeitpunkt erfüllen. Ohne einen
belegten Bekanntgabezeitpunkt ist das keine reale Einsatzfreigabe.

Der historische Export enthält Zeichenfehler in zwei Quellenbeschreibungen.
Der Loader vergleicht sämtliche operativen Profilwerte mit der unveränderten
Konfiguration; reine Quellenbeschreibungstexte sind von diesem Vergleich
ausgenommen. Weder Export noch Regeldatei werden reparierend überschrieben.

## Wie ein Ausfall gezählt wird

Ein Dienst von 08–12 Uhr und Krankheit von 09–11 Uhr bleibt als ursprüngliche
Zusage dokumentiert. Zur Besetzung zählt die Person nur von 08–09 und 11–12 Uhr.
Im JSON stehen die tatsächlichen gesunden Arbeitsintervalle ausdrücklich als
`effective_work_intervals`. Die Anwesenheit während der Krankheit ist damit 0.
Die Darstellung erteilt keinen Arbeitsauftrag für die Krankheitszeit.

Das vermeidet rückwirkende Änderungen und erhält gesunde Teile eines Dienstes.
Die vollständige alte Dienstzeit bleibt für Obergrenzen, Pausen-/Ruheabstände
und vertragliche Reservierungen konservativ gebunden. Krankheit erzeugt keine
zusätzlichen freien Stunden für weitere Dienste. Vollständig ausgefallene
Dienste haben keine effektive Arbeitszeit und werden auch nicht als Besetzung
gezählt. Fest zugesagte Dienste bleiben geschützt, eine Krankheit nimmt ihnen
aber ausdrücklich ihre betroffene Bedarfsdeckung.

Für Ersatz werden nur vorhandene Schichtvorlagen verwendet. Die Auswahl wird
am Meldezeitpunkt neu gegen Krankheit, Verfügbarkeit und die übrigen Regeln
geprüft. Personen sind nach Ende ihrer Krankheit wieder verfügbar, soweit ihre
anderen Regeln dies zulassen. Es gibt keine pauschale Wochensperre.

## Die beiden Methoden

Die einfache Methode `greedy_repair` behält alle bestehenden Dienste und fügt
zulässige Ersatzdienste hinzu. Sie wählt zunächst den größten Deckungsbeitrag,
dann die geringeren nominalen Kosten und eine stabile ID-Reihenfolge. Sie tauscht
keine vorhandenen Dienste um und macht kein Backtracking. Ein Scheitern dieser
Methode beweist keine Unlösbarkeit.
Sie stoppt, sobald die vorher vorhandene Deckung wiederhergestellt ist; zusätzliche
Dienste allein zum Füllen historischer Lücken werden nicht erzwungen.

`cp_sat_repair` verwendet dieselben Personal- und Bedarfsdaten. Die Suche ist
lexikografisch, also in getrennten Prioritätsstufen:

1. Zusätzliche Ausfalllücken gegenüber dem Original minimieren, einschließlich
   Mindestbesetzung und exklusiver Pflichtrollen.
2. Möglichst wenige bestehende Zuweisungen ändern.
3. Bei gleicher Wiederherstellung und Änderungszahl die gesamten verbleibenden
   Lücken minimieren. Ursprungslücken bleiben separat sichtbar.
4. Die vorhandenen weichen Ziele zu Kosten, Vertragsabweichung, Mehrstunden,
   Fairness, Präferenzen und Standortwechseln verbessern.

Gegenüber dem Zustand unmittelbar nach der Krankheit darf keine Viertelstunde
und keine Pflichtrolle schlechter werden. Lücken können daher nicht einfach
auf andere Tageszeiten verschoben werden. Der unabhängig geprüfte Greedy-Plan
ist der Start- und Rückfallplan. Eine schlechtere gefundene Lösung wird verworfen.
`UNKNOWN` wird gespeichert und niemals als Optimalitätsnachweis ausgegeben.

CP-SAT verwendet unverändert Seed 42 und einen Worker. Die vorhandenen
30 Sekunden Suchbudget werden für Phase 4 auf 45/25/20/10 Prozent für die vier
Stufen verteilt; die Profil-Datei wird dafür nicht geändert. Vorbereitung,
Modellaufbau und Nachprüfung kommen hinzu. Die Suche umfasst neue Vorlagen,
die einen Ausfallzeitraum schneiden, sowie veränderbare Originalzuweisungen.
Die Deckung anderer Filialen bleibt fest. Das ist eine lokale Reparatur,
kein Beweis optimaler Planung mit beliebigen zusätzlichen Schichtmustern.

## Verbindliche Regeln und Wochengrenzen

Qualifikation, aktive Verträge, explizite Verfügbarkeit, genehmigte Abwesenheit,
Jugendschutz, Nacht-/Wochenendzustimmung, bestätigte Mobilität, Abrufbedingungen,
Pausen, tägliche und wöchentliche Grenzen, die bisherigen 24 Stunden zwischen
Dienststarts und Ersatzruhe werden weiter geprüft. Es gibt keine fachliche
Lockerung für Krankheitsfälle. Verbindliche Vertragsuntergrenzen bleiben auch
im strengen Modus zwingend.

Arbeitsminuten eines Sonntagnacht-Dienstes werden an Montag 00 Uhr zwischen den
Kalenderwochen aufgeteilt. Bekannte Vor- und Folgedienste verbrauchen ihr Budget
und begrenzen Ruhezeiten, Tages-/Wochenstunden, Arbeitstage und Ersatzruhe.
Die ausgegebenen Ersatzdienste werden unabhängig vom CP-Modell erneut geprüft.
Ein Konflikt zwischen unveränderlichen Original-/Randdiensten stoppt die
Neuplanung mit einer verständlichen Fehlermeldung; es wird kein unzulässiger
Plan erzwungen.

Für die reale November-Planwoche sind vollständige bestätigte Vor-/Folgewochen
nicht vorhanden. Die Simulation weist das ausdrücklich aus. Die technischen
Grenzprüfungen funktionieren für übergebene Dienste, wie adversariale Tests
belegen; unbekannte Arbeit kann das Programm nicht zuverlässig prüfen.
`legally_released` bleibt deshalb und wegen der bisherigen Freigabevorbehalte
immer `false`, auch bei vollständiger Bedarfsdeckung.

## Kennzahlen und Dateien

`original_uncovered_hours` ist die bereits vorhandene Lücke. Sie bleibt als
historischer Vergleichswert erhalten. `outage_uncovered_hours` zeigt die Lücke
ohne Ersatz, `uncovered_staff_hours` die endgültige Lücke und
`additional_gap_hours` die gegenüber dem Original zusätzlich offene Deckung.
`original_gap_improvement_hours` zeigt unabhängig davon die Verbesserung bereits
vorhandener Lücken. Es gilt: neue Gesamtlücke = ursprüngliche Gesamtlücke +
zusätzliche Lücken − verbesserte Ursprungslücken. Ein insgesamt besserer Plan
kann also trotzdem noch neue Lücken an einzelnen Ausfallzeiten haben.
`restored_hours` zeigt die gesamte Deckungszunahme gegenüber dem unmittelbaren
Ausfallzustand, einschließlich Verbesserungen alter Lücken. Nur der speziell
zurückgewonnene Ausfallanteil ist `outage_added_gap_hours - additional_gap_hours`.
Mindest- und Rollenlücken werden gesondert berichtet, ohne sie als unabhängige
zusätzliche Personalstunden zusammenzurechnen.

`changed_assignments` zählt hinzugefügte plus entfernte Zuweisungen. Ein Wechsel
von Person oder Rolle kann daher zwei Zuweisungsänderungen darstellen.
`absence_affected_duties` zählt separat die krankheitsbetroffenen Originaldienste.
`changed_duties_including_absence` ist die Summe beider Arten von Änderungen.

Kosten sind nominale Planlohnkosten der vollständigen zugesagten Dienste
einschließlich Krankheitsanteilen und neuer Ersatzdienste. Das ist keine
Berechnung realer Entgeltfortzahlung, Zuschläge oder Arbeitgeberkosten.
`effective_staff_hours` zieht nur die kranken Arbeitsanteile ab;
`covered_staff_hours` ist auf die tatsächlich erforderliche Besetzung begrenzt.

Ein Lauf enthält `original_plan.json`, je Methode `result.json`, `plan.csv`,
`coverage.csv`, `changes.json`, einen Methodenvergleich, einen deutschen Bericht,
Umgebungsdaten, Eingangshashes und einen Unverändert-Nachweis. Historische
Ergebnisse bleiben erhalten. Neue Ausgabeordner dürfen noch nicht existieren.

Neue Dateien im Code:

| Datei | Zweck |
|---|---|
| `optimization/replanning.py` | Ausfallsperren, Schutz, Greedy und CP-SAT-Reparatur |
| `optimization/replan_audit.py` | Unabhängige Regeln, Wochenabrechnung und Deckungsvergleich |
| `optimization/replan_service.py` | Bestehenden Plan prüfen und neue Berichte speichern |
| `ui/replanning.py` | Streamlit-Seite mit Einzel-/Mehrfachausfall |
| `scripts/run_phase4.py` | Zwei reproduzierbare Szenarien ausführen |
| `tests/test_replanning.py` | Isolierte, adversariale und UI-Prüfungen |

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_replanning.py
.\.venv\Scripts\python.exe scripts/diagnose_solver.py --output data/processed/phase4_checks --label full_1 --kind full
```

Für weitere vollständige Läufe einen neuen Namen wählen. Der bestehende
Diagnose-Runner verhindert auf Windows vorübergehend automatischen Standby.
Die Tests schwächen keine bisherigen Assertions ab. Ein eigener Prüffall
zeigt einen Greedy-Fehlgriff, den CP-SAT mit korrektem Ersatz behebt. Weitere
Fälle manipulieren Ausgaben, simulieren ein Zeitlimit ohne Lösung und prüfen
Wochenübergänge, geschützte Dienste, teilweise Krankheit und die Oberfläche.

Ein zusätzlicher Gegenfall sichert die Prioritäten: Bei bereits vorhandener
Unterbesetzung genügt eine neue Zuweisung, um alle krankheitsbedingt verlorenen
Stunden wiederherzustellen. Eine zweite Zuweisung würde nur alte Lücken füllen.
Die erste Entwicklungsfassung wählte bei beiden Methoden unnötig zwei Dienste.
Der neue Test reproduzierte diesen Fehler vor der Korrektur. Die Umsetzung
minimiert jetzt Änderungen direkt nach der Ausfallwiederherstellung; der Test
verlangt unverändert genau einen Ersatzdienst. Die unveränderten alten Profile
und sämtliche vor Phase 4 vorhandenen Tests sind davon unberührt.

## Gemessene Szenarien der abschließenden Fassung

Der gespeicherte Ausgangsplan hat 4.198 Bedarfsstunden, davon 2.934,5 gedeckt,
1.263,5 offen, sowie nominale Plankosten von 51.277,35 EUR. Derselbe Plan ist
Ausgangspunkt beider Szenarien. Aktuelle Ergebnisse:
`reports/phase4/validated_20261113/`.

| Ausfall | Methode | Neu gedeckt h | Gesamtlücke h | Zusätzliche Lücke h | Zuweisungsänderungen | Plankosten EUR | Verfahrenszeit s |
|---|---|---:|---:|---:|---:|---:|---:|
| Eine Person | Einfacher Ersatz | 2.933,0 | 1.265,0 | 1,5 | 1 | 51.325,35 | 4,90 |
| Eine Person | CP-SAT | 2.934,5 | 1.263,5 | 1,0 | 2 | 51.245,35 | 35,17 |
| Drei Personen | Einfacher Ersatz | 2.925,5 | 1.272,5 | 9,0 | 2 | 51.371,10 | 6,00 |
| Drei Personen | CP-SAT | 2.928,5 | 1.269,5 | 6,0 | 5 | 51.290,22 | 42,66 |

Beim Einzelausfall ist M0136 betroffen, beim Mehrfachausfall M0136, M0138 und
M0139. Krankheitsbedingt entfallen 6,5 beziehungsweise 20,5 geplante
Personalstunden; wegen vorhandener Überbesetzung entstehen daraus zunächst
3,0 beziehungsweise 11,0 zusätzliche ungedeckte Bedarfsstunden.
CP-SAT stellt davon 2,0 beziehungsweise 5,0 Stunden wieder her. Zusätzlich
verbessert der Einzelplan eine Stunde alter Lücken. Daher bedeutet seine
unveränderte Gesamtlücke von 1.263,5 Stunden ausdrücklich **keine vollständige
Wiederherstellung**: Eine neue Stunde bleibt an anderen Zeitpunkten offen.

Krankheit betrifft einen beziehungsweise vier Originaldienste. Einschließlich
dieser zwingenden Auswirkungen und der eigentlichen Zuweisungsänderungen
meldet CP-SAT drei beziehungsweise neun Änderungen. Die nominalen Kosten ändern
sich gegenüber dem Original um −32,00 beziehungsweise +12,87 EUR. Die
ursprünglichen 149 Stunden Mindestbesetzungslücke bleiben bestehen; beim
Mehrfachausfall kommt eine halbe Stunde exklusiver Pflichtrollenlücke hinzu.

Alle vier Ausgaben sind korrekt als `PARTIAL_NOT_RELEASABLE` gekennzeichnet.
CP-SAT meldet gefundene zulässige Zwischenstände (`FEASIBLE`); globale Optimalität
und die Unvermeidbarkeit der Restlücken sind bei diesen Zeitlimits nicht bewiesen.
Die unabhängigen Prüfungen und das erneute Einlesen der tatsächlich gespeicherten
JSON-Dateien fanden keine Fehler im bekannten Kontext.

Die Verfahrenszeiten enthalten die jeweilige unabhängige Nachprüfung. Die
gemeinsame Rekonstruktion der RF-Datenbasis sowie rund 0,7 Sekunden
Szenariovorbereitung sind separat. CP-SAT verwendet den vorher berechneten
einfachen Ersatzplan als Startplan; dessen etwa 5–6 Sekunden kommen für einen
eigenständigen CP-SAT-Gesamtablauf hinzu. Zeitbegrenzte Suchen können bei anderer
Rechnerlast andere ebenso zulässige Zwischenstände finden.

## Abschließender Teststand

**254 Tests bestanden, 0 fehlgeschlagen, 0 Ausführungsfehler, 0 übersprungen.**
Der vollständige Lauf dauerte laut JUnit-XML 514,682 Sekunden, rund 8 Minuten
35 Sekunden. Enthalten sind alle 221 vorher vorhandenen Tests, 31 neue isolierte
und Oberflächentests sowie zwei Integrationstests mit aktuellen Daten.
Der zuvor sporadische F04-Test besteht; alle vier primären Phase-3.3-Stufen
melden `OPTIMAL` und Zielwert 0.

Der abschließende Gesamtlauf lief in einem frischen Prozess mit Python-Hash-Seed 0,
einem BLAS-Thread, CP-SAT-Seed 42 und einem Solver-Worker. Kein Watchdog-Abbruch,
keine auffällige Messlücke; der größte Messabstand betrug 2,109 Sekunden.
Der temporäre Schutz vor automatischem Standby wurde wieder freigegeben.
Szenarioberichte und vollständige Tests verwendeten dieselben Python-Quelldateien.

Der frühere Entwicklungs-Gesamtlauf mit 252 bestandenen Tests bleibt erhalten;
er enthielt den zusätzlichen Gegenfall zur Änderungspriorität noch nicht.
Die beiden Gegenfallprüfungen schlugen vor der Umsetzung nachweislich fehl
und bestehen danach mit unverändertem Erwartungswert. Keine vorher vorhandene
Testdatei wurde geändert.

Alle 203 vor Phase 4 gesicherten Dateien sind per SHA-256 unverändert:
Rohdaten einschließlich Personal und historischer Pläne, Datenbank, Modelle,
Regelprofile und frühere Berichte. Die bisherigen neun vorgemerkten
Git-Index-Entfernungen blieben unverändert; die betreffenden Dateien liegen
weiter auf der Festplatte. Es wurde kein Commit erstellt.

[Abschließender Testbericht](../reports/phase4/validated_20261113/test_results.md)
und [Phase-4-Berichtsindex](../reports/phase4/README.md) ordnen die Nachweise ein.
Vollständige lokale Logs, XML, Prozessmonitor und Eingangshashes liegen unter
`data/processed/phase4_work_20261113T200429Z/`; eine zusätzliche Sicherung unter
`data/backups/phase4_work_20261113T200429Z/final_evidence/`.
