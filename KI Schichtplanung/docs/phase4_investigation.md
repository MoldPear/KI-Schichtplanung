# Untersuchung des manuellen Phase-4-Tests am 16.11.2026

**Das Nullergebnis bei M0001 ist kein Beweis fehlender Reparierbarkeit.** Ohne
Änderung bestehender Dienste gibt es tatsächlich keinen zulässigen Ersatz.
Mit einer anderen CP-SAT-Suchkonfiguration, denselben Kandidaten und sämtlichen
unveränderten Regeln lässt sich jedoch **eine Stunde Ausfalllücke zurückgewinnen**.
Als alltagstauglicher Vergleichsfall mit zulässiger zusätzlicher Ersatzperson
eignet sich M0136 aus F04: Bereits die bisherige Standardkonfiguration von CP-SAT
erzielt dort einen messbaren Vorteil gegenüber der einfachen Methode.

## Datengrundlage und unveränderte Bedingungen

- Gespeicherter CP-SAT-Ausgangsplan aus Phase 3.2, Woche 16.–22.11.2026,
  RF-Prognose, alle vier Filialen, 495 Zuweisungen und 173 Mitarbeitende.
- Bedarf 4.198 h, ursprüngliche Bedarfsdeckung 2.934,5 h,
  ursprüngliche Besetzungslücke **1.263,5 h**. Diese historische Lücke wird
  durchgehend separat ausgewiesen.
- Ausgangsplan: `reports/phase3_2/cp_sat/result.json`, SHA-256
  `78195e5a84c1426400740743f6c5de901b17f89cd3354d2ad34e0a663889ef3b`.
- Beide Einzelausfälle: Meldung 18.11.2026, 10:00 Uhr; Krankheit
  18.11., 12:00 Uhr bis 19.11., 12:00 Uhr, jeweils Europe/Berlin.
  Keine zusätzlichen fest zugesagten Zukunftsdienste und kein erfundener Randplan.
- Unveränderte Positivliste der Verfügbarkeit, Qualifikationsniveau mindestens 2,
  aktive Verträge, genehmigte Abwesenheiten, Pausen, 8-h-Tagesgrenze,
  individuelle Wochenobergrenze, 11-h-Ruhezeit für Erwachsene, zusätzlich
  **24 Stunden zwischen Dienststarts**, Arbeitstage und Ersatzruhe.
- Keine bestätigte Mobilität: Wechsel zwischen Filialen bleiben ausgeschlossen.
  Jugendliche werden entsprechend dem bestehenden Profil nicht eingesetzt.
  Neue Abrufdienste müssen die im Vertrag hinterlegte Frist ab Meldung erfüllen.
- Vertragsuntergrenzen sind im verwendeten Profil weiterhin weiche Ziele
  (`enforce_contract_minimum=false`). Das wurde nicht für diese Untersuchung
  eingeführt. Wochenobergrenzen bleiben verbindlich.
- Die Suchdiagnosen ändern ausschließlich Solverparameter im Diagnoseprozess.
  Produktionscode, Regeldateien, Rohdaten, Datenbank und Modelle bleiben erhalten.

## M0001: tatsächlich betroffener Dienst

Philipp Novak ist ausschließlich am **Donnerstag, 19.11., 06:00–14:30 Uhr,
F01, KASSE** betroffen. Pause: **09:00–09:30 Uhr**. Der vollständige Dienst
umfasst acht Nettoarbeitsstunden; am Mittwoch schneidet kein Dienst von M0001
den Ausfallzeitraum.

Krankheitsbedingt entfallen die Arbeitsintervalle 06:00–09:00 und 09:30–12:00,
zusammen **5,5 h**. 12:00–14:30 bleibt als gesunder Anteil erhalten.
Die zusätzliche Bedarfslücke beträgt **4,5 h**: 06:00–09:00 und 09:30–11:00.
Zwischen 11:00 und 12:00 fängt vorhandene Überbesetzung den Ausfall auf.
Die ursprüngliche Pause verursacht keine zusätzliche Lücke.

Die Gesamtlücke steigt zunächst auf **1.268,0 h**. Mindestbesetzung und
Pflichtrollen verschlechtern sich jeweils um **3,5 h**; diese Größen sind
überlappende Kennzahlen und dürfen nicht zu den 4,5 Personalstunden addiert werden.

## Welche Personen kommen infrage?

Alle 173 Personen wurden geprüft. 125 gehören zu F02, F03 oder F04 und sind
für F01 wegen fehlender bestätigter Mobilität ausgeschlossen. Die vollständige
F01-Tabelle mit Namen, expliziten Fenstern, Kassenqualifikation, Wochenstunden,
Konflikten und tatsächlichen Kandidaten steht im
[Kandidatenbericht M0001](../reports/phase4/investigation_20261116/manual_M0001_candidates.md).
Das danebenliegende JSON enthält die konkreten Konfliktdienste und Einzelprüfungen.

Für die identische Übernahme des ursprünglichen Kassendienstes ergeben sich
unter den anderen 47 Personen aus F01 folgende erste Filterergebnisse:

| Gruppe | Personen | Bedeutung |
|---|---:|---|
| Einzelfilter bestanden | 1 | M0015; scheitert anschließend an Ruhe/Startabstand und Wochenbudget |
| Verfügbarkeit unzureichend | 16 | Vollständiger Frühdienst nicht durch explizite Fenster gedeckt |
| Kassenqualifikation fehlt oder unter Niveau 2 | 24 | Keine eigenständige Übernahme der Pflichtrolle KASSE |
| Jugendliche ohne Einsatzfreigabe im Profil | 5 | Ausschluss bereits im Einzelfilter; weitere Jugendliche können zuvor an Qualifikation scheitern |
| Abruffrist unterschritten | 1 | M0039; außerdem zu wenig Wochenbudget |

Die Filter geben jeweils den **ersten** Ablehnungsgrund zurück. Mehrere
Hindernisse können gleichzeitig gelten. Besonders aufschlussreiche Beispiele:

- **M0015, Said Brinkmann:** Kasse Niveau 2, Donnerstag 06:00–15:30 verfügbar.
  Mittwoch aber bereits 17:00–23:00 eingeplant. Zum Donnerstagstart 06:00
  wären nur 7 h Ruhe und 13 h zwischen Starts vorhanden. Außerdem 30 von
  maximal 32 Wochenstunden belegt: Schon die kürzeste neue Standardvorlage
  mit 3 h überschreitet die Grenze. Eine frei wirkende Kalenderzelle genügt nicht.
- **M0039, Finn Linde:** Kasse Niveau 2 und passendes Donnerstagfenster,
  aber vier Tage Abruffrist laut gespeichertem Vertrag gegenüber nur 20 h
  Vorlauf. Frühester neuer Abrufstart nach diesem Filter wäre 22.11., 10:00.
  Zusätzlich sind 8 von maximal 8,75 Wochenstunden bereits belegt.
- **M0016, Emir Mertens:** Donnerstag früh verfügbar, aber Kasse nur Niveau 1
  und gleichzeitig 06:00–14:30 in der Küche eingesetzt. Seine vorhandene
  Küchenbesetzung zählt bereits und kann nicht als zusätzlicher Kopf gezählt werden.
- **M0007, Zeynep Neumann:** Donnerstag 06:00–15:30 verfügbar, eigenständig
  nur WARE. Mittwoch 11:00–19:30 und Donnerstag ab 11:00 schon eingeplant.
  Einfaches Hinzufügen kollidiert mit dem Plan. Eine zulässige Dienstkette kann
  dagegen den Donnerstagdienst auf 10:00 vorziehen und die Kopfzahl verbessern.
- **M0023, Jasmin Eilers:** Donnerstag 06:00–15:30 verfügbar, keine
  eigenständige Kassenqualifikation. Mittwoch Dienst bis Donnerstag 02:00;
  Frühbeginn würde Ruhe- und Startabstand verletzen. Nur 2,5 h Wochenreserve.
- **M0021, Felix Kirsch:** Kasse qualifiziert, Verfügbarkeit erst ab 10:00;
  ab 10:00 ohnehin bereits eingesetzt. Kein zusätzlicher Kopf durch doppelte Zuweisung.
- **M0002/M0004/M0011/M0012/M0031/M0040:** kein explizites Donnerstagfenster.
  Ein freier Tag im Plan erzeugt keine Verfügbarkeit.

Zusätzlich zur identischen Dienstübernahme wurden **alle vorhandenen, am
Meldezeitpunkt erneut zulässigen Vorlagen mit Deckungsbeitrag in verschlechterten
Zeitfenstern** untersucht. Für M0001 bleiben 1.026 Zuweisungsvarianten für zehn
Personen übrig, bevor die Konflikte mit dem ganzen veränderbaren Altplan geprüft
werden. **Keine davon ist als reine Hinzufügung zulässig.** Das wurde unabhängig
von der Auswahlreihenfolge der einfachen Methode nachgeprüft. Andere Tätigkeiten
können Personalbedarf decken, aber keine fehlende exklusive Kassenrolle ersetzen.

## Zeitlimit, Suchstrategie und echte Grenzen

| M0001-Verfahren | Erste Stufe: Limit / Status | Primärziel / Schranke | Zurückgewonnene Ausfallstunden | Zusätzliche Lücke h | Zuweisungsänderungen | Verfahrenszeit s |
|---|---|---|---:|---:|---:|---:|
| Einfach | keine Suche | – | 0 | 4,5 | 0 | 4,72 |
| CP-SAT bisheriger Standard | 13,5 s / FEASIBLE | 46 / 0 | 0 | 4,5 | 0 | 26,43 |
| Gleiche Suche, erste Stufe verlängert | 60 s / FEASIBLE | 46 / 0 | 0 | 4,5 | 0 | 73,09 |
| Diagnose: andere Suche, ursprüngliche Stufenbudgets | 13,5 s / OPTIMAL | 42 / 42 | 1,0 | 3,5 | 26 | 32,32 |
| Diagnose: andere Suche, bis 60/10/10/10 s | 60 s / OPTIMAL | 42 / 42 | 1,0 | 3,5 | 6 | 38,40 |

Das Primärziel zählt Viertelstunden von Bedarf, Mindestbesetzung und Pflichtrollen
zusammen: vorher 18 + 14 + 14 = 46, verbessert 14 + 14 + 14 = 42.
Es ist deshalb **keine Stundenkennzahl**. In der verbesserten Lösung sinkt allein
die Bedarfslücke um eine Stunde; Mindest- und Rollenlücken bleiben unverändert.

Die bisherige Suche schaltet Presolve aus, verwendet `linearization_level=0`
und `HINT_SEARCH`. Die Diagnose aktiviert Presolve, setzt
`linearization_level=2` und `AUTOMATIC_SEARCH`, weiterhin Seed 42 und einen Worker.
Kandidaten, Modellbedingungen und Zielreihenfolge bleiben gleich. Weil diese drei
Parameter gemeinsam geändert wurden, ist der Vorteil nicht einem einzelnen
Parameter isoliert zuzurechnen. Eine bloße Zeitverlängerung half im gemessenen Lauf nicht.

Bereits nach **5,03 s Solverzeit** ist im Lauf mit ursprünglichem Budget das
Primärziel 42 als optimal bewiesen. Der längere Diagnoselauf beweist zusätzlich
alle übrigen Zielstufen optimal. Eine mögliche Reparatur dort:

| Person | Ursprünglicher Dienst | Neuer Dienst |
|---|---|---|
| M0007 | Mi 11:00–19:30, WARE, Pause 14:00–14:30 | Mi 10:00–19:00, WARE, Pause 14:00–15:00 |
| M0004 | Mi 10:30–14:30, KASSE | Mi 12:00–15:00, KASSE |
| M0007 | Do 11:00–15:30, WARE | Do 10:00–15:30, WARE |

Das stellt am Donnerstag **10:00–11:00** wieder einen zusätzlichen Kopf bereit,
ohne anderswo eine Bedarfslücke oder Pflichtrolle gegenüber dem unmittelbaren
Ausfallzustand zu verschlechtern. Es sind drei entfernte und drei hinzugefügte
Zuweisungen. Die unabhängige Prüfung meldet keine Fehler im bekannten Kontext.
Der neue Mittwochstart 10:00 liegt genau am Meldezeitpunkt; eine zusätzliche
Anreise-/Dispositionsvorlaufzeit modelliert das bestehende Regelwerk nicht.

**3,5 h zusätzliche Bedarfslücke bleiben im begrenzten Reparaturmodell bewiesen
unvermeidbar.** Begründung: Zusätzliche Mindest- und Rollenlücken dürfen jeweils
nicht über die 3,5 h des unmittelbaren Ausfalls steigen. Weniger als 3,5 h
zusätzliche Bedarfslücke ergäben daher ein Primärziel unter 42; dies widerspricht
dem Optimalitätsnachweis. Das ist kein Beweis für beliebige neue Schichtmuster
oder eine vollständige Neuplanung der Woche.

Mit dem ursprünglichen Gesamtbudget findet die andere Suche denselben
Deckungsgewinn, aber nur FEASIBLE in Stufe 2, FEASIBLE in Stufe 3 und UNKNOWN in
Stufe 4. Die verbleibenden **26 Änderungen sind nicht als minimal bewiesen**.
Die sechs Änderungen des längeren Laufs sind wesentlich praktikabler. Die
Diagnosekonfiguration wurde nicht als Produktionsänderung übernommen.

Spätere OPTIMAL-Meldungen der bisherigen Suche beweisen keine globale
Wiederherstellung: Nach FEASIBLE in Stufe 1 minimiert Stufe 2 die Änderungen
unter dem bisher erreichten Lückenziel. Bei null Änderungen werden spätere
Stufen auf den unveränderten Plan eingeschränkt. Fehlender Fortschritt in
Stufe 1 lässt sich daraus nicht nachträglich als Unmöglichkeit begründen.

## Alternativer realistischer Einzelausfall: M0136, F04

**Deniz Riedel (M0136)** fällt bei identischen Melde- und Krankheitszeiten aus.
Betroffen: Mittwoch 18.11., **10:30–19:30, KASSE**, Pause **14:30–15:30**.
Verloren gehen 6,5 Nettoarbeitsstunden; durch vorhandene Überbesetzung entstehen
daraus **3,0 h zusätzliche Bedarfslücke**. Die Auswahl entspricht der stabilen
ID-Auswahl des bereits dokumentierten Phase-4-Standardszenarios; es wurden keine
neuen Verfügbarkeiten erzeugt.

**Sarah Möllers (M0159)** ist eine konkret zulässige Ersatzperson:

- F04, aktiv und erwachsen, kein Abrufvertrag, KASSE und KUECHE aktiv auf Niveau 2.
- Explizites Mittwochfenster 15:30–23:00; keine entgegenstehende genehmigte Abwesenheit.
- Ursprünglich 26 h bei maximal 29 Wochenstunden: **3 h zusätzliche Reserve**.
- Vorheriger Dienst Dienstag bis 15:30; nächster Dienst Freitag ab 15:30.
  Mittwoch 16:00–19:00 hält Ruhezeit und 24-h-Startabstand ein.
- Ein neuer Kassendienst Mittwoch 16:00–19:00 besteht die vollständige
  unabhängige Personalprüfung. Unter allen geprüften reinen Hinzufügungen mit
  Beitrag zu den Ausfalllücken ist sie die einzige zulässige Person.

Weitere Kandidaten und Ausschlüsse stehen im
[Kandidatenbericht M0136](../reports/phase4/investigation_20261116/alternative_M0136_candidates.md).

| Standardverfahren, unveränderte Konfiguration | Ausfallstunden zurückgewonnen | Zusätzliche Lücke h | Alte Lücke verbessert h | Gesamtlücke h | Änderungen | Nominalkosten EUR | Verfahren s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Einfach | 1,5 | 1,5 | 0 | 1.265,0 | 1 | 51.325,35 | 4,64 |
| CP-SAT | 2,0 | 1,0 | 1,0 | 1.263,5 | 2 | 51.245,35 | 33,89 |

Die einfache Methode fügt Sarah am Mittwoch **16:00–19:00, KASSE** hinzu.
CP-SAT entfernt stattdessen ihren Freitagdienst **15:30–23:00, KUECHE, 7 h netto**
und setzt sie Mittwoch **16:00–21:30, KUECHE, Pause 18:00–18:30, 5 h netto** ein.
Sie bleibt damit unter ihrer Wochenobergrenze. Die Freitagsentfernung
verschlechtert weder Bedarfslücke noch Pflichtrollen gegenüber dem
unmittelbaren Ausfallplan; dieser Dienst war für diese Mindestdeckung redundant.
Die vollständige Prüfung der gespeicherten Ergebnisse findet keine Regelverletzung.

**Messbarer Standardvorteil von CP-SAT:** 0,5 h mehr Wiederherstellung des
Ausfalls, zusätzlich 1,0 h Verbesserung alter Lücken, insgesamt 1,5 h mehr
Bedarfsdeckung und 80,00 EUR weniger nominale Plankosten gegenüber der einfachen
Methode. Dafür zwei statt einer Zuweisungsänderung und längere Rechenzeit.
Der Vorteil wird bereits in Stufe 1 mit 13,5 s Limit erreicht; diese Stufe bleibt
FEASIBLE, Ziel 4, Schranke 0. Bessere Wiederherstellung ist damit nicht ausgeschlossen.

`restored_hours=3,0` bei CP-SAT enthält hier 2,0 h echte Ausfallwiederherstellung
plus 1,0 h alte Lückenverbesserung. **Die Gesamtlücke von 1.263,5 h bedeutet
keine vollständige Reparatur:** eine neue Stunde bleibt an anderen Zeitpunkten offen.

## Reproduzierbarkeit, Prüfungen und Grenzen

Ausführen aus dem Projektordner; jeder Ausgabeordner muss neu sein:

```powershell
$env:PYTHONHASHSEED='0'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
.\.venv\Scripts\python.exe scripts/investigate_phase4.py --output reports/phase4/meine_untersuchung
.\.venv\Scripts\python.exe scripts/probe_phase4_search.py --output reports/phase4/meine_suchdiagnose
.\.venv\Scripts\python.exe scripts/probe_phase4_search.py --mode original-budget --output reports/phase4/mein_originalbudget
.\.venv\Scripts\python.exe -m pytest -q tests/test_replanning.py tests/test_phase4_integration.py tests/test_phase4_investigation.py
```

Messartefakte:

- [Standardläufe und Kandidaten](../reports/phase4/investigation_20261116/summary.json)
- [Längere Suche und Diagnose](../reports/phase4/search_probe_20261116/presolve_same_model/cp_sat_repair/result.json)
- [Diagnose mit ursprünglichem Budget](../reports/phase4/search_original_budget_verified_20261116/presolve_original_budget/cp_sat_repair/result.json)

Die Verfahrenszeiten enthalten Modellaufbau und unabhängige Nachprüfung.
CP-SAT nutzt den einfachen Plan als Start-/Rückfallplan; seine angegebenen Zeiten
enthalten die vorherigen 4,6–4,7 s für Greedy nicht. Die gemeinsame Rekonstruktion
der Prognosebasis und des Kandidatenraums dauerte im Standardlauf weitere 18,84 s.
Die Kandidatenanalyse und Exportprüfung kommen im Untersuchungsrunner hinzu.
Zeitbegrenzte Lösungen, insbesondere die Zahl der Änderungen, können je nach
Rechnerlast schwanken. Ein Worker und Seed 42 garantieren keine identischen
Zwischenstände bei einem Wandzeitlimit.

Die Modelle erlauben nur vorhandene Vorlagen im Ausfallzeitraum und veränderbare
Originalzuweisungen. Bereits begonnene, betroffene und außerhalb der betroffenen
Filiale liegende Dienste bleiben fest. Ein Stundenbudget wird durch Krankheit
nicht freigegeben. Der Bekanntgabezeitpunkt des Originalplans bleibt die
dokumentierte Rekonstruktionsannahme **11.11.2026, 12:00 Uhr**.

Vollständige bestätigte Vor- und Folgewochen fehlen. Keine Ergebnisse sind eine
betriebliche oder rechtliche Einsatzfreigabe; `legally_released=false` bleibt
unverändert. Nominalkosten sind keine vollständigen Arbeitgeberkosten und keine
Entgeltfortzahlungsberechnung. Die Aussagen beziehen sich auf das gespeicherte
Projektprofil, nicht auf eine neue juristische Bewertung seiner Regeln.

Neue Tests prüfen den tatsächlich betroffenen M0001-Dienst, die fehlende zulässige
reine Hinzufügung und den realen M0159-Ersatz einschließlich CP-SAT-Nachprüfung.
Bestehende Testdateien und Assertions werden nicht geändert. Der abschließende
Prüfstand und der Hash-Abgleich aller zuvor vorhandenen Eingaben stehen in
`reports/phase4/investigation_20261116/final_verification.json`.

Die ersten beiden Diagnoseprozesse markierten auch zeitgleich neu angelegte
Berichts-/Testdateien als Integritätsabweichung und endeten nach vollständigem
Ergebnisexport mit einer Assertion. Die ursprünglichen Integritätsdateien bleiben
als Laufnachweis erhalten. Der abschließende Abgleich unterscheidet Änderungen
vorhandener Eingaben von neuen Untersuchungsdateien; der neue Runner tut dies
ebenfalls. Ein weiterer früher Diagnoseanlauf endete vor dem Solve durch einen
behobenen Argumentnamenfehler und lieferte kein verwendetes Ergebnis.
