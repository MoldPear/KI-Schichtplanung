# Gezielte Verbesserung der Ausfall-Neuplanung

**Technischer Entwicklungsbericht vom 16.11.2026.** Die nachfolgend verglichenen
Suchstrategien beschreiben den damaligen Planungsweg. In der heutigen normalen
Krankheitsbearbeitung hängt die Strategieauswahl vom Regelprofil ab und wird
nicht für jeden Personalbestand angeboten. Für Navigation und Bedienung gilt
die [aktuelle Anleitung](../README.md#manuelle-bearbeitung-und-krankheitsausfall).

Stand: 16.11.2026. Die Verbesserung betrifft ausschließlich die CP-SAT-Suche.
Rohdaten, Prognosemodell, Kandidatenraum, Personalregeln und die Prioritäten der
Planung bleiben unverändert. Vorherige Ergebnisse werden nicht überschrieben.

## Ursache und Umsetzung

Die [vorherige Untersuchung](phase4_investigation.md) zeigte zwei Probleme:

1. Ohne Presolve und lineare Relaxation blieb die erste Suche bei M0001 bei der
   bekannten Lösung ohne Ersatz. Eine Verlängerung von 13,5 auf 60 Sekunden
   änderte das im gemessenen Lauf nicht. Nachfolgend bewies die zweite Stufe
   zwar null Änderungen optimal, aber nur unter dem zuvor erreichten Lückenziel.
   Damit blieb die unveränderte Planung in den folgenden Stufen fixiert.
2. Mit besserer Suche fand die getrennte erste Stufe eine Stunde Wiederherstellung,
   jedoch zunächst sehr viele Änderungen. Das feste Budget von 7,5 Sekunden für
   die Änderungsminimierung reichte im früheren 30-Sekunden-Versuch nicht aus:
   26 Änderungen blieben übrig. Die spätere Untersuchung bewies, dass sechs genügen.

Die neue Standardvariante **`stable_v2`** setzt Presolve,
`linearization_level=2` und `AUTOMATIC_SEARCH` ein. Seed 42 und ein Worker bleiben
erhalten. Die vormalige Suche bleibt als **`legacy_v1`** vollständig auswählbar:
gleicher Modellaufbau, Presolve aus, Level 0, `HINT_SEARCH`, vier Stufen mit
45/25/20/10 Prozent des bisherigen Budgets.

Die neue Suche behandelt die beiden wichtigsten Ziele bereits gemeinsam:

```text
erste Suchphase = zusätzliche Lückenpunkte × (Anzahl Kandidaten + 1)
                 + geänderte Zuweisungen
danach: verbleibende Gesamtlücken
danach: bisherige weiche Ziele, unter anderem Kosten
```

Eine Zuweisung ist entweder eine entfernte oder hinzugefügte Person/Dienst/Rolle.
Wechsel derselben Person auf eine andere Vorlage zählen deshalb üblicherweise
als zwei Änderungen. Krankheitsbedingte Arbeitsanteile werden separat gezählt.

Die Skalierung ist **exakt lexikografisch**, keine neue fachliche Gewichtung:
Die Zahl der Änderungen kann höchstens der Anzahl der Kandidaten entsprechen.
Ein zusätzlicher Lückenpunkt wiegt daher mehr als alle möglichen Änderungen
zusammen. Bei gleicher Ausfallwiederherstellung hat stets der Plan mit weniger
Änderungen Vorrang. Erst danach werden alte Lücken und Kosten verbessert.
Es werden weder Arbeitszeitregeln gelockert noch willkürliche Änderungsobergrenzen
eingeführt. Mehr Änderungen für bessere Deckung bleiben möglich; für dieselbe
Deckung sind sie nach bewiesener erster Phase ausgeschlossen.

Die erste Phase erhält das gesamte noch verfügbare Solverbudget. Wird sie
früh optimal beendet, geht die ungenutzte Zeit an die nächste Phase weiter.
Andernfalls wird kein niedrigeres Ziel verfolgt. Das verhindert, dass bei
unbewiesener Wiederherstellung Zeit allein zur Kostenverbesserung verwendet wird.
Standard sind weiterhin **30 Sekunden kumulierte Solverzeit**, nicht 30 Sekunden
je Phase. Modellaufbau, Auswertung und unabhängige Nachprüfung kommen hinzu.
Ein Solver kann sein Zeitlimit geringfügig überschreiten; tatsächliche Zeiten
und Parameter werden für jede Phase gespeichert.

Der unabhängig geprüfte einfache Ersatzplan bleibt Start- und Rückfallplan.
Eine lexikografisch schlechtere gefundene Lösung wird verworfen. Ein Timeout
überschreibt keinen besseren bereits vorhandenen Plan.

## Status und Nachweise

- Jede Phase speichert unverändert ihren tatsächlichen Status, Zielwert,
  Schranke, Zeitlimit, tatsächliche Solverzeit und Suchparameter.
- `primary_optimality_proven` bezeichnet den Nachweis des besten Primärziels
  im unveränderten Reparaturmodell. Die Schranke der kombinierten Phase wird
  dafür sicher auf die ganzzahligen Lückenpunkte zurückgerechnet.
- `assignment_changes_optimality_proven` wird nur nach optimaler kombinierter
  erster Phase gesetzt: Die Zahl der Änderungen ist dann für die beste
  Wiederherstellung minimal.
- `lexicographic_optimality_proven` und der neue Gesamtstatus `OPTIMAL` verlangen
  den erfolgreichen Optimalitätsnachweis aller drei neuen Suchphasen.
- Eine akzeptierte CP-SAT-Lösung ohne vollständigen Nachweis bleibt **`FEASIBLE`**,
  auch bei vollständiger Bedarfsdeckung oder bereits bewiesener erster Phase.
  Bei `UNKNOWN` ohne akzeptierte CP-Lösung bleibt `WARM_START_ONLY` sichtbar;
  der geprüfte Startplan wird beibehalten. Die Altvariante behält ihre bisherigen
  konservativen Statusmeldungen bei.
- Der fachliche Status `PARTIAL_NOT_RELEASABLE` ist davon unabhängig:
  Ein optimal gefundener Teilplan bleibt unvollständig und nicht freigegeben.

## Bedienung und Wiederholung

Die Oberfläche verwendet standardmäßig **„Verbesserte Suche · wenige Änderungen“**.
Unter **Ersatzsuche** lässt sich **„Bisherige Suche · Vergleich“** auswählen.
Ein Wechsel verwirft das zuvor angezeigte Ergebnis, damit beide Varianten nicht
verwechselt werden. JSON-Exporte enthalten die jeweilige Strategiekennung.

```powershell
# Im Projektordner, für jeden Aufruf einen neuen Ausgabeordner wählen:
$env:PYTHONHASHSEED='0'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
.\.venv\Scripts\python.exe scripts/compare_replan_search.py --repeats 2 --output reports/phase4/mein_vergleich
.\.venv\Scripts\python.exe scripts/run_phase4.py --strategy legacy_v1 --output reports/phase4/mein_altlauf
.\.venv\Scripts\python.exe scripts/run_phase4.py --strategy stable_v2 --output reports/phase4/mein_neulauf
```

Programmierschnittstelle: `solve_replan(state, warm, strategy='legacy_v1')`
oder `strategy='stable_v2'`. Die früheren Untersuchungsrunner wählen ausdrücklich
`legacy_v1`, sodass ihre Bedeutung durch den neuen Standard nicht verändert wird.

Der Vergleich verwendet denselben gespeicherten Phase-3.2-Plan, dieselbe
Prognose und denselben einfachen Startplan je Szenario. M0001 und M0136 werden
ohne zusätzliche Zusagen simuliert. Der Mehrfachausfall betrifft M0136, M0138 und
M0139 und übernimmt die ausdrückliche Schutzzusage des bisherigen Standardszenarios.
Alle Meldungen erfolgen am 18.11.2026 um 10:00 Uhr, die Krankheiten dauern vom
18.11., 12:00 Uhr bis 19.11., 12:00 Uhr. Beim zweiten Durchlauf wird die Reihenfolge
der Strategien umgedreht. Rechnerlast kann zeitbegrenzte Zwischenstände verändern.

Der neue Runner speichert für beide Varianten vollständige Pläne, Viertelstunden-
Deckung, Änderungen, Kosten, Zeiten, Solverdiagnosen, Ausgangshashes und den
Nachweis unveränderter historischer Eingaben. Die tatsächlichen gespeicherten
JSON-Pläne werden erneut unabhängig eingelesen und geprüft.

## Bestehende Grenzen

Der Kandidatenraum bleibt auf vorhandene Vorlagen im Ausfallzeitraum und
veränderbare Originalzuweisungen begrenzt. Ein Optimalitätsnachweis gilt für
dieses Reparaturmodell, nicht für beliebige Schichtmuster oder eine vollständige
Neuplanung. Unveränderte Krankenzeiten geben kein zusätzliches Stundenbudget frei.

Vollständige bestätigte Nachbarwochen fehlen weiterhin. Die Annahme des
Bekanntgabezeitpunkts des Originalplans bleibt 11.11.2026, 12:00 Uhr. Kein Lauf
erteilt eine Betriebsfreigabe; `legally_released=false` bleibt erhalten.
Kosten bezeichnen nominale Plankosten, keine vollständige Lohnabrechnung.
Die historische Gesamtlücke von 1.263,5 Stunden bleibt separat sichtbar.

Echte Ausfallwiederherstellung wird als `outage_added_gap_hours - additional_gap_hours`
angegeben. `restored_hours` kann zusätzlich Verbesserungen alter Lücken enthalten.
Mindest- und Rollenlücken überschneiden sich mit Personalstunden und werden
nicht als unabhängige zusätzliche Stunden aufsummiert.

## Vergleich mit unveränderten Daten

Die erste Wiederholung ergab folgende Werte. Die zweite Wiederholung bestätigt
dieselben Stunden, Änderungszahlen, Kosten und Gesamtstatus; sämtliche Einzelzeiten
stehen in der [Vergleichstabelle](../reports/phase4/search_comparison_20261116/comparison.csv).
Die zusätzliche Bedarfslücke vor Ersatz beträgt 4,5 h bei M0001, 3,0 h bei M0136 und 11,0 h
im Mehrfachausfall. Die ursprüngliche Gesamtlücke bleibt stets 1.263,5 h.

| Szenario | Suche | Echte Ausfallwiederherstellung h | Zusätzliche Restlücke h | Alte Lücke verbessert h | Gesamtlücke h | Änderungen | Nominalkosten EUR | Verfahren s | Gesamtstatus |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| M0001 | legacy_v1 | 0,0 | 4,5 | 0,0 | 1.268,0 | 0 | 51.277,35 | 27,37 | FEASIBLE |
| M0001 | stable_v2 | **1,0** | **3,5** | 0,0 | 1.267,0 | **6** | 51.272,85 | 28,90 | **OPTIMAL** |
| M0136 | legacy_v1 | 2,0 | 1,0 | 1,0 | 1.263,5 | 2 | 51.245,35 | 34,62 | FEASIBLE |
| M0136 | stable_v2 | **2,5** | **0,5** | 1,0 | 1.263,0 | **4** | 51.261,35 | 37,08 | FEASIBLE |
| Drei Personen | legacy_v1 | 5,0 | 6,0 | 0,0 | 1.269,5 | 5 | 51.290,22 | 41,94 | FEASIBLE |
| Drei Personen | stable_v2 | **6,5** | **4,5** | **1,0** | 1.267,0 | **10** | 51.387,10 | 35,24 | FEASIBLE |

Die einfache Methode stellt in denselben drei Szenarien 0,0 / 1,5 / 2,0
Ausfallstunden wieder her, bei 0 / 1 / 2 Änderungen. Die neue CP-SAT-Suche gewinnt
gegenüber der einfachen Methode also 1,0 / 1,0 / 4,5 zusätzliche Ausfallstunden.

Bei M0001 entfällt das frühere Problem mit 26 Änderungen für eine Stunde:
Die neue kombinierte erste Phase beweist nach **4,11 s Solverzeit** bereits die
beste Wiederherstellung und **sechs als minimale Änderungszahl**. Insgesamt werden
21,49 der maximal 30 Solversekunden benötigt. Die spätere Kostenoptimierung ist
ebenfalls bewiesen; alle drei Phasen melden OPTIMAL.

Für M0136 beweist die erste Phase nach **6,50 s** die beste Wiederherstellung und
vier minimale Änderungen. Samir Albers' Mittwochdienst wird von 10:30–13:30 auf
11:00–14:00 verschoben. Sarah Möllers' Freitagdienst wird entfernt und durch
Mittwoch 15:30–21:30, KASSE, ersetzt. Beide Änderungen nutzen ausschließlich
vorhandene zulässige Vorlagen. Alte Bedarfsdeckung und Pflichtrollen werden an
keiner Viertelstunde gegenüber dem unmittelbaren Ausfallplan verschlechtert.

Beim Mehrfachausfall benötigt die erste Phase **6,49 s**, um die beste
Wiederherstellung und zehn minimale Änderungen zu beweisen. In beiden F04-Fällen
ist anschließend auch das Gesamtlückenziel bewiesen. Das nachrangige weiche Ziel
beendet die Suche aber mit UNKNOWN; der geprüfte vorherige Plan bleibt erhalten.
Deshalb steht für die gesamte Lösung weiterhin **FEASIBLE**, nicht OPTIMAL.

**Die neue Suche verbessert nicht jede Kennzahl gleichzeitig.** Gegenüber der
alten Suche kostet die zusätzliche halbe Ausfallstunde bei M0136 zwei weitere
Zuweisungsänderungen und 16,00 EUR zusätzliche nominale Plankosten. Beim
Mehrfachausfall werden 1,5 weitere Ausfallstunden und zusätzlich 1,0 Stunde alter
Lücken gewonnen, bei fünf weiteren Änderungen und 96,88 EUR höheren Plankosten.
Die Änderungszahlen sind für die jeweils beste Deckung bewiesen minimal.
Wer bewusst weniger Deckung für weniger Eingriffe akzeptieren möchte, trifft
eine andere fachliche Prioritätsentscheidung; eine solche Regel wurde hier nicht
stillschweigend eingeführt.

Die Zeitspalte umfasst den jeweiligen Modellaufbau, Auswertung und unabhängige
Nachprüfung. Vorheriger einfacher Ersatz kostet zusätzlich etwa 4,8 / 4,8 / 5,9 s;
die gemeinsame Rekonstruktion der Datenbasis dauerte 20,40 s. Exporte und deren
erneute Nachprüfung sind zusätzlicher Aufwand des Vergleichsrunners. Diese Zeiten
sind ausdrücklich nicht mit dem reinen 30-Sekunden-Suchbudget gleichzusetzen.

Ergebnisse und Nachweise liegen ausschließlich im neuen Ordner
[`reports/phase4/search_comparison_20261116/`](../reports/phase4/search_comparison_20261116/).
Der Entwicklungsversuch unter `search_development_20261116/` bleibt separat erhalten.

## Vollständiger abschließender Teststand

**264 Tests bestanden, 0 fehlgeschlagen, 0 Fehler, 0 übersprungen.** Die Suite
dauerte laut JUnit 656,291 s, rund 10 Minuten 56 Sekunden. Alle 256 zuvor
vorhandenen Tests blieben erhalten; acht neue Regressionstests ergänzen sie.
Die bestehenden Testdateien sind per SHA-256 unverändert.

Die neuen Prüfungen sichern die alte Vierstufensuche, das gemeinsame Zeitbudget,
minimale Änderungen bei gleicher Wiederherstellung, ehrliches FEASIBLE trotz
vollständiger Deckung, UNKNOWN in einer späteren Phase, die UI-Umschaltung sowie
die echte M0001-Reparatur mit einer Stunde Wiederherstellung und genau sechs
Änderungen. Die bisherigen adversarialen Prüfungen der Personalregeln bleiben
unverändert wirksam. Vergleichsläufe und vollständige Suite verwendeten dieselben
Python-Quelldateien.

Der überwachte Gesamtlauf meldet Exitcode 0, keinen Timeout und keinen Hinweis
auf eine Unterbrechung. Der vorübergehende Standby-Schutz wurde freigegeben.
Alle **348 bereits zuvor vorhandenen geschützten Dateien** sind hashgleich:
338 historische Berichtsdateien, fünf Daten-/Datenbankdateien, drei
Konfigurationen und zwei Modelle. Der Codevergleich bestätigt außerdem identische
alte Modellbildung, alte Suchschleife und unveränderte Auswahl-/Personalhelfer.

[Vollständiger Testnachweis](../reports/phase4/search_comparison_20261116/test_results.md),
[maschineller Integritätsnachweis](../reports/phase4/search_comparison_20261116/verification.json).

Den gesamten Testlauf erneut in einem neuen Ordner ausführen:

```powershell
.\.venv\Scripts\python.exe scripts/diagnose_solver.py --output data/processed/search_strategy_checks --label full_1 --kind full --timeout 1500
```
