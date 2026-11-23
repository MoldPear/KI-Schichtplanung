# Wartung nach dem Austausch der Bestellzahlen

Stand: 13.11.2026. Die bestehende Ordnerstruktur bleibt erhalten.

## Was wurde untersucht?

Die sechs zuletzt fehlgeschlagenen Tests wurden vor der Änderung einzeln erneut
ausgeführt. Alle sechs Fehler ließen sich reproduzieren. Der Nachweis liegt lokal
unter `reports/maintenance_before_tests.xml`; das Protokoll unter
`data/processed/maintenance_before.log`.

Die ursprünglichen Testdateien, README-Dateien und betroffenen Berichte wurden
vor der Wartung unter `data/backups/project_maintenance_20261113T162815Z`
gesichert. Das dortige Manifest enthält außerdem die SHA-256-Prüfsummen von
Quellcode, Rohdaten, Konfigurationen, Modellen und Datenbank.

## Warum waren die Erwartungen veraltet?

| Test | Frühere Erwartung | Nachweis und neue Prüfung |
|---|---|---|
| `test_no_branch_specific_fit_selection_or_production_changes` | 2.246 Stunden bei Kapazität 9 | Mit der neuen RF-Prognose sind es 2.926 Stunden. Der Test prüft jetzt alle sechs Kapazitäten je Filiale gegen die vorgelagerte Prognose und die dokumentierte Bedarfsformel. |
| `test_sources_and_productive_configuration_remain_unchanged` | Die aktive Bestelldatei hat weiterhin den alten SHA-256-Hash | Der Bericht gehört zur alten Phase 3. Der Test prüft den alten Hash am tatsächlich gesicherten alten Excel-Original und den neuen Hash an der aktiven Datei. Personalstammdaten und historische Pläne müssen unverändert passen. |
| `test_actual_saved_week_is_consistent_and_never_claims_release` | 3.149 Bedarfsstunden | Die neue Prognose ergibt 4.198 Stunden. Der Test prüft jeden 15-Minuten-Bedarf gegen das zugehörige Prognosefenster, die vollständigen Öffnungsstunden, das Regelprofil und den Datenfingerabdruck. |
| `test_original_diagnostics_separate_missing_availability_from_qualifications` | 564 offene Stunden | Der gespeicherte neue Plan hat 1.263,5 offene Stunden. Der Test prüft jetzt `max(Bedarf - Besetzung, 0)` je Intervall, dessen Dauer, die Filialsummen und die Übereinstimmung mit dem gespeicherten Plan. |
| `test_complete_weeks_and_same_period_comparison` | 1.283 Stunden im ausdrücklich beibehaltenen k20-Vergleich | Die neue Prognose ergibt 1.536 Stunden. Schlüssel, Prognosewerte, Öffnung und Personalbedarf werden jetzt je Zeitfenster verglichen. |
| `test_capacity_sensitivity_same_forecast_and_monotonic_hours` | Alte Summen für k20/k6/k8/k5 | Neu: 1.536/4.198/3.246/5.030 Stunden. Alle vorhandenen Kapazitäten werden jetzt je Filiale gegen dieselbe vorgelagerte Prognose geprüft. Die Monotonieprüfungen bleiben bestehen. |

Die neuen Stundenzahlen in dieser Tabelle sind dokumentierte Beobachtungen,
keine neuen festen Testerwartungen. `tests/conftest.py` liest dafür die 168
Prognosefenster vom 16. bis 22.11.2026 aus der vorgelagerten RF-Ausgabe und prüft
deren Vollständigkeit. Eine getrennte Rechnung mit `math.ceil` setzt die
fachliche Formel um. Sie ruft weder die produktive Bedarfsfunktion noch den
Sensitivitätsrechner auf und übernimmt keine erwarteten Werte aus dem jeweils
geprüften Export.

Prüfungen auf Personalregeln, Vertragsgrenzen, Qualifikationen, Datenlecks,
Mindestbesetzung, Pflichtrollen, fehlende Werte und Zeitumstellungen wurden
nicht gelockert. Auch der unvollständige Planstatus bleibt ausdrücklich geprüft.

## Ergebnis der Einordnung

Bei diesen sechs Fehlern wurde kein Fehler des aktuellen Prognose- oder
Planungsprogramms nachgewiesen. Fünf Tests enthielten überholte Ergebniszahlen;
ein Test verglich einen historischen Hash mit einer absichtlich ersetzten
aktiven Quelle. Korrigiert wurden ausschließlich diese Prüfungen und ihre
gemeinsame Testvorbereitung. Der Anwendungscode, die Daten, die Modelle und
sämtliche Szenario- und Regelparameter bleiben unverändert.

Die sechs korrigierten Tests bestanden anschließend gemeinsam. Der vollständige
abschließende Teststand steht in [reports/test_results.md](../reports/test_results.md).

## Zusätzlicher Befund im vollständigen Lauf

Der neue Gesamtlauf führte 218 Tests aus: 217 bestanden, einer schlug fehl.
Alle sechs oben beschriebenen ursprünglichen Fehler waren behoben.
Der zusätzliche Git-Schutztest bestand ebenfalls.

Offen blieb `test_end_to_end_four_restaurants_full_week` in Phase 3.3:
Der Plan hatte vollständige Bedarfs- und Pflichtrollendeckung und bestand die
unabhängige Personalprüfung. Für F04 meldete die Hauptsuche jedoch
`WARM_START_ONLY`, eine leere Liste `stage_values` und keinen primären Bound.
Die anderen drei Filialen hatten jeweils einen primären Stufenwert von 0.
Die für F04 gemessene Zeit betrug rund 2.232 Sekunden; das konfigurierte
Haupt-Suchbudget blieb bei 30 Sekunden pro Filiale. Die Messung umfasst auch
Modellaufbau und weitere Arbeit außerhalb des einzelnen Solver-Zeitlimits.

Der Test verlangt zu Recht mehr als einen vollständigen Greedy-Startplan:
Er soll einen erfolgreichen CP-SAT-Stufennachweis für jede Filiale sehen.
Diese Erwartung ist nicht nachweislich veraltet und wurde nicht verändert.
Auch Suchbudgets, Personalregeln und Szenarioannahmen wurden nicht angepasst.
Ein Fehler der ausgegebenen Personalbesetzung wurde in diesem Lauf nicht
nachgewiesen; der fehlende Solvernachweis und die auffällige Laufzeit müssen
getrennt geklärt werden. Eine bestimmte Ursache lässt sich daraus allein
nicht sicher ableiten.

Die statistischen Angaben wurden aus dem im fehlgeschlagenen Testlauf
gespeicherten Referenzplan übernommen und lokal unter
`reports/maintenance_solver_evidence.json` gesichert. Der unveränderte
Ende-zu-Ende-Test und sein Exporttest wurden zur Wiederholbarkeitsprüfung
zusätzlich separat ausgeführt: Beide bestanden nach rund 164 Sekunden.
Auch F04 hatte dabei einen primären CP-SAT-Stufenwert von 0. Zwischen beiden
Läufen wurden weder Anwendungscode noch Daten, Modelle oder Suchparameter geändert.
Das spricht für einen laufzeitabhängigen Befund, beweist aber keine konkrete
Umgebungsursache. Die Wiederholung überschreibt den vollständigen Testlauf
nicht; seine 217 bestandenen Tests und sein einzelner Fehlschlag bleiben sichtbar.

## Nachtrag: F04-Untersuchung

Der oben historisch offene Laufzeitbefund wurde anschließend gezielt untersucht.
Windows-Ereignisse belegen eine automatische Standby-Pause von 2.229,818 Sekunden.
Vier Einzelwiederholungen und zwei vollständige Suiten mit jeweils 221 Tests
bestanden unter protokollierten Bedingungen. Alle alten Nachweise bleiben erhalten.
Die genaue rohe Solver-Rückgabe des unterbrochenen Alt-Laufs wurde damals nicht
gespeichert und bleibt unbekannt. Die bisherigen Assertion-Bedingungen sind
unverändert; hinzu kamen Statusdiagnosen und drei kleine Regressionstests.
Siehe [vollständige Diagnose](f04_solver_diagnosis.md) und
[aktuellen Teststand](../reports/test_results.md).

## Git-Regeln

Die `.gitignore` im Repository-Hauptordner schützt lokale Entwicklungsumgebungen,
Caches, installierte Abhängigkeiten, Protokolle und übliche Geheimnisdateien.
Die `.gitignore` im Python-Projekt schützt zusätzlich Rohdaten, Zwischenstände,
Datenbank, Modelle, Backups und automatisch erzeugte Berichte.

Quellcode, Konfigurationen, Tests, Skripte, README und `docs/` bleiben für Git
sichtbar. Unter `reports/` sind nur die bewusst gepflegten Dateien `README.md`
und `test_results.md` zur Versionierung freigegeben. Ein zusätzlicher Test
prüft diese Trennung anhand von geschützten und erlaubten Beispielpfaden.

Eine `.gitignore` gilt nicht rückwirkend für bereits erfasste Dateien. Deshalb
wurden die drei bisher erfassten Rohdateien und sechs IDE-Dateien zusätzlich
mit `git rm --cached` aus dem Git-Index genommen. Alle neun Dateien bleiben auf
der Festplatte; ihre Inhalte wurden anhand der vorher gesicherten SHA-256-Werte
geprüft. Auch die frühere Git-Historie bleibt erhalten. Es wurde kein Commit
erstellt. Neue und geänderte Quellcode-/Dokumentationsdateien bleiben zur Prüfung
ungestagt; nur die neun Index-Entfernungen sind vorgemerkt.

## Historische Berichte

Alte Ergebnisse werden weder gelöscht noch als aktuelle Testfehler ausgegeben.
Der [Berichtsindex](../reports/README.md) trennt aktuelle Planungskennzahlen von
historischen Testständen. Frühere XML-Dateien und Laufprotokolle bleiben bestehen.
Die neue vollständige Testausgabe erhält einen eigenen Dateinamen.
