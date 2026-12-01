# Kontrolliertes synthetisches Experiment (keine produktive Übernahme)

**Historische technische Versuchsanleitung vom 19.11.2026, keine Anleitung zur
aktuellen Streamlit-Oberfläche.** Für Installation, die drei Personalbestände,
Planverwaltung und Krankheitsausfall gilt die [Projektanleitung](../../README.md).
Die [technische Zuordnung](../../README.md#technische-zuordnung) erläutert die
älteren Szenariokürzel. Datierte Versuchsvarianten und ihre Ergebnisse sind von
den heutigen Auswahlmöglichkeiten zu unterscheiden.

Alle Programme und Ausgaben dieses Experiments bleiben in diesem Ordner.
Originalquellen, SQLite, Modelle, produktive Konfiguration, bestehende Tests und
Berichte werden nicht verändert. Der Runner prüft diese Dateien vor/nach jedem
Lauf per SHA-256. Er liest SQLite mit `mode=ro&immutable=1` und verwendet die
gespeicherten 168 RF-Prognosefenster (01.11.2026 als Prognosestichtag).

## Gesondertes Regelprofil

* Erwachsene: maximal 480 Netto-Minuten pro Dienst/Arbeitsperiode und zusätzlich
  pro Kalendertag; 660 Minuten ununterbrochene Ruhe nach jedem Dienst. Damit
  gehören getrennte Dienste nur nach vollständiger Ruhe zu neuen Arbeitsperioden.
  Keine pauschale zusätzliche 1440-Minuten-Startsperre. Keine geteilten Dienste.
* Maximal 2880 Minuten/Woche, persönliche Vertrags-/Abrufobergrenzen, höchstens
  sechs berührte Kalendertage. Alle bisherigen Pausen- und Qualifikationsgrenzen.
* Bei Sonntagsarbeit mindestens 2100 zusammenhängende arbeitsfreie Minuten
  vollständig innerhalb der Testwoche, die einen vollen Kalendertag Montag–Samstag
  enthalten. Beginn auf dem 15-Minuten-Raster; die zusätzlichen elf Stunden dürfen
  vor/nach diesem Tag liegen. Genehmigte Abwesenheit zählt konservativ nicht als
  Ersatzruhe. Das ist eine konservative Projektannahme. Kein Ausweichen in ungeprüfte
  Nachbarwochen. Vor-/Folgewochen und Jahres-Sonntage fehlen: keine Rechtsfreigabe.
* Alle Minderjährigen bleiben ausgeschlossen; Urlaub, Schule, Nacht-/Wochenend-
  bereitschaft, Stammfilialen und Abrufankündigungen werden nicht gelockert.
* Synthetische Reservefenster sind vorab freiwillig bestätigte Ersatzverfügbarkeit,
  keine behauptete reale Rufbereitschaft. Sie werden nicht als reguläre Deckung
  gezählt. Regulärer Plan plus gleichzeitige vollständige Aktivierung sämtlicher
  Reservefenster muss bereits die Personalregeln erfüllen. Das schützt auch Ruhe,
  Wochenbudget, Kalendertage und Ersatzruhe um die Reserve herum.
* Mangels historischer Urlaubsstunden wird eine explizite konservative synthetische
  Zeitgutschrift verwendet: genehmigte Abwesenheit auf ursprünglichen verfügbaren
  Starttagen verbraucht die mögliche Tagesnettozeit (maximal 8h), insgesamt gedeckelt
  auf die persönliche Wochenobergrenze. Diese Annahme ist kein Originaldatum und
  keine rechtliche Feststellung; sie verhindert doppelte Nutzung bezahlter Zeit.

Rechtsquellen: ArbZG §§3–5,11; JArbSchG; TzBfG §12. Einordnung des Startabstands:
NRW-Durchführungserlass ArbZG vom 30.12.2013, Erläuterungen zu §3:
https://www.komnet.nrw.de/KomNet/files/29129/requ/durchfuehrung_arbzg_2013.pdf
Die Vertrags-/Tarifauslegung und Bereitschaftsklassifikation bleiben ungeklärt.

## Reproduktion

Im Projektordner mit vorhandener Umgebung, ohne Installation:

```
.venv/Scripts/python.exe -B experiments/controlled_20261119/run.py
```

Ausgeführter Hauptvergleich einschließlich zweier k=6-Ablationen:

```
.venv/Scripts/python.exe -B experiments/controlled_20261119/test_experiment.py
.venv/Scripts/python.exe -B experiments/controlled_20261119/run.py --seconds 60 --repair-seconds 15 --ablations
```

`--seconds` ist das CP-SAT-Verfahrensbudget je Filiale einschließlich Modellaufbau
(ein letzter bereits gestarteter Modellaufbau kann geringfügig überziehen). Zuerst
wird das Gesamtmodell mit höchstens fünf Solver-Sekunden versucht. Anschließend
werden innerhalb desselben Budgets Gruppen von vier Mitarbeitenden optimiert,
während die anderen Dienste fest bleiben. Alle Versuche verwenden dieselbe
vollständige Kandidatenfamilie; in einer Nachbarschaft ist nur die Variablenauswahl
eingeschränkt. Globale Abdeckung, Personalregeln und alle Grundplananker werden
weiter geprüft. Lokales `OPTIMAL` wird niemals zum globalen Optimum umgedeutet.
Grundplanung innerhalb jeder Teilsuche:
zuerst Personalunterdeckung, danach Pflichtrollenlücken, danach nominale Lohnkosten.
Die erste Stufe erhält 65 % des Teilbudgets, die zweite 65 % des verbleibenden Budgets.
Greedy wird als zulässiger Start- und Rückfallplan verwendet; `UNKNOWN` bleibt
sichtbar und wird niemals als `FEASIBLE` umetikettiert. Eine frühere zulässige
CP-Lösung bleibt bei späterem `UNKNOWN` erhalten; die letzte Suchantwort steht separat.
Rollen- und Mindestbesetzungslücken werden offen ausgewiesen, statt einen teilweise
besetzten Plan als betrieblich freigabefähig auszugeben.

Hauptvariante: vorhandene gezielte Anpassungen plus sieben temporäre
Vertragsobergrenzen, zehn Schulungsprofile, 48h vorreservierte Ersatzverfügbarkeit.
`--ablations` prüft bei k=6 denselben Datensatz ohne die sieben Obergrenzenänderungen
und separat mit zusätzlicher 1440-Minuten-Startsperre. Die Ablationen verändern keine
andere Annahme. Die Resultate sind zeitbegrenzte Suchergebnisse; kleine Unterschiede
zwischen Ablationen sind ohne Optimalitätsbeweis keine kausalen Kapazitätsnachweise.
`--extended` bietet zusätzlich eine ausdrücklich optimistische, breitere
Verfügbarkeitssensitivität aus dem vorhandenen Szenarioentwurf. Sie gehört nicht
zum Standardlauf und wird nicht zur Erreichung einer Zielquote nachgeschoben.

Fünf unveränderte Dienste aus dem gespeicherten Phase-3.2-Plan werden als feste
Vergleichsanker übernommen (M0001, M0136, M0138, M0139). Damit sind die geforderten
Krankheitstests auf jedem Grundplan tatsächlich wirksam. Das ist eine bewusst
eingeschränkte Kandidatenfamilie, keine freie globale Personaloptimierung.
Pro Grundplan beider Methoden werden alle drei Ausfälle vom 18.11.2026 12:00 bis
19.11.2026 12:00 simuliert, Meldung 18.11. 10:00. Beide Reparaturverfahren erhalten
dieselben zulässigen Zusatzdienste. Sämtliche Grunddienste bleiben fest; nur
Zusatzdienste sind erlaubt. Das schützt andere Schichten, begrenzt aber die
Reparaturoptimierung. Die vollständigen ursprünglichen Dienste kranker Personen
bleiben als Stunden-/Ruhereservierung bestehen; nur gesunde Arbeitsintervalle
zählen zur Deckung. Neue Abrufdienste müssen die Frist ab dem Meldezeitpunkt
einhalten. Reserveaktivierung wird nicht doppelt auf das Budget gerechnet.

Die unabhängige Prüfung in `audit.py` arbeitet auf exportierten Zeitstempeln,
rekonstruiert Verfügbarkeit/Pausen/Nettozeit/Deckung und prüft Personenregeln ohne
Aufruf der Solver-, Greedy- oder Kandidatenprüffunktionen. Gemeinsame Grenzwerte
stehen in `rules.py`. Adversariale Tests prüfen die Übereinstimmung. Die
Prüffunktionen von Audit/Engine werden nicht gegenseitig als Orakel verwendet.

Ergebnisdateien je Lauf:

* `manifest.json`: Versionen, Parameter, Quell-/Personen-/Prognosehashes und Annahmen.
* `*_personnel.json`, `*_personnel_changes.json`, `*_leave_credits.json`: exakter
  temporärer Datensatz und einzelnes Änderungsprotokoll; Urlaubszeitgutschrift 102h.
* `*_greedy.json`, `*_cp_sat.json`: Dienste einschließlich Pausen, effektiver Arbeit,
  Filialkennzahlen, Reserve, Audit, Vertragsunterschreitungen und Solverstufen.
* `*_coverage.csv`: jede geöffnete Viertelstunde samt Personal-/Rollenlücken.
* `diagnostics_*`: optimistische Stunden- und Zeitfensterschranken. Sie liefern
  keine vollständige Ursachenzerlegung; gegenseitige Konkurrenz ist nicht aufgelöst.
* `base_summary.csv`, `repair_summary.csv`, `summary.json`, `REPORT.txt`: Vergleich
  und deutschsprachiger Abschlussbericht A–F; dieser wird auch in der Konsole ausgegeben.
* `protected_before.json`, `protection_check.json`: SHA-256-Schutz einschließlich
  sämtlicher Dateien unter raw/interim/processed und unverändertem Git-Index.

Nicht eingesetzte Erwachsene und rechnerisch freie Vertragsstunden sind nicht
automatisch kurzfristig verfügbare Reserve. Daher werden diese Größen getrennt
von den 48h tatsächlich im Modell freigehaltenen Reservefenstern angegeben.
Vertragsuntergrenzen bleiben wie im produktiven Ausgangsprofil weiche Ziele und
werden je Person offengelegt. Lohnkennzahlen sind reine Nettozeitkosten; bei
Krankheit wird zusätzlich die nominell reservierte Lohnsumme ausgewiesen.

## Fachliche Einordnung, geprüft am 19.11.2026

ArbZG §§3–5 sehen Arbeitszeit-, Pausen- und Ruhegrenzen vor. Der zitierte
NRW-Durchführungserlass erläutert zu §3, dass eine erneute Arbeitsaufnahme vor
Ablauf von 24 Stunden bei eingehaltenen Mindestruhezeiten möglich ist. Das trägt
die Untersuchung ohne pauschale Startsperre, ersetzt aber keine Prüfung des
anwendbaren Tarif-/Vertragsrechts oder der vollständigen Arbeitszeithistorie.
Der Entwurf mit einem beliebigen 35h-Block war für den Ersatzruhetag zu ungenau;
das Experiment verlangt nun zusätzlich einen vollständigen freien Werktag.
ArbZG §11 verlangt außerdem jahresbezogene freie Sonntage, die hier nicht
belegt werden können. TzBfG §12 verlangt für neue Abrufarbeit grundsätzlich eine
Vorlauffrist und Referenzzeiten; eine Krankheit hebt diese Anforderungen nicht auf.

Primärquellen:

* https://www.gesetze-im-internet.de/arbzg/__3.html
* https://www.gesetze-im-internet.de/arbzg/__4.html
* https://www.gesetze-im-internet.de/arbzg/__5.html
* https://www.gesetze-im-internet.de/arbzg/__11.html
* https://www.gesetze-im-internet.de/tzbfg/__12.html
* https://www.komnet.nrw.de/KomNet/files/29129/requ/durchfuehrung_arbzg_2013.pdf

Keine Variante erhält `legally_released=true`. Auch 100 % Bedarfsdeckung wäre
ohne die fehlenden Nachweise keine rechtliche oder betriebliche Freigabe.

## Abgeschlossener Lauf

Ergebnisse: [runs/20261119T094306_631684Z/ABSCHLUSSBERICHT.txt](runs/20261119T094306_631684Z/ABSCHLUSSBERICHT.txt).
17 bestandene Tests, 44 unabhängig aus JSON geprüfte Pläne, 18.209 geschützte
Dateien und unveränderter Git-Index. Hauptvergleich:

| k | Bedarf h | CP-SAT gedeckt h | CP-SAT Quote | Greedy Quote | CP-SAT offen h | CP-SAT Kasse/Küche offen h |
|---|---:|---:|---:|---:|---:|---:|
| 6 | 4198 | 3521 | 83,87 % | 82,10 % | 677 | 49 / 53,5 |
| 7 | 3661 | 3239 | 88,47 % | 87,08 % | 422 | 45,5 / 50,5 |
| 8 | 3246 | 2965 | 91,34 % | 90,36 % | 281 | 55 / 41,5 |

Alle Hauptpläne `FEASIBLE`, kein globaler Optimalitätsbeweis. CP-SAT deckt mehr
Personalstunden, hat in diesem Lauf aber **mehr Pflichtrollenlücken als Greedy**.
Die Mengenpriorität ist damit eine verbleibende fachliche Schwäche. Alle Pläne
bleiben betrieblich unvollständig; null Personalregelverletzungen ist keine
Aussage über vollständige Mindest-/Rollenbesetzung oder Rechtskonformität.

Der gezielte temporäre Datensatz enthält 48 zusätzliche Verfügbarkeitszeilen,
13 Rollenfreigaben für zehn Personen und sieben Obergrenzenänderungen (+43h/Woche).
Das ist ausschließlich hypothetisch. Die Variante ohne Obergrenzenerhöhungen
findet zeitbegrenzt sogar 3527,5h Deckung: kein gesicherter Übernahmegrund für
pauschale Erhöhungen, ebenso kein Nachweis, dass größere Obergrenzen schaden.

Auf den CP-SAT-Grundplänen bleiben nach CP-Ersatz zusätzliche Personal-/Rollenstunden:

| Fall | k=6 | k=7 | k=8 |
|---|---:|---:|---:|
| M0001 | 1,5 / 0 | 2 / 1 | 0 / 0,5 |
| M0136 | 0 / 0 | 0 / 0 | 0 / 0 |
| M0136 + M0138 + M0139 | 1 / 0 | 1 / 1 | 0 / 0 |

Andere Viertelstunden verschlechtern sich in keinem Krankheitstest. Die
vollständigen Vergleichsergebnisse auf beiden Grundplänen stehen im Bericht
und in `repair_summary.csv`; ein Vorteil des Grundplans ist nicht automatisch
ein Vorteil bei jedem Krankheitsfall.

Die Zusatzvariante mit 24h-Startsperre ist unter identischer Reserve **INFEASIBLE**:
M0137 hat Mittwoch 15–21 Uhr und Donnerstag 08–12 Uhr zugesagte Reserve. Die 11h
Ruhe passen, die Starts liegen aber nur 17h auseinander. Kein Reservefenster
wurde zur Bereinigung entfernt. Der ursprünglich laufende Runner stoppte
korrekt an dieser Vorprüfung. `failure.json` bleibt als Nachweis erhalten.
`finalize.py` setzte die Berichterstellung aus unveränderten, bereits fertigen
Exporten fort und erbrachte den CP-SAT-Festteilbeweis. `continuation.json`
dokumentiert diesen Schritt und die Quellstände. Der aktualisierte Runner
protokolliert solche Profilablehnungen und setzt andere Varianten fort.

Erneute unabhängige Prüfung eines neuen, noch nicht verifizierten Ergebnisordners:

```
.venv/Scripts/python.exe -B experiments/controlled_20261119/verify_exports.py experiments/controlled_20261119/runs/<neuer-Lauf>
```

Die Prüfung überschreibt keine vorhandenen Nachweise. Zwei frühere technische
Probeläufe sind mit `ABORTED.json` als unvollständig gekennzeichnet und gehören
nicht zum Ergebnisvergleich. Es wurden keine produktiven Dateien übernommen.

## Zusätzlicher Vergleich: Pflichtrollen zuerst

`role_strategy.py` ergänzt eine Strategie mit lexikografischer Reihenfolge:
Pflichtrollenlücken, Mindestbesetzungslücken, übrige Mengenunterdeckung, nominale
Lohnkosten. Dieselbe Reihenfolge gilt für Modellziele, Lösungsvergleich und die
Auswahl der Mitarbeitergruppen. Die alte Implementierung in `engine.py` bleibt
unverändert. Der gespeicherte temporäre 173-Personen-Datensatz wird bytegenau
übernommen; es werden keine weiteren Qualifikationen oder Verfügbarkeiten ergänzt.

```
.venv/Scripts/python.exe -B experiments/controlled_20261119/test_roles.py
.venv/Scripts/python.exe -B experiments/controlled_20261119/compare_roles.py --seconds 60 --repair-seconds 15
```

Neue Ergebnisse entstehen ausschließlich unter `role_runs/<UTC-Zeitstempel>`.
Beide Strategien erhalten dieselben Kandidaten, denselben frisch berechneten
Greedy-Startplan und je Filiale 60 Sekunden Verfahrensbudget. Die Reihenfolge
alt/neu wechselt zwischen k=6, 7, 8. Gemeinsame Vorbereitung ist getrennt;
Greedy-Zeit wird beiden Methoden zugerechnet. Ein einzelner Zeitlauf erlaubt
keinen statistischen oder globalen Optimalitätsnachweis.

Die neue Suche führt zuerst eine CP-SAT-Rollenoptimierung bei festen Dienstzeiten
durch, versucht dann das Gesamtmodell und verwendet anschließend rollenorientierte
Nachbarschaften mit vier freien Mitarbeitenden. Ein abschließender Rollenschritt
nutzt verbleibende Zeit. Lokales `OPTIMAL` ist immer auf den jeweiligen Teilraum
beschränkt; der volle Strategieplan wird ohne globalen Nachweis nur `FEASIBLE`.

Die sieben diagnostizierten Umwidmungen werden zusätzlich auf dem gespeicherten
k=6-Plan exportiert und unabhängig geprüft. Dieser isolierte Nachweis wird vom
frischen Strategievergleich getrennt, damit die erwarteten 17h nicht mit einem
anderen zeitbegrenzten Ausgangsplan vermischt werden.

Alle drei Krankheitsfälle werden auf beiden frischen Grundplänen geprüft. Beide
Grundplanvarianten erhalten dafür dieselbe neue Reparaturzielfunktion: zusätzliche
Rollen-, Mindest- und Mengenlücken, danach Zuweisungsänderungen. Verglichen werden
reine Zusatzdienste und begrenzte Änderungen zukünftiger Grunddienste. Der zweite
Schritt erhält ein zusätzliches eigenes 15-Sekunden-Budget je betroffener Filiale;
seine gesamte Bearbeitungszeit wird separat protokolliert.

Maximal acht Grunddienste kommen für Änderungen infrage, höchstens zwei dürfen
tatsächlich entfallen/ersetzt werden. Beginn, Ende und Nettozeit dürfen sich um
höchstens 120 Minuten ändern, vorhandene Pausenendpunkte ebenfalls. Begonnene,
krankheitsbetroffene, ausdrücklich zugesagte und Abruf-Grunddienste bleiben
geschützt. Die fünf bisherigen Vergleichsanker bleiben ebenfalls fest. Neue
Abrufdienste müssen die Ankündigungsfrist ab der Krankmeldung einhalten.

Jede Viertelstunden-Unterdeckung und jede Pflichtrolle muss mindestens die bereits
erreichte Deckung der Ergänzungsvariante behalten; überschüssige Besetzung über
dem Bedarf ist kein zusätzliches Erhaltungsziel. Reguläre Dienste plus vollständige
Reserveaktivierung müssen weiterhin alle Personalregeln erfüllen. Krankheit gibt
kein neues Budget aus den unveränderten kranken Grunddiensten frei.

`audit_roles.py` ergänzt die vorhandene unabhängige Prüfung um Kostenrekonstruktion,
Schutz bestehender Dienste, Bewegungsgrenzen und Deckungsuntergrenzen. Jeder Export
wird erneut von der Festplatte gelesen. Alle früheren Experimente und produktiven
Dateien werden zusätzlich per Hash auf unveränderten Inhalt geprüft.

## Kombinierte Strategie: Mengenplan plus sicherer Rollenschritt

`hybrid.py` stellt zwei getrennte Schritte bereit: `plan_then_roles` ruft zuerst
unverändert `engine.optimize_branch` auf und anschließend `postprocess`. Die
abgelehnte vollständige rollenpriorisierte Wochenstrategie wird nicht verwendet.

Der Rollenschritt fixiert Mitarbeitende, Filiale, Beginn, Ende, Pausen und Nettozeit
jedes einzelnen Dienstes. CP-SAT wählt genau eine zulässige Rolle pro Dienst.
Die fünf bisherigen Vergleichsanker und die Reserve bleiben unverändert.
Zusätzlich bleibt jede zuvor besetzte KASSEN-/KÜCHEN-Viertelstunde besetzt.
Mehrfachbesetzung oberhalb des Rollenminimums darf anderen Rollen zugeteilt
werden; die tatsächliche Gesamtpersonenzahl bleibt in jeder Viertelstunde exakt
gleich. Es werden keine Lücken zwischen Zeitfenstern oder Rollen verschoben.

```
.venv/Scripts/python.exe -B experiments/controlled_20261119/test_hybrid.py
.venv/Scripts/python.exe -B experiments/controlled_20261119/run_hybrid.py --role-seconds 5 --repair-seconds 15
```

Der kontrollierte Vergleich verwendet exakt die bereits unabhängig bestätigten
mengenorientierten Pläne `old_k6/7/8` aus `role_runs/20261119T105615_910146Z`.
Die Wochenplanung wird dafür nicht erneut ausgeführt. Dadurch sind Vorher/Nachher
wirklich dieselben Dienste. Alte Planungszeiten sind als frühere Messungen und
die zusätzliche Rollenlaufzeit als neue Messung gekennzeichnet; eine gemischte
Summe wird nicht als frisch gemessene Gesamtlaufzeit ausgegeben.

Die frühere Verbesserung von 23,5h wird nicht vorausgesetzt: Die neue Bedingung
verbietet auch einzelne neue Rollenlücken, die bei bloß kleinerer Gesamtsumme
sonst möglich wären. Der ursprüngliche k=6-Plan wird deshalb zusätzlich mit dieser
strengeren Bedingung geprüft. `OPTIMAL` bezeichnet ausschließlich die Rollenwahl
bei festen Diensten, niemals das globale Wochenoptimum.

Beide Grundplanvarianten erhalten erneut dieselben drei Krankheitsfälle und
dieselben Reparaturbudgets. Verglichen werden reine Zusatzdienste und die bereits
implementierten begrenzten Änderungen zukünftiger Dienste. Dieser getrennte
Krankheitsschritt darf Dienstzeiten innerhalb der dokumentierten Grenzen ändern;
die Rollennachoptimierung des Grundplans darf das ausdrücklich nicht. Alle
geschützten Dienste und die bereits erreichte Viertelstunden-/Rollendeckung werden
unabhängig nachgeprüft.

Ergebnisse entstehen in `hybrid_runs/<UTC-Zeitstempel>`. `audit_hybrid.py` prüft
Dienstgeometrie als Multimenge, exakte Personenzahlen, Kosten, Reserve und jede
Pflichtrollen-Viertelstunde unabhängig vom Modell. Alle Ergebnisse werden nach
Export erneut gelesen. `remaining_gaps.csv` enthält zeitliche Restlücken;
`recommendations.json` ausschließlich nicht umgesetzte Personalvorschläge.
Personalsnapshot, alte Implementierungen und bisherige Ergebnisse werden per
SHA-256 gegen Änderungen geschützt. Es werden keine Git-Befehle ausgeführt.

Parameter und Ergebnisse werden in einem neuen, niemals überschriebenen
`runs/<UTC-Zeitstempel>` abgelegt. Die JSON-Pläne enthalten alle Pausen. Vergleiche
verwenden dieselben Kandidaten, Regeln, Reserve- und Urlaubsannahmen. CP-SAT ist
zeitbegrenzt; FEASIBLE ist kein Optimalitätsbeweis. Unterdeckung und Pflichtrollen
werden separat bilanziert. Lohnkosten sind Bruttostundenlohn × produktive Nettozeit,
keine Arbeitgebergesamt- oder Bereitschaftskosten.

## Synthetische Zielpersonalbasis (weiterhin 173 IDs)

`run_personnel.py` prüft bei unverändertem k=6 sechs getrennte Szenarien:
frische Kontrolle, sechs konkrete Vorschläge, bis zu 24 zusätzliche Nacht- und
Wochenendfenster, bis zu 40 weitere bedarfsbezogene Fenster, anhand gemessener
Auslastung ausgewählte temporäre Obergrenzen und eine reduzierte Variante.
`personnel_scenarios.py` verändert nur experimentelle Snapshots. Zustimmung zu
Nacht/Wochenende, Urlaub, Schule, Abrufvereinbarungen und Minderjährige bleiben
unverändert. Die Reserve von M0012 wird ausdrücklich von Donnerstag 06–10 auf
06–12 erweitert; ab diesem Szenario werden 50 statt 48 Reservestunden gehalten.

Aufruf: `.venv/Scripts/python.exe -B experiments/controlled_20261119/run_personnel.py`
(Standard: 60 Sekunden je Filiale für unveränderte Mengenplanung, 5 Sekunden
Rollenwahl, 15 Sekunden je betroffener Filiale und Reparaturstufe). Greedy und
CP-SAT verwenden je Szenario dieselben Personen/Kandidaten/Anker/Reserve/Regeln.
CP-SAT startet aus dem jeweiligen Greedy-Plan, ohne Lösungstransfer zwischen
Szenarien; endliche Suche und Schwankungen begrenzen kausale Aussagen.

Ergebnisse: `personnel_runs/<UTC>/S*/`. Je Szenario werden Wochenpläne, alle drei
Krankheitsfälle, eine unabhängige Exportprüfung, Viertelstundendiagnosen und ein
kumulativer, zellgenauer Änderungsvorschlag zur ORIGINAL-Excel exportiert.
Die Excel wird ausschließlich gelesen, keine produktive Datei geschrieben.
Die bisherige Experimentbasis enthält bereits Personaländerungen; sie werden
in der kumulativen Excel-Liste mitgeführt. Das Entfernen von Änderungen beweist
nur deren Entbehrlichkeit für konkrete gefundene Pläne, keine globale Minimalität.
Wochenrand-Fragmente bleiben gesonderte technische Beschränkungen und werden
nicht durch verkürzte Mindestdienste oder geänderte Schutzregeln kaschiert.

`run_target_personnel.py personnel_runs/<UTC>` ist die nachgelagerte,
ausdrücklich bedingte Sensitivität: zehn einzeln benannte freiwillige
Nachtzusagen und fünf Wochenendzusagen Erwachsener, passende begrenzte
Schichtfenster, danach gemessen ausgelastete Obergrenzen bis höchstens 44h.
Diese Zustimmungen sind synthetische Annahmen und keine geänderten Schutzregeln.
Nach erneuter Bereinigung werden Obergrenzen auf tatsächlich benötigte halbe
Stunden abgesenkt. Falls bei M0001 weiterhin eine Mittwochslücke bleibt, wird
M0033 mit einem eigenen, vorab gebuchten Reservefenster und vollständig
reserviertem Wochenbudget getestet. Gehaltene Reserve zählt nie zur Grunddeckung.
Die zusätzliche Reserve wird über den optionalen `guard_override` des gemeinsamen
Experiment-Runners eingespeist; die Mengenplanung in `engine.py` bleibt gleich.
Ergebnisse entstehen getrennt in `target_personnel_runs/<UTC>`.

`run_final_personnel.py target_personnel_runs/<UTC>` ergänzt als getrennte
Verfügbarkeitssensitivität bis zu 64 weitere gemessen bedarfsbezogene Fenster.
M0167 hält Mittwoch 19–23 Uhr als Reserve; seine Obergrenze bleibt bei 9h,
also passen höchstens 5 reguläre Stunden daneben. Eine vorhandene dreistündige
M0033-Mittwochreserve wird bei gleicher Stundenzahl auf 12–15 Uhr ausgerichtet.
Die erste Experimentvariante `C9` wird frisch mit Greedy-Start gerechnet. Die bereinigte Variante entfernt
entbehrliche Änderungen einschließlich der älteren Experimentannahmen gegenüber
der ORIGINAL-Excel, reduziert Obergrenzen und bestätigt den bereinigten Datensatz
mit dem nachgewiesen zulässigen C9-Plan als zusätzlichem CP-Warmstart.
Diese zusätzliche Suchhistorie wird ausdrücklich ausgewiesen; die bereinigte Variante ist kein
unabhängiger Vergleich mit gleichem kumulativem Rechenbudget. In dieser Variante heißt die
Delta-Datei deshalb `changes_from_original.json`. Ergebnisse stehen getrennt
in `final_personnel_runs/<UTC>`. Keine Variante wird produktiv übernommen.

Der abgeschlossene Personalvergleich steht in [PERSONNEL_RESULT.md](PERSONNEL_RESULT.md).
Er dokumentiert auch die bewusste Abwägung zwischen90,67% Mengenabdeckung und
der empfohlenen90,19%-Betriebsvariante mit weniger Mindest-/Pflichtrollenlücken.
Der vollständige Bericht A–G, alle Zellvorschläge zur Original-Excel und die
unabhängigen Prüfungen sind dort verlinkt. Es gibt keine produktive Freigabe.
