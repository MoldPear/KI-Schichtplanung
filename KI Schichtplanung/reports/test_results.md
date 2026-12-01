# Historischer Teststand nach der F04-Untersuchung

**Historischer Nachweis vom 13.11.2026, kein aktueller Gesamtteststand.** Neuere datierte Prüfungen und die heutige Bedienung sind im [Berichtsindex](README.md) und in der [Projektanleitung](../README.md) eingeordnet.

Stand: 13.11.2026, nach den Wiederholungen bis 20:40 Uhr Ortszeit.

| Prüfung | Ergebnis |
|---|---|
| Vollständige Suite, normale Reihenfolge | **221/221 bestanden**, 372,821 Sekunden. |
| Vollständige Suite, exakt umgekehrte Reihenfolge | **221/221 bestanden**, 362,890 Sekunden. |
| Betroffener F04-Ende-zu-Ende-Test einzeln | **4/4 Wiederholungen bestanden**, jeweils 191–196 Sekunden. |
| Primärer CP-SAT-Nachweis | In allen sechs Läufen bei allen vier Filialen `OPTIMAL`, Zielwert 0. |
| Neue Diagnosetests | Drei Tests, in beiden Gesamtläufen enthalten; Statusprotokollierung, kontrollierter Abbruch und Freigabe des temporären Wachhalters geprüft. |
| Abschließende kleine Nachprüfung nach Dokumentation/Paketdeklaration | Vier Tests bestanden: drei Diagnosetests und Git-Schutztest, 1,21 Sekunden. |

Der auffällig lange frühere Lauf wurde durch automatischen Standby unterbrochen:
Windows dokumentiert 2.229,818 Sekunden Pause; F04 dauerte damals 2.231,862 Sekunden.
Die genaue rohe Solver-Rückgabe des alten Aufrufs wurde nicht gespeichert.
Ein Suchabbruch ohne akzeptierte Lösung ist aus dem Kontrollfluss ableitbar;
der konkrete Status `UNKNOWN` ist rückblickend nicht gesichert.

Die Wiederholungen liefen nacheinander in frischen Prozessen, mit identischen
Eingaben, CP-SAT-Seed 42, einem Solver-Worker und unveränderten Suchbudgets.
Abweichende Testreihenfolge, Python-Hash-Seed und BLAS-Parallelität reproduzierten
den Fehler nicht. Keine Energieereignisse oder langen Messlücken im Messzeitraum.

Neu sind ausführliche Solverdiagnosen und ein optionaler Diagnose-Runner mit
temporärem Schutz vor automatischem Standby. Die fachlichen Regeln und alle
bisherigen Assertion-Bedingungen blieben unverändert. Rohdaten, Konfigurationen,
Modelle und Datenbank sind anhand von SHA-256 unverändert. Kein Commit erstellt.

Ausführliche Ergebnisse, Grenzen und Wiederholungsbefehl:
[F04-Diagnose](../docs/f04_solver_diagnosis.md).
Lokale XML-/JSON-/Laufzeitprotokolle: `data/processed/f04_diagnosis_20261113T190909Z/`;
zusätzliche Sicherung: `data/backups/f04_diagnosis_20261113T190909Z/evidence/`.

Phase 4 kann als synthetischer Entwicklungsprototyp beginnen. Die bekannten
Besetzungslücken und fehlenden Voraussetzungen einer realen Betriebsfreigabe
bleiben bestehen. Details stehen in der Diagnose.

## Historischer Wartungsstand vor der F04-Untersuchung

Die folgenden Angaben bleiben als Verlauf erhalten. Der damals offene
Laufzeitbefund wurde anschließend wie oben beschrieben untersucht; die alten
XML-Dateien und Logs werden nicht durch neue Ergebnisse überschrieben.

Stand: 13.11.2026. Die bestehende Ordnerstruktur ist unverändert.

| Prüfung | Ergebnis |
|---|---|
| Sechs ursprüngliche Fehlschläge vor der Korrektur erneut ausgeführt | 6 fehlgeschlagen, alle reproduziert. |
| Dieselben sechs Tests nach begründeter Korrektur | 6 bestanden. |
| Neuer Git-Schutztest | Bestanden; Quellcode und Dokumentation sichtbar, lokale Daten und Artefakte geschützt. |
| Vollständige Testsuite einschließlich Git-Schutztest | **218 Tests: 217 bestanden, 1 fehlgeschlagen, 0 Ausführungsfehler, 0 übersprungen.** |
| Unveränderte Wiederholung des fehlgeschlagenen Ende-zu-Ende-Tests und seines Exporttests | **2 bestanden** in rund 164 Sekunden. |

Der vollständige Lauf war nicht fehlerfrei. Seine Ausgabe wird nicht durch die
anschließende erfolgreiche Wiederholung ersetzt.

### Damals offener Punkt

`tests/test_phase33.py::test_end_to_end_four_restaurants_full_week` verlangte im
Gesamtlauf einen erfolgreichen primären CP-SAT-Stufennachweis für alle Filialen.
F04 meldete jedoch `WARM_START_ONLY` und eine leere Liste `stage_values`.
Die gemessene F04-Laufzeit war mit rund 2.232 Sekunden auffällig lang.
Der ausgegebene Plan hatte trotzdem vollständige Bedarfs-/Pflichtrollendeckung
und bestand die unabhängige Personalprüfung.

In der unveränderten Wiederholung erfüllten alle vier Filialen den geforderten
Stufennachweis. Anwendungscode, Quelldaten, Modelle, Regelprofil, Seed und
Suchbudgets waren unverändert. Die konkrete Ursache des laufzeitabhängigen
Fehlschlags ist noch nicht gesichert. Der betreffende Test wurde nicht gelockert.

### Historische Nachweise

- [Begründung aller sechs Testkorrekturen](../docs/test_maintenance.md)
- [Vollständiger Lauf](maintenance_tests.xml)
- [Gezielte Wiederholung](maintenance_solver_recheck.xml)
- `maintenance_solver_evidence.json`: Solver-Angaben beider Läufe.
- `data/processed/maintenance_tests.log`: vollständiges Laufprotokoll.
- [Berichtsindex](README.md): Einordnung aktueller und historischer Ergebnisse.

Die Anwendung, Rohdaten, Personalstammdaten, historischen Schichtpläne,
Konfigurationen, trainierten Modelle und Datenbank wurden bei dieser Wartung
nicht verändert. Die ursprünglichen sechs Tests wurden anhand der dokumentierten
neuen Datenbasis korrigiert; die fachlichen Regeln und Szenarioannahmen blieben
erhalten. Ein zusätzlicher Test schützt die Git-Ausschlussregeln.

Besetzungslücken im Phase-3.2-Plan und bekannte historische Datenprobleme bleiben
auch bei bestandenen Konsistenztests bestehen. Frühere XML-Dateien und
Austauschberichte sind weiterhin historische Nachweise und wurden nicht gelöscht.
