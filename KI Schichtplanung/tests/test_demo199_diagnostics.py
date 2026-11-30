"""Reproduce the dated input contradiction without running CP-SAT or a heuristic."""
from datetime import datetime
from zoneinfo import ZoneInfo
from copy import deepcopy
import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.paths import ROOT
from restaurant_planning.optimization.scenarios import prepare_scenario
from restaurant_planning.ui.planning_diagnostics import blocking_input_issues
from restaurant_planning.ui.planning_controls import preflight
from ui_navigation import visit


@pytest.fixture(scope='module')
def november_problem():
    return prepare_scenario(datetime(2026,11,2),'demo199',strict=True,
        now=datetime(2026,10,28,12,tzinfo=ZoneInfo('Europe/Berlin')),_build_candidates=False)


def test_absence_contract_contradictions_are_proven_without_solver(november_problem):
    before=deepcopy(november_problem)
    rows={r['Personal']:r for r in blocking_input_issues(november_problem)}
    assert set(rows)=={'M0009','M0024','M0054','M0056','M0117','M0156'}
    assert rows['M0117']['Verbindliche Untergrenze (h)']==26
    assert rows['M0117']['Höchstens anrechenbar (h)']==0
    assert rows['M0054']['Zeitgutschrift (h)']==8
    assert rows['M0054']['Höchstens anrechenbar (h)']==24
    assert november_problem['employees']==before['employees']
    assert november_problem['context']==before['context']
    assert november_problem['policy']==before['policy']


def test_confirmed_success_week_has_no_same_contradiction():
    p=preflight(datetime(2026,11,23).date(),'demo199',strict=True,
        now=datetime(2026,11,18,12,tzinfo=ZoneInfo('Europe/Berlin')))
    assert not blocking_input_issues(p)
    assert sum(s.demand*.25 for s in p['slots'])==4214


def test_failed_result_never_claims_success(november_problem):
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.planning import render_result
render_result(st.session_state['fixture'])
''')
    app.session_state['fixture']=('failure',november_problem,{'status':'NO_VALID_PLAN','metrics':{},'start_diagnostics':[]},None)
    app.run()
    assert not app.exception
    assert app.error and not app.success and not app.metric
    assert any('M0117' in w.value for w in app.warning)
    assert not any('Automatisch erstellter Plan' in w.value for w in app.info)


def test_preflight_error_survives_rerun_and_solver_is_not_started(monkeypatch):
    from restaurant_planning.optimization import scenarios
    def forbidden(*args,**kwargs):pytest.fail('A contradictory week must not start optimization')
    monkeypatch.setattr(scenarios,'compute_scenario',forbidden)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    next(w for w in app.selectbox if w.label=='Planungsszenario').select('demo199')
    visit(app,'Schichtplanung')
    next(w for w in app.date_input if w.label=='Wochenbeginn (Montag)').set_value(datetime(2026,11,2).date()).run()
    next(w for w in app.button if w.label=='Wochenplan erstellen').click().run()
    assert not app.exception
    assert any('M0117' in w.value for w in app.error)
    assert not app.session_state.get('_ui_jobs')
    assert not next(w for w in app.button if w.label=='Wochenplan erstellen').disabled


def test_no_global_infeasibility_claim_from_status_alone(november_problem):
    p=dict(november_problem,policy=dict(november_problem['policy'],enforce_contract_minimum=False))
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.planning_diagnostics import show_failure
p=st.session_state['problem']
show_failure(p,{'status':'NO_VALID_PLAN','start_diagnostics':[{'status':'UNKNOWN'}]})
''')
    app.session_state['problem']=p
    app.run()
    assert not app.exception and not app.success
    assert any('beweist keine generelle Unlösbarkeit' in w.value for w in app.info)
