from ui_navigation import visit
"""Smoke checks that need only versioned demo files and installed dependencies."""
import hashlib
import json
import warnings
from datetime import datetime
from zoneinfo import ZoneInfo

import joblib
import pytest
from sklearn.exceptions import InconsistentVersionWarning
from streamlit.testing.v1 import AppTest

from restaurant_planning.paths import ROOT, planning_database
from restaurant_planning.forecasting.data import load_data, fingerprint
from restaurant_planning.forecasting.model import forecast


def test_demo_integrity_and_both_frozen_models():
    manifest = json.loads((ROOT/'data/demo/manifest.json').read_text(encoding='utf8'))
    for name, digest in manifest['sha256'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == digest, name
    data, schedule = load_data((ROOT/'data/demo/planning.sqlite').resolve())
    with warnings.catch_warnings():
        warnings.simplefilter('error', InconsistentVersionWarning)
        for name in ['demand_production.joblib', 'demand_evaluation.joblib']:
            bundle = joblib.load(ROOT/'models'/name)
            assert bundle['data_fingerprint'] == fingerprint(data, schedule)
            assert bundle['model'].n_estimators == 160
        production = joblib.load(ROOT/'models/demand_production.joblib')
        frame = forecast(production['model'], production['history'], production['schedule'],
                         production['forecast_origin'], 7)
        assert len(frame) == 7*6*4
        assert frame.predicted_orders.notna().all()


@pytest.mark.parametrize('scenario', ['original173', 'c10_173', 'demo199'])
def test_scenario_inputs_available(scenario):
    from restaurant_planning.optimization.scenarios import prepare_scenario
    problem = prepare_scenario(datetime(2026, 11, 23), scenario,
        now=datetime(2026, 11, 18, 12, tzinfo=ZoneInfo('Europe/Berlin')))
    assert len(problem['employees']) == (199 if scenario == 'demo199' else 173)
    assert problem['assignments']
    assert problem['slots']


@pytest.mark.parametrize('scenario', ['original173', 'c10_173', 'demo199'])
def test_every_demo_page_renders(scenario):
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=60).run()
    app.selectbox(key='scenario_selector').set_value(scenario).run()
    from ui_navigation import VIEWS
    for section in VIEWS:
        visit(app, section)
        assert not app.exception, (scenario, section, app.exception)
        assert not app.error, (scenario, section, app.error)


def test_saved_plan_loads_without_raw_imports():
    from restaurant_planning.optimization.replan_service import load_existing
    problem, assignments = load_existing()
    assert assignments
    assert len(problem['employees']) == 173
