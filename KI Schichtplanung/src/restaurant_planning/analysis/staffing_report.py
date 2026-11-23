"""Tabellen, methodische Grenzen und begründete Szenarioempfehlung."""
import json
import os
from pathlib import Path
import pandas as pd
from restaurant_planning.pipeline import ROOT


def table(frame):
    lines=['| '+' | '.join(frame.columns)+' |','|'+'|'.join(['---']*len(frame.columns))+'|']
    for row in frame.to_dict('records'):
        lines.append('| '+' | '.join(f'{v:.2f}' if isinstance(v,float) else str(v) for v in row.values())+' |')
    return lines


def write_report(output):
    summary=json.loads((output/'summary.json').read_text(encoding='utf-8'))
    averages=pd.read_csv(output/'weekly_averages.csv')
    weekly=pd.read_csv(output/'weekly_history.csv',parse_dates=['week_start','week_end'])
    nov=pd.read_csv(output/'november_weeks.csv',parse_dates=['week_start','week_end'])
    sensitivity=pd.read_csv(output/'capacity_sensitivity.csv')
    ratios=pd.read_csv(output/'historical_implied_ratios.csv')
    matched=pd.read_csv(output/'same_week_october_comparison.csv')
    observed=pd.read_csv(output/'historical_windows.csv',parse_dates=['timestamp'])
    profile=pd.read_csv(output/'target_vs_november_profile.csv',parse_dates=['timestamp'])
    full=weekly[weekly.complete_history_week]
    comparison=averages[['branch_id','mean_gross_hours','mean_net_hours','nov_mean_net_hours','nov_mean_open_net_hours','forecast20_net_hours','vertragsstunden_woche']].copy()
    comparison.columns=['Restaurant','Historie Ø Bruttospanne','Historie Ø Netto','November 2025 Ø Netto gesamt','November 2025 Ø Netto geöffnet','16.–22.11.2026 Bedarf k20','16.–22.11.2026 Vertragssoll']
    novtable=nov.pivot(index='week_start',columns='branch_id',values='net_estimated_hours')
    novtable['Gesamt']=novtable.sum(axis=1); novtable=novtable.reset_index(); novtable['week_start']=novtable.week_start.dt.strftime('%d.%m.%Y')
    novtable=novtable.rename(columns={'week_start':'Wochenbeginn (7 Tage)'})
    sens=sensitivity.pivot(index='orders_per_employee_hour',columns='branch_id',values='required_staff_hours')
    sens['Gesamt']=sens.sum(axis=1); sens=sens.reset_index().rename(columns={'orders_per_employee_hour':'Bestellungen/Mitarbeiterstunde'})
    period_open_ratio={}
    for name,group in ratios.groupby('reference'):
        period_open_ratio[name]=float(group.orders.sum()/group.planned_open_net_hours.sum())
    nov_totals=nov.groupby('week_start').sum(numeric_only=True)
    bounds=nov.groupby('week_start')[['net_lower_hours','net_estimated_hours','net_upper_hours']].sum().reset_index()
    bounds['week_start']=bounds.week_start.dt.strftime('%d.%m.%Y')
    # Historische und Ziel-Besetzung pro Wochentag/4h; für Lesbarkeit Mittel über sieben Wochentage.
    profile['hour']=profile.timestamp.dt.hour
    hourly=profile.groupby(['branch_id','hour']).agg(historical_net_staff_4h=('reference_net_hours','mean'),historical_open_net_hours=('reference_open_net_hours','mean'),
        demand20_net_hours=('staff_hours','mean'),open_hours=('open_hours','mean')).reset_index()
    hourly['historical_net_staff_4h']/=4
    hourly['demand20_equivalent_4h']=hourly.demand20_net_hours/4
    hourly['historical_open_net_staff']=hourly.historical_open_net_hours/hourly.open_hours.replace(0,float('nan'))
    hourly.to_csv(output/'hourly_staff_comparison.csv',index=False,encoding='utf-8-sig')
    plot(output,full,sens,profile)
    source=summary['audit']
    latest=full.sort_values('week_start').groupby('branch_id').tail(4)
    headcounts=pd.read_csv(output/'source_month_net_reconciliation.csv')
    lines=['# Überprüfung des Personalbedarfs vor Phase 3.2','',
        '**Empfehlung:** 20 Bestellungen pro Mitarbeiterstunde sind für ein alle Beschäftigten umfassendes Bedarfsszenario gegenüber dieser synthetischen Planreferenz sehr optimistisch. Für den Prototyp vorläufig **6 Bestellungen pro produktiver Mitarbeiterstunde** als transparentes mittleres Szenario verwenden und **5 bis 8** als Sensitivitätsband zeigen. Dies ist keine gemessene Produktivität, kein optimales Personalbedarfslabel und keine automatische Konfigurationsänderung.',
        '', '## Einheitliche Definitionen und Zeiträume', '',
        '- Kalenderwoche: Montag 00:00 bis folgender Montag 00:00, Europe/Berlin, halboffen. Schichten werden am Wochen-/Fensterrand nach Überlappung geteilt, nicht vollständig dem Beginn zugeschlagen.',
        '- Bruttospanne: lokale Zeit zwischen geplantem Beginn und Ende. Keine tatsächlich geleistete oder gestempelte Arbeitszeit.',
        '- Historisches Netto: mit Excel-Summen abgeglichene Rechenregel; mangels Pausenposition proportional über die Schicht verteilt. Unter-/Obergrenzen zeigen die mögliche Verteilung ohne erfundene Pausenzeiten. Dezimalstellen der Schätzung sind keine Messgenauigkeit.',
        '- Bedarf: produktive Netto-Personalstunden während der angenommenen Öffnung, ceil je Fenster und Mindestbesetzung 2. Kein zusätzliches Vorbereitungs-/Nachbereitungsbudget und keine Pausenanwesenheit enthalten.',
        '- Vertragsstunden: vereinbartes Wochen-Soll zum Stammdatenstichtag 01.11.2026. Kein gemessener Einsatz und keine Garantie produktiver Verfügbarkeit; genehmigte/vergütete Abwesenheiten und andere Tätigkeiten sind getrennt zu betrachten.',
        '- Die Zielwoche ist stets 16.–22.11.2026. Hierzu gibt es keine historische Schichtdatei: Die Historie endet im Oktober 2026. Vergleiche mit November 2025 sind ausdrücklich historische Referenzen eines anderen Jahres. Ein zusätzlicher Oktobervergleich benutzt exakt denselben Zeitraum für Plan und Prognose.',
        '', '## 1. Quellen-, Vertrags- und Dublettenprüfung', '',
        f"{source['employee_rows']} Mitarbeitendenzeilen und {source['unique_employee_ids']} eindeutige IDs; Summe normalisiert und erneut aus den Rohzeilen: jeweils **{source['contract_hours']:.0f} Stunden/Woche**. {source['contract_mismatch_rows']} Abweichungen, {source['currently_active_employees']} aktive Personen und {source['employees_contract_valid_whole_target_week']} Verträge über die gesamte Zielwoche.",
        f"Historie: {source['canonical_shifts']} einmalig gezählte Schichten. {source['duplicate_canonical_shift_keys']} doppelte fachliche Schlüssel, {source['duplicate_employee_time_keys']} identische Mitarbeitenden-Zeitpaare und {source['historical_overlapping_shifts']} historische Überschneidungen. FK-Fehler: {source['foreign_key_errors']}.",
        f"{source['shift_observations']} Excel-/PDF-Schichtnachweise verweisen auf dieselben {source['canonical_shifts']} Schichten. Es werden die kanonischen Schichten gezählt, niemals beide Nachweise addiert. Die {source['additional_on_call_agreements']} Abrufvereinbarungen sind Ergänzungen vorhandener Beschäftigter; ihre Mindeststunden werden nicht nochmals zum Vertragssoll addiert. U-Einträge zählen nicht als Arbeitsschichten.",
        'Die heutigen 173 Personen dürfen nicht rückwirkend für alle zwölf Monate als gleich große Belegschaft angenommen werden: Im November 2025 haben 111 verschiedene Personen Schichteinträge, im Oktober 2026 172. Die Pläne wachsen im Jahr. Historische Vertragsversionen fehlen; das heutige 4.410h-Soll ist kein belegtes damaliges Soll.',
        '', '## 2. Pausen, Mitternacht und Zeitumstellungen', '',
        f"Aus {summary['total_source_gross_wall_hours']:.1f} lokalen Bruttostunden ergeben sich **{summary['total_source_net_hours']:.1f} Excel-Netto-Stunden**; Differenz {summary['reconstructed_pause_hours']:.1f} Stunden. Die Rechenregel 0,5h Abzug bei Spanne >6h, sonst kein Abzug, reproduziert alle {source['checked_employee_month_rows']} Mitarbeiter-Monatszeilen und {source['checked_branch_month_rows']} Filial-Monatssummen exakt (maximale Abweichung {source['net_reconstruction_max_difference']:.1f}h).", 
        'Das bestätigt die numerische Excel-Rechnung, nicht die tatsächliche Einhaltung gesetzlicher Pausen oder deren Uhrzeit. Insbesondere wird aus der historischen Rechenregel keine verbindliche Pausenregel für die Zukunft abgeleitet. Es wurden keine Pausen an erfundenen Uhrzeiten in die Rohdaten geschrieben.',
        'Beispiel Wochenrand: Sonntag 19:00–Montag 02:00 ergibt 7h Bruttospanne und 6,5h Excel-Netto. Die Bruttostunden teilen sich 5h/2h. Neutrale Nettoaufteilung: 6,5×5/7 und 6,5×2/7; wegen unbekannter Pausenlage liegen die möglichen Nettoanteile bei 4,5–5h beziehungsweise 1,5–2h. Beide Wochen erhalten dadurch keine doppelt gezählten Stunden.',
        f"{summary['dst_unresolved_shifts']} Schichten haben nicht existierende oder mehrdeutige lokale Endzeiten. Sie bleiben in den lokalen Excel-Rechnungen markiert enthalten, aber ohne erfundene UTC-Korrektur. Eindeutige Schichten ergeben {summary['utc_valid_shift_hours']:.1f} physische UTC-Stunden; die gesamte physische Jahresstundenzahl bleibt wegen der 19 Fälle unbestimmt. Bei den eindeutigen Schichten beträgt die Differenz UTC minus lokale Spanne {summary['valid_utc_minus_wall_hours']:.1f}h. Beide relevanten Novembervergleiche und die Oktoberwoche 12.–18.10. liegen außerhalb der Zeitumstellung.",
        'Vier historische Wochen (Filialen zusammen) mit Grenzen allein wegen unbekannter Pausenlage:',
        '',*table(bounds),'',
        '', '## 3. Historische Wochenstunden und Zielwoche', '',
        f"Es existieren {summary['full_weeks_per_branch']} vollständige Montag–Sonntag-Wochen pro Filiale. Die erste Kalenderwoche enthält nur zwei gelieferte Schichtstarttage, die letzte nur sechs und bekannte Nachläufe: beide werden aus Wochenmitteln ausgeschlossen. Alle Randwochen bleiben mit Vollständigkeitskennzeichen in weekly_history.csv erhalten.",
        '',*table(comparison),'',
        f"Über vollständige Wochen: **{summary['mean_complete_week_gross_hours']:.1f}h Bruttospanne** und **{summary['mean_complete_week_net_hours']:.1f}h Netto-Schätzung** pro Woche. November 2025: **{summary['november_mean_week_net_hours']:.1f}h Netto gesamt**, davon **{summary['november_mean_open_week_net_hours']:.1f}h während der angenommenen Öffnung**. Der k20-Vergleichsbedarf beträgt {summary['target_forecast20_hours']:.0f}h. Das aktuelle Standardszenario bleibt k=6; die Tabelle unten enthält beide Werte.",
        'Alle vollständigen Novemberwochen 2025, lokale proportional verteilte Netto-Planstunden:',
        '',*table(novtable),'',
        'Der vollständige Wochenverlauf je Filiale steht in weekly_history.csv. Die Netto-Rekonstruktion bleibt über alle Wochen und Fenster erhalten; bekannte Nachläufe werden nicht am Monatsende abgeschnitten.',
        '', '## 4. Vergleich für exakt dieselbe Kalenderwoche', '',
        '12.–18.10.2026: historische Netto-Planstunden und RF-Testprognose vom 01.10.2026 mit derselben Kapazität 20, denselben Öffnungszeiten und derselben Mindestbesetzung. Hier werden keine unterschiedlichen Jahre oder Wochen verglichen. Diese Woche wurde gewählt, weil sie im Gegensatz zu 19.–25.10. keine Zeitumstellung enthält:',
        '',*table(matched),'',
        f"Gesamt: {matched.historical_net_estimated_hours.sum():.1f}h historisches Netto, davon {matched.historical_open_net_estimated_hours.sum():.1f}h während Öffnung, gegenüber {matched.forecast20_net_hours.sum():.0f}h RF-/Kapazitätsbedarf. Die Differenz bleibt auch bei identischem Zeitraum groß und ist somit nicht allein ein Kalender- oder Pausenartefakt.",
        '', '## 5. Besetzung pro Restaurant und 4h-Fenster', '',
        'historical_windows.csv enthält jedes gelieferte Datum/Restaurant/4h-Fenster, einschließlich Nullbesetzung, Brutto-/Netto-Stunden, Nettoverteilungsgrenzen und Schichten mit unklaren Endzeiten. Historische äquivalente Besetzung = Netto-Personalstunden / 4. Während Teilöffnung: offene Netto-Personalstunden / offene Stunden. Bedarf und Historie werden jeweils mit demselben Nenner verglichen.',
        'target_vs_november_profile.csv stellt jedem der 168 Zielwochenfenster das Mittel desselben Wochentags und derselben Uhrzeit aus den vier Novemberwochen 2025 gegenüber. Es ist ein Referenzprofil, keine beobachtete Besetzung der Zukunft. same_week_october_windows.csv bietet zusätzlich den datumsgleichen Vergleich. hourly_staff_comparison.csv fasst die Tageszeiten zusammen.',
        'Historische Einsätze außerhalb der angenommenen Öffnung bleiben erhalten: im Jahresmittel etwa 28,5h/Woche in F03 und 19,1h in F04, im November etwa 27,9h bzw. 16,3h. Ob Vorbereitung, Nachbereitung oder falsche Öffnungsannahme vorliegt, ist nicht belegt. Diese Zeiten dürfen weder pauschal gelöscht noch automatisch als überflüssig bezeichnet werden. Das derzeitige Bedarfsmodul enthält hierfür kein eigenes Tätigkeitsbudget.',
        '', '## 6. Kapazitätssensitivität – immer 16.–22.11.2026', '',
        f"Identische {summary['target_predicted_orders']:.1f} prognostizierte Bestellungen, identische Öffnung, Mindestbesetzung 2 und identisches Aufrunden. Formel: max(2, ceil(Bestellungen / (Kapazität × offene Stunden))), geschlossen 0. Keine CP-SAT-Berechnung oder Konfigurationsänderung.",
        '',*table(sens),'',
        f"20 ergibt vor Mindestbesetzung/Rundung {summary['target_predicted_orders']/20:.1f}h; diese beiden Effekte erhöhen das Ergebnis auf {summary['target_forecast20_hours']:.0f}h. Es handelt sich nicht um einen Stundenverlust im Solver. Schon die Mindestbesetzung erzeugt {sensitivity[sensitivity.orders_per_employee_hour==20].minimum_only_hours.sum():.0f}h/Woche. Alle Kapazitäten sind Szenarioannahmen, kein empirisch bestätigter Bedarf.",
        '', '## 7. Nachvollziehbare Empfehlung', '',
        f"Die historischen Mischkennzahlen während der Öffnung betragen insgesamt {period_open_ratio['all_full_weeks']:.2f} Bestellungen je Netto-Planstunde über das Jahr, {period_open_ratio['november_2025']:.2f} im November 2025 und {period_open_ratio['recent_4_full_weeks']:.2f} in den letzten vier vollständigen Wochen. Sie enthalten Arbeitsteilung, Leerlauf, sonstige Aufgaben und synthetische Generierung; sie sind keine gemessene individuelle Produktivität.",
        '',*table(ratios[['reference','branch_id','orders_per_all_plan_net_hour','orders_per_open_plan_net_hour']]),'',
        f"**Unverändertes Demonstrationsszenario: Kapazität 6, Sensitivität 5–8.** Bei 6 ergeben sich {sensitivity[sensitivity.orders_per_employee_hour==6].required_staff_hours.sum():.0f}h Netto-Bedarf in der Zielwoche, gegenüber {summary['mean_complete_week_net_hours']:.0f}h durchschnittlichem historischen Netto und {summary['november_mean_week_net_hours']:.0f}h Novemberreferenz. 5 ergibt {sensitivity[sensitivity.orders_per_employee_hour==5].required_staff_hours.sum():.0f}h, 8 ergibt {sensitivity[sensitivity.orders_per_employee_hour==8].required_staff_hours.sum():.0f}h. Es wird kein optimaler Personalbedarf aus der Planbesetzung gelernt.",
        '6 bleibt der vorab festgelegte gemeinsame Szenariowert. Er wird nach dem synthetischen Nachfragewachstum weder an Vertragsstunden noch an historische Pläne angepasst. Ein höherer Bedarf löst keine fehlende Nachtverfügbarkeit und keine Qualifikationslücke. 20 bleibt ein ausdrücklich optimistisches Vergleichsszenario.',
        'Vor Phase 3.2: (1) Kapazität und Mindestbesetzung als Annahmen fachlich freigeben; (2) reale Tätigkeits-/Produktivitätsdaten oder Serviceziele erheben; (3) Vor-/Nachbereitung und rollenabhängige Grundbesetzung als getrennte bestätigte Budgets modellieren; (4) Datum und Netto-/Anwesenheitsdefinition in jeder Anzeige beibehalten; (5) erst dann einen ausdrücklich gewählten Bedarf an CP-SAT übergeben. Prognosegüte und Kapazitätsgüte bleiben getrennte Prüfungen.',
        'Produktive Netto-Bedarfsstunden werden für die Schichtplanung zu Anwesenheitszeiten mit expliziten Pausen. Ein pauschaler Aufschlag ohne Schichtlängen ist nicht exakt; längere Dienste benötigen mehr Bruttoanwesenheit, Pausen zählen nicht als besetzte Arbeit. Auch vergütete Abwesenheiten erklären Unterschiede zwischen Vertragssoll und produktivem Bedarf.',
        '', '## Reproduktion und Integrität', '',
        'python -m restaurant_planning.analysis.staffing',
        f"Schreibzugriffe ausschließlich auf diesen Analyseordner. Prüfsummen von Rohdateien, Datenbank, Betriebsmodell und config/planning.json unverändert: **{summary['immutable_inputs_verified']}**. Es wurden keine Mitarbeitenden hinzugefügt/gelöscht, keine RF-Gewichte oder CP-SAT-Regeln geändert und keine Empfehlung automatisch angewendet."]
    (output/'staffing_review.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def plot(output,full,sensitivity,profile):
    os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'data/processed/.matplotlib'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(13,9),layout='constrained')
    series=full.pivot(index='week_start',columns='branch_id',values='net_estimated_hours').sort_index()
    series.plot(ax=axes[0],title='Historische Netto-Planstunden · 51 vollständige Wochen',linewidth=1.5)
    axes[0].set(xlabel='Wochenbeginn',ylabel='Netto-Personalstunden je Woche'); axes[0].grid(alpha=.2)
    axes[1].plot(sensitivity['Bestellungen/Mitarbeiterstunde'],sensitivity.Gesamt,marker='o',color='#147D75')
    for rate in [6,20]:
        row=sensitivity[sensitivity['Bestellungen/Mitarbeiterstunde']==rate].iloc[0]
        axes[1].annotate(f"k={rate}: {row.Gesamt:.0f} h",(rate,row.Gesamt),xytext=(10,10),textcoords='offset points')
    axes[1].axhline(4410,color='gray',linestyle='--',label='Vertragssoll der Zielwoche: 4.410 h')
    axes[1].set(title='Gleiche Zielwoche 16.–22.11.2026 · Mindestbesetzung 2',xlabel='Hypothetische Bestellungen pro Mitarbeiterstunde',ylabel='Produktive Netto-Bedarfsstunden')
    axes[1].legend(); axes[1].grid(alpha=.2)
    fig.savefig(output/'weekly_hours_and_sensitivity.png',dpi=160); plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(13,8),layout='constrained')
    for axis,branch in zip(axes.flat,sorted(profile.branch_id.unique())):
        frame=profile[profile.branch_id==branch]
        axis.plot(frame.timestamp,frame.reference_open_net_hours/4,label='Nov. 2025 Referenzprofil: Netto geöffnet / 4h')
        axis.plot(frame.timestamp,frame.staff_hours/4,label='Zielwoche 2026: k=20, Netto / 4h')
        axis.set_title(branch); axis.set_ylabel('Äquivalente Personalbesetzung'); axis.tick_params(axis='x',rotation=25); axis.grid(alpha=.2)
    axes[0,0].legend(fontsize=8)
    fig.suptitle('Referenzvergleich gleicher Wochentage/Uhrzeiten · unterschiedliche Jahre, keine Ist-Besetzung der Zielwoche')
    fig.savefig(output/'staffing_window_profile.png',dpi=160); plt.close(fig)
