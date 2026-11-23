# F04: Untersuchung des fehlenden CP-SAT-Nachweises

Stand: 13.11.2026. Es wurden keine Rohdaten oder fachlichen Planungsregeln geändert.
Die historischen Nachweise wurden erhalten; ein Commit wurde nicht erstellt.

## Ergebnis in einfacher Sprache

Der frühere Gesamtlauf wurde durch einen automatischen Energiesparzustand des
Rechners unterbrochen. Die Pause dauerte rund 37 Minuten und erklärt praktisch
die gesamte ungewöhnliche Laufzeit der Filiale F04. Der Test prüfte zu Recht,
dass CP-SAT selbst eine vollständige Lösung bestätigt; ein vollständiger
Greedy-Startplan genügt dafür nicht.

Im alten Lauf fehlte dieser Solver-Nachweis. Der Plan selbst war vollständig
und bestand die unabhängige Personalprüfung. Welchen rohen CP-SAT-Status der
unterbrochene Suchaufruf zurückgab, wurde damals nicht gespeichert und lässt
sich nicht sicher nachträglich rekonstruieren. `UNKNOWN` nach einem erreichten
Suchlimit ist eine plausible Erklärung, aber kein nachträglich gemessener Status.

## Der belegte zeitliche Zusammenhang

| Nachweis | Wert |
|---|---|
| Windows Kernel-Power, Ereignis 42 | 13.11.2026, 17:43:01 Ortszeit; Ursache `System Idle`. |
| SleepTime im Power-Troubleshooter-Ereignis 1 | 13.11.2026, 16:43:01,2609472 UTC. |
| WakeTime im selben Ereignis | 13.11.2026, 17:20:11,0788234 UTC. |
| Daraus berechnete Pause | 2.229,818 Sekunden. |
| Damals gemessene F04-Laufzeit | 2.231,862 Sekunden. |
| Differenz | Rund 2,044 Sekunden. |
| Früherer Gesamtlauf | 2.516,924 Sekunden; nach Abzug der Pause rund 287,106 Sekunden. |

Die Pause ist aus den enthaltenen UTC-Zeitstempeln `SleepTime` und `WakeTime`
berechnet. Zusätzlich dokumentiert das System eine Uhrzeitsynchronisierung
nach der Reaktivierung. Die unveränderten relevanten Ereignisse stehen lokal
unter `data/processed/f04_diagnosis_20261113T190909Z/historical_power_events.json`.

Damit ist die Ursache des Laufzeit-Ausreißers belegt. Die genaue alte
CP-SAT-Rückgabe bleibt wegen der damaligen Protokolllücke offen. Aus
`WARM_START_ONLY` und leeren `stage_values` folgt im vorhandenen Kontrollfluss:
Die erste Stufe lieferte keine von diesem Code akzeptierte Solverlösung.
Der gültige Startplan blieb als Rückfall erhalten. Das ist weder ein Beweis
für Unlösbarkeit noch ein erfolgreicher CP-SAT-Stufennachweis.

## Was wurde technisch verbessert?

`optimization/partial.py` speichert zusätzlich für jeden tatsächlich ausgeführten
Suchaufruf den rohen Status, Stufennummer, Start-/Endzeit, Zeitlimit, Workerzahl,
Seed, reale Dauer, Prozess-CPU-Zeit, deterministische Solverzeit sowie Zielwert
und Bound, soweit diese für eine gefundene Lösung aussagekräftig sind.
Auch `UNKNOWN`, `INFEASIBLE` und `MODEL_INVALID` gehen damit nicht mehr hinter
einem allgemeinen Rückfallstatus verloren. Modellaufbauzeit wird separat sichtbar.

Die Auswahl der Schichten, Zielfunktionen, Rückfallentscheidung und fachlichen
Regeln sind unverändert. Der Ende-zu-Ende-Test enthält dieselbe Assertion;
nur die Fehlermeldung zeigt jetzt die Solverdetails. Ein AST-Vergleich bestätigt,
dass sämtliche bisherigen Assertion-Bedingungen in `test_phase33.py` identisch sind.

`scripts/diagnose_solver.py` startet jeden Versuch als frischen Python-Prozess.
Unter Windows fordert es für die Laufzeit vorübergehend einen aktiven
Systemzustand an. Das Energieprofil wird nicht bearbeitet, der Bildschirm darf
weiter schlafen, und der vorherige Zustand wird auch bei Fehlern wiederhergestellt.
Manuelles Suspendieren bleibt möglich. Ein Überwachungsprotokoll erkennt lange
Abstände zwischen Messungen; ein separater 1.200-Sekunden-Prozesswatchdog ist
kein verändertes CP-SAT-Suchbudget.

Die ersten beiden Versuche erfassten im äußeren Ressourcenmonitor zunächst nur
den Windows-venv-Launcher. Diese äußeren CPU-/RSS-Zahlen werden deshalb nicht
zur Ressourcenbewertung verwendet. Die Laufzeiten und direkt im Solverprozess
gemessenen CPU-Zeiten waren davon nicht betroffen. Der Monitor berücksichtigt
inzwischen den gesamten eigenen Testprozessbaum und beendet beim Watchdog auch
die zugehörigen Interpreterprozesse. Die ursprüngliche Monitorversion ist im
Diagnoseverzeichnis als `controller_initial.py` erhalten.

## Zeitlimits und Solverstatus

Die Konfiguration blieb bei Seed 42 und 30 Sekunden Haupt-Suchbudget pro Filiale.
Die drei Stufen verwenden unverändert 16,5 / 4,5 / 9 Sekunden. Modellaufbau,
Greedy-Startplan, Nachprüfung und zusätzliche Nachbarschaftssuchen sind eigene
Arbeitsschritte. Das Suchbudget begrenzt daher nicht die gesamte Python-Funktion.

Der entscheidende Test verlangt in der ersten Stufe einen erfolgreichen Wert 0
für jede Filiale. Ein `UNKNOWN` in einer späteren kurzen Verbesserungsstufe ist
davon zu unterscheiden: Der bereits gültige Zwischenstand bleibt erhalten und
wird unabhängig geprüft. Es wurde kein `UNKNOWN` in einen Erfolgsstatus umetikettiert.

## Vorab festgelegte Vergleichsbedingungen

Die Versuche laufen nacheinander, nicht gleichzeitig. Jeder startet frisch,
verwendet dieselben Modelle und Quelldateien und protokolliert deren SHA-256.
CP-SAT verwendet stets genau einen Worker und Seed 42. pytest-xdist ist nicht
installiert; es werden keine verteilten pytest-Worker gestartet.

| Versuch | Umfang | Python-Hash-Seed | BLAS-Threads | Reihenfolge |
|---|---|---:|---:|---|
| `isolated_1` | Betroffener Ende-zu-Ende-Test | 0 | 1 | Einzeltest |
| `full_1` | Gesamte Suite | 0 | 1 | Normal |
| `isolated_2` | Derselbe Einzeltest erneut | 0 | 1 | Einzeltest |
| `full_2_reverse` | Gesamte Suite | 0 | 1 | Alle Testknoten exakt umgekehrt |
| `isolated_hash_1` | Einzeltest mit anderem Python-Hash-Startwert | 1 | 1 | Einzeltest |
| `isolated_blas_16` | Einzeltest mit ursprünglicher BLAS-Parallelität | 0 | 16 | Einzeltest |

Der Python-Hash-Seed ist nicht der Solver-Seed. Er prüft mögliche Auswirkungen
von Mengen-/Dictionary-Reihenfolgen. Die BLAS-Einstellung betrifft native
numerische Bibliotheken, nicht die Zahl der CP-SAT-Worker.

## Ergebnisse der Wiederholungen

Alle sechs Versuche bestanden. Die folgende Gesamtdauer stammt aus der jeweiligen
JUnit-XML, nicht aus dem leicht längeren äußeren Start-/Überwachungsprozess.
F04-Zeiten beziehen sich auf `solve_branch`, ohne nachfolgende Nachbarschaftssuchen.

| Versuch | Tests bestanden | Gesamtdauer (s) | F04 Hauptoptimierung (s) | F04 erste Stufe (s) | Status / Zielwert erste Stufe |
|---|---:|---:|---:|---:|---|
| `isolated_1` | 1/1 | 196,375 | 24,638 | 5,599 | OPTIMAL / 0 |
| `full_1` | 221/221 | 372,821 | 24,453 | 5,684 | OPTIMAL / 0 |
| `isolated_2` | 1/1 | 193,469 | 24,334 | 5,453 | OPTIMAL / 0 |
| `full_2_reverse` | 221/221 | 362,890 | 24,565 | 5,548 | OPTIMAL / 0 |
| `isolated_hash_1` | 1/1 | 191,116 | 24,415 | 5,544 | OPTIMAL / 0 |
| `isolated_blas_16` | 1/1 | 196,143 | 24,737 | 5,643 | OPTIMAL / 0 |

Messzeitraum: 13.11.2026, 19:14:42 bis 19:40:11 UTC, entsprechend
20:14:42 bis 20:40:11 Uhr Ortszeit. Kein Lauf hatte Fehler, übersprungene Tests,
Watchdog-Abbruch oder eine Messlücke über 15 Sekunden. Der größte beobachtete
Messabstand betrug 2,109 Sekunden. Die Windows-Systemabfrage für diesen Zeitraum
fand keine einschlägigen Energie-/Reaktivierungsereignisse. Alle vorübergehenden
Wachhalteanforderungen wurden wieder freigegeben.

Bei allen vier Filialen und in allen sechs Läufen war die erste Stufe `OPTIMAL`
mit Zielwert 0. F04 benötigte dafür 5,422 bis 5,625 Sekunden Prozess-CPU-Zeit.
Die spätere Rollenstufe erreichte bei F04 ihr kurzes Budget mit `UNKNOWN`;
die abschließende Verbesserungsstufe lieferte `FEASIBLE`. Das ändert den
erfolgreichen primären Nachweis nicht und beweist keine Kostenoptimalität.

Kandidaten samt Reihenfolge, Bedarfszeitfenster, Nachfragefingerabdruck,
Regelprofil und Szenarioänderungen waren zwischen allen Läufen identisch.
Auch die ausgewählten Schichten waren in dieser Stichprobe identisch:
1.784 Bedarfsstunden vollständig gedeckt, 2.187,5 eingeplante Personalstunden,
keine offenen Pflichtrollen und keine Fehler der unabhängigen Personalprüfung.
`legally_released` blieb ausdrücklich `false`.

Weder veränderte Python-Hash-Reihenfolge noch 16 statt einem BLAS-Thread oder
umgekehrte Testreihenfolge reproduzierten den Fehler. CP-SAT selbst blieb bei
einem Worker und Seed 42. Zeitbegrenzte Verbesserungsstufen können unter anderer
Last trotzdem andere Lösungen liefern; sechs erfolgreiche Messungen garantieren
keine bitweise Wiederholbarkeit unter allen Umgebungsbedingungen.

Die Nachweise liegen unter `data/processed/f04_diagnosis_20261113T190909Z/`:
`summary.json` und `comparison.csv` fassen alle Vergleiche zusammen. Jeder
Versuchsordner enthält `conditions.json`, `tests.xml`, `pytest.log`,
`reference.json`, Testereignisse, Ressourcenmonitor und Freigabe des Wachhalters.
Eine zusätzliche Kopie liegt unter `data/backups/f04_diagnosis_20261113T190909Z/evidence/`.
Diese lokalen Protokolle sind durch Git-Ausschlussregeln geschützt.

SHA-256 bestätigt: vier Rohdateien, drei Konfigurationen, beide Modelle und die
Datenbank sind unverändert. Quellcode und Testdateien waren während aller sechs
Versuche identisch. Die neun bereits vorher vorgemerkten Git-Index-Entfernungen
bleiben bestehen; alle betreffenden Dateien liegen weiterhin lokal vor.

## Mögliche Testabhängigkeiten

Die Funktion `prepare_reference` baut pro Referenzlauf ein neues Problem auf und
kopiert die Mitarbeiterobjekte vor den hypothetischen Verfügbarkeitsergänzungen.
Der Greedy-Cache `_partial_baseline` gehört zum einzelnen Problemobjekt.
Manipulationsprüfungen verwenden eigene Kopien; die vorhandenen `monkeypatch`-
Änderungen an Trainingseinstellungen werden durch pytest zurückgenommen.

Die umgekehrte Suite setzt unter anderem die neuen Timeout-Diagnosetests vor den
Phase-3.3-Referenztest. Dadurch wird auch geprüft, dass ein simuliert abgebrochener
Solver nicht als globale Änderung in den nächsten Test gelangt. Kandidatenreihenfolge,
Zeitfenster, Regelprofil und Nachfragefingerabdruck werden zwischen den Läufen
verglichen. Ein bestandener Vergleich ist Evidenz für diese Fälle, kein Beweis
für jede denkbare zukünftige Testabhängigkeit.

## Regressionstests und Diagnose bei erneuten Problemen

Drei neue kleine Tests prüfen, dass echte Solverstatus und Zeitlimits im
Protokoll bleiben, ein kontrolliert vor der ersten Lösung abgebrochener Solver
weiterhin `UNKNOWN` und `WARM_START_ONLY` zeigt und die temporäre Windows-
Anforderung auch bei einer Ausnahme zurückgesetzt wird. Im simulierten Abbruch
wird nur im Testdouble ein Null-Zeitlimit verwendet; das produktive Profil
bleibt unverändert. Ein vollständiger Startplan erhält dadurch ausdrücklich
keinen falschen CP-SAT-Nachweis.

Beispiel für eine erneute vollständige Prüfung im Projektordner:

```powershell
.\.venv\Scripts\python.exe scripts/diagnose_solver.py --output data/processed/solver_checks --label full_1 --kind full
```

Für eine weitere Messung einen neuen Namen wie `full_2` verwenden. Vorhandene
Messungen werden nicht überschrieben. `--reverse`, `--hash-seed` und
`--native-threads` erlauben dieselben kontrollierten Vergleiche. `solver_probe.py`
ist ein Beobachter für dieses Skript, kein einzeln zu startendes Programm und
kein Plugin zum automatischen Wiederholen fehlgeschlagener Tests.

Die benötigten Diagnosepakete `psutil` und `threadpoolctl` sind im Test-Extra
von `pyproject.toml` ausdrücklich aufgeführt. Diese Paketdeklaration wurde nach
den sechs Messungen ergänzt; beide Pakete waren dabei bereits installiert.
An Solver- oder Szenariokonfigurationen wurde nichts geändert.
Die abschließende Wiederholung der drei Diagnosetests zusammen mit dem
Git-Schutztest bestand ebenfalls: vier Tests in 1,21 Sekunden.

Bei erneutem Fehlschlag zuerst Stufe und rohen Status, UTC-Zeitstempel, Zeitlimit,
Prozess-CPU-Zeit, Messlücken und Windows-Energiesparereignisse vergleichen.
Dann Eingabe-/Modellhashes, Worker, Seed, Testreihenfolge und Paketversionen
abgleichen. Einen unterbrochenen Lauf sichtbar behalten und separat wiederholen;
weder Assertions abschwächen noch das Suchbudget nur für einen grünen Lauf erhöhen.

## Einschätzung zu Phase 4

**Ja, Phase 4 kann als Entwicklung eines synthetischen Prototyps beginnen.**
Der frühere Laufzeitausreißer ist durch Standby erklärt, der fehlende
Stufennachweis trat in den sechs kontrollierten Versuchen nicht erneut auf,
und beide vollständigen Testsuiten bestanden. Ein Produktionsbetrieb oder
eine rechtliche Betriebsfreigabe folgt daraus nicht.

Für Phase 4 sollten zunächst Abwesenheiten und Neuplanung mit eigenen
Regressionstests umgesetzt werden. Es gibt bereits `PlanningContext` mit
Abwesenheiten, vorherigen Zuweisungen und gesperrten Diensten. Vor dessen
breiter Nutzung muss insbesondere geprüft werden, dass bei Ausfällen der
Kandidatenbestand neu aufgebaut wird, begonnene/gesperrte Dienste erhalten
bleiben und deren Bedarfsdeckung korrekt mitgezählt wird. Die bisherige
Deckungsaggregation zählt ausgewählte Zuweisungen; sie darf feste Dienste nicht
übersehen. Ruhezeiten und Stundenkonten über die Wochengrenze benötigen
ebenfalls gezielte Prüfungen.

Neue Szenarien getrennt speichern und zusätzliche Ausfalllücken von bereits
vorhandenen Lücken unterscheiden. Der gespeicherte Phase-3.2-Plan hat weiterhin
nur rund 69,90 % Deckung und 1.263,5 offene Personalstunden. Die vollständige
Deckung aus Phase 3.3 gilt für dessen ausdrücklich hypothetische Tagesöffnungen
und Verfügbarkeiten. Nachfragewachstum bleibt eine synthetische Annahme.
Diese Untersuchung ändert weder diese Annahmen noch Personalstammdaten,
historische Schichtpläne oder gesetzliche Regeln.

Offen bleibt allein die genaue rohe Solver-Rückgabe des alten unterbrochenen
Aufrufs. Dafür fehlt ein historisches Protokoll. Ein absichtlicher Standby-Test
wurde auf dem Arbeitsrechner nicht ausgelöst; der neue kleine Regressionstest
prüft stattdessen den kritischen Abbruch-/Rückfallpfad kontrolliert.

## Technische Quellen

- [Microsoft: SetThreadExecutionState](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate): CPU-Aktivität allein verhindert automatischen Standby nicht; eine zeitlich begrenzte Systemanforderung ist dafür vorgesehen.
- [Google OR-Tools: Suchlimits](https://developers.google.com/optimization/cp/cp_tasks): Konfiguration des Solver-Zeitlimits.
- [OR-Tools: Bedeutung der Solverstatus](https://github.com/google/or-tools/blob/stable/ortools/sat/docs/troubleshooting.md): `UNKNOWN` nach einem Suchlimit ist kein Unlösbarkeitsbeweis.
- [OR-Tools 9.15: Parameterdefinitionen](https://github.com/google/or-tools/blob/v9.15/ortools/sat/sat_parameters.proto): installierte Versionsfamilie, Seeds und Worker-Einstellungen.
