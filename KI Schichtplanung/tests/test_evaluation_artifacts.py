from ui_navigation import visit
"""Validate generated evaluation results and the real read-only Streamlit page."""
import json
import numpy as np
import pandas as pd
import pytest
from restaurant_planning.pipeline import ROOT
from restaurant_planning.ui.evaluation import available_runs


@pytest.fixture(scope='module')
def evaluation_run():
    runs = available_runs()
    if not runs:
        pytest.skip('Zuerst scripts/run_phase5.py ausführen')
    return runs[0]


def test_all_methods_repeated_with_identical_scenario_inputs(evaluation_run):
    manifest = json.loads((evaluation_run/'manifest.json').read_text(encoding='utf-8'))
    p = pd.read_csv(evaluation_run/'planning_runs.csv')
    i = pd.read_csv(evaluation_run/'illness_runs.csv')
    assert manifest['complete'] and manifest['repeats'] >= 3
    assert manifest['integrity']['unchanged']
    assert len(p) == manifest['repeats']*2*5
    assert len(i) == manifest['repeats']*2*3
    assert p.groupby('branch_id').required_staff_hours.nunique().eq(1).all()
    for field in ['original_uncovered_hours', 'outage_added_gap_hours']:
        assert i.groupby('scenario')[field].nunique().eq(1).all()
    assert p.loc[p.branch_id == 'All', 'seconds'].gt(0).all()
    assert p.loc[p.branch_id != 'All', 'seconds'].isna().all()
    assert i.seconds.ge(i.warm_start_seconds).all()
    np.testing.assert_allclose(i.outage_restored_hours, i.outage_added_gap_hours-i.additional_gap_hours)


def test_forecast_metrics_recomputed_from_saved_predictions(evaluation_run):
    frame = pd.read_csv(evaluation_run/'forecast_predictions.csv')
    metrics = pd.read_csv(evaluation_run/'forecast_metrics.csv')
    for row in metrics.itertuples():
        subset = frame[(frame.split == row.split) & (frame.method == row.model)]
        if row.branch_id != 'All':
            subset = subset[subset.branch_id == row.branch_id]
        assert len(subset) == row.windows
        residual = subset.orders-subset.predicted_orders
        assert np.abs(residual).mean() == pytest.approx(row.mae)
        assert np.sqrt((residual**2).mean()) == pytest.approx(row.rmse)


def test_every_export_has_successful_independent_audit_and_no_false_release(evaluation_run):
    exports = list((evaluation_run/'planning').rglob('result.json')) + list((evaluation_run/'illness').rglob('result.json'))
    manifest = json.loads((evaluation_run/'manifest.json').read_text(encoding='utf-8'))
    assert len(exports) == manifest['repeats']*8
    for path in exports:
        payload = json.loads(path.read_text(encoding='utf-8'))
        audit = json.loads((path.parent/'audit.json').read_text(encoding='utf-8'))
        assert not audit['errors']
        assert not payload['legally_released']
        if not payload['complete']:
            assert payload['status'] == 'PARTIAL_NOT_RELEASABLE'
        if payload.get('search_strategy') == 'stable_v2' and payload['solver_status'] == 'OPTIMAL':
            assert payload['lexicographic_optimality_proven']
            assert all(s['status'] == 'OPTIMAL' for s in payload['stage_diagnostics'])


def test_real_evaluation_ui_and_branch_filter(evaluation_run):
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=60).run()
    visit(app, 'Evaluation')
    assert not app.exception and not app.error
    assert any('Archivierter Testlauf' in w.value for w in app.warning)
    app.sidebar.selectbox[0].set_value('F01').run()
    assert not app.exception and not app.error
    forecast = app.dataframe[0].value
    assert forecast['branch_id'].tolist() == ['F01','F01']
    assert len(app.dataframe[1].value) == 2


def test_isolated_branch_timings_and_audits(evaluation_run):
    manifest = json.loads((evaluation_run/'manifest.json').read_text(encoding='utf-8'))
    frame = pd.read_csv(evaluation_run/'branch_planning_runs.csv')
    assert len(frame) == manifest['repeats']*8
    assert frame.seconds.gt(0).all()
    assert frame.groupby('branch_id').required_staff_hours.nunique().eq(1).all()
    paths = list((evaluation_run/'branch_planning').rglob('audit.json'))
    assert len(paths) == len(frame)
    assert all(not json.loads(p.read_text(encoding='utf-8'))['errors'] for p in paths)
