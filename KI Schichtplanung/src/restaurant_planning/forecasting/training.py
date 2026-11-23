"""CLI für Analyse, fest getrennte Evaluation und anschließendes Betriebsmodell."""
import argparse
from dataclasses import asdict
import hashlib
import json
import platform
import sqlite3
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error,mean_squared_error
from sklearn.inspection import permutation_importance
from .data import load_data,fingerprint
from .model import training_matrix,forecast,MAX_HORIZON_DAYS
from .analysis import analyze
from restaurant_planning.capacity import load_capacity_assumptions,derive_staff,compare_plan
from restaurant_planning.pipeline import ROOT

SEED=42
CONFIGS=[dict(n_estimators=160,max_depth=16,min_samples_leaf=3,max_features=1.0),
         dict(n_estimators=160,max_depth=None,min_samples_leaf=8,max_features=1.0)]


def split_data(data):
    return {name:data[(data.timestamp>=start)&(data.timestamp<end)].copy()
            for name,start,end in [('train','2025-11-01','2026-09-01'),('validation','2026-09-01','2026-10-01'),('test','2026-10-01','2026-11-01')]}


def metrics(frame,split,method):
    result=[]
    for branch in ['All']+sorted(frame.branch_id.unique()):
        subset=frame if branch=='All' else frame[frame.branch_id==branch]
        result.append(dict(split=split,model=method,branch_id=branch,windows=len(subset),
                           mae=float(mean_absolute_error(subset.orders,subset.predicted_orders)),
                           rmse=float(np.sqrt(mean_squared_error(subset.orders,subset.predicted_orders)))))
    return result


def scored_forecast(model,data,schedule,origin,days,method):
    prediction=forecast(model,data,schedule,origin,days,method)
    return prediction.merge(data[['timestamp','branch_id','orders']],on=['timestamp','branch_id'],validate='one_to_one')


def run_training(database=None,output=None):
    capacity=load_capacity_assumptions(ROOT/'config/planning.json')
    database=Path(database or ROOT/'data/processed/planning.sqlite').resolve()
    output=Path(output or ROOT/'reports/phase2')
    output.mkdir(parents=True,exist_ok=True)
    models=ROOT/'models'; models.mkdir(exist_ok=True)
    data,schedule=load_data(database)
    if data.timestamp.min()!=pd.Timestamp('2025-11-01') or data.timestamp.max()!=pd.Timestamp('2026-10-31 20:00'):
        raise ValueError('Dieses Evaluationsprotokoll erwartet November 2025 bis Oktober 2026')
    analyze(data,output/'analysis')
    parts=split_data(data)
    x,y,training_dates=training_matrix(parts['train'],schedule)
    candidates=[]; fitted=[]
    for params in CONFIGS:
        model=RandomForestRegressor(**params,random_state=SEED,n_jobs=1)
        model.fit(x,y)
        validation=scored_forecast(model,data,schedule,'2026-09-01',30,'random_forest')
        score=mean_absolute_error(validation.orders,validation.predicted_orders)
        candidates.append(dict(parameters=params,validation_mae=float(score)))
        fitted.append((model,validation))
    best=int(np.argmin([c['validation_mae'] for c in candidates]))
    model,validation=fitted[best]
    selected=CONFIGS[best]
    all_metrics=[]; predictions=[]
    for split,origin,days in [('validation','2026-09-01',30),('test','2026-10-01',31)]:
        for method in ('random_forest','historical_mean','seasonal_naive'):
            frame=validation.copy() if split=='validation' and method=='random_forest' else scored_forecast(model,data,schedule,origin,days,method)
            all_metrics.extend(metrics(frame,split,method))
            frame['split']=split; frame['model']=method
            predictions.append(frame)
    scores=pd.DataFrame(all_metrics)
    scores.to_csv(output/'metrics.csv',index=False)
    combined=pd.concat(predictions,ignore_index=True)
    combined.to_csv(output/'evaluation_predictions.csv',index=False)
    # Permutation der validierten rekursiven Merkmale; korrelierte Lags begrenzen Interpretation.
    recursive_x=validation[[f'feature__{c}' for c in x.columns]].copy(); recursive_x.columns=x.columns
    permutation=permutation_importance(model,recursive_x,validation.orders,scoring='neg_mean_absolute_error',n_repeats=5,random_state=SEED,n_jobs=1)
    importance=pd.DataFrame(dict(feature=x.columns,impurity_importance=model.feature_importances_,
                                 validation_permutation_mae_increase=permutation.importances_mean,
                                 permutation_std=permutation.importances_std)).sort_values('validation_permutation_mae_increase',ascending=False)
    importance.to_csv(output/'feature_importance.csv',index=False)
    digest=fingerprint(data,schedule)
    evaluation_bundle=dict(model=model,schedule=schedule,feature_names=list(x.columns),data_fingerprint=digest,
                           trained_until='2026-08-31',role='evaluation_only')
    joblib.dump(evaluation_bundle,models/'demand_evaluation.joblib',compress=3)
    # Erst nach abgeschlossener Auswertung: separates Betriebsmodell auf allen bekannten Zielwerten.
    final_x,final_y,_=training_matrix(data,schedule)
    production=RandomForestRegressor(**selected,random_state=SEED,n_jobs=1).fit(final_x,final_y)
    bundle=dict(model=production,schedule=schedule,feature_names=list(final_x.columns),data_fingerprint=digest,
                trained_until='2026-10-31',forecast_origin='2026-11-01',max_horizon_days=MAX_HORIZON_DAYS,
                history=data,role='production_synthetic_demo',sklearn_version=sklearn.__version__)
    target=models/'demand_production.joblib'; tmp=target.with_suffix('.tmp')
    joblib.dump(bundle,tmp,compress=3); tmp.replace(target)
    future=forecast(production,data,schedule,'2026-11-01',31)
    future=derive_staff(future,capacity)
    future.to_csv(output/'future_forecast_default_capacity.csv',index=False)
    with sqlite3.connect(database) as db:
        shifts=pd.read_sql_query("SELECT employee_id,branch_id,start_local,end_local,time_status FROM historical_entries WHERE kind='shift'",db)
    comparison=derive_staff(combined[(combined.model=='random_forest')&(combined.split=='test')],capacity)
    comparison=compare_plan(comparison,shifts)
    comparison.to_csv(output/'staffing_vs_historical_plan.csv',index=False)
    metadata=dict(seed=SEED,selected_parameters=selected,candidates=candidates,data_fingerprint=digest,
        source='synthetic',python=platform.python_version(),sklearn=sklearn.__version__,numpy=np.__version__,pandas=pd.__version__,
        split_windows={k:len(v) for k,v in parts.items()},training_feature_rows=len(x),production_feature_rows=len(final_x),
        training_target_min=str(training_dates.min()),training_target_max=str(training_dates.max()),
        evaluation_model_trained_until='2026-08-31',production_model_trained_until='2026-10-31',
        forecast_origin='2026-11-01',forecast_end_exclusive='2026-12-02',max_horizon_days=MAX_HORIZON_DAYS,
        protocol='Frozen origin per month; recursive weekly lags; no observed targets inside forecast horizon; choose configuration only on September MAE; October used once for final evaluation.',
        features=list(x.columns),model_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        capacity_defaults=dict(**asdict(capacity),validated=False),
        plan_comparison=dict(windows=len(comparison),uncertain_windows=int(comparison.historical_time_uncertain.sum()),
            average_derived_equivalent=float(comparison.staff_equivalent_4h.mean()),
            average_plan_equivalent=float(comparison.historical_plan_equivalent_4h.mean())))
    (output/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    plot_results(combined,output)
    write_report(scores,importance,metadata,future,output)
    return scores


def plot_results(frame,output):
    import matplotlib.pyplot as plt
    test=frame[frame.split=='test']
    fig,axes=plt.subplots(4,1,figsize=(14,12),layout='constrained')
    for axis,branch in zip(axes,sorted(test.branch_id.unique())):
        subset=test[test.branch_id==branch]
        daily=subset.assign(date=subset.timestamp.dt.normalize()).groupby(['date','model']).agg(actual=('orders','sum'),forecast=('predicted_orders','sum')).reset_index()
        actual=daily[daily.model=='random_forest'].set_index('date').actual
        axis.plot(actual.index,actual,label='Synthetische Beobachtung',color='black')
        for method in ('random_forest','historical_mean','seasonal_naive'):
            d=daily[daily.model==method]; axis.plot(d.date,d.forecast,label=method,alpha=.8)
        axis.set_title(f'{branch} · Oktober 2026 · Monatsprognose vom 01.10.'); axis.set_ylabel('Bestellungen/Tag'); axis.legend(ncol=4,fontsize=8); axis.grid(alpha=.2)
    fig.savefig(output/'test_forecast.png',dpi=160); plt.close(fig)
    fig,axis=plt.subplots(figsize=(7,6),layout='constrained')
    rf=test[test.model=='random_forest']; axis.scatter(rf.orders,rf.predicted_orders,s=8,alpha=.4)
    limit=max(rf.orders.max(),rf.predicted_orders.max()); axis.plot([0,limit],[0,limit],color='black')
    axis.set(xlabel='Synthetisch beobachtete Bestellungen / 4h',ylabel='Prognostizierte Bestellungen / 4h',title='Oktober-Test: Random Forest')
    fig.savefig(output/'test_scatter.png',dpi=160); plt.close(fig)


def write_report(scores,importance,metadata,future,output):
    assessment=[]
    for split in ['validation','test']:
        values=scores[(scores.split==split)&(scores.branch_id=='All')].set_index('model')
        rf=values.loc['random_forest']; mean=values.loc['historical_mean']
        assessment.append(f'{split}: Random Forest MAE {rf.mae:.4f}, RMSE {rf.rmse:.4f}; '
                          f'historischer Durchschnitt MAE {mean.mae:.4f}, RMSE {mean.rmse:.4f}. '
                          f'MAE-Differenz RF minus Durchschnitt {rf.mae-mean.mae:+.4f}.')
    lines=['# Phase 2 – Nachfrageprognose und hypothetischer Personalbedarf','',
           'Alle Zielwerte sind synthetische Bestellzahlen. Es wurde kein Personalbedarfsmodell trainiert.',
           '', '## Evaluation', '', 'MAE und RMSE in Bestellungen pro Restaurant und 4h-Fenster; All ist fenstergewichtet, keine Metrik auf Tagessummen.',
           '',scores.round(4).to_string(index=False),'','## Wichtigste Merkmale (Validierungs-Permutation)', '',
           importance.head(10).round(4).to_string(index=False),'',
           'Permutation misst Veränderung des MAE, keine Kausalität. Korrelierte Lags können sich gegenseitig ersetzen; saisonale Merkmale sind mit nur einem Jahr nicht stabil validierbar.',
           '', '## Beispiel: 01.11.2026, F01', '',
           future[(future.branch_id=='F01')&(future.timestamp<'2026-11-02')][['timestamp','predicted_orders','open_hours','required_staff']].to_string(index=False,float_format=lambda value:f'{value:.3f}'),
           '', '## Protokoll und Grenzen', '',json.dumps(metadata,ensure_ascii=False,indent=2),
           '', 'Training: November–August; erste 28 Tage nur Lag-Aufwärmphase. Validierung: gesamter September mit Stichtag 01.09. Test: gesamter Oktober mit Stichtag 01.10. Modellgewichte bleiben im Test auf dem Stand Ende August; Septemberwerte sind ab Oktober als abgeschlossene Historie verfügbar.',
           'Historischer Durchschnitt: Mittelwert je Filiale/Wochentag/4h-Slot aus vor dem Stichtag bekannten Beobachtungen. Saisonale Naive: letzte vollständig bekannte Woche wird rekursiv wiederholt. Alle Verfahren verwenden dieselbe Öffnungszeitenannahme und denselben Horizont.',
           'Das Betriebsmodell wird erst nach der Evaluation mit den ausgewählten Parametern auf November 2025 bis Oktober 2026 neu trainiert. Seine Trainingsgüte wird nicht als Testgüte ausgegeben.',
           f'Kapazität: max(Mindestbesetzung, ceil(Bestellungen / (Bestellungen pro Mitarbeiterstunde × geöffnete Stunden))). Geschlossene Fenster erhalten 0. Standardannahme {metadata["capacity_defaults"]["orders_per_employee_hour"]:g} Bestellungen/Mitarbeiterstunde und {metadata["capacity_defaults"]["minimum_staff"]} Mitarbeitende ist hypothetisch und unvalidiert. Mitarbeitende werden während der geöffneten Teilzeit des Fensters als konstant anwesend angenommen.',
           'Planvergleich nutzt Brutto-Überlappungsstunden / 4 als äquivalente Besetzung und dieselbe Bezugsgröße für abgeleiteten Bedarf. Keine Pausen-/Qualifikationsprüfung und kein Optimalitätsnachweis. Fenster mit ungeklärten DST-Schichten werden im Stundenvergleich nicht bewertet.',
           'Es liegen keine bestätigten optimalen Personalbedarfslabels vor. Innerhalb eines 4h-Fensters können Belastungsspitzen verborgen sein. Kalenderfeiertage, Wetter und Ereignisse sind nicht zuverlässig vorab bereitgestellt und werden nicht aus zukünftigen Ist-Daten rekonstruiert.',
           'Ein synthetisches Jahr erlaubt nur eine begrenzte Demonstration. Keine reale Produktivitätsvalidierung, keine kalibrierten Prognoseintervalle, keine automatische Freigabe als Produktionsplanung.',
           'Ergebnisbewertung: '+' '.join(assessment)+' Ein synthetisches Jahr belegt keinen robusten Vorteil auf realen Daten. Das Nachfragewachstum ist eine synthetische Annahme.',
           'Die Ergebnisse können als ausdrücklich hypothetische Bedarfsszenarien an spätere CP-SAT-Experimente übergeben werden; bestätigte Kapazitäten, Rollenanforderungen, Pausen, Regeln und historische Gültigkeiten fehlen weiterhin.',
           '', '## Reproduktion', '', 'python -m restaurant_planning.forecasting.training',
           'Seed 42, ein Rechenthread, sortierte Eingaben, feste zwei Kandidaten. Modelle, Parameter, Paketversionen, Datenfingerabdruck und Modellhash werden gespeichert. Nur vertrauenswürdige eigene joblib-Dateien laden.',
           '', '## Technische Quellen', '',
           '[RandomForestRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor.html)',
           '[Permutation importance](https://scikit-learn.org/stable/modules/generated/sklearn.inspection.permutation_importance.html)']
    (output/'model_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    print(run_training(args.database,args.output).round(3).to_string(index=False))


if __name__=='__main__': main()
