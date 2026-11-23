"""Reproduzierbare deskriptive Analyse; Spitzen sind keine automatischen Fehler."""
import json
import os
from restaurant_planning.pipeline import ROOT
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'data/processed/.matplotlib'))
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def analyze(data,directory):
    directory.mkdir(parents=True,exist_ok=True)
    x=data.assign(weekday=data.timestamp.dt.day_of_week,hour=data.timestamp.dt.hour,
                  month=data.timestamp.dt.strftime('%Y-%m'),weekend=data.timestamp.dt.day_of_week>=5)
    summaries={}
    for name,keys in [('restaurants',['branch_id']),('weekday_hour',['branch_id','weekday','hour']),
                      ('monthly',['branch_id','month']),('weekend',['branch_id','weekend'])]:
        table=x.groupby(keys).agg(windows=('orders','size'),orders_sum=('orders','sum'),orders_mean=('orders','mean'),
                                  orders_max=('orders','max'),open_hours=('open_hours','sum')).reset_index()
        table['orders_per_open_hour']=table.orders_sum/table.open_hours.replace(0,float('nan'))
        table.to_csv(directory/f'{name}.csv',index=False)
        summaries[name]=table
    peaks=x.sort_values('orders',ascending=False).head(30)
    peaks.to_csv(directory/'peaks.csv',index=False)
    audit=dict(rows=len(x),missing_values=int(x[['orders','open_hours','timestamp','branch_id']].isna().sum().sum()),
               duplicate_windows=int(x.duplicated(['branch_id','timestamp']).sum()),negative_orders=int((x.orders<0).sum()),
               orders_while_closed=int(((x.orders>0)&(x.open_hours==0)).sum()),closed_windows=int((x.open_hours==0).sum()),
               min_orders=int(x.orders.min()),max_orders=int(x.orders.max()),p99=float(x.orders.quantile(.99)),
               note='Vollständiges 4h-Raster bei Datenladung geprüft. 99%-Quantil und Spitzen sind deskriptiv, keine bestätigten Ausreißerfehler. Keine extern validierte obere Bestellgrenze vorhanden.')
    (directory/'quality.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    fig,axes=plt.subplots(2,2,figsize=(13,8),layout='constrained')
    summaries['restaurants'].set_index('branch_id').orders_sum.plot.bar(ax=axes[0,0],title='Synthetische Bestellungen je Restaurant',rot=0)
    x.groupby(['hour','branch_id']).orders.mean().unstack().plot(ax=axes[0,1],title='Mittelwert je 4h-Fenster',marker='o')
    x.groupby(['weekday','branch_id']).orders.mean().unstack().plot(ax=axes[1,0],title='Wochentage (0=Mo, 6=So)',marker='o')
    x.groupby(['month','branch_id']).orders.mean().unstack().plot(ax=axes[1,1],title='Monatlicher Mittelwert je Fenster',rot=35)
    for ax in axes.flat: ax.set_ylabel('Bestellungen'); ax.grid(alpha=.2)
    axes[0,1].set_xticks([0,4,8,12,16,20],['00–04','04–08','08–12','12–16','16–20','20–24'])
    axes[0,1].set_xlabel('Zeitfenster (lokal)')
    fig.savefig(directory/'demand_analysis.png',dpi=160)
    plt.close(fig)
    observations=[]
    for branch,group in x.groupby('branch_id'):
        wk=summaries['weekend'].set_index(['branch_id','weekend']).orders_mean
        effect=100*(wk[branch,True]/wk[branch,False]-1)
        hourly=group.groupby('hour').orders.mean()
        daily=group.groupby('weekday').orders.mean()
        monthly=group.groupby('month').orders.mean()
        observations.append(f"{branch}: Wochenende {effect:+.1f}% gegenüber Werktagen je Fenster; stärkster Wochentag {daily.idxmax()} (0=Mo), stärkstes Zeitfenster ab {hourly.idxmax():02d}:00; höchster Monatsmittelwert {monthly.idxmax()} ({monthly.max():.2f}), niedrigster {monthly.idxmin()} ({monthly.min():.2f}).")
    text=['# Nachfrageanalyse – synthetische Daten','',f'{len(x)} Fenster, {x.timestamp.min()} bis {x.timestamp.max()}.',
          '',summaries['restaurants'].to_string(index=False),'',summaries['weekend'].to_string(index=False),'',
          *observations,'',
          'Monatsschwankungen sind deskriptiv. Ein einziges synthetisches Jahr belegt keine wiederkehrende reale Saisonalität.',
          'Details nach Wochentag/Uhrzeit stehen in weekday_hour.csv, Monatsschwankungen in monthly.csv, die 30 höchsten Fenster in peaks.csv.',
          '',json.dumps(audit,ensure_ascii=False,indent=2)]
    (directory/'analysis.md').write_text('\n'.join(text),encoding='utf-8')
    return audit
