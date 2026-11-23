"""Lesbare Sensitivitätstabellen und Diagramme ohne Optimierungs-/Modelländerung."""
import json
import os
import numpy as np
import pandas as pd
from restaurant_planning.pipeline import ROOT


def md(frame):
    lines=['| '+' | '.join(frame.columns)+' |','|'+'|'.join(['---']*len(frame.columns))+'|']
    for row in frame.to_dict('records'):
        lines.append('| '+' | '.join(f'{v:.2f}' if isinstance(v,(float,np.floating)) else str(v) for v in row.values())+' |')
    return lines


def report(output):
    annual=pd.read_csv(output/'annual_comparison.csv')
    monthly=pd.read_csv(output/'monthly_comparison.csv')
    future=pd.read_csv(output/'future_week_comparison.csv')
    structure=pd.read_csv(output/'restaurant_structure.csv')
    opening=pd.read_csv(output/'opening_hours_effect.csv')
    floor=pd.read_csv(output/'minimum_staff_sensitivity.csv')
    profile=pd.read_csv(output/'weekday_hour_comparison.csv')
    weekday=pd.read_csv(output/'weekday_comparison.csv')
    hourly=pd.read_csv(output/'hour_comparison.csv')
    summary=json.loads((output/'summary.json').read_text(encoding='utf-8'))
    weektable=annual.pivot(index='rate',columns='branch_id',values='weekly_scenario_hours').reset_index()
    weektable['Gesamt']=weektable[['F01','F02','F03','F04']].sum(axis=1)
    futuretable=future.pivot(index='rate',columns='branch_id',values='scenario_hours').reset_index()
    futuretable['Gesamt']=futuretable[['F01','F02','F03','F04']].sum(axis=1)
    deltas=annual.pivot(index='rate',columns='branch_id',values='signed_difference_pct').reset_index()
    components=annual[['branch_id','rate','weekly_volume_hours','weekly_rounding_hours','weekly_minimum_increment_hours','weekly_scenario_hours','at_minimum_open_pct']]
    minimum_table=floor[floor.rate==6].pivot(index='minimum',columns='branch_id',values='weekly_hours').reset_index()
    floor_base=annual[annual.rate==6]
    week_profiles=weekday[weekday.rate==6][['branch_id','weekday','scenario_staff_during_open','historical_staff_during_open','signed_difference_pct']]
    hour_profiles=hourly[hourly.rate==6][['branch_id','hour','scenario_staff_during_open','historical_staff_during_open','signed_difference_pct']]
    rec=[]
    for branch in ['F01','F02','F03','F04']:
        s=structure[structure.branch_id==branch].iloc[0]
        a=floor_base[floor_base.branch_id==branch].iloc[0]
        rec.append(dict(Restaurant=branch,Basisszenario=6,Prüfwerte='5, 6, 7, 8, 9, 10',
            Historische_Mischkennzahl=s.historical_orders_per_plan_hour,
            Monatsband_Mischkennzahl=f'{s.month_ratio_min:.2f}–{s.month_ratio_max:.2f}',
            Stunden_je_Woche_k6=a.weekly_scenario_hours,
            Begründung='Gemeinsamer vorab festgelegter Szenarioanker; keine gemessene filialbezogene Produktivität'))
    pd.DataFrame(rec).to_csv(output/'recommendations.csv',index=False,encoding='utf-8-sig')
    plot(output,annual,monthly,profile)
    lines=['# Systematische Kapazitätssensitivität vor Phase 3.2','',
        '**Ergebnis und Empfehlung:** Mit den vorhandenen Daten ist kein eindeutig plausibelster Produktivitätswert je Restaurant identifizierbar. Für alle vier Restaurants bleibt **6 Bestellungen je produktiver Mitarbeiterstunde** ein transparenter vorläufiger gemeinsamer Szenarioanker; **5–8** bilden das Haupt-Testband, **9–10** zusätzliche optimistische Stresstests. Filialspezifische Werte nur zur besseren Anpassung an die Dienstpläne wären nicht begründet und werden nicht empfohlen.',
        '', '## Methode, gemeinsame Zeitbasis und Grenzen', '',
        f"Berechnet wurden die sechs Werte {summary['rates']} auf allen 8.760 historischen Nachfragefenstern (November 2025 bis Oktober 2026). Primäre Wochenvergleiche verwenden 51 vollständige Montag–Sonntag-Wochen pro Restaurant, insgesamt {summary['complete_week_windows']} Fenster. Beide Seiten verwenden **dieselben beobachteten synthetischen Bestellzahlen, dieselben Daten und dieselben Öffnungsstunden**. Keine RF-Prognose wird mit einem anderen historischen Nachfragezeitraum vermischt.",
        'Die historischen Zielwerte sind geplante, keine optimalen oder tatsächlich geleisteten Personalstunden. Gemäß der vorherigen Prüfung sind Excel-Netto-Stunden um 0,5h bei Spannen >6h reduziert; die unbekannte Pausenlage wird proportional verteilt. Verglichen wird primär Netto während der angenommenen Öffnung. Netto außerhalb der Öffnung steht separat. Die 19 DST-Fälle bleiben markiert; alle Kennzahlen sind lokale Modell-/Buchungsstunden, keine erfundenen physischen UTC-Zuordnungen. dst_excluded_comparison.csv ermöglicht den separaten Robustheitsblick auf eindeutige Fenster.',
        'Teilöffnungen werden korrekt berücksichtigt. „Personalbesetzung während Öffnung“ = Personalstunden / geöffnete Stunden auf beiden Seiten. „4h-Äquivalent“ = Personalstunden / 4 ist eine andere Kennzahl. Geschlossene Fenster haben keinen Öffnungsnenner und werden nicht als Nullpersonenfehler gegen eine Kopfzahl interpretiert.',
        'Der Wert 6 wurde vor dieser Auswertung als bisheriger Prototyp-Vorschlag fixiert. Es findet keine Auswahl nach kleinster Stundenabweichung, WAPE, MAE oder einem anderen Dienstplan-Anpassungsmaß statt. Planabstände unten sind ausschließlich deskriptiv.',
        '', '## 1. Durchschnittlicher Wochenbedarf bei exakt gleicher historischer Nachfrage', '',
        'Netto-Personalstunden pro vollständiger Woche; Mindestbesetzung 2, Aufrundung je 4h-Fenster:',
        '',*md(weektable),'',
        'Historische Referenz, ebenfalls Netto während derselben Öffnung:',
        '',*md(annual[annual.rate==6][['branch_id','weekly_historical_open_net_hours','weekly_historical_all_net_hours','weekly_historical_closed_net_hours']]),'',
        'Alle einzelnen Wochen stehen in weekly_comparison.csv. Monatsvergleiche auf allen zwölf Kalendermonaten in monthly_comparison.csv; Randmonate sind wegen fehlender Vorjahres-Nachläufe vorsichtig zu lesen. Kalender-Monatswerte werden dort zusätzlich als Summe × 7 / gelieferte Kalendertage normalisiert, nicht mit einer festen Vier-Wochen-Annahme.',
        '', '## 2. Abweichungen zur historischen Planreferenz', '',
        'Prozentuale signierte Abweichung der Netto-Stundensummen: (Szenario − Plan während Öffnung) / Plan. Negativ bedeutet unter der Planreferenz, nicht bewiesene Unterbesetzung; positiv bedeutet darüber, nicht bewiesene Überbesetzung.',
        '',*md(deltas),'',
        'annual_comparison.csv enthält außerdem absolute Zeitfensterabstände, getrennte positive/negative Abweichungsstunden und Vergleichsgrenzen für unbekannte Pausenlage. So werden gegenläufige Tageszeitunterschiede nicht durch eine passende Wochensumme verdeckt. Die Reihenfolge der Werte bleibt 5–10; es wird kein „Fit-Sieger“ ausgezeichnet.',
        '', '## 3. Wochentage und Tageszeiten', '',
        'Die folgenden Tabellen zeigen den gemeinsamen Basisanker 6. Vollständige Ergebnisse für alle sechs Werte, sieben Wochentage und sechs Uhrzeitfenster stehen in weekday_hour_comparison.csv. Darin sind 1.008 Restaurant-/Wochentag-/Uhrzeit-/Kapazitätskombinationen enthalten.',
        'Wochentage: 0=Montag bis 6=Sonntag. Besetzung zeitgewichtet während Öffnung:',
        '',*md(week_profiles),'',
        'Uhrzeit bezeichnet den Beginn des 4h-Fensters. Wiederum auf beiden Seiten Personalstunden / tatsächliche angenommene Öffnungsstunden:',
        '',*md(hour_profiles),'',
        'Sechs heatmap_k*.png-Dateien zeigen pro Restaurant und Wochentag/Uhrzeit die Abweichung bei jedem einzelnen Kapazitätswert. Graue Zellen sind geschlossen. Diese Profile zeigen auch bei ähnlichen Wochensummen verbleibende zeitliche Unterschiede; sie werden nicht als Nachfrage- oder Servicequalitätslabels gewertet.',
        '', '## 4. Mindestbesetzung und Aufrundung', '',
        'Exakte Zerlegung in definierter Reihenfolge: (1) Q/k Stunden ohne diskrete Besetzung; (2) zusätzliche Stunden durch ceil(Q/(k×H))×H; (3) weitere Stunden durch max(Mindestbesetzung, aufgerundete Besetzung). Alle Komponenten sind nichtnegativ und summieren sich exakt zum Szenariobedarf. Mindestbesetzung und Aufrundung interagieren; die Zuordnung hängt von der ausgewiesenen Reihenfolge ab.',
        '',*md(components),'',
        'Zusätzlicher Vergleich bei k=6 mit Mindestbesetzung 0/1/2/3, durchschnittliche Wochenstunden:',
        '',*md(minimum_table),'',
        '0 und 1 isolieren lediglich den Effekt der Mindestannahme. Sie sind keine vorgeschlagenen Betriebspläne und können die unveränderten Pflichtrollen des CP-SAT-Modells verletzen. Es wird damit kein Solverplan erstellt und keine gesetzliche Vorgabe gelockert. at_minimum_open_pct zählt alle offenen Fenster auf Mindestniveau; floor_adds_open_pct nur solche, bei denen der Floor nach Aufrundung noch Stunden hinzufügt.',
        '', '## 5. Öffnungsstunden und Tätigkeiten außerhalb der Öffnung', '',
        'opening_hours_effect.csv vergleicht die korrekte Öffnungsdauer mit der fehleranfälligen Vereinfachung „jedes teilweise geöffnete Fenster dauert vier Stunden“. Bestellzahlen bleiben identisch und geschlossene Fenster geschlossen. Der Vergleich ist eine Einheiten-/Modellrechnung, keine Änderung realer Öffnungszeiten.',
        '',*md(opening[opening.rate==6][['branch_id','weekly_correct_hours','weekly_nominal4_hours','weekly_unit_error_hours','unit_error_pct']]),'',
        'Ohne Mindestbesetzung/Aufrundung gilt benötigte Zeit Q/k unabhängig von der Verteilung über Öffnungsstunden. Kürzere Öffnung erhöht jedoch die erforderliche Kopfzahl im Teilfenster; diskrete Rundung und Mindestbesetzung verändern dann die Personalstundensumme. Deshalb darf eine kleinere durchschnittliche 4h-Besetzung nicht mit einer niedrigeren Besetzung während Öffnung verwechselt werden.',
        'F03 und F04 enthalten zusätzliche historische Stunden außerhalb der angenommenen Öffnung. Diese werden nicht durch ein kleineres k als variable Bestellarbeit „wegkalibriert“. Mögliche Vor-/Nachbereitung, Logistik und Rollen-Grundlasten brauchen getrennte fachliche Budgets. Die Öffnungszeiten sind weiterhin synthetische Annahmen aus FILIALEN_ANNAHMEN, kein bestätigter realer Betriebskalender.',
        '', '## 6. Einheitliche oder unterschiedliche Kapazität?', '',
        'Deskriptive Unterschiede der Restaurants:',
        '',*md(structure[['branch_id','historical_orders_per_plan_hour','month_ratio_min','month_ratio_max','weekday_ratio_min','weekday_ratio_max']]),'',
        'Die beobachtete Kennzahl Bestellungen / geplante Netto-Stunde unterscheidet sich nach Restaurant, Monat und Wochentag. Das kann Produktmix, Tätigkeitsmix, Leerlauf, Grundlasten oder die synthetische Personalaufstockung abbilden. Es identifiziert nicht die Produktivität. Die Zahl historisch eingesetzter Personen steigt im Datensatz von 111 im November 2025 auf 172 im Oktober 2026; eine Anpassung von k an die Pläne würde auch diesen Generierungseffekt übernehmen.',
        'Ein niedrigeres k für F04 oder höheres k für F02 ließe sich aus Planabständen konstruieren. Ohne gemessene Arbeitsabläufe, Standardzeiten, Serviceziele und Tätigkeitsaufteilung wäre dies lediglich eine versteckte Kalibrierung auf historische Besetzung. Unterschiedliche Kapazitäten sind als künftige fachliche Hypothesen möglich, gegenwärtig aber nicht besser belegt als der gemeinsame Wert.',
        '', '## 7. Empfehlung je Restaurant und weitere Tests', '',
        '',*md(pd.DataFrame(rec)),'',
        'F01: Nacht-/Tagesprofil und Mindestbesetzung getrennt prüfen; keine Nachtverfügbarkeit durch Produktivitätsanpassung ersetzen. F02: Teilöffnungen und Abend-/Drive-Profil getrennt messen; daraus folgt derzeit kein belegter höherer Durchsatz pro Person. F03: Mittagsprofil und Stunden außerhalb Öffnung trennen. F04: Wochenendprofil sowie konstante Grund-/Nebenaufgaben prüfen; geringere historische Bestellungen pro Planstunde sind kein Produktivitätsnachweis.',
        'Nächste Tests: alle sechs Werte mit unveränderten Nachfragezahlen und geprüften Zeitfenster-/Rollenanforderungen vergleichen; als Hauptband 5/6/7/8, als optimistische Stresstests 9/10. Künftige Filialdifferenzierung vorab mit Arbeitsprozessdaten begründen und anschließend unabhängig an Service-/Belastungskennzahlen prüfen. Kapazität nicht anhand der späteren Dienstplanähnlichkeit auswählen.',
        '', '## 8. Separater Ausblick auf 16.–22.11.2026', '',
        'Identische gespeicherte RF-Bestellprognosen für alle sechs Werte; keine historischen Planstunden dieser Zukunftswoche vorhanden. Diese Tabelle dient nur der Größenordnung und wird nicht mit anderen historischen Wochen als datumsgleicher Ist-Vergleich ausgegeben:',
        '',*md(futuretable),'',
        '', '## Reproduktion und unveränderte Eingaben', '',
        'python -m restaurant_planning.analysis.capacity_sensitivity',
        f"Geschützte Dateien unverändert: **{summary['unchanged']}**. Rohdaten, Random-Forest-Quellcode/-Modelle, CP-SAT-Quellcode, Datenbank, Kapazitätsmodul und produktives Regelprofil werden nur gelesen. Es wurden keine Mitarbeitenden ergänzt und keine Kapazitätsannahmen dauerhaft umgestellt. Alle Ergebnisse bleiben synthetische Szenarien."]
    (output/'sensitivity_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def plot(output,annual,monthly,profile):
    os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'data/processed/.matplotlib'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,2,figsize=(13,8),layout='constrained')
    for axis,branch in zip(axes.flat,['F01','F02','F03','F04']):
        data=annual[annual.branch_id==branch].sort_values('rate')
        axis.plot(data.rate,data.weekly_scenario_hours,marker='o',label='Kapazitätsszenario')
        reference=data.weekly_historical_open_net_hours.iloc[0]
        axis.axhline(reference,color='black',linestyle='--',label='Historische Netto-Planreferenz geöffnet')
        axis.set(title=branch,xlabel='Bestellungen je Mitarbeiterstunde',ylabel='Netto-Stunden je vollständiger Woche')
        axis.set_xticks([5,6,7,8,9,10]); axis.grid(alpha=.2)
    axes[0,0].legend(fontsize=8)
    fig.suptitle('Identische historische Bestellungen/Zeiträume · Planreferenz ist kein optimaler Bedarf')
    fig.savefig(output/'weekly_capacity_comparison.png',dpi=160); plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(13,8),layout='constrained')
    for axis,branch in zip(axes.flat,['F01','F02','F03','F04']):
        data=annual[annual.branch_id==branch].sort_values('rate')
        axis.bar(data.rate,data.weekly_volume_hours,label='Menge Q/k')
        axis.bar(data.rate,data.weekly_rounding_hours,bottom=data.weekly_volume_hours,label='Aufrundung')
        axis.bar(data.rate,data.weekly_minimum_increment_hours,bottom=data.weekly_volume_hours+data.weekly_rounding_hours,label='Zusätzlicher Mindestanteil')
        axis.set(title=branch,xlabel='Bestellungen je Mitarbeiterstunde',ylabel='Netto-Stunden je vollständiger Woche'); axis.set_xticks([5,6,7,8,9,10])
    axes[0,0].legend(fontsize=8)
    fig.suptitle('Exakte Zerlegung: Menge → Rundung → Mindestbesetzung 2')
    fig.savefig(output/'hours_decomposition.png',dpi=160); plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(13,8),layout='constrained')
    for axis,branch in zip(axes.flat,['F01','F02','F03','F04']):
        for rate in [5,6,7,8,9,10]:
            data=monthly[(monthly.branch_id==branch)&(monthly.rate==rate)].sort_values('month')
            axis.plot(pd.to_datetime(data.month),data.signed_difference_pct,label=f'k={rate}')
        axis.axhline(0,color='black',linestyle='--'); axis.set(title=branch,ylabel='Abstand zur Netto-Planreferenz (%)')
        axis.tick_params(axis='x',rotation=30); axis.grid(alpha=.2)
    axes[0,0].legend(ncol=3,fontsize=8)
    fig.suptitle('Alle zwölf Monate · gleiche Bestellzahlen je Datum · keine Fit-Auswahl')
    fig.savefig(output/'monthly_plan_deviations.png',dpi=160); plt.close(fig)
    for rate in [5,6,7,8,9,10]:
        matrices={}
        for branch in ['F01','F02','F03','F04']:
            data=profile[(profile.branch_id==branch)&(profile.rate==rate)].copy()
            data['staff_difference']=data.scenario_staff_during_open-data.historical_staff_during_open
            matrices[branch]=data.pivot(index='weekday',columns='hour',values='staff_difference').reindex(index=range(7),columns=[0,4,8,12,16,20])
        limit=max(np.nanmax(np.abs(m.to_numpy())) for m in matrices.values())
        fig,axes=plt.subplots(2,2,figsize=(12,8),layout='constrained')
        for axis,(branch,matrix) in zip(axes.flat,matrices.items()):
            cmap=plt.get_cmap('RdBu_r').copy(); cmap.set_bad('#dddddd')
            mesh=axis.imshow(matrix.to_numpy(),aspect='auto',cmap=cmap,vmin=-limit,vmax=limit)
            axis.set_title(branch); axis.set_xticks(range(6),['00–04','04–08','08–12','12–16','16–20','20–24'])
            axis.set_yticks(range(7),['Mo','Di','Mi','Do','Fr','Sa','So'])
            for i in range(7):
                for j in range(6):
                    value=matrix.iloc[i,j]
                    if pd.notna(value): axis.text(j,i,f'{value:+.1f}',ha='center',va='center',fontsize=8,color='black' if abs(value)<limit*.65 else 'white')
        fig.colorbar(mesh,ax=axes.ravel().tolist(),label='Szenario − Planreferenz (Personen während Öffnung)')
        fig.suptitle(f'k={rate}, Mindestbesetzung 2 · identische historische Nachfrage · geschlossen = grau')
        fig.savefig(output/f'heatmap_k{rate}.png',dpi=160); plt.close(fig)
