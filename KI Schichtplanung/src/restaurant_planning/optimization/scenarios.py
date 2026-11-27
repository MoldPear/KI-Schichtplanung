"""Independent scenario inputs. No solved roster or mutable database is loaded."""
from restaurant_planning.paths import planning_database, c10_database
import copy
import hashlib
import json
import logging
from datetime import datetime, timedelta
from functools import lru_cache
from time import perf_counter
from zoneinfo import ZoneInfo

import joblib
import pandas as pd

from restaurant_planning.pipeline import ROOT
from restaurant_planning.capacity import CapacityAssumptions, derive_staff
from restaurant_planning.forecasting.data import load_data, fingerprint
from restaurant_planning.forecasting.model import forecast
from .domain import Employee, PlanningContext, load_policy
from .personnel_basis import from_export
from .problem import build_problem, load_employees
from .c10_rules import profile
from .week_context import boundary_conflict
from .progress import PhaseTracker, phase
from restaurant_planning.runtime_cache import revisions

SCENARIOS = {'original173': 'Originaler Personalbestand · 173 Mitarbeitende',
             'c10_173': 'Angepasstes C10 · 173 Mitarbeitende',
             'demo199': 'Synthetischer Demo-Modus · 199 Mitarbeitende'}
REFERENCE = ROOT / 'experiments/controlled_20261119'
DATABASE = c10_database()
DEMO = ROOT / 'config/demo199.json'
C10_CONTEXT = REFERENCE / 'reusable_weeks/context_23.json'


def scenario_people(scenario_id):
    """Read the existing personnel version for display; never alter its records."""
    if scenario_id == 'c10_173':
        from .personnel_basis import selected_version
        version = selected_version(DATABASE, '2026-11-23')
        if not version or version['name'] != 'C10':
            raise ValueError('Geprüfte C10-Personalversion fehlt')
        return version['people']
    if scenario_id == 'demo199':
        return json.loads(DEMO.read_text(encoding='utf8'))['people']
    raise ValueError('Originalpersonal wird aus den unveränderten Stammdatentabellen angezeigt')


def scenario_revision(scenario_id):
    paths = [DATABASE, C10_CONTEXT] if scenario_id=='c10_173' else [DEMO] if scenario_id=='demo199' else []
    return revisions(paths)


def forecast_week(start, method='random_forest'):
    """Recurse without observed target values; label extrapolation beyond 31 days."""
    database=planning_database().resolve()
    model=ROOT/'models/demand_production.joblib'
    with phase('Nachfrage für die Planwoche prognostizieren',.08):
        frame,schedule,data_hash=_forecast_week_cached(pd.Timestamp(start).isoformat(),method,str(database),str(model),revisions([database,model]))
    # Callers may adapt opening hours or add display columns. Never expose the
    # shared cached DataFrame or schedule to mutation across scenarios/sessions.
    return frame.copy(deep=True),dict(schedule),data_hash


@lru_cache(maxsize=4)
def _forecast_inputs(database,model,revision):
    from pathlib import Path
    data,schedule=load_data(Path(database))
    bundle=joblib.load(model)
    data_hash=fingerprint(data,schedule)
    if data_hash!=bundle['data_fingerprint']:
        raise ValueError('Prognosemodell ist veraltet; erneut trainieren')
    return data,bundle,schedule,data_hash


@lru_cache(maxsize=16)
def _forecast_week_cached(start,method,database,model,revision):
    data,bundle,schedule,data_hash=_forecast_inputs(database,model,revision)
    origin = pd.Timestamp(bundle['forecast_origin'])
    start = pd.Timestamp(start).normalize()
    if start < origin:
        raise ValueError('Planwoche liegt vor dem Modellstichtag')
    end = start + timedelta(days=7)
    history = data.copy()
    cursor = origin
    frames = []
    while cursor < end:
        days = min(31, (end-cursor).days)
        frame = forecast(bundle['model'], history, schedule, cursor, days, method)
        frames.append(frame)
        generated = frame[['timestamp', 'branch_id', 'predicted_orders']].rename(columns={'predicted_orders': 'orders'})
        generated['available_at'] = generated.timestamp + pd.Timedelta(hours=4)
        history = pd.concat([history[history.timestamp < cursor], generated], ignore_index=True)
        cursor += timedelta(days=days)
    result = pd.concat(frames, ignore_index=True)
    result = result[(result.timestamp >= start) & (result.timestamp < end)].copy()
    result['simulation_extrapolation'] = (end-origin).days > 31
    return result, schedule, data_hash


def prepare_scenario(start, scenario_id, *, method='random_forest', capacity=6., minimum=2,
                     strict=False, now=None, test_scenario=None, _build_candidates=True):
    if scenario_id not in SCENARIOS:
        raise ValueError('Unbekanntes Planungsszenario')
    start = datetime.combine(pd.Timestamp(start).date(), datetime.min.time())
    if start.weekday():
        raise ValueError('Planungsbeginn muss ein Montag sein')
    now = now or datetime.now(ZoneInfo('Europe/Berlin'))
    if now.tzinfo is None or start.date() <= now.astimezone(ZoneInfo('Europe/Berlin')).date():
        raise ValueError('Planwoche muss nach dem Planungszeitpunkt beginnen')
    policy = profile(load_policy())
    policy.update(orders_per_employee_hour=float(capacity), minimum_staff=int(minimum),
                  enforce_contract_minimum=bool(strict))
    if scenario_id == 'c10_173':
        # Reuse the existing dated C10 adapter, including all confirmed bookings.
        # Its context is valid for this week only; do not invent other weeks.
        if start.date().isoformat() != '2026-11-23' or (method, float(capacity), int(minimum), bool(strict)) != ('random_forest', 6., 2, False) or test_scenario:
            raise ValueError('Angepasstes C10 verwendet ausschließlich die geprüfte Woche 23.–29.11.2026 mit Random Forest, Produktivität 6, Mindestbesetzung 2 und weichen Vertragsuntergrenzen')
        from .service import prepare
        problem = prepare(start, ['F01','F02','F03','F04'], method, policy, now,
                          database=DATABASE, week_document=json.loads(C10_CONTEXT.read_text(encoding='utf8')),
                          **({} if _build_candidates else {'_build_candidates':False}))
        problem.update(scenario_id=scenario_id, original_provenance=dict(
            source='fresh_c10_scenario', scenario_id=scenario_id,
            scenario_inputs_sha256=scenario_revision(scenario_id)))
        problem['personnel_basis'].update(personnel_source=str(DATABASE), extrapolation=False,
                                          template_week='2026-11-23')
        return problem
    doc = json.loads(DEMO.read_text(encoding='utf8')) if scenario_id=='demo199' else {'reference_week':None}
    delta = start - datetime.fromisoformat(doc['reference_week']) if scenario_id=='demo199' else timedelta(0)
    def shifted(rows):
        items = []
        for row in rows:
            row = copy.deepcopy(row)
            for field in ('start', 'end'):
                row[field] = (datetime.fromisoformat(row[field])+delta).isoformat()
            row['breaks'] = [[(datetime.fromisoformat(t)+delta).isoformat() for t in pair] for pair in row['breaks']]
            items.append(from_export(row))
        return items
    if scenario_id == 'demo199':
        employees = {k: Employee(k, v['attributes'], v['details']) for k, v in doc['people'].items()}
        # Explicitly re-date only the one-week synthetic agreements and test contracts.
        for employee in employees.values():
            a = employee.attributes
            if employee.id.startswith('SYN_'):
                for key in ('vertrag_seit', 'vertrag_befristet_bis'):
                    if a.get(key): a[key] = (datetime.fromisoformat(a[key])+delta).date().isoformat()
            for rows in employee.details.values():
                for row in rows:
                    for key in ('experiment_valid_from', 'experiment_valid_until'):
                        if row.get(key): row[key] = (datetime.fromisoformat(row[key])+delta).date().isoformat()
        context = PlanningContext(reserve=shifted(doc['reserve']), locked=shifted(doc['locked']),
                                  leave_credits=doc['credit_minutes'])
        adjacent = shifted(doc['adjacent'])
    else:
        # Main scenario means the actual original tables, not the 96 modified
        # qualification/consent records of the optional C10 personnel preview.
        employees = load_employees(planning_database())
        context = PlanningContext()
        adjacent = []
    predicted, schedule, data_hash = forecast_week(start, method)
    from .service import apply_test_scenario
    policy, schedule = apply_test_scenario(policy, schedule, test_scenario)
    if test_scenario and test_scenario.get('opening_hours'):
        # Recompute opening durations when the existing optional opening test is used.
        from restaurant_planning.forecasting.data import scheduled_hours
        predicted['open_hours'] = [scheduled_hours(r.timestamp, r.branch_id, schedule) for r in predicted.itertuples()]
    demand = derive_staff(predicted, CapacityAssumptions(float(capacity), int(minimum)))
    problem = build_problem(demand, schedule, employees, policy, start, start+timedelta(days=7), now, context,
                            **({} if _build_candidates else {'_build_candidates':False}))
    problem['adjacent_by_person'] = {}
    for duty in adjacent:
        problem['adjacent_by_person'].setdefault(duty.employee, []).append(duty)
    problem['assignments'] = [a for a in problem['assignments'] if not boundary_conflict(problem, a)]
    problem.update(scenario_id=scenario_id, forecast_method=method, demand_frame=demand,
                   original_provenance=dict(source='fresh_c10_scenario',scenario_id=scenario_id,
                                            scenario_inputs_sha256=hashlib.sha256(DEMO.read_bytes()).hexdigest() if scenario_id=='demo199' else None),
                   data_fingerprint=data_hash, personnel_basis=dict(name=SCENARIOS[scenario_id],
                   effective_from=str(start.date()), database=str(planning_database()),
                   personnel_source=str(DEMO if scenario_id=='demo199' else planning_database()), personnel_count=len(employees),
                   reserve_hours=sum(a.shift.minutes for a in context.reserve)/60,
                   boundary_complete=False, activated=False, template_week=doc['reference_week'],
                   extrapolation=bool(predicted.simulation_extrapolation.any())))
    return problem


def compute_scenario(start, scenario_id, *, rebuild_seconds=None, cp_seconds=None, progress=None, **kwargs):
    """Always run a fresh search; only deterministic input work is memoized."""
    if '_build_candidates' in kwargs:
        raise ValueError('Eine Neuberechnung benötigt den vollständigen Kandidatenraum')
    tracker=PhaseTracker(progress)
    with tracker.activate():
        problem,result,baseline=_compute_scenario(start,scenario_id,rebuild_seconds=rebuild_seconds,cp_seconds=cp_seconds,**kwargs)
        result['performance']=tracker.summary()
    return problem,result,baseline


def _compute_scenario(start, scenario_id, *, rebuild_seconds=None, cp_seconds=None, **kwargs):
    from .c10_week_search import plan_week
    from .c10_contract_start import complete_time_grid
    with phase('Personaldaten und Regeln für das Szenario vorbereiten',.02):
        problem = prepare_scenario(start, scenario_id, **kwargs)
    known={a.key for a in problem['assignments']}
    problem['assignments'].extend(a for a in problem['context'].locked if a.key not in known)
    problem,_=complete_time_grid(problem)
    rebuild_seconds=60 if rebuild_seconds is None else rebuild_seconds
    cp_seconds=40 if cp_seconds is None else cp_seconds
    logger=logging.getLogger(__name__)
    logger.info('Fresh %s inputs: %s people, %s candidates',scenario_id,len(problem['employees']),len(problem['assignments']))
    result, baseline = plan_week(problem, rebuild_seconds=rebuild_seconds, cp_seconds=cp_seconds)
    if scenario_id=='demo199' and not result.get('assignments'):
        result,baseline=plan_week(problem,rebuild_seconds=20,cp_seconds=40)
    logger.info('Fresh %s portfolio finished: %s',scenario_id,result.get('metrics'))
    # The search creates legal quarter-grid, incoming and relocated columns.
    # Keep them in the returned candidate space for output validation and repair.
    def retain_generated(items):
        known = {a.key for a in problem['assignments']}
        problem['assignments'].extend(a for a in items if a.key not in known)
    retain_generated(result.get('assignments', []))
    # Calendar-day relocation must run also when the initial candidate pool was unrestricted.
    if scenario_id == 'demo199' and result.get('assignments') and not result.get('complete'):
        from .c10_local_moves import targeted_completion
        from .c10_audit import coverage
        from .scenario_patterns import complete_by_patterns
        from .partial import finish
        begin = perf_counter()
        prior={k:result[k] for k in ('coverage_repair','start_diagnostics','role_refinement','restricted_candidate_search') if k in result}
        chosen=result['assignments']; stages=[]; pattern_stages=[]
        for iteration in range(3):
            if not any(r['shortage'] or r['role_shortage'] or r['minimum_shortage'] for r in coverage(problem,chosen)):break
            with phase(f'Demo199: Wochenmuster verbessern, Durchlauf {iteration+1}',.85):
                chosen,patterns=complete_by_patterns(problem,chosen,cycles=8)
            pattern_stages.extend(dict(pass_index=iteration,**record) for record in patterns)
            retain_generated(chosen)
            # Week-pattern changes can alter duty counts. The tested C10 moves
            # then close remaining clock/weekday gaps in that fresh incumbent.
            with phase(f'Demo199: Dienste verschieben, Durchlauf {iteration+1}',.88):
                chosen,moves=targeted_completion(problem,chosen,seconds=80)
            stages.extend(dict(pass_index=iteration,**record) for record in moves)
            retain_generated(chosen)
        result = finish(problem, chosen, 'c10_fresh_week_patterns', result['metrics']['seconds']+perf_counter()-begin,
                        dict(**prior,weekday_refinement=stages,weekly_pattern_completion=pattern_stages,reference_plan_used=False))
        logger.info('Fresh %s weekday completion: %s',scenario_id,result['metrics'])
    if result.get('complete'):
        from .c10_contract_start import verify_cp_witness
        with phase('Vollständigen Plan zusätzlich mit CP-SAT bestätigen',.95):
            witness = verify_cp_witness(dict(problem, assignments=result['assignments']), result['assignments'])
        if witness['status'] not in ('OPTIMAL', 'FEASIBLE'):
            raise RuntimeError('Vollbesetzung nicht durch CP-SAT bestätigt')
        result['cp_witness'] = witness
    result['scenario_id'] = scenario_id
    result['reference_plan_used'] = False
    with phase('Arbeitsstunden und Kosten für die Planwoche auswerten',.98):
        for output in (result,baseline):
            week_metrics(problem,output)
    return problem, result, baseline


def week_metrics(problem,result):
    """Use the same in-week labor/cost basis before and after an incident."""
    from collections import defaultdict
    from .c10_rules import footprint
    if not result.get('metrics'):return
    used=defaultdict(int);cost_minutes=0
    for a in result['assignments']:
        minutes=sum(n for day,n in footprint(a).items() if problem['start'].date()<=day<problem['end'].date())
        used[a.employee]+=minutes
        cost_minutes+=minutes*problem['employees'][a.employee].wage_cents
    for row in result['employee_hours']:
        planned=used[row['employee_id']]/60
        row.update(planned_hours=planned,shortfall_hours=max(0,row['contract_hours']-planned),
                   overtime_hours=max(0,planned-row['contract_hours']))
    metrics=result['metrics'];hours=result['employee_hours']
    # Sum integer cent-minutes before rounding once, independent of duty order.
    metrics.update(staff_hours=sum(used.values())/60,wage_cost_eur=round(cost_minutes/60)/100,
                   contract_shortfall_hours=sum(r['shortfall_hours'] for r in hours),
                   absolute_contract_deviation_hours=sum(abs(r['planned_hours']-r['contract_hours']) for r in hours),
                   overtime_hours=sum(r['overtime_hours'] for r in hours),cost_scope='planning_week')
    metrics['surplus_staff_hours']=metrics['staff_hours']-metrics['covered_staff_hours']
