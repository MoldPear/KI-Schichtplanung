"""Explicit alternatives and scenario/week-safe defaults; no solver calls."""
from copy import deepcopy
from datetime import timedelta
import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.paths import ROOT
from restaurant_planning.ui.plan_sources import matching_plan
from restaurant_planning.ui.reference_planning import load_reference
from ui_navigation import visit


def field(app,kind,label):return next(w for w in getattr(app,kind) if w.label==label)


def test_matching_plan_rejects_other_scenario_and_week():
    cached=load_reference('original173')
    state={'active_scenario':'original173','manual_latest_plans':{'original173':cached}}
    assert matching_plan(state,'original173') is cached
    state['scenario_preferences']={'original173':{'week':cached[1]['start'].date()+timedelta(days=7)}}
    assert matching_plan(state,'original173') is None
    state['scenario_preferences']={}
    state['manual_latest_plans']['c10_173']=cached
    assert matching_plan(state,'c10_173') is None


def test_no_plan_does_not_silently_load_history():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    visit(app,'Ausfall-Neuplanung')
    assert not app.exception and not app.error
    assert not any(w.label=='Ausgangsplan' for w in app.selectbox)
    assert 'phase4_loaded' not in app.session_state
    field(app,'button','Andere Planversion öffnen').click().run()
    assert not any(w.label=='Ausgangsplan' for w in app.selectbox)
    assert any('Zuerst im ausgewählten Szenario einen Schichtplan erstellen' in w.value for w in app.info)
    assert not any('Hochschulprototyp' in w.value for w in [*app.info,*app.warning,*app.caption])


def test_historical_tools_are_not_a_regular_planning_choice():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    visit(app,'Schichtplanung')
    assert not any(w.label=='Planungsbereich' for w in app.radio)
    field(app,'button','Einstellungen').click().run()
    assert field(app,'selectbox','Bedarfsmethode')
    assert not any(w.label in ['Technische Entwicklungstests öffnen','Zusätzliche Prüffunktion'] for w in [*app.checkbox,*app.selectbox])
    assert not app.json
