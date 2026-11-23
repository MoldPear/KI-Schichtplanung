"""Einheitliche Merkmale für Training und rekursive Stichtagsprognose."""
import numpy as np
import pandas as pd
from .data import scheduled_hours

MAX_HORIZON_DAYS=31
LAGS=(7,14,21,28)


def feature_row(timestamp,branch,history,schedule):
    t=pd.Timestamp(timestamp)
    values=[history.get((branch,t-pd.Timedelta(days=days)),np.nan) for days in LAGS]
    row={f'branch_{b}':float(branch==b) for b in sorted(schedule)}
    row.update(weekday=t.day_of_week,hour=t.hour,month=t.month,day_of_month=t.day,
        weekend=int(t.day_of_week>=5),day_of_year_sin=np.sin(2*np.pi*t.day_of_year/365.25),
        day_of_year_cos=np.cos(2*np.pi*t.day_of_year/365.25),scheduled_open_hours=scheduled_hours(t,branch,schedule))
    row.update({f'lag_{days}d':value for days,value in zip(LAGS,values)})
    row['mean_previous_4_weeks']=float(np.mean(values))
    return row


def training_matrix(data,schedule):
    history={}
    rows,targets,dates=[],[],[]
    for r in data.sort_values(['timestamp','branch_id']).itertuples():
        features=feature_row(r.timestamp,r.branch_id,history,schedule)
        if np.isfinite(list(features.values())).all():
            rows.append(features); targets.append(r.orders); dates.append(r.timestamp)
        # Target becomes observable only at window end. Weekly lags are always earlier.
        history[r.branch_id,r.timestamp]=float(r.orders)
    return pd.DataFrame(rows),np.asarray(targets),pd.DatetimeIndex(dates)


def forecast(model,history_data,schedule,origin,days,method='random_forest'):
    """origin: Tagesbeginn; nur abgeschlossene Fenster bis origin sind bekannt.

    Ein Monat wird in einem Lauf vorhergesagt. Vorhersagen ersetzen unbekannte
    Verzögerungswerte; echte Zielwerte sind dieser Funktion nicht zugänglich.
    """
    origin=pd.Timestamp(origin)
    if origin.tzinfo is not None or origin!=origin.normalize(): raise ValueError('Lokaler Prognosestichtag muss Tagesbeginn sein')
    if isinstance(days,bool) or not isinstance(days,int) or not 1<=days<=MAX_HORIZON_DAYS: raise ValueError('Prognosehorizont: 1 bis 31 Tage')
    if method not in ('random_forest','historical_mean','seasonal_naive'): raise ValueError('Unbekannte Prognosemethode')
    known=history_data[(history_data.available_at<=origin)&(history_data.timestamp<origin)].copy()
    expected=pd.date_range(origin-pd.Timedelta(days=28),origin-pd.Timedelta(hours=4),freq='4h')
    for branch in schedule:
        if not set(expected).issubset(set(known.loc[known.branch_id==branch,'timestamp'])):
            raise ValueError('Mindestens 28 vollständig bekannte Tage unmittelbar vor dem Stichtag erforderlich')
    history={(r.branch_id,r.timestamp):float(r.orders) for r in known.itertuples()}
    means=known.assign(weekday=known.timestamp.dt.day_of_week,hour=known.timestamp.dt.hour).groupby(['branch_id','weekday','hour']).orders.mean().to_dict()
    results=[]
    # Tagesweise Batch-Prognose, da wöchentliche Lags keine Abhängigkeit innerhalb eines Tages besitzen.
    for day in pd.date_range(origin,periods=days,freq='D'):
        slots=[(day+pd.Timedelta(hours=hour),branch) for hour in range(0,24,4) for branch in sorted(schedule)]
        features=pd.DataFrame([feature_row(t,b,history,schedule) for t,b in slots])
        if method=='random_forest':
            predictions=model.predict(features)
        elif method=='historical_mean':
            predictions=[means[b,t.day_of_week,t.hour] for t,b in slots]
        else:
            predictions=[history[b,t-pd.Timedelta(days=7)] for t,b in slots]
        for idx,((t,branch),prediction) in enumerate(zip(slots,predictions)):
            opened=scheduled_hours(t,branch,schedule)
            value=max(0,float(prediction)) if opened else 0.0
            history[branch,t]=value
            record=dict(timestamp=t,branch_id=branch,predicted_orders=value,open_hours=opened,
                                origin=origin,horizon_day=(t.normalize()-origin).days+1,
                                predicted_lag_count=sum(t-pd.Timedelta(days=d)>=origin for d in LAGS),
                                data_origin='forecast_from_synthetic')
            record.update({f'feature__{k}':v for k,v in features.iloc[idx].items()})
            results.append(record)
    return pd.DataFrame(results)
