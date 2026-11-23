"""Tables, shareable figures and German interpretation from actual Phase-5 runs."""
import os
import pandas as pd
import numpy as np
from .evaluation import summarize
from restaurant_planning.optimization.reporting32 import table


def document(output):
    forecast = pd.read_csv(output/'forecast_metrics.csv')
    planning = pd.read_csv(output/'planning_runs.csv')
    illness = pd.read_csv(output/'illness_runs.csv')
    forecast_times = pd.read_csv(output/'forecast_runs.csv')
    pvalues = ['required_staff_hours', 'covered_staff_hours', 'uncovered_staff_hours',
               'coverage_ratio', 'wage_cost_eur', 'unmet_minimum_hours', 'unmet_role_hours']
    ivalues = ['original_uncovered_hours', 'outage_added_gap_hours', 'outage_restored_hours',
               'additional_gap_hours', 'original_gap_improvement_hours', 'changed_assignments',
               'wage_cost_eur', 'seconds', 'warm_start_seconds', 'repair_seconds']
    ps = summarize(planning, ['branch_id', 'method'], pvalues)
    pt = summarize(planning[planning.branch_id == 'All'], ['method'], ['seconds'])
    ins = summarize(illness, ['scenario', 'method'], ivalues)
    ft = summarize(forecast_times, ['split', 'method'], ['seconds'])
    for name, frame in [('planning_summary', ps), ('planning_runtime', pt),
                        ('illness_summary', ins), ('forecast_runtime', ft)]:
        frame.to_csv(output/f'{name}.csv', index=False)
    plot(output, forecast, ps, pt, ins)
    comparisons = []
    for split in ['validation', 'test']:
        for branch in ['All', 'F01', 'F02', 'F03', 'F04']:
            scores = forecast[(forecast.split == split) & (forecast.branch_id == branch)].set_index('model')
            rf, mean = scores.loc['random_forest'], scores.loc['historical_mean']
            comparisons.append(dict(split=split, branch_id=branch, rf_mae=rf.mae,
                mean_mae=mean.mae, mae_improvement_percent=100*(mean.mae-rf.mae)/mean.mae,
                rf_rmse=rf.rmse, mean_rmse=mean.rmse))
    fc = pd.DataFrame(comparisons)
    fc.to_csv(output/'forecast_comparison.csv', index=False)
    lines = ['# Phase 5 – Systematische Evaluation', '',
        'Auswertung des bestehenden Prototyps für vier Restaurants mit den aktuellen synthetischen Daten. '
        'Alle nachfolgenden Messwerte stammen aus neuen Läufen. Frühere Berichte, Modelle, Rohdaten und Regeln wurden nicht überschrieben.', '',
        '## Was wurde verglichen?', '',
        '- Prognose: gespeicherter Random Forest gegen den vorhandenen historischen Durchschnitt je Filiale, Wochentag und 4h-Fenster.',
        '- Wochenplanung: bestehendes CP-SAT-Verfahren gegen Greedy auf demselben RF-Bedarf, denselben Mitarbeitenden, Schichtvorlagen und Regeln.',
        '- Krankheit: einfache Ersatzsuche gegen CP-SAT stable_v2 für M0001, M0136 und gleichzeitig M0136/M0138/M0139.', '',
        '## 1. Prognosequalität ohne Datenleck', '',
        'Training: November 2025 bis August 2026. Die ersten 28 Tage dienen dem Aufbau der Lags. '
        'Validierung: September 2026. Test: Oktober 2026. Verwendet wird ausschließlich demand_evaluation.joblib '
        '(Trainingsstand 31.08.), nicht das auf späteren Daten trainierte Betriebsmodell. Es wurde kein Modell neu trainiert. '
        'Die bestehende Parameterauswahl erfolgte anhand des September-MAE. Der Oktober dient weiterhin ausschließlich der Evaluation; '
        'seine wiederholte Berechnung wählt keine neuen Parameter.', '',
        'Jede Monatsprognose erhält nur vor dem Monatsanfang abgeschlossene Beobachtungen. '
        'September ist am 01.10. bekannte Historie. Innerhalb des Monats werden unbekannte Lags rekursiv durch Prognosen ersetzt. '
        'Ein Merge mit den Ist-Zielwerten erfolgt erst nach der Prognose.', '',
        'MAE und RMSE: Bestellungen je Filiale und 4h-Fenster, einschließlich geschlossener Nullfenster. '
        'All ist über alle Fenster gewichtet; es ist kein Fehler einer aggregierten Tages- oder Filialsummenprognose. '
        'Drei Laufzeitwiederholungen erzeugen keine zusätzlichen unabhängigen Testdaten.', '', table(fc), '',
        '![Prognosefehler im Oktober](forecast_errors.png)', '',
        'Die Bestellzahlen sind synthetisch. Auch der Nachfrageanstieg wurde modelliert. '
        'Ein Vorteil auf diesen Daten ist ein Demonstrationsergebnis und kein Nachweis für reale Restaurants.', '',
        '## 2. Automatische Wochenplanung', '',
        'Testwoche: 16.–22.11.2026. Rekonstruierter Planungszeitpunkt: 11.11.2026, 12:00 Uhr, Europe/Berlin. '
        'Beide Verfahren verwenden denselben prognostizierten Bedarf und unveränderte Personalregeln. '
        'Es wird das bestehende Teilplanverfahren verwendet, ohne Öffnungszeiten oder Verfügbarkeiten zu lockern. '
        'Die Woche ist ein Demonstrationsszenario nach dem historischen Datenende; reale Nachfrage oder optimale Dienstplanlabels für diese Woche fehlen.', '',
        'Mittelwerte über die Wiederholungen; vollständige Einzelwerte und Streuungen stehen in planning_runs.csv und planning_summary.csv.', '',
        table(ps[['branch_id', 'method', 'required_staff_hours_mean', 'covered_staff_hours_mean',
                  'coverage_ratio_mean', 'uncovered_staff_hours_mean', 'wage_cost_eur_mean']]), '',
        '![Abdeckung nach Restaurant](planning_coverage.png)', '',
        '## 3. Krankheit und Ersatzplanung', '',
        'Alle Ausfälle werden am 18.11.2026, 10:00 Uhr gemeldet; Krankheit von 18.11., 12:00 Uhr bis 19.11., 12:00 Uhr. '
        'Die Einzelfälle haben keine zusätzlichen Zukunftszusagen. Der Mehrfachausfall übernimmt die bestehende ausdrückliche Schutzzusage. '
        'Alle Methoden starten vom selben gespeicherten Phase-3.2-CP-SAT-Plan, nicht von den wechselnden neuen Phase-5-Wochenplänen.', '',
        table(ins[['scenario', 'method', 'original_uncovered_hours_mean', 'outage_added_gap_hours_mean',
                   'outage_restored_hours_mean', 'additional_gap_hours_mean', 'original_gap_improvement_hours_mean',
                   'changed_assignments_mean', 'wage_cost_eur_mean']]), '',
        'Echte Ausfallwiederherstellung = zusätzliche Lücke unmittelbar nach Ausfall minus verbleibende zusätzliche Lücke. '
        'restored_hours kann zusätzlich die Verbesserung alter Lücken enthalten und wird deshalb nicht als reine Ausfallwiederherstellung ausgegeben. '
        'Zuweisungsänderungen zählen entfernte plus hinzugefügte Person/Dienst/Rolle-Zuweisungen; eine Verschiebung zählt üblicherweise zweimal. '
        'Krankheitsbedingt entfallene Arbeitsanteile werden separat erfasst.', '',
        '![Wiederherstellung bei Krankheit](illness_restoration.png)', '',
        '## 4. Faire Zeit- und Kostenmessung', '',
        'Alle Verfahren laufen nacheinander auf derselben Maschine mit einem nativen Thread; CP-SAT verwendet einen Worker und Seed 42. '
        'Die Reihenfolge wechselt zwischen Wiederholungen. Angegeben sind Mittelwert, Stichproben-Standardabweichung (ddof=1), Minimum und Maximum. '
        'Die Streuung beschreibt Rechnerlast und zeitbegrenzte Suche, keine statistische Sicherheit für neue Restaurants. '
        'Es gibt keinen pauschalen Signifikanz- oder Kausalitätsnachweis.', '',
        'Wochenplanung: unverändert 30 Solver-Sekunden je Filiale (55/15/30 Prozent für die drei Ziele) '
        'plus bis zu 20 Sekunden Nachbarschaftssuche je Filiale, wenn diese aktiviert wird: maximal 200 konfigurierte Solversekunden für vier Filialen. '
        'Ausfallplanung stable_v2: insgesamt 30 Solver-Sekunden über alle drei Phasen. '
        'Greedy ist eine Heuristik ohne Solver-Zeitbudget. Modellbau, Startplan, Auswertung und Prüfungen kommen zum Solverbudget hinzu.', '',
        'Gemessene Verfahrenszeit ist die vollständige Methodenlaufzeit inklusive eigener, frisch berechneter Greedy-Startlösung bei CP-SAT und interner Nachprüfung. '
        'Gemeinsame Daten-/Problemvorbereitung sowie Export und erneute Exportprüfung werden getrennt und nicht einer Methode zugerechnet. '
        'Die vier Filialen werden gemeinsam aufgerufen; die Gesamtzeit wird nicht fälschlich jeder Filiale zugeschrieben. '
        'Eine isolierte Laufzeitmessung je Filiale liegt nicht vor.', '',
        table(pt), '', table(ft), '',
        table(ins[['scenario', 'method', 'seconds_mean', 'seconds_std', 'seconds_min', 'seconds_max']]), '',
        '![Verfahrenszeiten und Streuung](runtime.png)', '',
        'Kosten sind ausschließlich nominaler Bruttostundenlohn × geplante Nettoarbeitszeit, bei beiden Methoden identisch berechnet. '
        'Keine Arbeitgeberbeiträge, Zuschläge, Anreise oder Entgeltfortzahlung. Ausfallkosten bezeichnen den gesamten verbleibenden Wochenplan. '
        'Niedrigere Kosten bei schlechterer Abdeckung sind kein Effizienznachweis. Kosten werden gemeinsam mit Abdeckung und Änderungen bewertet; '
        'sie sind nachrangige Ziele und keine zugesicherte globale Kostenminimierung.', '',
        '## 5. Unabhängige Prüfung und Solverstatus', '',
        'Jeder Plan wird mit den vorhandenen unabhängigen Prüffunktionen bewertet, nach JSON-Export erneut eingelesen und nochmals geprüft. '
        'Bei der Wochenplanung werden zusätzlich sämtliche Kennzahlen und die Viertelstundendeckung aus dem gespeicherten Plan neu berechnet. '
        'Eine Personalregelverletzung bricht die Evaluation ab. Offene Mindestbesetzungs- und Pflichtrollenstunden '
        'werden getrennt von Personalregelverletzungen ausgewiesen. Null Personalregelverletzungen bedeutet daher keine vollständige Betriebsbesetzung. '
        'Die überlappenden Mindest-/Rollenlücken werden nicht zu Personalstunden addiert.', '',
        table(planning[['branch_id', 'method', 'repeat', 'personnel_rule_violations', 'unmet_minimum_hours',
                        'unmet_role_hours', 'status', 'solver_status']]), '',
        table(illness[['scenario', 'method', 'repeat', 'solver_status', 'primary_optimality_proven',
                      'assignment_changes_optimality_proven', 'lexicographic_optimality_proven']]), '',
        'FEASIBLE bedeutet zulässig im geprüften Kontext, ohne vollständigen Optimalitätsnachweis. '
        'OPTIMAL wird bei stable_v2 nur für nachgewiesene Optimalität aller drei Phasen ausgegeben. '
        'Bei der Wochenplanung werden die lokalen Phasen und Nachbarschaftssuchen im vollständigen Export erhalten; '
        'ein lokales letztes OPTIMAL wird nicht als globales Wochenoptimum umgedeutet. '
        'Alle Pläne bleiben legally_released=false. Unvollständige Pläne heißen PARTIAL_NOT_RELEASABLE.', '',
        '## 6. Wann ist das Verfahren besser, gleich gut oder schlechter?', '']
    for row in fc[fc.split == 'test'].itertuples():
        verdict = 'besser' if row.rf_mae < row.mean_mae else 'gleich gut' if row.rf_mae == row.mean_mae else 'schlechter'
        lines.append(f'- Prognose {row.branch_id}: RF ist beim MAE {verdict}; Veränderung gegenüber Durchschnitt {row.mae_improvement_percent:+.2f} % Verbesserung. RMSE: {row.rf_rmse:.2f} gegenüber {row.mean_rmse:.2f}.')
    for branch in ['All', 'F01', 'F02', 'F03', 'F04']:
        group = ps[ps.branch_id == branch].set_index('method')
        cp, gr = group.loc['cp_sat'], group.loc['greedy']
        gain = cp.covered_staff_hours_mean-gr.covered_staff_hours_mean
        lines.append(f'- Wochenplanung {branch}: CP-SAT deckt im Mittel {gain:+.2f} Personalstunden mehr ab; nominale Kostenänderung {cp.wage_cost_eur_mean-gr.wage_cost_eur_mean:+.2f} EUR. Gleich gute Abdeckung liegt bei 0 Stunden Differenz vor.')
    for label in ['M0001', 'M0136', 'multiple']:
        group = ins[ins.scenario == label].set_index('method')
        cp, gr = group.loc['stable_v2'], group.loc['greedy_repair']
        lines.append(f'- Krankheit {label}: stable_v2 gewinnt im Mittel {cp.outage_restored_hours_mean-gr.outage_restored_hours_mean:+.2f} echte Ausfallstunden; Änderungen {cp.changed_assignments_mean:.2f} statt {gr.changed_assignments_mean:.2f}; Kostenänderung {cp.wage_cost_eur_mean-gr.wage_cost_eur_mean:+.2f} EUR.')
    lines += ['', 'Gleiche Bedarfsdeckung kann einen Gleichstand im Hauptziel bedeuten, trotz anderer Kosten, Laufzeiten oder Zuweisungen. '
        'CP-SAT benötigt zusätzliche Suchzeit. Mehr Wiederherstellung kann mehr Eingriffe und höhere Kosten verlangen. '
        'Die Ergebnisdateien zeigen die Einzelwerte; Mittelwerte sind keine konkret freigebbaren Dienstpläne.', '',
        '## 7. Grenzen und Projektabschluss', '',
        '- Nur ein synthetisches Jahr und eine Planwoche: keine externe oder mehrjährige Validierung. Nachfragewachstum wurde modelliert.',
        '- Produktivität von 6 Bestellungen je Mitarbeiterstunde, Öffnungsannahmen und Rollenbedarf sind hypothetisch und betrieblich nicht validiert.',
        '- Bestehende Personal- und Rollenlücken bleiben sichtbar. Das System kann fehlende Verfügbarkeit oder Qualifikation nicht erfinden.',
        '- Vollständige bestätigte Vor- und Folgewochen fehlen; Ruhezeiten und Wochenkonten sind nur im bekannten Kontext prüfbar.',
        '- Suchraum besteht aus vorhandenen Schichtvorlagen. Optimalität gilt nur im jeweiligen Modell und bei vorhandenem Nachweis.',
        '- Für den Abschluss: vollständige Testsuite und Integrität prüfen; Ergebnisse fachlich erläutern; echte Betriebsdaten, Produktivität, Öffnungs-/Rollenbedarf sowie Nachbarwochen validieren; fehlende Besetzung klären. Reale Einsatzfreigabe erfordert zusätzlich bestätigten betrieblichen Kontext.', '',
        '## Reproduktion und Dateien', '',
        'Aus dem Projektordner: `$env:PYTHONHASHSEED="0"; .\\.venv\\Scripts\\python.exe scripts/run_phase5.py --repeats 3 --output reports/phase5/neuer_lauf`.',
        'Für jeden Lauf einen neuen Ordner wählen. Kein Import, Training oder Überschreiben bestehender Ergebnisse. '
        'manifest.json dokumentiert Versionen, Quellcodehashes, gemeinsame Vorbereitungszeit, Regeln und Abschlussstatus. '
        'protected_inputs.json und der Integritätsabgleich sichern vorhandene Daten/Modelle/Regeln/Berichte. '
        'planning/ und illness/ enthalten Einzelpläne, rohe Solverdiagnosen und Exportprüfungen. '
        'CSV-Dateien enthalten Einzelmessungen und Zusammenfassungen. Ein separater quality_assurance.json-Nachweis ergänzt den vollständigen Testlauf.', '']
    (output/'report.md').write_text('\n'.join(lines), encoding='utf-8')


def plot(output, forecast, planning, runtime, illness):
    os.environ.setdefault('MPLCONFIGDIR', str(output/'.matplotlib'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colors = ['#8294a4', '#147d75']
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout='constrained')
    for axis, metric in zip(axes, ['mae', 'rmse']):
        frame = forecast[forecast.split == 'test'].pivot(index='branch_id', columns='model', values=metric)
        frame[['historical_mean', 'random_forest']].plot.bar(ax=axis, color=colors, rot=0)
        axis.set(title=f'Oktober-Test: {metric.upper()}', xlabel='Restaurant', ylabel='Bestellungen / 4h-Fenster')
        axis.legend(['Durchschnitt', 'Random Forest']); axis.set_ylim(bottom=0)
    fig.savefig(output/'forecast_errors.png', dpi=160); plt.close(fig)
    fig, ax = plt.subplots(figsize=(10, 4), layout='constrained')
    frame = planning.pivot(index='branch_id', columns='method', values='coverage_ratio_mean')*100
    frame[['greedy', 'cp_sat']].plot.bar(ax=ax, color=colors, rot=0)
    ax.set(title='Bedarfsdeckung – Teilpläne, keine Freigabe', ylabel='Abdeckung (%)', xlabel='Restaurant', ylim=(0, 100))
    ax.legend(['Greedy', 'CP-SAT']); fig.savefig(output/'planning_coverage.png', dpi=160); plt.close(fig)
    fig, ax = plt.subplots(figsize=(9, 4), layout='constrained')
    frame = illness.pivot(index='scenario', columns='method', values='outage_restored_hours_mean')
    frame[['greedy_repair', 'stable_v2']].plot.bar(ax=ax, color=colors, rot=0)
    ax.set(title='Echte Ausfallwiederherstellung – Mittelwerte', ylabel='Wiederhergestellte Stunden', xlabel='Szenario')
    ax.legend(['Einfache Ersatzsuche', 'CP-SAT stable_v2']); ax.set_ylim(bottom=0)
    fig.savefig(output/'illness_restoration.png', dpi=160); plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout='constrained')
    runtime.plot.bar(x='method', y='seconds_mean', yerr='seconds_std', ax=axes[0], color='#147d75', legend=False, rot=0, capsize=5)
    axes[0].set(title='Wochenplanung: vier Restaurants', xlabel='Verfahren', ylabel='Sekunden inkl. Startplan')
    labels = illness.scenario+' / '+illness.method
    axes[1].bar(np.arange(len(illness)), illness.seconds_mean, yerr=illness.seconds_std, capsize=4, color='#147d75')
    axes[1].set_xticks(np.arange(len(illness)), labels, rotation=35, ha='right')
    axes[1].set(title='Ersatzplanung', ylabel='Sekunden inkl. Startplan', ylim=(0, None))
    fig.suptitle('Mittelwert ± Stichproben-Standardabweichung; gleiche Maschine')
    fig.savefig(output/'runtime.png', dpi=160); plt.close(fig)
