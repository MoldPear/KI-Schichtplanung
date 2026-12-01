# Architektur und Erweiterung

**Technische Architektur- und Entwicklungshistorie.** Frühere Entwurfsverträge
und Zukunftsformulierungen unten sind von der inzwischen implementierten
Wochenplanung zu unterscheiden. Die aktuelle Oberfläche, Installation und
Bedienung beschreibt die [Projektanleitung](../README.md); nur ihr Ablauf ist
als Nutzeranleitung gedacht.

## Schichten der Anwendung

`importers` lesen ausschließlich Quellen. `models` stellt gemeinsame Zeitregeln bereit. `pipeline` ordnet IDs zu, archiviert Originalwerte und schreibt Fachdaten. `validation` dokumentiert Konflikte. `ui` liest SQLite ohne Schreibrechte. Prognose und Optimierung erhalten später explizite fachliche Eingaben und bleiben unabhängig von Excel-Layouts.

## SQLite-Datenmodell

| Tabelle | Inhalt und Schlüssel |
|---|---|
| sources | Quelldatei, Typ, SHA-256 |
| raw_rows | Alle belegten Quellzeilen; Quelle, Blatt, Zeile, JSON-Inhalt |
| branches | Filial-ID als Primärschlüssel; Name und sämtliche Quelldetails |
| employees | Mitarbeiter-ID als Primärschlüssel; Stammfilial-FK, Vertrag, Name und sämtliche weiteren Felder |
| employee_details | 1:n zu Mitarbeitenden, Kategorie, Referenz-ID, Filial-FK, Zeit-/Datumsfelder und vollständige Attribute |
| reference_data | Regeln, Annahmen, Wörterbuch und ergänzende Quelltabellen |
| historical_entries | Geplante Schicht oder modellierter Urlaub, Mitarbeiter-/Filial-FK, lokaler Beginn/Ende, Ursprung und Quellzelle |
| historical_observations | Getrennte Excel-/PDF-Beobachtungen mit Quelle, Position und optionalem kanonischem Eintrag; abweichende PDF-Zeilen werden nicht automatisch übernommen |
| pdf_pages | Vollständigkeitsnachweis pro PDF-Seite, Schicht-/U-Zähler und Parserbefunde |
| demand | Nachfrage je Zeitfenster/Filiale, Bestellzahl, Öffnungsstunden, expliziter Ursprung |
| issues | Schweregrad, Code, Quelle, Position, Meldung und Kontext |
| quarantine | Nicht in Fachtabellen aufgenommene Datensätze mit Originalinhalt und Grund |
| import_summary | Importzähler und Zeitstempel |

Mitarbeiterverträge sind Teil der einmaligen Stammdatenaufnahme. Qualifikationen, Verfügbarkeit, Schulzeiten, Standortwechsel, Abwesenheiten, Schulungen, Abrufvereinbarungen und Referenzfenster bilden getrennte Kategorien in `employee_details`. Kategorien besitzen keine automatisch angenommene historische Gültigkeit. `attributes` enthält alle ursprünglichen Spalten; dies verhindert Informationsverlust und hält das Quellmodell erweiterbar. Vor einer produktiven Optimierung werden versionierte, typisierte Vertrags-/Regelobjekte aus diesen Daten benötigt.

## Maßgebliche Historie und Quellenvergleich

Die historische Excel-Datei ist maßgeblich, da sie explizite Mitarbeiter-IDs enthält und als strukturiertes Format ohne Namensrekonstruktion weiterverarbeitet werden kann. Alle 24.714 Schichten und 1.233 U-Einträge stimmen mit den zwölf PDFs (95 Seiten) überein. Beide Formate sind Darstellungen desselben synthetischen Bestands. PDF-Beobachtungen sind keine zusätzlichen Trainingsbeispiele. Ein vollständiger natürlicher Vergleichsschlüssel umfasst Mitarbeiter-ID, Filial-ID, Datum, Eintragsart, Beginn und Ende einschließlich Tageswechsel. Ein eindeutiger SQLite-Index verhindert doppelte kanonische Einträge. `historical_observations` dokumentiert die zusätzliche Herkunft; im Abweichungsfall verbleiben PDF-only-Zeilen dort ohne kanonische Verknüpfung und erhalten einen Abgleichbefund.

Vor jedem erneuten Import entsteht die Datenbank neu. Ein technischer Importerfolg ist keine Freigabe der verbleibenden Qualitätskonflikte. Details: `reports/reconciliation.json`, `reports/investigation.json` und `reports/validation.md`.

## Zeiten

Halboffene Intervalle `[Beginn, Ende)` in lokalen ISO-Zeitstempeln; Zeitzone `Europe/Berlin` steht separat. Ende vor Beginn bedeutet Folgetag. Explizites `bis_folgetag` in Wochenfenstern hat Vorrang; Widersprüche werden abgewiesen. `24:00` ist ausschließlich als Ende erlaubt. Gleiche Zeiten benötigen explizite 24h-Kennzeichnung. Bei nicht existierenden oder doppelt vorkommenden Uhrzeiten bleibt der lokale Quellenwert erhalten, `time_status` markiert die Unsicherheit. Eine genaue UTC-Dauer wird nicht erfunden. Schichten über Mitternacht werden auch auf Überschneidung mit U-Tagen des Folgetags geprüft; Ende exakt 00:00 berührt den Folgetag nicht.

## Datenqualität

Prüfungen umfassen Pflichtfelder, IDs, FK-Integrität, identische Stammdatenzeilen, Schichtdubletten einschließlich U-Tagen, negative/ungültige Zahlen, Datums- und Zeitintervalle, Wochentage, Abrufreferenzen, historische Schichtüberschneidungen, Schicht/Urlaub-Konflikte, Abwesenheitsüberschneidungen, Schulungsdaten, Datensatzabdeckung und Nachfrage-Monatssummen. Zeitliche Abweichungen zum aktuellen Vertragsbeginn sind Hinweise auf ungeklärte Historie. Konflikte werden weder automatisch bereinigt noch als bestätigte Rechtsverstöße ausgegeben.

## Prognose ohne Datenleck

Phase 2 implementiert `forecasting/data.py` (Prüfung und bekannte Öffnungszeitenannahmen), `model.py` (gemeinsame Merkmale und rekursive Prognose), `analysis.py` (deskriptive Analyse) und `training.py` (Training, Evaluation, Artefakte). `capacity.py` rechnet unabhängig vom Modell prognostizierte Bestellungen in hypothetische Besetzung um. `ui/forecast.py` lädt gespeicherte Artefakte, ohne in Browseranfragen zu trainieren. Die ursprünglichen Import-/Historientabellen werden nicht verändert. Prognosen und Szenarien stehen getrennt in Phase-2-Artefakten und werden nicht als beobachtete Nachfrage in SQLite zurückgeschrieben.

Prognose-Ausgabestichtage sind lokale Tagesbeginne. Nur Fenster mit `available_at <= origin` sind bekannt. Bei der Monatsprognose werden Werte ab dem Stichtag vollständig ausgeblendet. Die Lags 7, 14, 21 und 28 Tage werden aus eigener vorangegangener Prognose gefüllt, wenn sie innerhalb des Horizonts liegen. Merkmale: Filial-One-Hot, Wochentag, Stunde, Monat, Monatstag, Wochenende, zyklischer Jahrestag, vorab angenommene Öffnungsstunden, Wochen-Lags und deren Mittelwert. Ereignisannahmen und spätere tatsächliche Bestellungen sind keine Eingaben. Alle Zweige nutzen dieselben Merkmale bei Training und Inferenz; erste 28 Tage sind Aufwärmhistorie.

September und Oktober werden als eingefrorene 30-/31-Tage-Prognosen ausgewertet. Oktober-Labels werden nicht zur Parameterwahl verwendet; die beiden fest vorgegebenen RF-Kandidaten werden allein nach September-MAE ausgewählt. Modellgewichte im Oktober-Test stammen weiterhin aus November–August. Der historische Durchschnitt als Baseline wird je Ausgabestichtag aus bis dahin bekannter Historie berechnet; saisonale Naive wiederholt die letzte bekannte Woche. Nach der Evaluation entsteht ein separat gespeichertes Betriebsmodell auf allen bekannten Daten bis Oktober. Evaluation und Betriebsmodell sind ausdrücklich verschiedene Artefakte.

Die Öffnungszeiten stammen aus `FILIALEN_ANNAHMEN` und gelten für dieses synthetische Szenario als vorab bekannte konstante Kalenderregeln. Geöffnete Ist-Stunden aus zukünftigen Nachfragezeilen werden nicht nachgeladen. Für reale Öffnungszeitenänderungen ist ein versionierter Planungskalender nötig. Das Betriebsmodell trägt Datenfingerabdruck, bekannten Stichtag, Paketversion und Featureliste. Die UI vergleicht den Fingerabdruck mit der aktuellen Datenbank. Der feste aktuelle Modellstichtag 01.11.2026 erlaubt höchstens 31 Tage, einschließlich 01.12.2026. Ohne neue Beobachtungen kann ein späterer Ausgabestichtag nicht einfach als bekannt angenommen werden.

`CapacityAssumptions` ist eine Szenariokonfiguration ohne Produktivitätsvalidierung. Formel: `0`, wenn geschlossen, sonst `max(minimum_staff, ceil(predicted_orders / (orders_per_employee_hour * open_hours)))`. Positive Prognose bei null Öffnung wird als Fehler abgewiesen. Besetzung gilt konstant während des offenen Anteils des 4h-Fensters. Der Planvergleich verwendet beidseitig Personalstunden / 4, damit Teilöffnungen nicht mit voller 4h-Besetzung verwechselt werden. Pausen und Qualifikationen fehlen; historische Planbesetzung ist kein Zielwert für Personalbedarf. Nachfragefenster und Öffnungsstunden sind lokale synthetische Modellzeiten; ungeklärte DST-Schichten werden nicht als reale Dauerlabels verwendet.

Die Schnittstelle `StaffDemandForecaster` und `FeatureValue` definiert für jedes Merkmal den Zeitpunkt seiner tatsächlichen Verfügbarkeit. `validate_features` weist erst später bekannte Informationen ab. Ein Merkmalsname allein garantiert keine Datenleckfreiheit: spätere Feature-Pipelines müssen die Verfügbarkeitszeitpunkte nachweisbar korrekt liefern. Erlaubte Kandidaten sind Kalendermerkmale und zum Prognosezeitpunkt bereits beobachtete Verzögerungswerte. Auch Skalierung, Imputation und Auswahl dürfen künftig nur auf dem Trainingszeitraum gelernt werden. Zeitlich geordnete Train-/Validierungs-/Testblöcke verwenden; keine zufällige Mischung benachbarter Zeitfenster. Zukünftige Bestellungen benötigen eine eigene Nachfrageprognose, falls sie für Personalbedarf verwendet werden.

Ein bestätigtes Ziel für Personalbedarf muss fachlich definiert werden, etwa anhand dokumentierter Serviceziele, Kapazitäten und gemessener Belastung. Historisch geplante Personalzahlen dürfen lediglich als Planungsreferenz dienen und heißen nicht automatisch optimaler Bedarf. Synthetische Bestellzahlen bleiben auch beim späteren Modelltraining ausdrücklich synthetisch.

## Optimierung und Baseline

`ShiftPlanner` ist der gemeinsame Vertrag einer späteren CP-SAT-Implementierung und einer regelbasierten Baseline. `VerifiedRule` verlangt Quelle, prüfende Person und Gültigkeitsbeginn. Keine unbestätigten Grenzwerte werden aus dem Blatt `Regeln` ausführbar übernommen. Künftige Schichten, Szenarien und Ausfall-Neuplanungen müssen in eigenen Tabellen mit Szenario-ID gespeichert werden; historische Quellen bleiben getrennt. Beide Planer werden auf identischen Bedarfen und bestätigten Regeln mit denselben Kennzahlen verglichen: Deckung, Regelverletzungen, Kosten, Fairness und Zahl geänderter Schichten.

### Phase 3 implementiert

`optimization/problem.py` erzeugt geprüfte Kandidaten und Viertelstundenbedarf. `eligibility.py` entscheidet personenbezogene Zulässigkeit; `solver.py` implementiert CP-SAT, gemeinsame Nachprüfung und Greedy-Baseline. `service.py` verbindet die Phase-2-Prognose mit dem Solver und exportiert getrennte Szenarioartefakte. `reporting.py` dokumentiert das tatsächliche Quelleninventar und Konflikte. Das versionierbare Regelprofil mit Primärquellen und Freigabehindernissen steht in `config/planning.json`; es ist keine individuell bestätigte Rechtsfreigabe.

Binäre Variablen entsprechen Mitarbeiter × Schichtvorlage × Rolle. Optionale UTC-Intervalle verhindern Überschneidungen und erzwingen Standardruhezeiten sowie die zusätzliche konservative 24h-Startabstandsregel. Ganzzahlige Wochen-/Tagesbudgets verwenden Nettoarbeitsminuten. Mindest-/Rollenbesetzung je geöffneter Viertelstunde ist zwingend; Prognose-Unterdeckung oberhalb dieser Minima wird lexikografisch zuerst minimiert. Danach folgen gewichtete Kosten, Vertragsabweichungen, Überstunden, relative Auslastungsstreuung, Präferenzen, Standortwechsel und Änderungen. Teilöffnungen und Pausen sind im Deckungskoeffizienten enthalten.

Ein lokaler Kandidatenmangel liefert einen konkreten Unlösbarkeitsnachweis. Gekoppelte Konflikte werden vom Solver erkannt; UNKNOWN bedeutet keinen Beweis. Ein nachgeprüfter Plan ist FEASIBLE/OPTIMAL im dokumentierten Modell, nicht automatisch gesetzlich freigegeben. Ohne vollständigen zulässigen Plan entsteht eine leere Dienstplantabelle mit Konfliktnachweisen. Keine automatische Lockerung harter Regeln. Ein Greedy-Scheitern beweist außerhalb lokaler Mängel keine allgemeine Unlösbarkeit.

Vorhandene Historie, Nachfrage und neue Szenarien bleiben getrennt. `PlanningContext.unavailable` liefert zusätzliche personenbezogene Sperren, `previous_keys` ermöglicht Änderungsminimierung und `locked` sperrt inkompatible Einsätze an festen Randdiensten. Umfangreiche rollierende Konten und bereits begonnene Pläne sind Aufgabe von Phase 4. Details und echte Ergebnisse: `reports/phase3/planning_report.md`.

### Phase 3.2 implementiert

Das bisherige strenge Modell bleibt für reproduzierbare Archiv- und Vergleichsfälle verfügbar. Das aktuelle Profil aktiviert `allow_partial_plan`. `optimization/partial.py` hält sämtliche Personalregeln zwingend und bilanziert nicht erreichbare Betriebsanforderungen als explizite Defizite. Nur Nachfrage-, Mindest- und Pflichtrollendefizite von exakt null ergeben `COMPLETE`; jeder Teilplan heißt `PARTIAL_NOT_RELEASABLE`. Eine rechtliche Freigabe wird daraus nie abgeleitet. Vertragsuntergrenzen bleiben auf Wunsch auch für Teilpläne zwingend.

`assignment_roles` trennt nachgewiesene mögliche Tätigkeiten von `role_requirements`. Zusätzliche eigenständige Tätigkeiten erhöhen die allgemeine Besetzung, ersetzen aber keine unpassende Pflichtqualifikation. Vorlagen umfassen 3–8 Netto-Stunden in 30-Minuten-Schritten mit expliziten Pausenvarianten. Vorab vereinigte positive Verfügbarkeitsfenster beschleunigen die Kandidatensuche; der nachfolgende Personalfilter und seine Semantik bleiben identisch.

CP-SAT minimiert lexikographisch Personalunterdeckung, Pflichtrollendefizite und gewichtete weiche Ziele. Ohne bestätigte Standortwechsel wird die primäre Deckung exakt nach Restaurant zerlegt. Fairness wird dabei innerhalb der Restaurants optimiert. Zusätzlich können kleine Mitarbeitergruppen mit CP-SAT nachoptimiert werden, während alle übrigen Dienste feststehen. Residualbedarfe berücksichtigen diese festen Dienste exakt. Jede Gruppe und der Gesamtplan werden erneut geprüft. Zeitlimits und Nachbarschaftssuche liefern keinen globalen Optimalitätsnachweis.

`service.apply_test_scenario` erlaubt ausschließlich gekennzeichnete Kopien unbestätigter Öffnungszeiten und Rollenanforderungen. Personalregeln und Originaldateien werden dadurch nicht verändert. `reporting32.py` rekonstruiert gespeicherte CSV/JSON-Schichten, prüft beide Verfahren erneut und erzeugt die aktuelle Vergleichs- und Engpassdokumentation. Ergebnisse unter `reports/phase3_2`; Phase-3-Berichte und `config/planning_phase3_original.json` bleiben erhalten. Kapazität standardmäßig 6, hypothetische Alternativen 5/7/8; RF bleibt unverändert.

### Phase 3.3: isolierte synthetische Referenz

`optimization/reference33.py` ergänzt einen ausdrücklich synthetischen Wochenfall mit
demselben RF, derselben Kapazitätsformel, allen 173 Stammpersonen und unverändertem
Personalregelprofil. `config/reference_phase33.json` definiert ausschließlich zusätzliche
Testannahmen: Tagesbetrieb 08–16 Uhr an sieben Tagen und ergänzte Verfügbarkeit Erwachsener
mit bestehender aktiver Qualifikation. Der Produktionsplaner und seine UI akzeptieren
weiterhin keine Personal-Overrides; diese werden ausschließlich in der isolierten
in-memory-Referenzkopie angewendet. Alle Deltas werden vor dem Lauf mit den ursprünglichen
Werten protokolliert. Keine Qualifikations-, Jugend- oder Mobilitätsbestätigungen werden
erzeugt. Der eingefrorene Planungszeitpunkt macht den Novemberfall wiederholbar.

Die Ausgaben dürfen nur unter `reports/phase3_3` liegen; Quellen, SQLite, RF-Modelle,
Originalprofile und Altberichte werden per Prüfsumme kontrolliert. `audit_reference`
prüft die konkrete Lösung unabhängig vom CP-Modell einschließlich Personalregeln,
vollständiger Deckung, Pflichtrollen und erneut berechneter Nettozeiten/Lohnkosten.
`COMPLETE` bleibt eine Szenarioaussage bei `legally_released=False`. Der neue automatisierte
Ende-zu-Ende-Test führt die gesamte Kette tatsächlich aus. Die Ausgangslücken werden
separat nach Verfügbarkeit, Qualifikation, Pflichtrollen, Öffnungsannahmen,
Personalfiltern und Schichtmodell ausgewertet; gekoppelte Wochenlimits und Suchlimit
werden ohne behaupteten Kausalnachweis zusammen ausgewiesen. Keine Phase-4-Implementierung.

`capacity.load_capacity_assumptions` liest die zentrale Planungs-JSON für das Training.
Ein gemeinsames Objekt steuert Zukunfts-/Vergleichsexporte und Metadaten; der Bericht
verwendet dieselben gespeicherten Parameter. Regressionstests trainieren kleine echte
RFs ausschließlich in temporären Verzeichnissen und prüfen auch abweichende Einstellungen.
