"""Evaluation regressions: independent accounting, leakage guards, truthful status."""
import json
import pandas as pd
import pytest
from test_optimization import problem
from restaurant_planning.analysis.evaluation import (
    summarize, planning_status, branch_metrics, export_planning, check_hashes, run, sha,
    evaluation_bundle, illness_scenarios)
from restaurant_planning.pipeline import ROOT


def test_summary_uses_sample_spread_not_population_spread():
    frame = pd.DataFrame(dict(method=['a']*3, seconds=[1., 2., 3.]))
    row = summarize(frame, ['method'], ['seconds']).iloc[0]
    assert row.repetitions == 3 and row.seconds_mean == 2
    assert row.seconds_std == 1 and row.seconds_min == 1 and row.seconds_max == 3


@pytest.mark.parametrize('status', ['FEASIBLE', 'UNKNOWN'])
def test_last_local_optimal_does_not_prove_global_plan(status):
    result = dict(method='cp_sat', branch_solver_statistics=[dict(solver_status='OPTIMAL',
        stage_diagnostics=[dict(status=status), dict(status='OPTIMAL'), dict(status='OPTIMAL')])])
    assert planning_status(result) == 'FEASIBLE'
    result['branch_solver_statistics'][0]['stage_diagnostics'][0]['status'] = 'OPTIMAL'
    assert planning_status(result) == 'BRANCH_OBJECTIVES_OPTIMAL'
    result['branch_solver_statistics'][0]['neighborhood_search'] = [dict(solver_status='OPTIMAL')]
    assert planning_status(result) == 'FEASIBLE'


def test_branch_accounting_is_weighted_and_does_not_sum_overlapping_gaps():
    result = dict(assignments=[], coverage=[
        dict(branch_id='F01', required=4, assigned=2, slot_hours=.25, minimum_shortage=1, role_shortage=1, complete=False),
        dict(branch_id='F02', required=2, assigned=2, slot_hours=.5, minimum_shortage=0, role_shortage=0, complete=True)])
    rows = {r['branch_id']: r for r in branch_metrics({}, result)}
    assert rows['All']['required_staff_hours'] == 2
    assert rows['All']['covered_staff_hours'] == 1.5
    assert rows['All']['coverage_ratio'] == .75
    assert rows['All']['uncovered_staff_hours'] == .5
    assert rows['All']['unmet_minimum_hours'] == .25
    assert not rows['All']['complete'] and not rows['All']['legally_released']


def test_export_recomputes_metrics_and_rejects_forged_cost(tmp_path, problem):
    from restaurant_planning.optimization.partial import greedy
    result = greedy(problem)
    export_planning(problem, result, tmp_path/'valid')
    bad = dict(result, metrics=dict(result['metrics'], wage_cost_eur=999999))
    with pytest.raises(RuntimeError, match='wage_cost'):
        export_planning(problem, bad, tmp_path/'forged')


def test_integrity_detects_changed_and_missing_inputs(tmp_path):
    f = tmp_path/'protected'; f.write_text('original')
    before = {'protected': sha(f)}
    assert check_hashes(tmp_path, before)['unchanged']
    f.write_text('changed')
    with pytest.raises(RuntimeError, match='protected'):
        check_hashes(tmp_path, before)
    f.unlink()
    with pytest.raises(RuntimeError, match='protected'):
        check_hashes(tmp_path, before)


def test_run_refuses_old_output_and_too_few_repeats(tmp_path):
    with pytest.raises(ValueError, match='phase5'):
        run(ROOT/'reports/phase3_2')
    with pytest.raises(ValueError, match='drei'):
        run(ROOT/'reports/phase5/unused_test_run', 2)


def test_evaluation_rejects_production_model_even_with_matching_fingerprint(monkeypatch):
    import restaurant_planning.analysis.evaluation as module
    data, schedule = module.load_data(ROOT/'data/processed/planning.sqlite')
    bundle, _ = evaluation_bundle(data, schedule)
    bad = dict(bundle, role='production_synthetic_demo', trained_until='2026-10-31')
    monkeypatch.setattr(module.joblib, 'load', lambda _: bad)
    with pytest.raises(ValueError, match='Evaluationsmodell'):
        evaluation_bundle(data, schedule)


@pytest.mark.parametrize('method', ['historical_mean', 'random_forest'])
def test_october_targets_cannot_affect_monthly_predictions(method):
    from restaurant_planning.forecasting.data import load_data
    from restaurant_planning.forecasting.model import forecast
    data, schedule = load_data(ROOT/'data/processed/planning.sqlite')
    bundle, _ = evaluation_bundle(data, schedule)
    altered = data.copy()
    altered.loc[altered.timestamp >= '2026-10-01', 'orders'] = 999999
    a = forecast(bundle['model'], data, schedule, '2026-10-01', 31, method)
    b = forecast(bundle['model'], altered, schedule, '2026-10-01', 31, method)
    pd.testing.assert_frame_equal(a, b)


def test_ui_hides_incomplete_runs(tmp_path):
    from restaurant_planning.ui.evaluation import available_runs
    for name, complete in [('a', False), ('b', True)]:
        (tmp_path/name).mkdir()
        (tmp_path/name/'manifest.json').write_text(json.dumps(dict(complete=complete)))
    assert [p.name for p in available_runs(tmp_path)] == ['b']


def test_evaluation_ui_empty_state(monkeypatch):
    from streamlit.testing.v1 import AppTest
    import restaurant_planning.ui.evaluation as ui
    monkeypatch.setattr(ui, 'available_runs', lambda: [])
    app = AppTest.from_string('from restaurant_planning.ui.evaluation import render_evaluation\nrender_evaluation()').run()
    assert not app.exception and any('Noch kein vollständiger' in message.value for message in app.info)
