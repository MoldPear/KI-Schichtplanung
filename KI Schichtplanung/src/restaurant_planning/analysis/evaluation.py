"""Phase 5: repeat existing algorithms, audit exports, preserve all prior inputs."""
from restaurant_planning.paths import planning_database
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
import hashlib
import json
import platform
import sys

import joblib
import numpy as np
import pandas as pd
import sklearn
import ortools
from threadpoolctl import threadpool_limits

from restaurant_planning.pipeline import ROOT
from restaurant_planning.forecasting.data import load_data, fingerprint
from restaurant_planning.forecasting.model import forecast
from restaurant_planning.forecasting.training import metrics, split_data
from restaurant_planning.optimization import replan_service as service
from restaurant_planning.optimization.partial import finish, validate_assignments
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.service import plan_rows
from restaurant_planning.optimization.solver import solve, baseline
from restaurant_planning.optimization.replanning import prepare_replan, greedy_replan, solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_hashes(root, before):
    changed = [name for name, digest in before.items()
               if not (root/name).is_file() or sha(root/name) != digest]
    if changed:
        raise RuntimeError(f'Geschützte Dateien verändert: {changed}')
    return dict(checked_files=len(before), changed_files=[], unchanged=True)


def summarize(frame, groups, values):
    """Sample standard deviation; repetitions describe runtime, not new data."""
    rows = []
    for keys, subset in frame.groupby(groups, dropna=False, sort=True):
        keys = keys if isinstance(keys, tuple) else (keys,)
        row = dict(zip(groups, keys))
        row['repetitions'] = len(subset)
        for name in values:
            x = subset[name].astype(float)
            row.update({f'{name}_{stat}': float(value) for stat, value in
                        [('mean', x.mean()), ('std', x.std(ddof=1)),
                         ('min', x.min()), ('max', x.max())]})
        rows.append(row)
    return pd.DataFrame(rows)


def evaluation_bundle(data, schedule):
    bundle = joblib.load(ROOT/'models/demand_evaluation.joblib')
    metadata = json.loads((ROOT/'reports/phase2/metadata.json').read_text(encoding='utf-8'))
    if (bundle.get('role') != 'evaluation_only' or bundle.get('trained_until') != '2026-08-31'
            or bundle['data_fingerprint'] != fingerprint(data, schedule)
            or metadata['data_fingerprint'] != bundle['data_fingerprint']):
        raise ValueError('Evaluationsmodell oder Datenstand passt nicht zum zeitlichen Protokoll')
    parts = split_data(data)
    if {k: len(v) for k, v in parts.items()} != {'train': 7296, 'validation': 720, 'test': 744}:
        raise ValueError('Unerwartete zeitliche Datenteilung')
    return bundle, metadata


def evaluate_forecast(output, repeats):
    data, schedule = load_data(planning_database())
    bundle, metadata = evaluation_bundle(data, schedule)
    scores, timings, predictions = [], [], []
    for split, origin, days in [('validation', '2026-09-01', 30), ('test', '2026-10-01', 31)]:
        reference = {}
        for repeat in range(1, repeats+1):
            methods = ['historical_mean', 'random_forest']
            for method in methods if repeat % 2 else methods[::-1]:
                started = perf_counter()
                # Explicitly pass only information available before the origin.
                history = data[(data.timestamp < origin) & (data.available_at <= origin)]
                predicted = forecast(bundle['model'], history, schedule, origin, days, method)
                seconds = perf_counter()-started
                scored = predicted.merge(data[['timestamp', 'branch_id', 'orders']],
                                         on=['timestamp', 'branch_id'], validate='one_to_one')
                if len(scored) != days*24:
                    raise RuntimeError('Unvollständige Prognoseauswertung')
                if method in reference:
                    np.testing.assert_array_equal(reference[method], scored.predicted_orders)
                else:
                    reference[method] = scored.predicted_orders.to_numpy()
                    scores.extend(metrics(scored, split, method))
                    predictions.append(scored[['timestamp', 'branch_id', 'orders', 'predicted_orders']]
                                       .assign(split=split, method=method))
                timings.append(dict(split=split, method=method, repeat=repeat, seconds=seconds))
    pd.DataFrame(scores).to_csv(output/'forecast_metrics.csv', index=False)
    pd.concat(predictions).to_csv(output/'forecast_predictions.csv', index=False)
    pd.DataFrame(timings).to_csv(output/'forecast_runs.csv', index=False)
    write(output/'forecast_protocol.json', dict(
        training='2025-11-01 through 2026-08-31; first 28 days lag warmup',
        validation='2026-09-01 through 2026-09-30', test='2026-10-01 through 2026-10-31',
        training_performed=False, selected_parameters=metadata['selected_parameters'],
        selection='Existing September MAE selection; October does not select or tune a model',
        history='Only completed observations before origin; September is known at October origin',
        recursion='Unknown lags use predictions; no actual observations inside monthly horizon',
        metric_unit='orders per branch and 4-hour window; All is window-weighted, including closed windows',
        repeats='Same fixed data and model; repetitions measure inference runtime, not statistical generalization',
        synthetic=True, demand_growth='modelled in synthetic source data',
        model_sha256=sha(ROOT/'models/demand_evaluation.joblib'), data_fingerprint=bundle['data_fingerprint']))


def planning_status(result):
    """Never infer global optimality from the last local stage's status."""
    if result['method'] == 'greedy':
        return 'NOT_APPLICABLE'
    branches = result.get('branch_solver_statistics', [])
    proven = bool(branches) and all(
        len(b.get('stage_diagnostics', [])) == 3
        and all(s['status'] == 'OPTIMAL' for s in b['stage_diagnostics'])
        and b.get('solver_status') != 'BASELINE_FALLBACK'
        and not b.get('neighborhood_search') for b in branches)
    # Branch-local fairness is not the same as an optimum of the joint objective.
    return 'BRANCH_OBJECTIVES_OPTIMAL' if proven else 'FEASIBLE'


def branch_metrics(problem, result):
    frame = pd.DataFrame(result['coverage'])
    plan = pd.DataFrame(plan_rows(problem, result))
    rows = []
    for branch in sorted(frame.branch_id.unique()) + ['All']:
        c = frame if branch == 'All' else frame[frame.branch_id == branch]
        a = plan if branch == 'All' or plan.empty else plan[plan.branch_id == branch]
        required = float((c.required*c.slot_hours).sum())
        covered = float((c[['required', 'assigned']].min(axis=1)*c.slot_hours).sum())
        rows.append(dict(branch_id=branch, required_staff_hours=required,
                         covered_staff_hours=covered, uncovered_staff_hours=required-covered,
                         coverage_ratio=covered/required if required else 1,
                         staff_hours=float(a.net_hours.sum()) if not a.empty else 0,
                         # Aggregate unrounded wage contributions, round only the final total.
                         wage_cost_eur=round(sum(x.shift.minutes*problem['employees'][x.employee].wage_cents/6000
                             for x in result['assignments'] if branch == 'All' or x.shift.branch == branch), 2),
                         personnel_rule_violations=0,
                         unmet_minimum_hours=float((c.minimum_shortage*c.slot_hours).sum()),
                         unmet_role_hours=float((c.role_shortage*c.slot_hours).sum()),
                         complete=bool(c.complete.all()), legally_released=False))
    return rows


def export_planning(problem, result, directory):
    directory.mkdir(parents=True, exist_ok=False)
    payload = {k: v for k, v in result.items() if k != 'assignments'}
    payload.update(plan=plan_rows(problem, result))
    write(directory/'result.json', payload)
    stored = json.loads((directory/'result.json').read_text(encoding='utf-8'))
    chosen = read_assignments(stored)
    errors = validate_assignments(problem, chosen)
    if errors:
        raise RuntimeError(f'Exportprüfung fehlgeschlagen: {errors}')
    checked = finish(problem, chosen, result['method'], 0)
    for name, value in checked['metrics'].items():
        if name != 'seconds' and not np.isclose(value, stored['metrics'][name], atol=1e-7):
            raise RuntimeError(f'Exportkennzahl inkonsistent: {name}')
    if checked['coverage'] != stored['coverage'] or checked['complete'] != stored['complete']:
        raise RuntimeError('Exportdeckung oder Vollständigkeitsstatus inkonsistent')
    write(directory/'audit.json', dict(errors=errors, coverage_recomputed=True,
          metrics_recomputed=True, complete=checked['complete'], legally_released=False))


def evaluate_planning(problem, output, repeats):
    rows = []
    for repeat in range(1, repeats+1):
        methods = [('greedy', baseline), ('cp_sat', solve)]
        for method, planner in methods if repeat % 2 else methods[::-1]:
            fresh = dict(problem)
            fresh.pop('_partial_baseline', None)  # Never benchmark a cached Greedy call.
            started = perf_counter()
            result = planner(fresh)
            seconds = perf_counter()-started  # CP includes its own freshly computed Greedy warm start.
            if validate_assignments(problem, result['assignments']):
                raise RuntimeError('Plan verletzt verbindliche Personalregeln')
            export_planning(problem, result, output/'planning'/f'repeat_{repeat}'/method)
            for row in branch_metrics(problem, result):
                row.update(repeat=repeat, method=method, status=result['status'],
                           solver_status=planning_status(result),
                           coverage_optimality_proven=result.get('coverage_optimality_proven', False),
                           # End-to-end runtime is for the full four-branch call, never copied to each branch.
                           seconds=seconds if row['branch_id'] == 'All' else None)
                rows.append(row)
            pd.DataFrame(rows).to_csv(output/'planning_runs.csv', index=False)
            print(f'planning repeat={repeat} {method}: {result["metrics"]["covered_staff_hours"]} h; {seconds:.2f}s', flush=True)


def illness_scenarios(problem, original):
    now = datetime(2026, 11, 18, 10)
    interval = [(datetime(2026, 11, 18, 12), datetime(2026, 11, 19, 12))]
    scenarios = {name: dict(absences={name: interval}, now=now) for name in ['M0001', 'M0136']}
    multiple = service.default_scenarios(problem, original)[1]
    multiple.pop('label')
    scenarios['multiple'] = multiple
    return scenarios


def evaluate_illness(problem, original, output, repeats):
    rows = []
    for label, scenario in illness_scenarios(problem, original).items():
        started = perf_counter()
        state = prepare_replan(problem, original, **scenario)
        preparation = perf_counter()-started
        for repeat in range(1, repeats+1):
            methods = ['greedy_repair', 'stable_v2']
            for method in methods if repeat % 2 else methods[::-1]:
                started = perf_counter()
                warm = greedy_replan(state)
                warm_seconds = perf_counter()-started
                result = warm if method == 'greedy_repair' else solve_replan(state, warm, strategy='stable_v2')
                seconds = perf_counter()-started
                checked = audit_replan(state, result)
                if checked['errors']:
                    raise RuntimeError(f'Ausfallplan verletzt Regeln: {checked["errors"]}')
                directory = output/'illness'/label/f'repeat_{repeat}'/method
                directory.mkdir(parents=True, exist_ok=False)
                write(directory/'result.json', service.payload(state, result))
                stored = json.loads((directory/'result.json').read_text(encoding='utf-8'))
                stored['assignments'] = read_assignments(stored)
                audit = audit_replan(state, stored)
                if audit['errors']:
                    raise RuntimeError(f'Gespeicherter Ausfallplan ungültig: {audit["errors"]}')
                write(directory/'audit.json', audit)
                m = result['metrics']
                rows.append(dict(m, scenario=label, repeat=repeat, method=method,
                    seconds=seconds, warm_start_seconds=warm_seconds,
                    repair_seconds=seconds-warm_seconds, preparation_seconds=preparation,
                    outage_restored_hours=m['outage_added_gap_hours']-m['additional_gap_hours'],
                    solver_status=result['solver_status'], status=result['status'],
                    primary_optimality_proven=result.get('primary_optimality_proven', False),
                    assignment_changes_optimality_proven=result.get('assignment_changes_optimality_proven', False),
                    lexicographic_optimality_proven=result.get('lexicographic_optimality_proven', False),
                    legally_released=result['legally_released']))
                pd.DataFrame(rows).to_csv(output/'illness_runs.csv', index=False)
                print(f'illness {label} repeat={repeat} {method}: restored={rows[-1]["outage_restored_hours"]} h; {seconds:.2f}s', flush=True)


def run(output, repeats=3):
    output = Path(output).resolve()
    base = (ROOT/'reports/phase5').resolve()
    if not output.is_relative_to(base) or output == base or output.exists():
        raise ValueError('Neuer Ausgabeordner unter reports/phase5 erforderlich')
    if isinstance(repeats, bool) or not isinstance(repeats, int) or repeats < 3:
        raise ValueError('Mindestens drei Wiederholungen erforderlich')
    before = service.protected_inputs()
    output.mkdir(parents=True)
    write(output/'protected_inputs.json', before)
    started = perf_counter()
    manifest = dict(started_at_utc=datetime.now(timezone.utc).isoformat(), complete=False,
        repeats=repeats, python=platform.python_version(), sklearn=sklearn.__version__,
        ortools=ortools.__version__, command=sys.argv, workers=1, native_threads=1,
        source_sha256={p.relative_to(ROOT).as_posix(): sha(p) for folder in ['src', 'scripts', 'tests']
                       for p in (ROOT/folder).rglob('*.py')},
        synthetic=True, legally_released=False)
    write(output/'manifest.json', manifest)
    with threadpool_limits(limits=1):
        evaluate_forecast(output, repeats)
        begin = perf_counter()
        problem, original = service.load_existing()
        manifest.update(shared_preparation_seconds=perf_counter()-begin,
            original_provenance=problem['original_provenance'], policy=problem['policy'],
            test_week=['2026-11-16', '2026-11-22'], forecast_method=problem['forecast_method'],
            employees=len(problem['employees']), candidates=len(problem['assignments']))
        write(output/'planning_protocol.json', dict(
            policy=problem['policy'], data_fingerprint=problem['data_fingerprint'],
            original_provenance=problem['original_provenance'],
            demand_sha256=hashlib.sha256(problem['demand_frame'].to_csv(index=False).encode()).hexdigest(),
            runtime='Full four-branch method call including model construction, own cold Greedy start and internal audit; excludes common preparation and export/re-audit',
            branch_runtime='Not attributed: full-call runtime is only reported for All',
            planning_budget='30s per branch: 55/15/30 percent phases, plus 20s neighborhood per branch if activated; upper configured aggregate 200s for four branches, plus overhead',
            illness_budget='stable_v2: cumulative 30s solver budget across three phases; Greedy and model/audit overhead additional',
            greedy_budget='Deterministic heuristic without solver time limit; no artificial wait or CPU matching',
            order='Alternating method order; sequential calls on same machine, 3 or more repeats; fixed seed 42, 1 worker',
            costs='Nominal gross hourly wage times net scheduled hours; no contributions, supplements or sick-pay accounting',
            rules='Personnel constraints unchanged and audited independently; uncovered operating minima and roles explicitly prevent release',
            scenario='Original synthetic data and opening assumptions; no relaxed daytime reference scenario'))
        evaluate_planning(problem, output, repeats)
        evaluate_illness(problem, original, output, repeats)
    from .evaluation_report import document
    document(output)
    manifest.update(complete=True, ended_at_utc=datetime.now(timezone.utc).isoformat(),
                    seconds=perf_counter()-started, integrity=check_hashes(ROOT, before))
    write(output/'manifest.json', manifest)
    return manifest
