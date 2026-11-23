"""Matched-period Kapazitätssensitivität, ohne Modell- oder Regeländerung."""
from pathlib import Path
import json
import hashlib
import numpy as np
import pandas as pd
from restaurant_planning.pipeline import ROOT

RATES=(5,6,7,8,9,10)
BASE_RATE=6  # Vorab festgelegter bisheriger Prototyp-Vorschlag, kein Fit-Optimum.


def decompose(orders,open_hours,rate,minimum=2):
    """Exakte Zerlegung: Menge -> Aufrunden -> Mindestbesetzung.

    Die Reihenfolge wird ausdrücklich ausgewiesen; Floor/Rundung interagieren.
    Geschlossene Fenster bleiben geschlossen, auch im nominellen 4h-Vergleich.
    """
    q=np.asarray(orders,dtype=float); h=np.asarray(open_hours,dtype=float)
    if q.shape!=h.shape or isinstance(rate,bool) or rate<=0 or not np.isfinite(rate) or isinstance(minimum,bool) or not isinstance(minimum,int) or minimum<0:
        raise ValueError('Ungültige Kapazitätsparameter')
    if not np.isfinite(q).all() or not np.isfinite(h).all() or (q<0).any() or (h<0).any() or (h>4).any():
        raise ValueError('Ungültige Nachfrage/Öffnung')
    if ((h==0)&(q>0)).any(): raise ValueError('Nachfrage bei geschlossener Filiale')
    continuous=np.divide(q,rate*h,out=np.zeros_like(q),where=h>0)
    rounded=np.ceil(continuous)
    staff=np.where(h>0,np.maximum(rounded,minimum),0)
    return pd.DataFrame(dict(staff=staff.astype(int),staff_hours=staff*h,volume_hours=q/rate,
        rounding_hours=(rounded-continuous)*h,minimum_increment_hours=(staff-rounded)*h,
        continuous_floor_hours=np.where(h>0,np.maximum(continuous,minimum)*h,0),
        at_minimum=(h>0)&(staff==minimum),floor_adds_after_rounding=(h>0)&(rounded<minimum)))


def summarize(frame,keys):
    """Abstände zur Planreferenz sind keine Fehler gegen ein optimales Ziel."""
    x=frame.copy()
    x['delta']=x.staff_hours-x.open_net_estimated_hours
    x['absolute_distance']=x.delta.abs()
    x['positive_distance']=x.delta.clip(lower=0)
    x['negative_distance']=(-x.delta).clip(lower=0)
    x['open_window']=(x.open_hours>0).astype(int)
    x['below_reference']=((x.delta<0)&(x.open_hours>0)).astype(int)
    result=x.groupby(keys,dropna=False).agg(windows=('staff_hours','size'),open_windows=('open_window','sum'),
        orders=('orders','sum'),open_hours=('open_hours','sum'),
        historical_open_net_hours=('open_net_estimated_hours','sum'),historical_all_net_hours=('net_estimated_hours','sum'),
        historical_closed_net_hours=('closed_net_estimated_hours','sum'),
        scenario_hours=('staff_hours','sum'),volume_hours=('volume_hours','sum'),rounding_hours=('rounding_hours','sum'),
        minimum_increment_hours=('minimum_increment_hours','sum'),continuous_floor_hours=('continuous_floor_hours','sum'),
        absolute_distance_hours=('absolute_distance','sum'),above_reference_hours=('positive_distance','sum'),
        below_reference_hours=('negative_distance','sum'),below_reference_windows=('below_reference','sum'),
        at_minimum_windows=('at_minimum','sum'),floor_adds_windows=('floor_adds_after_rounding','sum'),
        historical_pause_lower_hours=('open_net_lower_hours','sum'),historical_pause_upper_hours=('open_net_upper_hours','sum'),
        dst_affected_windows=('dst_affected','sum')).reset_index()
    result['signed_difference_hours']=result.scenario_hours-result.historical_open_net_hours
    result['signed_difference_pct']=100*result.signed_difference_hours/result.historical_open_net_hours.replace(0,np.nan)
    result['absolute_plan_distance_pct']=100*result.absolute_distance_hours/result.historical_open_net_hours.replace(0,np.nan)
    result['scenario_staff_during_open']=result.scenario_hours/result.open_hours.replace(0,np.nan)
    result['historical_staff_during_open']=result.historical_open_net_hours/result.open_hours.replace(0,np.nan)
    result['at_minimum_open_pct']=100*result.at_minimum_windows/result.open_windows.replace(0,np.nan)
    result['floor_adds_open_pct']=100*result.floor_adds_windows/result.open_windows.replace(0,np.nan)
    return result


def run(output=None):
    output=Path(output or ROOT/'reports/capacity_sensitivity'); output.mkdir(parents=True,exist_ok=True)
    protected=[p for p in (ROOT/'data/raw').rglob('*') if p.is_file()]
    for folder in ['optimization','forecasting']:
        protected+=list((ROOT/'src/restaurant_planning'/folder).rglob('*.py'))
    protected += [ROOT/'src/restaurant_planning/capacity.py',ROOT/'config/planning.json',ROOT/'data/processed/planning.sqlite']
    protected += list((ROOT/'models').glob('*.joblib'))
    previous=ROOT/'reports/staffing_review'
    prior_manifest=json.loads((previous/'summary.json').read_text(encoding='utf-8'))
    # The source-code / policy state is archival provenance, not an input to
    # the historical hour aggregation. Authorized later code changes do not
    # invalidate unchanged raw data, imported DB or trained forecast artifacts.
    prior_inputs={p:h for p,h in prior_manifest['protected_sha256'].items() if Path(p).suffix not in ('.py','.json')}
    if any(hashlib.sha256(Path(p).read_bytes()).hexdigest()!=h for p,h in prior_inputs.items()):
        raise ValueError('Vorherige Stundenanalyse ist veraltet; zuerst analysis.staffing erneut ausführen')
    protected += [previous/name for name in ['historical_windows.csv','weekly_history.csv','summary.json']]
    protected += [ROOT/'reports/phase2/future_forecast_default_capacity.csv']
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    history=pd.read_csv(previous/'historical_windows.csv',parse_dates=['timestamp','week_start'])
    weeks=pd.read_csv(previous/'weekly_history.csv',parse_dates=['week_start'])
    full_keys=set(zip(weeks.loc[weeks.complete_history_week,'branch_id'],weeks.loc[weeks.complete_history_week,'week_start']))
    history['complete_week']=[(b,w) in full_keys for b,w in zip(history.branch_id,history.week_start)]
    history['month']=history.timestamp.dt.strftime('%Y-%m')
    history['weekday']=history.timestamp.dt.day_of_week; history['hour']=history.timestamp.dt.hour
    history['dst_affected']=(history.dst_unresolved_shift_parts>0).astype(int)
    if len(history)!=8760 or history.duplicated(['timestamp','branch_id']).any(): raise ValueError('Historisches Raster nicht vollständig/eindeutig')
    baseline_columns=['timestamp','branch_id','orders','open_hours','open_net_estimated_hours','net_estimated_hours',
        'closed_net_estimated_hours','open_net_lower_hours','open_net_upper_hours','week_start','complete_week','month','weekday','hour','dst_affected']
    scenarios=[]
    for rate in RATES:
        x=history[baseline_columns].copy()
        numeric=decompose(x.orders,x.open_hours,rate)
        for name in numeric: x[name]=numeric[name].to_numpy()
        x['rate']=rate
        scenarios.append(x)
    frame=pd.concat(scenarios,ignore_index=True)
    full=frame[frame.complete_week].copy()
    annual=summarize(full,['branch_id','rate'])
    annual['complete_weeks']=51
    for field in ['scenario_hours','historical_open_net_hours','historical_all_net_hours','historical_closed_net_hours',
                  'volume_hours','rounding_hours','minimum_increment_hours','signed_difference_hours','absolute_distance_hours']:
        annual[f'weekly_{field}']=annual[field]/annual.complete_weeks
    weekly=summarize(full,['branch_id','week_start','rate'])
    monthly=summarize(frame,['branch_id','month','rate'])
    month_dates=history.groupby('month').timestamp.agg(lambda values:values.dt.normalize().nunique()).to_dict()
    monthly['calendar_days']=monthly.month.map(month_dates)
    monthly['equivalent_week_scenario_hours']=monthly.scenario_hours*7/monthly.calendar_days
    monthly['equivalent_week_historical_hours']=monthly.historical_open_net_hours*7/monthly.calendar_days
    # Alle Profile vergleichen exakt dieselben historischen Zeitfenster/Bestellzahlen.
    profile=summarize(full,['branch_id','weekday','hour','rate'])
    weekday=summarize(full,['branch_id','weekday','rate'])
    hour=summarize(full,['branch_id','hour','rate'])
    clean=summarize(full[full.dst_affected==0],['branch_id','rate'])
    # Minima sind reine Szenarioisolation, kein CP-SAT-Plan mit gelockerten Rollen.
    floor_scenarios=[]
    for rate in RATES:
        for minimum in (0,1,2,3):
            values=decompose(history.orders,history.open_hours,rate,minimum)
            temp=history[['branch_id','complete_week']].copy()
            temp['staff_hours']=values.staff_hours.to_numpy()
            temp['minimum']=minimum; temp['rate']=rate
            floor_scenarios.append(temp[temp.complete_week].groupby(['branch_id','rate','minimum']).staff_hours.sum().reset_index())
    floor=pd.concat(floor_scenarios,ignore_index=True)
    floor['weekly_hours']=floor.staff_hours/51
    opening=[]
    for rate in RATES:
        correct=frame[(frame.rate==rate)&frame.complete_week]
        nominal=decompose(correct.orders,np.where(correct.open_hours>0,4.0,0.0),rate)
        temp=correct[['branch_id','orders','open_hours','staff_hours']].copy()
        temp['nominal4_staff_hours']=nominal.staff_hours.to_numpy()
        grouped=temp.groupby('branch_id').agg(correct_hours=('staff_hours','sum'),nominal4_hours=('nominal4_staff_hours','sum'),
                                               actual_open_hours=('open_hours','sum'),orders=('orders','sum')).reset_index()
        grouped['rate']=rate
        grouped['weekly_correct_hours']=grouped.correct_hours/51
        grouped['weekly_nominal4_hours']=grouped.nominal4_hours/51
        grouped['weekly_unit_error_hours']=(grouped.nominal4_hours-grouped.correct_hours)/51
        grouped['unit_error_pct']=100*(grouped.nominal4_hours/grouped.correct_hours-1)
        opening.append(grouped)
    opening=pd.concat(opening,ignore_index=True)
    future=pd.read_csv(ROOT/'reports/phase2/future_forecast_default_capacity.csv',parse_dates=['timestamp'])
    future=future[(future.timestamp>='2026-11-16')&(future.timestamp<'2026-11-23')].copy()
    future_rows=[]
    for rate in RATES:
        values=decompose(future.predicted_orders,future.open_hours,rate)
        temp=future[['branch_id','predicted_orders']].copy()
        for name in values: temp[name]=values[name].to_numpy()
        grouped=temp.groupby('branch_id').agg(forecast_orders=('predicted_orders','sum'),scenario_hours=('staff_hours','sum'),
            volume_hours=('volume_hours','sum'),rounding_hours=('rounding_hours','sum'),minimum_increment_hours=('minimum_increment_hours','sum')).reset_index()
        grouped['rate']=rate; future_rows.append(grouped)
    future_summary=pd.concat(future_rows,ignore_index=True)
    # Beschreibung der Referenz, kein Kapazitäts-Fit und keine Auswahl nach Distanz.
    base=full[full.rate==BASE_RATE]
    structural=[]
    for branch,g in base.groupby('branch_id'):
        ratios=g.groupby('month').apply(lambda part:part.orders.sum()/part.open_net_estimated_hours.sum())
        weekday_rates=g.groupby('weekday').apply(lambda part:part.orders.sum()/part.open_net_estimated_hours.sum())
        night=g[g.hour.isin([0,4])]; daytime=g[g.hour.isin([8,12,16,20])]
        structural.append(dict(branch_id=branch,orders=g.orders.sum(),historical_open_net_hours=g.open_net_estimated_hours.sum(),
            historical_orders_per_plan_hour=g.orders.sum()/g.open_net_estimated_hours.sum(),
            month_ratio_min=ratios.min(),month_ratio_max=ratios.max(),weekday_ratio_min=weekday_rates.min(),weekday_ratio_max=weekday_rates.max(),
            weekend_order_mean=g[g.weekday>=5].orders.mean(),weekday_order_mean=g[g.weekday<5].orders.mean(),
            night_open_hours=night.open_hours.sum(),night_orders=night.orders.sum(),day_orders=daytime.orders.sum(),
            closed_plan_hours=g.closed_net_estimated_hours.sum(),recommended_base_rate=BASE_RATE,
            recommendation_status='provisional_common_scenario_no_branch_productivity_evidence'))
    structural=pd.DataFrame(structural)
    exports={'window_scenarios.csv':frame,'annual_comparison.csv':annual,'weekly_comparison.csv':weekly,
             'monthly_comparison.csv':monthly,'weekday_hour_comparison.csv':profile,'weekday_comparison.csv':weekday,
             'hour_comparison.csv':hour,'dst_excluded_comparison.csv':clean,'minimum_staff_sensitivity.csv':floor,
             'opening_hours_effect.csv':opening,'future_week_comparison.csv':future_summary,'restaurant_structure.csv':structural}
    for filename,table in exports.items(): table.to_csv(output/filename,index=False,encoding='utf-8-sig')
    summary=dict(rates=list(RATES),minimum_baseline=2,historical_windows=len(history),complete_week_windows=int(history.complete_week.sum()),
        full_weeks=51,scope='synthetic historical observations 2025-11-01 through 2026-10-31; primary matched complete weeks',
        historical_dst_affected_windows=int(history.dst_affected.sum()),
        comparison='scenario productive local net hours versus historical estimated net during same opening and exact same demand windows',
        base_recommendation={branch:BASE_RATE for branch in structural.branch_id},
        recommendation_rule='Keep predeclared common provisional anchor 6; do not choose by closeness to historical schedule. Branch-specific productivity is not identified.',
        observed_orders_used_only_for_retrospective_description=True,models_retrained=False,cp_sat_executed=False,
        decomposition='volume Q/k, then ceiling increment, then minimum increment; interactions are order-dependent',
        protected_sha256=hashes,unchanged=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in hashes.items()))
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    from .sensitivity_report import report
    report(output)
    print(annual[['branch_id','rate','weekly_scenario_hours','weekly_historical_open_net_hours','signed_difference_pct','at_minimum_open_pct']].round(2).to_string(index=False))
    return summary


if __name__=='__main__': run()
