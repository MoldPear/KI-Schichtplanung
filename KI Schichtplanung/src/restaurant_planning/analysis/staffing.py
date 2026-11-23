"""Audit von Vertragsstunden, historischer Planbesetzung und Kapazitätsannahmen.

Keine Änderung an Datenbank, Rohdaten, Modellen oder Planungsregelprofil.
"""
from collections import defaultdict,Counter
from datetime import datetime,timedelta,time
from pathlib import Path
import hashlib
import json
import sqlite3
import numpy as np
import pandas as pd
from restaurant_planning.pipeline import ROOT
from restaurant_planning.models.time import utc_candidates
from restaurant_planning.optimization.problem import is_open
from restaurant_planning.forecasting.data import load_data
from restaurant_planning.capacity import derive_staff,CapacityAssumptions

HISTORY_START=datetime(2025,11,1)
HISTORY_END=datetime(2026,11,1)
TARGET_START=pd.Timestamp('2026-11-16')
TARGET_END=pd.Timestamp('2026-11-23')
RATES=[4,5,6,7,8,10,12,15,20,25,30]


def monday(moment):
    return datetime.combine(moment.date()-timedelta(days=moment.weekday()),time())


def overlap_hours(start,end,begin,finish):
    return max(0,(min(end,finish)-max(start,begin)).total_seconds()/3600)


def net_bounds(gross_overlap,gross_shift,break_hours):
    """Ohne Pausenposition: Untergrenze, neutrale Verteilung, Obergrenze."""
    net=gross_shift-break_hours
    return max(0,gross_overlap-break_hours),gross_overlap*net/gross_shift,min(gross_overlap,net)


def source_break(gross_hours):
    """Zu prüfende Excel-Rechenhypothese; keine gesetzliche Pausenfeststellung."""
    return .5 if gross_hours>6 else 0.0


def audit_sources(db,shifts,employees):
    raw=pd.read_sql_query("SELECT sheet,row_number,payload FROM raw_rows r JOIN sources s ON s.id=r.source_id WHERE s.kind='historical_excel'",db)
    expected_rows=[]; overview=[]
    for row in raw.itertuples():
        values=json.loads(row.payload)
        if row.sheet=='Übersicht' and row.row_number>=6 and len(values)>=7:
            overview.append(dict(month=values[0],branch_id=values[1],source_shifts=values[4],source_net_hours=values[5]))
        elif row.sheet!='Übersicht' and row.row_number>=7 and len(values)>2 and isinstance(values[1],str) and values[1].startswith('M'):
            expected_rows.append(dict(month=row.sheet[:7],branch_id=row.sheet[-3:],employee_id=values[1],source_shifts=values[-3],source_net_hours=values[-2],location=f'{row.sheet}:R{row.row_number}'))
    monthly=shifts.groupby(['month','branch_id','employee_id']).agg(reconstructed_shifts=('id','size'),reconstructed_gross_hours=('gross_wall_hours','sum'),reconstructed_net_hours=('source_net_hours','sum')).reset_index()
    checks=pd.DataFrame(expected_rows).merge(monthly,on=['month','branch_id','employee_id'],how='left').fillna({'reconstructed_shifts':0,'reconstructed_gross_hours':0,'reconstructed_net_hours':0})
    checks['net_difference']=checks.reconstructed_net_hours-checks.source_net_hours
    checks['shift_difference']=checks.reconstructed_shifts-checks.source_shifts
    if (checks.net_difference.abs()>1e-8).any() or (checks.shift_difference!=0).any():
        raise ValueError('Excel-Nettohypothese oder Schichtzählung stimmt nicht mit Quellzeilen überein')
    month_checks=pd.DataFrame(overview).merge(monthly.groupby(['month','branch_id'])[['reconstructed_shifts','reconstructed_net_hours','reconstructed_gross_hours']].sum().reset_index(),on=['month','branch_id'],validate='one_to_one')
    month_checks['net_difference']=month_checks.reconstructed_net_hours-month_checks.source_net_hours
    if month_checks.net_difference.abs().max()>1e-8: raise ValueError('Monatsübersicht stimmt nicht mit Rekonstruktion überein')
    master_rows=pd.read_sql_query("SELECT payload FROM raw_rows r JOIN sources s ON s.id=r.source_id WHERE s.kind='master' AND sheet='Mitarbeitende' AND row_number>1",db)
    raw_employees=[json.loads(v) for v in master_rows.payload]
    contracts=employees[['mitarbeiter_id','stammfiliale_id','vertragsstunden_woche','vertrag_seit','vertrag_befristet_bis']].copy()
    contracts['raw_weekly_hours']=[next(v[11] for v in raw_employees if v[0]==identifier) for identifier in contracts.mitarbeiter_id]
    contracts['difference']=contracts.vertragsstunden_woche-contracts.raw_weekly_hours
    a=shifts[['employee_id','branch_id','date','kind','start_local','end_local']]
    counts=dict(employee_rows=len(employees),unique_employee_ids=employees.mitarbeiter_id.nunique(),raw_employee_rows=len(raw_employees),
        raw_unique_employee_ids=len({v[0] for v in raw_employees}),contract_hours=float(employees.vertragsstunden_woche.sum()),
        raw_contract_hours=float(sum(v[11] for v in raw_employees)),contract_mismatch_rows=int((contracts.difference!=0).sum()),
        canonical_shifts=len(shifts),duplicate_canonical_shift_keys=int(a.duplicated().sum()),
        duplicate_employee_time_keys=int(shifts.duplicated(['employee_id','start_local','end_local']).sum()),
        shift_observations=int(db.execute("SELECT COUNT(*) FROM historical_observations WHERE kind='shift'").fetchone()[0]),
        observation_sources_per_shift=[dict(count=int(r[0]),shifts=int(r[1])) for r in db.execute("SELECT n,COUNT(*) FROM (SELECT canonical_id,COUNT(*) n FROM historical_observations WHERE kind='shift' GROUP BY canonical_id) GROUP BY n")],
        additional_on_call_agreements=int(db.execute("SELECT COUNT(*) FROM employee_details WHERE category='Abrufvereinbarungen'").fetchone()[0]),
        checked_employee_month_rows=len(checks),checked_branch_month_rows=len(month_checks),
        net_reconstruction_max_difference=float(checks.net_difference.abs().max()))
    overlaps=0
    for _,group in shifts.groupby('employee_id'):
        latest=None
        for r in group.sort_values('start').itertuples():
            if latest is not None and r.start<latest: overlaps+=1
            latest=max(latest,r.end) if latest is not None else r.end
    counts['historical_overlapping_shifts']=overlaps
    counts['foreign_key_errors']=len(db.execute('PRAGMA foreign_key_check').fetchall())
    counts['currently_active_employees']=sum(json.loads(v).get('status')=='Aktiv' for v in employees.attributes)
    contracts['active_for_target_week']=[datetime.fromisoformat(r.vertrag_seit).date()<=TARGET_START.date() and
        (pd.isna(r.vertrag_befristet_bis) or datetime.fromisoformat(r.vertrag_befristet_bis).date()>=(TARGET_END-pd.Timedelta(days=1)).date()) for r in contracts.itertuples()]
    counts['employees_contract_valid_whole_target_week']=int(contracts.active_for_target_week.sum())
    return counts,checks,month_checks,contracts


def aggregate_history(shifts,schedule):
    """Schichtspannen nach Kalenderwoche und 4h-Fenster teilen.

    Netto wird proportional verteilt; zusätzlich sind Grenzen ohne angenommene
    Pausenposition vorhanden. Arbeitsstunden außerhalb der Öffnung bleiben erhalten.
    """
    weeks=defaultdict(Counter); windows=defaultdict(Counter)
    for row in shifts.itertuples():
        start,end=row.start,row.end; gross=row.gross_wall_hours; pause=row.break_hours
        # Wochenaufteilung umfasst auch bekannte Nachläufe hinter dem Monatsende.
        cursor=monday(start)
        while cursor<end:
            finish=cursor+timedelta(days=7)
            g=overlap_hours(start,end,cursor,finish)
            if g:
                lower,estimate,upper=net_bounds(g,gross,pause)
                item=weeks[cursor,row.branch_id]
                item['gross_wall_hours']+=g; item['net_estimated_hours']+=estimate
                item['net_lower_hours']+=lower; item['net_upper_hours']+=upper
                if start>=cursor and start<finish:
                    item['shifts_started']+=1; item['net_start_date_accounting_hours']+=row.source_net_hours
                item['shift_parts']+=1
                item['dst_unresolved_shift_parts']+=row.time_status!='valid'
            cursor=finish
        # Originale 4h-Fenster, ergänzt um ausdrücklich getrennte Nachläufe.
        cursor=start.replace(hour=(start.hour//4)*4,minute=0,second=0,microsecond=0)
        while cursor<end:
            finish=cursor+timedelta(hours=4)
            begin=max(start,cursor); stop=min(end,finish)
            g=(stop-begin).total_seconds()/3600
            if g:
                opened=0.0; t=begin
                while t<stop:
                    next_t=min(stop,t+timedelta(minutes=15))
                    if is_open(t,row.branch_id,schedule): opened+=(next_t-t).total_seconds()/3600
                    t=next_t
                lower,estimate,upper=net_bounds(g,gross,pause)
                item=windows[cursor,row.branch_id]
                item['gross_wall_hours']+=g; item['net_estimated_hours']+=estimate
                item['net_lower_hours']+=lower; item['net_upper_hours']+=upper
                item['open_gross_hours']+=opened
                item['open_net_estimated_hours']+=opened*row.source_net_hours/gross
                item['open_net_lower_hours']+=max(0,opened-pause)
                item['open_net_upper_hours']+=min(opened,row.source_net_hours)
                item['closed_gross_hours']+=g-opened
                item['closed_net_estimated_hours']+=(g-opened)*row.source_net_hours/gross
                item['dst_unresolved_shift_parts']+=row.time_status!='valid'
            cursor=finish
    weekly=pd.DataFrame([dict(week_start=w,branch_id=b,**v) for (w,b),v in weeks.items()]).fillna(0)
    window=pd.DataFrame([dict(timestamp=t,branch_id=b,**v) for (t,b),v in windows.items()]).fillna(0)
    return weekly,window


def table(frame):
    result=['| '+' | '.join(frame.columns)+' |','|'+'|'.join(['---']*len(frame.columns))+'|']
    for row in frame.to_dict('records'):
        result.append('| '+' | '.join(f'{v:.2f}' if isinstance(v,(float,np.floating)) else str(v) for v in row.values())+' |')
    return result


def run(output=None):
    output=Path(output or ROOT/'reports/staffing_review'); output.mkdir(parents=True,exist_ok=True)
    protected=[p for p in (ROOT/'data/raw').rglob('*') if p.is_file()]+[ROOT/'config/planning.json',ROOT/'data/processed/planning.sqlite',ROOT/'models/demand_production.joblib']
    before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    db=sqlite3.connect(f'{(ROOT/"data/processed/planning.sqlite").as_uri()}?mode=ro',uri=True)
    shifts=pd.read_sql_query("SELECT * FROM historical_entries WHERE kind='shift' ORDER BY start_local,employee_id",db)
    employees=pd.read_sql_query('SELECT * FROM employees',db)
    demand,schedule=load_data((ROOT/'data/processed/planning.sqlite').resolve())
    shifts['start']=pd.to_datetime(shifts.start_local); shifts['end']=pd.to_datetime(shifts.end_local)
    shifts['gross_wall_hours']=(shifts.end-shifts.start).dt.total_seconds()/3600
    shifts['break_hours']=shifts.gross_wall_hours.map(source_break)
    shifts['source_net_hours']=shifts.gross_wall_hours-shifts.break_hours
    shifts['month']=shifts.start.dt.strftime('%Y-%m')
    audit,checks,month_checks,contracts=audit_sources(db,shifts,employees)
    db.close()
    weekly,window=aggregate_history(shifts,schedule)
    # Raum-/Zeit-Raster einschließlich unbesetzter Nachfragefenster.
    observed=demand[['timestamp','branch_id','orders','open_hours']].merge(window,on=['timestamp','branch_id'],how='left').fillna(0)
    observed['week_start']=observed.timestamp.map(monday)
    observed['historical_gross_equivalent_4h']=observed.gross_wall_hours/4
    observed['historical_net_equivalent_4h']=observed.net_estimated_hours/4
    observed['historical_open_net_staff']=observed.open_net_estimated_hours/observed.open_hours.replace(0,np.nan)
    # Planstunden und bekannte Nachläufe vollständig erhalten, auch am letzten
    # unvollständigen Rand. Nachfrage ist außerhalb des gelieferten Jahres unbekannt.
    window['week_start']=window.timestamp.map(monday)
    plan_metrics=['open_gross_hours','open_net_estimated_hours','closed_net_estimated_hours']
    plan_sums=window.groupby(['week_start','branch_id'])[plan_metrics].sum().reset_index()
    sums=observed.groupby(['week_start','branch_id'])[['orders','open_hours']].sum().reset_index().merge(plan_sums,on=['week_start','branch_id'],how='outer')
    weekly=weekly.merge(sums,on=['week_start','branch_id'],how='left').fillna(0)
    weekly['week_end']=weekly.week_start+pd.Timedelta(days=7)
    weekly['complete_history_week']=(weekly.week_start>=HISTORY_START)&(weekly.week_end<=HISTORY_END)
    weekly['observed_start_dates']=[max(0,(min(e,HISTORY_END)-max(s,HISTORY_START)).days) for s,e in zip(weekly.week_start,weekly.week_end)]
    full=weekly[weekly.complete_history_week].copy()
    nov=full[(full.week_start>=pd.Timestamp('2025-11-01'))&(full.week_end<=pd.Timestamp('2025-12-01'))].copy()
    # Für dieselben historischen Wochen: retrospektiver Kapazitätsvergleich mit beobachteter synthetischer Nachfrage.
    retrospective=derive_staff(observed.rename(columns={'orders':'predicted_orders'}),CapacityAssumptions(20,2))
    observed['capacity20_from_observed_orders']=retrospective.staff_hours.to_numpy()
    retro_week=observed.groupby(['week_start','branch_id']).capacity20_from_observed_orders.sum().reset_index()
    weekly=weekly.merge(retro_week,on=['week_start','branch_id'],how='left')
    full=weekly[weekly.complete_history_week].copy(); nov=full[(full.week_start>='2025-11-01')&(full.week_end<='2025-12-01')]
    future=pd.read_csv(ROOT/'reports/phase2/future_forecast_default_capacity.csv',parse_dates=['timestamp'])
    target=future[(future.timestamp>=TARGET_START)&(future.timestamp<TARGET_END)].copy()
    if len(target)!=168: raise ValueError('Zielwoche enthält nicht 7*6*4 Nachfragefenster')
    current=derive_staff(target,CapacityAssumptions(20,2))
    # k=20 remains an explicitly labelled legacy comparison scenario. Its old
    # result (1283h) is not an invariant after an authorized demand refresh.
    if not np.isfinite(current.staff_hours).all():
        raise ValueError('Nicht endlicher Personalbedarf')
    scenarios=[]; scenario_windows=[]
    for rate in RATES:
        derived=derive_staff(target,CapacityAssumptions(rate,2))
        for branch,group in derived.groupby('branch_id'):
            scenarios.append(dict(week_start=TARGET_START,week_end=TARGET_END,branch_id=branch,orders_per_employee_hour=rate,
                predicted_orders=group.predicted_orders.sum(),required_staff_hours=group.staff_hours.sum(),
                capacity_only_unrounded_hours=group.predicted_orders.sum()/rate,
                floor_and_rounding_hours=group.staff_hours.sum()-group.predicted_orders.sum()/rate,
                minimum_only_hours=2*group.open_hours.sum(),maximum_staff=group.required_staff.max()))
        if rate in [6,7,8,10,20]: scenario_windows.append(derived)
    scenarios=pd.DataFrame(scenarios)
    # November-Referenzprofil gleiche Wochentage/Uhrzeiten, aber ausdrücklich anderes Jahr.
    reference=observed[(observed.timestamp>=nov.week_start.min())&(observed.timestamp<nov.week_end.max())].copy()
    reference['weekday']=reference.timestamp.dt.day_of_week; reference['hour']=reference.timestamp.dt.hour
    reference=reference.groupby(['branch_id','weekday','hour']).agg(
        reference_net_hours=('net_estimated_hours','mean'),reference_open_net_hours=('open_net_estimated_hours','mean'),
        reference_gross_hours=('gross_wall_hours','mean'),reference_closed_net_hours=('closed_net_estimated_hours','mean'),
        reference_orders=('orders','mean')).reset_index()
    compared=current.assign(weekday=current.timestamp.dt.day_of_week,hour=current.timestamp.dt.hour).merge(reference,on=['branch_id','weekday','hour'],validate='one_to_one')
    compared['need20_minus_reference_open_net']=compared.staff_hours-compared.reference_open_net_hours
    compared['need20_minus_reference_all_net']=compared.staff_hours-compared.reference_net_hours
    # Exakt gleicher Zeitraum für historischen Plan und bereits out-of-time RF-Prognose.
    evaluation=pd.read_csv(ROOT/'reports/phase2/evaluation_predictions.csv',parse_dates=['timestamp'])
    evaluation=evaluation[(evaluation.model=='random_forest')&(evaluation.timestamp>='2026-10-12')&(evaluation.timestamp<'2026-10-19')]
    matched=derive_staff(evaluation,CapacityAssumptions(20,2)).merge(observed.drop(columns=['open_hours']),on=['timestamp','branch_id'],suffixes=('_forecast','_history'),validate='one_to_one')
    matched_summary=matched.groupby('branch_id').agg(forecast20_net_hours=('staff_hours','sum'),historical_gross_hours=('gross_wall_hours','sum'),
        historical_net_estimated_hours=('net_estimated_hours','sum'),historical_open_net_estimated_hours=('open_net_estimated_hours','sum'),
        historical_closed_net_estimated_hours=('closed_net_estimated_hours','sum')).reset_index()
    # Retrospektive Mischkennzahl: keine Produktivitätsmessung, kein optimales Ziel.
    ratios=[]
    for label,part in [('all_full_weeks',full),('november_2025',nov),('recent_4_full_weeks',full.sort_values('week_start').groupby('branch_id').tail(4))]:
        for branch,group in part.groupby('branch_id'):
            ratios.append(dict(reference=label,branch_id=branch,weeks=len(group),orders=group.orders.sum(),
                planned_net_hours=group.net_estimated_hours.sum(),planned_open_net_hours=group.open_net_estimated_hours.sum(),
                orders_per_all_plan_net_hour=group.orders.sum()/group.net_estimated_hours.sum(),
                orders_per_open_plan_net_hour=group.orders.sum()/group.open_net_estimated_hours.sum()))
    ratios=pd.DataFrame(ratios)
    dst=shifts[shifts.time_status!='valid'][['id','employee_id','branch_id','start_local','end_local','time_status','gross_wall_hours','source_net_hours']].copy()
    elapsed=[]
    for r in shifts.itertuples():
        a,b=utc_candidates(r.start.to_pydatetime()),utc_candidates(r.end.to_pydatetime())
        elapsed.append((next(iter(b))-next(iter(a))).total_seconds()/3600 if len(a)==len(b)==1 else np.nan)
    shifts['elapsed_utc_hours']=elapsed
    avg=full.groupby('branch_id').agg(full_weeks=('week_start','size'),mean_gross_hours=('gross_wall_hours','mean'),
        mean_net_hours=('net_estimated_hours','mean'),mean_open_net_hours=('open_net_estimated_hours','mean'),
        mean_closed_net_hours=('closed_net_estimated_hours','mean'),mean_retrospective20_hours=('capacity20_from_observed_orders','mean')).reset_index()
    nov_avg=nov.groupby('branch_id').agg(nov_weeks=('week_start','size'),nov_mean_gross_hours=('gross_wall_hours','mean'),nov_mean_net_hours=('net_estimated_hours','mean'),nov_mean_open_net_hours=('open_net_estimated_hours','mean'),nov_mean_closed_net_hours=('closed_net_estimated_hours','mean')).reset_index()
    target_summary=current.groupby('branch_id').agg(forecast_orders=('predicted_orders','sum'),forecast20_net_hours=('staff_hours','sum')).reset_index()
    summaries=avg.merge(nov_avg,on='branch_id').merge(target_summary,on='branch_id').merge(employees.groupby('stammfiliale_id').vertragsstunden_woche.sum().rename_axis('branch_id').reset_index(),on='branch_id')
    integrity={p:hashlib.sha256(Path(p).read_bytes()).hexdigest()==digest for p,digest in before.items()}
    summary=dict(audit=audit,full_weeks_per_branch=int(avg.full_weeks.min()),november_full_weeks=int(nov_avg.nov_weeks.min()),
        total_source_net_hours=float(shifts.source_net_hours.sum()),total_source_gross_wall_hours=float(shifts.gross_wall_hours.sum()),
        reconstructed_pause_hours=float(shifts.break_hours.sum()),
        mean_complete_week_net_hours=float(avg.mean_net_hours.sum()),mean_complete_week_gross_hours=float(avg.mean_gross_hours.sum()),
        november_mean_week_net_hours=float(nov_avg.nov_mean_net_hours.sum()),november_mean_open_week_net_hours=float(nov_avg.nov_mean_open_net_hours.sum()),
        target_forecast20_hours=float(current.staff_hours.sum()),target_predicted_orders=float(current.predicted_orders.sum()),
        dst_unresolved_shifts=len(dst),utc_valid_shift_hours=float(shifts.elapsed_utc_hours.sum()),
        utc_total_hours=None if len(dst) else float(shifts.elapsed_utc_hours.sum()),
        valid_utc_minus_wall_hours=float((shifts.elapsed_utc_hours-shifts.gross_wall_hours).sum()),
        weekly_net_conservation_difference=float(weekly.net_estimated_hours.sum()-shifts.source_net_hours.sum()),
        window_net_conservation_difference=float(window.net_estimated_hours.sum()-shifts.source_net_hours.sum()),
        immutable_inputs_verified=all(integrity.values()),protected_sha256=before,
        definitions=dict(week='Monday 00:00 to following Monday 00:00 Europe/Berlin, half-open',
            historical_net='Excel-equivalent net accounting reconstructed and checked; proportional allocation without known break times',
            historical_gross='local wall-clock span of planned shifts, not actual clocked work',
            target='productive net scenario hours during assumed opening, floor 2 and ceil per window; no preparation or cleanup budget',
            source='All data are synthetic; historical staffing is not optimal demand'))
    exports={'weekly_history.csv':weekly,'weekly_averages.csv':summaries,'november_weeks.csv':nov,
        'historical_windows.csv':observed,'target_vs_november_profile.csv':compared,'capacity_sensitivity.csv':scenarios,
        'capacity_window_scenarios.csv':pd.concat(scenario_windows),'same_week_october_comparison.csv':matched_summary,
        'same_week_october_windows.csv':matched,'historical_implied_ratios.csv':ratios,'source_row_net_reconciliation.csv':checks,
        'source_month_net_reconciliation.csv':month_checks,'contract_reconciliation.csv':contracts,
        'unresolved_dst_shifts.csv':dst,'shift_hours_audit.csv':shifts}
    for name,frame in exports.items(): frame.to_csv(output/name,index=False,encoding='utf-8-sig')
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    from .staffing_report import write_report
    write_report(output)
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    return summary


if __name__=='__main__': run()
