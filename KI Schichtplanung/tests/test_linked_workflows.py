"""Week/day selection, actual demand linkage, pauses and illness hand-off."""
from copy import deepcopy
from datetime import datetime,timedelta
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from test_optimization import shift
from test_replanning import repair_problem
from test_manual_planning import workspace,field
from restaurant_planning.optimization.domain import Assignment,Slot
from restaurant_planning.optimization.partial import finish
from restaurant_planning.ui.gap_overview import checked_gaps,overview_rows,selection_key,identity
from restaurant_planning.ui.manual import duty_label,pause_text
from restaurant_planning.ui.manual_options import suitable_assignments,open_needs
from restaurant_planning.ui.planning_flow import validate_demand_link,source_label
from restaurant_planning.ui.reference_planning import load_reference
from restaurant_planning.paths import ROOT
from ui_navigation import visit


@pytest.fixture
def december_week(repair_problem):
    p,_=repair_problem
    p['start']=datetime(2026,12,14); p['end']=p['start']+timedelta(days=7)
    for e in p['employees'].values(): e.attributes['stammfiliale_id']='F01'
    duties=[Assignment('E0',shift(p['start'],length=2,branch='F01'),'KASSE'),
            Assignment('E1',shift(p['start']+timedelta(days=1),hour=11,length=3,branch='F01'),'KUECHE')]
    p['assignments']=duties
    p['slots']=[Slot('F01',a.shift.start+timedelta(minutes=i*15),a.shift.start+timedelta(minutes=(i+1)*15),
                     2,3,{'KASSE':1,'KUECHE':1}) for a in duties for i in range(int(a.shift.minutes/15))]
    return p,finish(p,duties,'fixture',0)


def test_monday_tuesday_selection_and_plan_reload_are_synchronized(december_week):
    p,r=december_week
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.gap_overview import render,checked_gaps
p,r=st.session_state['fixture']
render(p,r,checked_gaps(p,r),'regression')
''')
    app.session_state['fixture']=(p,r)
    app.session_state['_restaurant_labels']={'F01':'Restaurant Nord'}
    app.run()
    assert not app.exception
    generation=app.session_state['regression_generation']
    table_key='regression_rows_'+str(generation)
    app.session_state[table_key]={'selection':{'rows':[1],'columns':[],'cells':[]}}
    app.run()
    assert app.session_state['regression_selected'][1].startswith('2026-12-15')
    field(app,'selectbox','Tag der Engpässe').select(datetime(2026,12,14).date()).run()
    assert not app.exception
    assert app.session_state['regression_selected'][1].startswith('2026-12-14')
    assert any('14.12.2026' in w.value and '08:00–10:00' in w.value for w in app.markdown)
    assert app.session_state['regression_generation']>generation
    # Reloading the same week with a distinct result must not reuse a widget selection.
    generation=app.session_state['regression_generation']
    app.session_state['fixture']=deepcopy((p,r))
    app.run()
    assert app.session_state['regression_generation']>generation
    assert app.session_state['regression_selected'][1].startswith('2026-12-14')


def test_duration_person_hours_and_parallel_people_are_distinct(december_week):
    p,r=december_week
    gaps=checked_gaps(p,r)
    table=overview_rows(gaps,{'F01':'Restaurant Nord'})
    assert table['Dauer (Stunden)'].tolist()==[2,3]
    assert table['Gleichzeitig fehlende Mitarbeitende'].tolist()==[2,2]
    assert table['Fehlende Personalstunden'].tolist()==[4,6]
    assert table['Kasse fehlt'].tolist()==[0,1]
    assert table['Küche fehlt'].tolist()==[1,0]
    assert table.Beginn.tolist()==['08:00','11:00']
    assert table['Fehlende Personalstunden'].sum()==pytest.approx(r['metrics']['uncovered_staff_hours'])


@pytest.mark.parametrize('corruption',['missing','duplicate','count','role','hours','metric'])
def test_incomplete_or_incorrect_coverage_is_not_presented(december_week,corruption):
    p,r=december_week
    if corruption=='missing': r['coverage'].pop()
    elif corruption=='duplicate': r['coverage'][0]=r['coverage'][1]
    elif corruption=='count': r['coverage'][0]['assigned']+=1
    elif corruption=='role': r['coverage'][0]['role_KUECHE']+=1
    elif corruption=='hours': r['coverage'][0]['slot_hours']=1
    else: r['metrics']['uncovered_staff_hours']+=1
    with pytest.raises(ValueError,match='Besetzungsnachweis'): checked_gaps(p,r)


@pytest.mark.parametrize('scenario',['original173','c10_173'])
def test_packaged_forecast_need_and_gaps_match_actual_plan(scenario):
    _,p,r,_=load_reference(scenario)
    assert validate_demand_link(p,r)
    from restaurant_planning.ui.forecast_current import period_forecast
    preview=period_forecast(p['start'].date(),(p['end']-timedelta(days=1)).date()).sort_values(['branch_id','timestamp'])
    actual=p['demand_frame'].sort_values(['branch_id','timestamp'])
    assert preview.predicted_orders.tolist()==pytest.approx(actual.predicted_orders.tolist())
    gaps=checked_gaps(p,r)
    table=overview_rows(gaps,{})
    assert table['Fehlende Personalstunden'].sum()==pytest.approx(r['metrics']['uncovered_staff_hours'])
    bad=deepcopy(p)
    bad['demand_frame']['timestamp']+=pd.Timedelta(days=7)
    with pytest.raises(ValueError,match='Planwochen'): validate_demand_link(bad,r)
    bad=deepcopy(p)
    bad['demand_frame']['required_staff']+=1
    with pytest.raises(ValueError,match='Kapazitätsannahme'): validate_demand_link(bad,r)


def test_short_and_long_duties_pause_filter_and_final_check(workspace):
    w=workspace; p=w.problem
    short=next(a for a in p['assignments'] if a.employee=='E1' and a.role=='KUECHE')
    assert pause_text(short,p)=='keine erforderlich'
    invalid=Assignment('E1',shift(length=7.5),'KUECHE')
    begin=p['start']+timedelta(hours=11,minutes=30)
    valid=Assignment('E1',shift(length=7.5,breaks=((begin,begin+timedelta(minutes=30)),)),'KUECHE')
    p['assignments'].extend([invalid,valid])
    options,_=suitable_assignments(w,open_needs(w)[0])
    assert valid in options and invalid not in options
    assert 'Pausenregel nicht erfüllt' in duty_label(invalid,p)
    assert '11:30–12:00' in duty_label(valid,p)
    with pytest.raises(ValueError,match='Personalregeln'): w.apply(new=invalid,confirmed=True)
    w.apply(new=valid,confirmed=True)
    # The break still leaves a real half-hour gap; it must not count as coverage.
    assert w.result['metrics']['uncovered_staff_hours']==pytest.approx(.5)
    options,_=suitable_assignments(w)
    assert not any(a.employee=='E1' for a in options)


@pytest.mark.parametrize('method,label',[('random_forest','Random Forest'),('historical_mean','Durchschnittsprognose'),(None,'nicht ausgewiesen')])
def test_method_labels_never_claim_a_different_source(method,label):
    assert label in source_label({'forecast_method':method})


def test_actual_average_method_and_future_simulation_keep_their_provenance():
    from restaurant_planning.optimization.scenarios import prepare_scenario
    from test_optimization import NOW
    p=prepare_scenario(datetime(2026,12,14),'original173',method='historical_mean',now=NOW,_build_candidates=False)
    assert p['personnel_basis']['extrapolation']
    assert source_label(p)=='Durchschnittsprognose'
    # No optimizer: independently reconstruct coverage for the empty test roster.
    from restaurant_planning.optimization.partial import summarize
    r=summarize(p,[],'fixture',0)
    assert validate_demand_link(p,r)


def test_original_demo_row_handoff_and_c10_illness_reaches_real_preparation(monkeypatch,tmp_path):
    from restaurant_planning.ui import replanning,manual_state
    from restaurant_planning.optimization.replanning import prepare_replan
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'drafts.sqlite')
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    visit(app,'Schichtplanung')
    field(app,'radio','Ausführung').set_value('Schnell-Demo').run()
    field(app,'button','Schnell-Demo laden').click().run()
    assert not app.exception and not app.error
    assert app.tabs[0].label=='Abdeckung & Engpässe'
    assert not app.tabs[0].get('html')  # employee roster is in its own tab
    field(app,'button','Diesen Engpass bearbeiten').click().run()
    assert not app.exception and not app.error
    assert field(app,'radio','Bearbeitung').options==['Offene Schicht besetzen','Krankheitsausfall bearbeiten']
    assert field(app,'selectbox','Offenen Personalbedarf auswählen')
    field(app,'selectbox','Planungsszenario').select('c10_173').run()
    visit(app,'Schichtplanung')
    field(app,'radio','Ausführung').set_value('Schnell-Demo').run()
    field(app,'button','Schnell-Demo laden').click().run()
    visit(app,'Ausfall-Neuplanung')
    assert not app.exception and not app.error
    loaded=app.session_state['phase4_loaded']
    p,original=loaded[1:3]
    person=field(app,'selectbox','Ausgefallene Person').value
    assert person in {a.employee for a in original}
    duty=next(a for a in original if a.shift.start>=p['start']+timedelta(days=2))
    field(app,'selectbox','Ausgefallene Person').select(duty.employee).run()
    field(app,'date_input','Meldedatum').set_value((duty.shift.start-timedelta(hours=2)).date())
    field(app,'time_input','Meldezeit').set_value((duty.shift.start-timedelta(hours=2)).time())
    field(app,'date_input','Ausfall ab Datum').set_value(duty.shift.start.date())
    field(app,'time_input','Ausfall ab Uhrzeit').set_value(duty.shift.start.time())
    field(app,'date_input','Ausfall bis Datum').set_value(duty.shift.end.date())
    field(app,'time_input','Ausfall bis Uhrzeit').set_value(duty.shift.end.time()).run()
    prepared=[]
    def stop_before_solver(state,warm,**kwargs):
        prepared.append(state)
        raise RuntimeError('Testgrenze vor dem Solver erreicht')
    monkeypatch.setattr(replanning,'solve_replan',stop_before_solver)
    # Keep the actual existing compute_repair and prepare_replan functions.
    # Skip only the warm search for this hand-off test, then stop at the solver.
    monkeypatch.setattr(replanning,'greedy_replan',lambda state:None)
    field(app,'button','Ausfall-Neuplanung starten').click().run()
    assert not app.exception and len(prepared)==1
    assert duty.key in prepared[0]['affected_keys']
    assert 'phase4_result' not in app.session_state  # no invented repaired result


def test_illness_automatically_uses_changed_current_workspace(tmp_path,monkeypatch):
    from restaurant_planning.ui import manual_state
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'drafts.sqlite')
    cached=load_reference('original173')
    state={'active_scenario':'original173','manual_latest_plans':{'original173':cached}}
    w=manual_state.create_workspace(state,'original173',cached)
    removed=w.result['assignments'][0]
    w.apply(removed.key,confirmed=True)
    app=AppTest.from_string("from restaurant_planning.ui.replanning import render_replanning\nrender_replanning('Alle')",default_timeout=60)
    for key,value in state.items(): app.session_state[key]=value
    app.run()
    assert not app.exception and not app.error
    loaded=app.session_state['phase4_loaded']
    assert loaded[2]==w.result['assignments']
    assert removed not in loaded[2]
    assert not any('widget with key' in warning.value for warning in app.warning)
