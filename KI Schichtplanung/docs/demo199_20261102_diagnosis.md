# Erweiterter Personalbestand (199 Mitarbeitende): Diagnose für 02.–08.11.2026

**Datierte Diagnose für die ausdrücklich genannte Testwoche.** Die hier
beschriebenen Eingabewidersprüche sind keine allgemeine Aussage über andere
Wochen. Die Schnell-Demo für 23.–29.11.2026 ist ein gesonderter geprüfter Lauf.
Aktuelle Bedienung und [technische Zuordnung](../README.md#technische-zuordnung)
stehen in der [Projektanleitung](../README.md).

## Ergebnis

Mit den aktuellen Eingaben für den Erweiterten Personalbestand (199 Mitarbeitende) und **zwingenden vertraglichen Wochenuntergrenzen**
ist diese Woche widersprüchlich. Das lässt sich ohne Solver nachweisen. Genehmigte
Abwesenheiten werden im Programm an ihren tatsächlichen Kalendertagen berücksichtigt.
Die synthetischen Gutschriften, Reserven und Randdienste werden dagegen aus der
Vorlage ab 23.11.2026 auf die gewählte Woche verschoben. Die Gutschriften werden
nicht aus den tatsächlichen Urlaubseinträgen einer beliebigen anderen Woche neu berechnet.

Die folgende Schranke zählt jeden nicht vollständig gesperrten Tag großzügig mit
dem gesamten konfigurierten Tageslimit (acht Stunden für Erwachsene), addiert
die vorhandenen Zeitgutschriften und begrenzt durch die Wochenobergrenze. Teilweise
Verfügbarkeit, Qualifikationen, Ruhezeiten, Schulzeiten und Dienstgeometrien können
die erreichbaren Stunden weiter reduzieren, niemals diese Schranke erhöhen.
Die Rechnung ist kein gelockerter oder neu erzeugter Plan.

| Personal | Verbindliche Untergrenze | Höchstens anrechenbar, großzügige Schranke | Enthaltene Gutschrift |
|---|---:|---:|---:|
| M0009 | 38 h | 24 h | 0 h |
| M0024 | 40 h | 24 h | 0 h |
| M0054 | 40 h | 24 h | 8 h |
| M0056 | 35 h | 24 h | 0 h |
| M0117 | 26 h | 0 h | 0 h |
| M0156 | 25 h | 24 h | 0 h |

Beispiel M0117: genehmigter Urlaub 02.–06.11., keine Wochenendfreigabe und keine
Zeitgutschrift. Die Untergrenze von 26 Stunden kann nicht erfüllt werden.
Die reine Kandidatenaufbereitung für diese Woche liefert für M0117 ebenfalls
null zulässige Dienste; insgesamt existieren 768.383 Kandidaten. Es wurde kein
Solver oder Optimierungsheuristiklauf für diese Diagnose gestartet.

## Einordnung von NO_VALID_PLAN

`c10_week_search.plan_week` gibt diesen Status zurück, wenn die aus den Teilmodellen
zusammengestellten Dienste die unabhängige Prüfung mit Vertragsuntergrenzen nicht
bestehen. Der Status allein bedeutet weder global bewiesene Unlösbarkeit noch
eindeutig Zeitlimit. Startreparaturen und Wochenmodelle können mit eingeschränkten
Kandidatenpools arbeiten; deren INFEASIBLE gilt nur für das jeweilige Teilmodell.
UNKNOWN ist ohne vollständige Laufdiagnose kein eindeutiger Zeitlimitnachweis.

Ein gespeichertes Ergebnis mit vollständigen Solver-Statusprotokollen speziell
für den fehlgeschlagenen November-2-Lauf wurde in den vorhandenen Diagnose- und
E2E-Dateien nicht gefunden. Ein historischer Solverstatus oder eine genaue
Abbruchzeit wird deshalb nicht behauptet. Der oben belegte Eingabewiderspruch
gilt unabhängig vom Zeitlimit. Er liegt vor der eigentlichen Suche; ein längerer
Lauf behebt ihn nicht. Ein Python-/Importfehler ist durch NO_VALID_PLAN nicht belegt.

## Vergleich mit erfolgreichem echtem Streamlit-E2E-Lauf

Die lokale, von `test_dual_scenarios_e2e.py` gespeicherte Datei
`.pytest_cache/demo199_fresh_diagnostic.pkl` enthält die Woche **23.–29.11.2026**.
Die aktuellen rekonstruierten Eingabefingerabdrücke dieser Woche stimmen exakt mit
diesem erfolgreichen Lauf überein (Personalversion, Datum/Planungszeitpunkt,
Regelprofil, Nachfrage und Wochenkontext). Der zugehörige Bericht liegt lokal unter
`reports/dual_scenarios/demo199_e2e.json`. Diese lokalen Diagnoseartefakte werden
nicht als neue Referenzpläne eingebunden.

| Merkmal | 02.–08.11.2026 | Erfolgreicher E2E-Lauf 23.–29.11.2026 |
|---|---|---|
| Personalpool | 199, davon 26 synthetische Kräfte | 199, davon 26 synthetische Kräfte |
| Tatsächlich eingeplant | Kein gültiger Plan vorhanden | 171, darunter alle 26 synthetischen Kräfte |
| Nachfragebedarf | 4.202 Personalstunden | 4.214 Personalstunden |
| Harte Vertragsuntergrenzen | aktiviert | aktiviert |
| Regelprofil, Produktivität, Mindestbesetzung | identisches Profil; 6; 2 | identisches Profil; 6; 2 |
| Reserve | 57 h, auf diese Woche verschoben | 57 h, datierter Vorlagenkontext |
| Zeitgutschriften | 110,25 h, Vorlagenwerte | 110,25 h, Vorlagenwerte |
| Eingehende Randdienste | vier, ab 01.11., sechs Arbeitsstunden innerhalb der Woche | vier, ab 22.11., sechs Arbeitsstunden innerhalb der Woche |
| Genehmigte Abwesenheiten der Originalkräfte | unverändert datiert; die obigen Konflikte wirken in dieser Woche | andere Kalenderwoche; obige Schranken verhindern hier keine Lösung |
| Ergebnis | Eingabewiderspruch mit aktuellen zwingenden Untergrenzen | 100 % Abdeckung und null geprüfte Personalregelfehler im gespeicherten Lauf |

Experimentelle Gültigkeitsdaten und die synthetischen Vertragsdaten werden vom
bestehenden Adapter mit der Wochenvorlage verschoben. Die Originalverträge und
genehmigten Abwesenheiten werden nicht entsprechend umdatiert. Qualifikations- und
Verfügbarkeitsanforderungen bleiben zwingend. Die vorhandenen Reserve-/Randdienste
bestehen für beide Wochen die bestehende Vorprüfung; auch ein pauschales Überschreiten
der individuellen Wochenobergrenzen durch die Untergrenzen wurde nicht gefunden.
Der erfolgreiche Lauf hat zusätzliche zeitlich begrenzte Muster-/Dienstverbesserungen
ausgeführt; sein Ergebnis ist keine Garantie für eine andere Woche oder einen neuen Lauf.

Die Kennzahl `contract_shortfall_hours` des erfolgreichen Laufs vergleicht geplante
Arbeitsstunden mit nominalen Vertragszielen. Sie ist nicht identisch mit einer
Verletzung der harten, einschließlich Gutschriften/Reserve geprüften Untergrenzen.

## Bedienung und Voraussetzungen

- Die Vorlage ab 23.11.2026 ist als erfolgreich geprüfter Test mit erweitertem Personalbestand belegbar.
- Für 02.11. sind fachlich bestätigte, zu den tatsächlichen Abwesenheiten passende
  Wochenangaben erforderlich. Zusätzliche Kräfte können die persönliche Untergrenze
  einer gesperrten Person nicht erfüllen. Gutschriften dürfen nicht erfunden werden.
- Untergrenzen werden nicht automatisch abgesenkt oder deaktiviert. Eine bewusste
  Änderung dieser Einstellung wäre ein anderes Szenario und kein Nachweis für das
  unveränderte Szenario.
- Die UI prüft die konservativen Widersprüche vor dem Start der Optimierung,
  zeigt konkrete Personen und Stunden und bewahrt den Hinweis nach dem UI-Neustart.
- Ohne gültiges Ergebnis erscheinen keine Erfolgsmeldungen oder erfundenen Kennzahlen.
  Die tatsächlich vorhandenen Suchdiagnosen bleiben im technischen Bereich sichtbar.

Regressionstests: `tests/test_demo199_diagnostics.py`.
