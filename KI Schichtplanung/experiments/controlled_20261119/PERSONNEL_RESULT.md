# Geprüfter synthetischer Personalstand

**Historischer Versuchsbericht vom 19.11.2026, keine aktuelle Bedienanleitung.**
Die technischen Varianten in der Tabelle sind damalige Experimente mit
angepassten Profilen. Sie sind von den drei heutigen Personalbeständen und deren
geprüfter Planwoche zu unterscheiden. Aktuelle Bedienung und
[technische Zuordnung](../../README.md#technische-zuordnung) stehen in der
[Projektanleitung](../../README.md). Messwerte bleiben unverändert.

11 Personalszenarien, 12 Planvarianten, 148 unabhängig geprüfte Exporte,
48 bestandene Regressionstests. Genau dieselben 173 IDs; 143 Personen im
empfohlenen Grundplan. k=6, Prognosen und Öffnungszeiten unverändert.

Empfohlener weiterer Prüfstand: `operational_personnel_runs/20261119T223646_210170Z/R11_operational_selection`.
Er verwendet die bereinigten angepassten Personalprofile und eine überprüfte Kombination
bereits gerechneter Filialpläne: F01/F03 aus `C9`, F02/F04 aus `C10`. Keine neuen
Solveraufrufe für die Auswahl; keine globale Optimalität.

| Plan | Gesamtdeckung | Mengenlücke | KASSE | KUECHE | Minimum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gespeicherte Ausgangsbasis | 83,84% | 678,5h | 44,5h | 38h | 60,5h |
| Experimentvariante `C9`, frische Wochenplanung | 90,17% | 412,5h | 12h | 13,5h | 8,5h |
| Experimentvariante `C10`, mengenstärkste Bestätigung | 90,67% | 391,5h | 11h | 17h | 10h |
| R11, Betriebsabwägung | 90,19% | 412h | 12h | 12,5h | 8,5h |
| Greedy mit denselben R11-Daten | 88,63% | 477,5h | 11h | 14h | 10h |

R11: 63.808 EUR Stundenlohnkosten, 4.094,5 Nettoarbeitsstunden, 57 gehaltene
Reservestunden. Alle drei Krankheitsfälle vollständig bis zum eigenen
Grundplanniveau wiederhergestellt; beim Dreifachausfall ein begrenzt veränderter
Grunddienst. Der Grundplan bleibt unvollständig. 95% und100% wurden nicht erreicht.

Die Personaldatei enthält gegenüber ORIGINAL 204 Änderungsdatensätze bei97 IDs:
144 Verfügbarkeitsänderungen (142 neue Zeilen,2 Updates),16 Qualifikationen,
31 Obergrenzen,8 Nacht- und5 Wochenendzusagen. Die kumulative Bereinigung
entfernte42 entbehrliche Änderungen und senkte11 Obergrenzen weiter ab.
Das beweist keine globale Minimalität. Minderjährige, Urlaub, Schule,
Abrufvereinbarungen und gesetzliche Schutzparameter blieben unverändert.

Vollständiger Bericht A–G und Szenarienvergleich:
`personnel_review/20261119T223831_623339Z/ABSCHLUSSBERICHT.txt` und
`personnel_review/20261119T223831_623339Z/scenario_comparison.csv`.

Exakte ursprüngliche Excel-Blätter, Zelladressen und Alt-/Neuwerte:
`operational_personnel_runs/20261119T223646_210170Z/R11_operational_selection/excel_changes_cumulative.csv`
und gleichnamige JSON-Datei. Die Original-Excel wurde ausschließlich gelesen.
`held_reserve.json` ist zusätzlich nötig; Verfügbarkeit allein ist keine Reserve.

Der nach den fertigen C9/C10-Läufen aufgetretene reine Berichtsfehler bei neuen
Qualifikationszeilen wurde mit Regressionstest behoben. `failure.json` bleibt
erhalten; `report_finalization.json` dokumentiert die erneute unabhängige Prüfung
aller26 dortigen Exporte ohne Solverwiederholung. Die alte Runnerfassung ist als
`runner_before_report_fix.py` gesichert. Der produktive Solver blieb unverändert.

Keine produktive Freigabe: offene Besetzung, fehlende Nachbarwochen- und
individuelle Vertragsnachweise sowie unbestätigte synthetische Zusagen.
Alle18.209 geschützten Dateien blieben unverändert. Keine Git-Befehle.
