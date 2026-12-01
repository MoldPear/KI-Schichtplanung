# Drei Planungsszenarien in Streamlit

Für die aktuelle Bedienung gilt die [Projektanleitung](../README.md).
Die drei Bestände heißen **Ursprünglicher Personalbestand (173 Mitarbeitende)**,
**Angepasster Personalbestand (173 Mitarbeitende)** und **Erweiterter
Personalbestand (199 Mitarbeitende)**. Ältere Kürzel sind einmal in der
[technischen Zuordnung](../README.md#technische-zuordnung) erklärt.
Die Auswahl steht in der Schichtplanung im Hauptbereich, sonst in der Seitenleiste;
die Nachfrageprognose übernimmt den zuletzt gewählten Bestand.

Die dokumentierten historischen Referenzmessungen für 23.–29.11.2026 betragen
79,91 %, 90,56 % und 100 %. Sie werden nicht automatisch als aktuelle
Dashboard-Kennzahlen angezeigt. Aktuelle Plankennzahlen stammen entweder aus einer
Neuberechnung oder aus einer beim Laden erneut geprüften Schnell-Demo.
Unterschiedliche Personalannahmen verhindern einen isolierten Methodenvergleich.

## Technische Einordnung

Das zusätzliche Szenario mit angepasstem Personalbestand verwendet die vorhandene versionierte
Personalbasis `integration_20261121/run_final_30s/c10_test.sqlite` und den geprüften
Kontext `reusable_weeks/context_23.json`. Dieser enthält die 12 Reservebuchungen
(57 h), 110,25 h Gutschriften und 607 bekannte Vorwochenbuchungen. Die Woche
23.–29.11.2026, Random Forest, Produktivität 6, Mindestbesetzung 2 und weiche
Vertragsuntergrenzen sind festgelegt; es werden keine Annahmen auf neue Wochen
übertragen. Die Oberfläche zeigt den simulierten Planungszeitpunkt explizit an.
Der Button **Wochenplan erstellen** berechnet über den bestehenden Planungsdienst einen neuen Plan;
ein Ergebnisplan wird nicht als Startlösung eingelesen. Vorwochenbuchungen sind
ausschließlich Randbedingungen. Die Krankheits-Neuplanung verwendet den ausgewählten aktuellen oder ausdrücklich
gespeicherten Wochenplan. Ein historischer Teilplan wird nicht automatisch gewählt.

Für einen frischen Clone liefert `data/demo/c10.sqlite` eine bereinigte Kopie
derselben vorhandenen Version angepasster Personalprofile. Ohne lokale Importdatenbank verwendet
der Ursprüngliche Personalbestand (173 Mitarbeitende) `data/demo/planning.sqlite`;
der Erweiterte Personalbestand (199 Mitarbeitende) liest seine zusätzliche
Personalvorlage weiterhin aus `config/demo199.json`. Die vorhandenen trainierten
Modelle und ausgewählte Ansichtsberichte gehören zum vorbereiteten Git-Stand.
Installation und Start stehen in der [README](../README.md#schnellstart-unter-windows).

Der Ursprüngliche Personalbestand (173 Mitarbeitende) und der Erweiterte
Personalbestand (199 Mitarbeitende) behalten ihre freie Wochenwahl. Grundplan,
Neuplanung und Parameter werden für alle drei Modi getrennt verwaltet.
Personalansichten zeigen jeweils die ausgewählte Personalversion; historische
Pläne, Nachfrage, Evaluation und Datenqualität bleiben gemeinsame Originalquellen.
Die frühere frei konfigurierbare Personalvorschau ist keine Auswahl in den fünf
normalen Hauptbereichen; der technische Altpfad ist keine aktuelle Bedienanleitung. Am Optimierungsverfahren
und an Original- oder geprüften Eingabedateien wurde nichts verändert.

Die damalige Integration wurde mit einem echten Streamlit-AppTest geprüft: frische
Planung mit angepasstem Personalbestand (0 s iterativer Neuaufbau, 2 s CP-Budget zur Ressourcenbegrenzung),
Excel-Export, tatsächlicher Ausfall, Reparatur (1 s je Phase) und Hin-/Rückwechsel
über alle drei Modi. Dieser Funktionstest ist keine erneute Bestätigung des
historischen 90,56-%-Werts mit dessen vollem Suchbudget. Die referenzierten
Prüfergebnisse bleiben separat gekennzeichnet.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_three_scenarios.py tests/test_dual_scenarios_ui.py tests/test_scenario_inputs.py tests/test_replanning.py -q
```

Historische Integrationsprüfung: **121 betroffene Tests bestanden**, davon 92 Szenario-,
Eingabe-, UI- und Neuplanungsprüfungen einschließlich des neuen echten
Durchlaufs mit angepasstem Personalbestand sowie 29 Kompatibilitätsprüfungen für bisherige Seiten,
Originalplanung, Prognose und frühere Personalvorschau. Sequenziell mit vier logischen
CPU-Kernen und je einem Thread für numerische Bibliotheken ausgeführt.
Nachweise: `reports/three_scenarios_ui.xml` und
`reports/three_scenarios_compatibility.xml`. Die 9.243 geschützten Originaldaten-,
Modell- und Konfigurationsdateien sind unverändert. Keine erneuten vollständigen
173er-/199er-Langläufe, keine Algorithmusänderung, kein Commit oder Push.

Start im Projektordner:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Bedienung

1. In **Schichtplanung** den Personalbestand unter **Planungsszenario** wählen.
2. Unter **Ausführung** entweder **Neuen Plan berechnen** und anschließend
   **Wochenplan erstellen** wählen oder **Schnell-Demo** und **Schnell-Demo laden**.
3. Unter **Name des Schichtplans** einen verständlichen Namen eingeben und
   **Planvorschlag speichern** wählen. Der [Speicherablauf](../README.md#eigene-pläne-speichern-und-wieder-öffnen)
   beschreibt Wiederöffnen, lokale Speicherung und Versionen.
4. Unter **Plan anpassen & Ausfälle** die gewünschte Bearbeitung wählen:
   **Offene Schicht besetzen** oder **Krankheitsausfall bearbeiten**.
   Ausgangsplan über **Meine gespeicherten Schichtpläne** auswählen.
   Die [Anleitung zum Krankheitsausfall](../README.md#manuelle-bearbeitung-und-krankheitsausfall)
   nennt die aktuellen Felder und den Button **Ausfall-Neuplanung starten**.

Die alten Hauptmenüs und Entwicklungsfunktionen in früheren Testprotokollen
sind keine aktuellen Navigationsschritte. Für neue Rechner gilt die
[Windows-Installation](../README.md#schnellstart-unter-windows).

## Eingaben und Grenzen

- Der Ursprüngliche Personalbestand (173 Mitarbeitende) verwendet exakt die 173 Personen der unveränderten
  Original-Stammdatentabellen. Die Regeln für angepasste Personalprofile gelten für die Schichtplanung,
  zusätzliche Qualifikationen oder Verfügbarkeiten der separaten früheren Vorschau angepasster Personalprofile
  werden nicht übernommen. Es gibt keine erfundenen Reserve- oder Zeitbuchungen.
  Die datierte Personalvorschau bleibt ein technischer Altpfad und gehört nicht zur normalen Bedienung.
- `config/demo199.json` enthält ausschließlich Eingaben aus dem dokumentierten
  199-Personen-Versuch, keinen fertigen Dienstplan und keine Zielabdeckung.
  Enthalten sind Personalattribute, Qualifikationen, Verfügbarkeiten, vereinbarte
  Arbeitsuntergrenzen, synthetische Freistellungsannahmen, Zeitgutschriften,
  57 Stunden gehaltene Reserve und vier eingehende Dienste am Wochenrand.
  Die 173 bestehenden IDs erhalten hier die dokumentierten synthetischen
  Qualifikations-/Einwilligungs-Overlays der isolierten früheren Vorschau angepasster Personalprofile;
  diese werden im Ursprünglichen Personalbestand (173 Mitarbeitende) ausdrücklich nicht verwendet.
  Die Annahmen und Änderungen sind in der Oberfläche einsehbar.
- Die Demo-Vorlage wird ausdrücklich als synthetische Annahme auf andere Wochen
  übertragen. Testverträge, zeitgebundene Demo-Freigaben und Buchungen werden
  zusammen neu datiert. Originale Abwesenheiten und Verträge bleiben unverändert.
- Nur **Wochenplan erstellen** startet eine Neuberechnung. **Schnell-Demo laden** prüft und lädt den archivierten Plan. Bei verbleibenden
  Demo-Lücken läuft die geprüfte Nachoptimierung einschließlich Verlegung auf
  andere Wochentage auch außerhalb des bisher beschränkten Kandidatenpfads.
  Dafür werden zulässige Wochenmuster je Person erzeugt und gemeinsam ausgewählt.
  Die Auswahl berücksichtigt auch Kasse und Küche; LP-Schattenpreise steuern
  die Suche nach weiteren Mustern für verbleibende Engpässe. Dienste können
  ergänzt oder entfernt werden, persönliche Regeln bleiben zwingend.
  Anschließend schließt die getestete Nachoptimierung verbleibende
  Uhrzeit- und Wochentagslücken. Nur tatsächlich belegte Viertelstunden zählen.
  Vollständige Ergebnisse werden zusätzlich durch CP-SAT bestätigt.
- 100 % ist ein Ergebnis für konkrete Eingaben, keine Garantie für jede Woche,
  Mindestbesetzung oder Produktivitätsannahme. Scheitert die Suche innerhalb des
  Budgets, bleibt der tatsächliche Teilplan sichtbar.
- Die bisher validierte Prognose bleibt auf 31 Tage ab Modellstichtag begrenzt.
  Die freie Wochenwahl berechnet spätere Wochen rekursiv ohne beobachtete
  Zielwerte; solche Ergebnisse sind ausdrücklich als Extrapolation gekennzeichnet.
- Vollständige Nachbarwochen und fachliche Freigaben fehlen weiterhin. Plankosten
  sind nominale Schichtlohnkosten, keine vollständige Lohnabrechnung mit Garantien.

## Trennung und Tests

Getrennte Arbeitsbereiche in der Streamlit-Sitzung halten Grundplan, geladenen
Ausgangsplan und Reparatur je Szenario. Gespeicherte Pläne eines Personalbestands
werden nicht als Pläne eines anderen angeboten. Parameter- und
Revisionssignaturen verwerfen veraltete Anzeigen.
Originaldateien, SQLite-Quellen, Modelle und historische Berichte bleiben erhalten.
Ausfallberichte werden nur auf Klick in neuen Ordnern erzeugt.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_dual_scenarios_e2e.py -v --junitxml=reports/dual_scenarios_e2e.xml
.\.venv\Scripts\python.exe -m pytest tests/test_scenario_inputs.py -v
```

Die End-to-End-Tests öffnen `app.py` mit Streamlit AppTest und durchlaufen ohne
Solver-Mocks Prognose, Schichtplanung, Hin-/Rückwechsel und tatsächlichen Ausfall
von M0098 für beide Szenarien. Geprüft werden Personalzahl, Abdeckungskennzahlen,
Excel-Ausgabe, unabhängige Personal- und Besetzungsprüfung sowie SHA-256-Gleichheit
der Originaldaten und Modelle. Ergebnisse erfolgreicher Läufe liegen unter
`reports/dual_scenarios/`. Rechenzeit: mehrere Minuten je Planung.

## Historische Entwicklungs- und Prüfnachweise

Die folgenden Abschnitte halten datierte Ergebnisse fest. Formulierungen wie
„aktuell“ beziehen sich dort auf den genannten Prüftag. Alte UI- und
Git-Angaben sind keine Anweisungen für den heutigen Stand.

### Wiederaufnahme am 26.11.2026

- Vorhanden sind beide Planungswege, freie Wochenprognose, Exporte und
  Krankheits-Neuplanung. Der gespeicherte erfolgreiche Original-Test weist
  173 Personen und rund 79,84 % Personalabdeckung aus.
- Der letzte Demo-Test vom 25.11. erreichte mit 199 Personen 100 % Abdeckung,
  scheiterte anschließend aber in der Neuplanung. Die bereits vorhandenen
  Korrekturen behandeln eingehende Randdienste als einmalig gezählte feste Dienste.
  Der gespeicherte Demo-Diagnoseplan wurde bei der Wiederaufnahme ohne erneute
  Wochenoptimierung unabhängig geprüft: 100 % Abdeckung, keine Personal- oder
  Besetzungsprüffehler; der tatsächliche Ausfall von M0098 lässt sich vorbereiten.
  Dies ersetzt keinen erfolgreichen vollständigen Demo-End-to-End-Lauf.
- Eine anschließende echte M0098-Reparatur auf diesem Diagnoseplan läuft mit
  einer Sekunde Solverbudget je Suchphase ohne Auditfehler durch. Sie liefert
  einen korrekt als unvollständig ausgewiesenen Plan mit rund 99,87 % Abdeckung.
  Der Diagnose-Schnappschuss enthält nur die damaligen gewählten Dienste,
  keinen vollständigen Ersatz-Kandidatenraum; dies ist ein begrenzter
  Regressionstest der Neuplanung, kein Nachweis vollständiger Wiederbesetzung.
- Ergänzt wurden die dauerhafte Entfernung verworfener Ergebnisse beim
  Szenariowechsel und die Sperre der Neuplanung nach geänderten Demo-Eingaben.
  72 gezielte Eingabe-, Oberflächen-, Neuplanungs- und Kompatibilitätstests
  bestehen. Umfangreiche Wochen-Solverläufe wurden nicht wiederholt.

Schnelle Prüfung ohne die mehrminütigen End-to-End-Läufe:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_scenario_inputs.py tests/test_dual_scenarios_ui.py tests/test_replanning.py tests/test_c10_integration.py::test_streamlit_legacy_remains_available_without_implicit_activation -q
```

## Vollständiger Oberfläche-Test am 26.11.2026

Dieser neue Nachweis ersetzt die oben beschriebene noch offene
End-to-End-Bestätigung. Beide Szenarien wurden nacheinander mit Streamlit
AppTest über `app.py` geprüft. Testwoche: **23.–29.11.2026**, Random Forest,
6 Bestellungen je Mitarbeiterstunde, Mindestbesetzung 2; Original mit weichen,
Demo mit zwingenden Vertragsuntergrenzen. Der Planungszeitpunkt wird ausdrücklich
simuliert. Der gesamte Testprozess war auf vier logische CPU-Kerne begrenzt;
OMP, MKL, OpenBLAS und NumExpr nutzten jeweils einen Thread.

| Ergebnis | Original: 173 Personen | Synthetisch: 199 Personen |
| --- | ---: | ---: |
| Neu berechnete Personalabdeckung | 79,9122 % | **100 %** |
| Benötigte Personalstunden | 4.214,00 | 4.214,00 |
| Gedeckte Personalstunden | 3.367,50 | 4.214,00 |
| Offene Personalstunden | 846,50 | **0,00** |
| Offene Mindestbesetzungsstunden | 100,50 | **0,00** |
| Offene Pflichtrollenstunden | 140,00 | **0,00** |
| Abdeckung nach M0098-Krankheits-Neuplanung | 79,8529 % | **100 %** |
| Offene Personalstunden nach Neuplanung | 849,00 | **0,00** |
| Zusätzlich offene Personalstunden nach Neuplanung | 2,50 | **0,00** |
| Geänderte Zuweisungen bei der Reparatur | 2 | 4 |

Die Kategorien der Lücken können sich zeitlich überschneiden und dürfen nicht
einfach addiert werden. Der neue 199er-Plan wurde aus **783.100 frisch erzeugten
Kandidaten** berechnet; `reference_plan_used=false`, Herkunft
`fresh_c10_scenario`. Es wurde kein gespeicherter Referenzdienstplan übernommen.
Die Wochenoptimierung benötigte rund **1.497 Sekunden**. Die Vollbesetzung wurde
zusätzlich mit CP-SAT bestätigt und unabhängig auf Personalregeln und Besetzung
geprüft. Ein echter zukünftiger M0098-Dienst wurde anschließend krankgemeldet;
die Reparatur schloss die zunächst entstandene zusätzliche Zwei-Stunden-Lücke
vollständig. Die 57 Stunden gehaltene Reserve wurden dabei nicht aktiviert.

Geprüft wurden Nachfrageprognose, Planerzeugung per Button, Personalzahl,
Excel-Ausgabe, Kennzahlen vor und nach Krankheit, unabhängige Audits sowie
Szenariowechsel vor und nach der Reparatur einschließlich Wiederherstellung des
jeweiligen Zustands. Beide vollständigen Tests bestanden in zusammen 1.834,23
Sekunden. Die Aussage zur Oberfläche betrifft funktionale Streamlit-AppTests;
eine zusätzliche visuelle Browserabnahme wurde nicht durchgeführt.

Ein konkreter Fehler wurde im Ergebnisvergleich sichtbar: Die ursprünglichen
Demo-Plankosten unterschieden sich durch die Reihenfolge der Gleitkommaaddition
um einen Cent. Grundplan und Reparaturvergleich summieren jetzt ganzzahlige
Cent-Minuten und runden erst die Gesamtsumme. Zwei neue Tests prüfen halbe Cent
und umgekehrte Dienstreihenfolge. Eine unabhängige Decimal-Nachprüfung beider
frisch erzeugter Diagnosepläne bestätigt konsistente Werte von 80.625,02 EUR
(Demo) und 55.501,55 EUR (Original). Die Planungsalgorithmen wurden nicht geändert.
Die aufwendigen Oberfläche-Läufe wurden nach dieser reinen Kostenkorrektur
nicht erneut berechnet; deren Kostensummen wurden separat nachgeprüft.

Maschinenlesbare Nachweise befinden sich unter:

- `reports/dual_scenarios_current_e2e.xml` und `.log`
- `reports/dual_scenarios/demo199_e2e.json` und `original173_e2e.json`
- `reports/current_cost_recheck.json` (Kosten nach der Rundungskorrektur;
  die End-to-End-JSON-Dateien bewahren ihre vor der Korrektur gemessenen Werte)
- `reports/current_full_regression.xml` und `.log` (anschließende Regressionen)

Abschluss: **373 Tests bestanden**, davon 2 vollständige Oberfläche-Tests
(1.834,23 s) und anschließend alle 371 übrigen Tests einschließlich der neuen
Rundungsprüfungen (795,10 s). Keine Fehler, keine übersprungenen Tests.
Die gesamte Suite wurde in diesen zwei sequenziellen Teilen abgedeckt, um die
teuren Oberfläche-Tests nicht doppelt zu rechnen. Die abschließende SHA-256-Prüfung
bestätigt **9.243 unveränderte Dateien** aus `data/`, `models/` und der
Original-Planungskonfiguration; keine Dateien hinzugefügt oder entfernt.
Nachweis: `reports/current_test_input_integrity.json`.
Kein Git-Commit oder Push wurde ausgeführt.

Testbefehle (im Durchlauf mit Prozessaffinität auf vier logische Kerne sowie
jeweils einem OMP-/MKL-/OpenBLAS-/NumExpr-Thread gestartet):

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_dual_scenarios_e2e.py -v --tb=short --junitxml=reports/dual_scenarios_current_e2e.xml
.\.venv\Scripts\python.exe -m pytest --ignore=tests/test_dual_scenarios_e2e.py -q --tb=short --junitxml=reports/current_full_regression.xml
```

## Warum der Ursprüngliche Personalbestand (173 Mitarbeitende) 79,91 % erreicht

Die gespeicherten Eingaben und Ergebnisse wurden am 26.11.2026 ohne neuen
Solverlauf verglichen. **Die Personalzahl ist gleich, die Personalbasis nicht.**
Das aktuelle `original173` verwendet bewusst die ursprünglichen Stammdatentabellen.
Die früheren 90–91-%-Experimente verwenden die isolierte Personalversion `C10`
aus `integration_20261121/run_final_30s/c10_test.sqlite`. Diese ist kein
unveränderter Originalbestand.

Der geeignetste Vergleich ist der gespeicherte Lauf
`week_context_20261123/runs/week2_native_s53/result.json`, weil er dieselbe Woche
betrifft. Die oft genannten 91,14 % stammen hingegen vom 16.–22.11.2026 mit
4.198 benötigten Stunden; das Mittel von drei Seeds lag dort bei 91,03 %.

| Vergleichspunkt | Ursprünglicher Personalbestand (173 Mitarbeitende) | Angepasster Personalbestand (173 Mitarbeitende), damaliger Lauf |
| --- | --- | --- |
| Woche | 23.–29.11.2026 | 23.–29.11.2026 |
| Planungszeitpunkt | 18.11.2026, 12 Uhr Berlin | identisch |
| Nachfrage, Prognose, Öffnungszeiten | 4.214 benötigte Stunden | exakt identische Prognosewerte und alle Bedarfsintervalle |
| Personen | 173 Original-IDs | dieselben 173 IDs, aber 96 veränderte Personalprofile |
| Verfügbarkeiten | Original | Verfügbarkeitsdaten bei 79 Personen verändert |
| Qualifikationen | Original | Qualifikationsdaten bei 13 Personen verändert |
| Weitere Freigaben | Original | 8 zusätzliche Nacht-, 5 zusätzliche Wochenendfreigaben |
| Flexible Wochenobergrenzen | insgesamt 4.537 h | bei 30 Personen erhöht; insgesamt 4.644,5 h |
| Verträge und Abwesenheiten | Original | Vertrags-Sollstunden, Untergrenzen, Vertragsdaten und Abwesenheiten identisch |
| Reserve | keine | 12 synthetische Buchungen mit zusammen 57 h |
| Zeitgutschriften | keine | 110,25 h bei 10 Personen |
| Nachbarwoche | keine bestätigten Randdienste | bekannte synthetische Vorwoche; 1.488 Kandidaten wegen Wochenrand ausgeschlossen |
| Regelprofil | Angepasster Personalbestand (173 Mitarbeitende) | sämtliche Werte im gespeicherten Policy-Dictionary identisch |
| Kandidaten | 105.046 laut aktuellem Laufprotokoll | 142.468 im gespeicherten Eingabesnapshot |
| Suche | drei frische Starts, Seed 53, iterativer Neuaufbau in Gruppen bis 6 Personen, CP je Restaurant, Rollenoptimierung | derselbe grundlegende Ablauf |
| Suchbudgets | 60 s Neuaufbau + 40 s CP, auf vier Restaurants verteilt | identisch; ein CP-Worker je Teilmodell |
| Gemessene Planlaufzeit | 134,21 s | 161,31 s laut Planmetrik, 162,06 s gesamter Versuch |
| Gedeckte Stunden | 3.367,5 h / 79,9122 % | 3.816 h / 90,5553 % |
| Offene Stunden | 846,5 h | 398 h |

Die Mengenlücke unterscheidet sich somit um **448,5 h bzw. 10,643 Prozentpunkte**.
Die Summe der flexiblen Obergrenzen ist keine tatsächlich nutzbare Kapazität:
Verfügbarkeit, Qualifikation, Abwesenheiten, Schulzeiten und Ruhezeiten schränken
ihre Nutzung zusätzlich ein. Die Kategorien veränderter Personen überschneiden
sich und dürfen nicht zu einer Gesamtpersonenzahl addiert werden.

**Direkter Gegenbeleg zur Vergleichbarkeit:** Der frühere Plan mit 597 Diensten
besteht weiterhin das aktuelle unabhängige Ressourcen-Audit in seinem eigenen Kontext.
Wendet man dagegen die Original-Personalbasis auf genau dieselben Dienste an,
scheitern 154 Dienste bereits einzeln an der Eignungsprüfung: 91 an Verfügbarkeit,
50 an Qualifikation, 8 an Nachtfreigabe und 5 an Wochenendfreigabe. Gezählt wird
je Dienst der erste Ablehnungsgrund. Die höheren früheren Ergebnisse beruhen
damit nachweislich auf Diensten, die im Original-Szenario verboten sind.

Die Reserve wurde auch früher nicht in die Grunddeckung hineingezählt. Sie
belegt Stunden- und Ruhezeitbudgets und steht erst bei Aktivierung für Ersatz
bereit. Ihr Fehlen erklärt daher keinen direkten Verlust von 57 gedeckten
Stunden. Ebenso zählen Zeitgutschriften nicht als Personalbesetzung. Im hier
verglichenen weichen Vertragsmodus beeinflussen sie die Sollabweichung und
Ressourcenbudgets. Die frühere Vorwoche macht die damalige Suche zusätzlich
restriktiver; ihr Fehlen ist kein Nachteil des aktuellen Originalplans.

**Suchstrategie und Regressionseinordnung:** Das Original-Szenario verwendet
keinen reduzierten Kandidatenpfad (`restricted_candidate_search=false`). Die
zusätzliche Wochenmuster-Nachoptimierung des 199er-Demos läuft hier nicht; sie
war auch nicht Bestandteil des historischen 90,56-%-Versuchs. Die damaligen
vier CP-Teilmodelle behielten sämtlich ihren frischen Startplan bei, gewannen
also null Deckungsstunden. Eine vermeintlich längere frühere CP-Suche erklärt
den Abstand nicht. Die aktuellen CP-Ergebnisse sind dreimal `FEASIBLE` und
einmal `WARM_START_ONLY`; globale Optimalität ist auch aktuell nicht bewiesen.

Ein Quellvergleich des alten Laborablaufs mit dem aktuellen Wochenplaner zeigt
denselben Grundaufbau. Neu sind insbesondere die korrekte einmalige Anrechnung
fester Dienste und die Begrenzung auf Wochenanteile, Unterstützung strenger
Untergrenzen und ein zusätzliches unabhängiges Audit vor Annahme einer
Heuristikverbesserung. Im verglichenen Originalfall gibt es keine festen oder
Reservedienste und keine zwingenden Untergrenzen. Der Auditaufwand kann die
Anzahl von Iterationen innerhalb der 60 Sekunden beeinflussen. Kleine
zeitabhängige Schwankungen sind deshalb möglich; der Abstand von 10,64 Punkten
ist kein belegter Algorithmusregressionsfall. Kandidatenfilter, ursprünglicher
Personallader und Prognosemodell-Code sind gegenüber den archivierten
Quell-Hashes unverändert. Das Regelmodul selbst hat seitdem Änderungen; deshalb
wird keine vollständige Quellidentität behauptet, sondern Policy-Gleichheit und
die erneute Gültigkeit des archivierten Plans mit angepasstem Personalbestand.

**Ergebnis:** Nachgewiesene unterschiedliche Testbedingungen erklären, warum die
beiden Prozentwerte nicht direkt vergleichbar sind. Es wurde kein
Implementierungsfehler nachgewiesen, daher kein Produktivcode und keine
Originaldaten geändert. Ohne einen neuen kontrollierten Vergleichslauf lässt
sich nicht jeder Anteil der 448,5 Stunden kausal isolieren; insbesondere ist
79,91 % keine bewiesene Obergrenze für die Originaldaten. Eine Ersetzung des
Originalpersonals durch die Version angepasster Personalprofile wäre eine Änderung des Szenarios,
keine Fehlerbehebung.

Maschinenlesbarer Vergleich:
`reports/original173_c10_conditions_comparison.json`. Die Untersuchung liest
gespeicherte Eingabesnapshots und Pläne; sie erzeugt keine neue Optimierung.
