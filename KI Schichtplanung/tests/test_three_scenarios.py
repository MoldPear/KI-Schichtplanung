from ui_navigation import visit
"""Existing C10 inputs as a third workspace; no changed solver implementation."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import json

import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization import scenarios


def field(app,kind,label):
    return next(w for w in getattr(app,kind) if w.label==label)


def test_comparison_is_a_labelled_benchmark_not_a_current_plan():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    assert not app.exception and not app.error
    assert not any('Gepr\u00fcfte Personalabdeckung' in w.value.columns for w in app.dataframe)
    assert not any(w.label=='Personalabdeckung' for w in app.metric)
    from restaurant_planning.ui.reference_planning import load_reference
    from restaurant_planning.ui.saved_demo import load_verified_saved_demo
    plans=[load_reference('original173'),load_reference('c10_173'),load_verified_saved_demo()]
    assert [len(p[1]['employees']) for p in plans]==[173,173,199]
    for _,problem,result,_ in plans:
        required=sum(row['required']*row['slot_hours'] for row in result['coverage'])
        covered=sum(min(row['assigned'],row['required'])*row['slot_hours'] for row in result['coverage'])
        assert result['metrics']['coverage_ratio']==pytest.approx(covered/required)
    assert plans[2][2]['metrics']['coverage_ratio']==1
    assert all(plan[2]['metrics']['coverage_ratio']<1 for plan in plans[:2])


def test_adjusted_personnel_display_reads_existing_version():
    from restaurant_planning.optimization.personnel_basis import selected_version
    people=scenarios.scenario_people('c10_173')
    assert people==selected_version(scenarios.DATABASE,'2026-11-23')['people']
    assert len(people)==173 and not any(k.startswith('SYN_') for k in people)
    original=scenarios.load_employees(ROOT/'data/processed/planning.sqlite')
    assert sum(people[k]!=dict(attributes=e.attributes,details=e.details) for k,e in original.items())==96


@pytest.mark.parametrize('changes',[
    {'start':date(2026,11,30)}, {'method':'historical_mean'}, {'capacity':7},
    {'minimum':3}, {'strict':True}, {'test_scenario':{'role_requirements':{}}},
])
def test_adjusted_scenario_never_redates_or_invents_inputs(changes):
    args=dict(start=date(2026,11,23),scenario_id='c10_173',
              now=datetime(2026,11,18,12,tzinfo=ZoneInfo('Europe/Berlin')))
    args.update(changes)
    with pytest.raises(ValueError,match='geprüfte Woche'):
        scenarios.prepare_scenario(**args)


def test_adjusted_input_revision_includes_personnel_and_context(monkeypatch,tmp_path):
    database=tmp_path/'version.sqlite';database.write_bytes(b'personnel')
    context=tmp_path/'context.json';context.write_bytes(b'week')
    monkeypatch.setattr(scenarios,'DATABASE',database)
    monkeypatch.setattr(scenarios,'C10_CONTEXT',context)
    first=scenarios.scenario_revision('c10_173')
    context.write_bytes(b'new week')
    assert scenarios.scenario_revision('c10_173')!=first
    first=scenarios.scenario_revision('c10_173')
    database.write_bytes(b'new people')
    assert scenarios.scenario_revision('c10_173')!=first


def test_c10_third_workspace_fresh_plan_sickness_and_switching(monkeypatch):
    """Real UI and solvers, with small budgets; no stored result as input."""
    from restaurant_planning.optimization.c10_audit import errors
    from restaurant_planning.optimization.replan_audit import audit_replan
    from restaurant_planning.optimization.service import export_excel
    from restaurant_planning.optimization.personnel_basis import selected_version
    from restaurant_planning.ui import replanning
    compute=scenarios.compute_scenario
    repair=replanning.compute_repair
    def bounded(*args,**kwargs):
        return compute(*args,rebuild_seconds=0,cp_seconds=2,**kwargs)
    def bounded_repair(problem,*args,**kwargs):
        return repair(dict(problem,policy=dict(problem['policy'],repair_seconds=1)),*args,**kwargs)
    monkeypatch.setattr(scenarios,'compute_scenario',bounded)
    monkeypatch.setattr(replanning,'compute_repair',bounded_repair)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=300).run()
    field(app,'selectbox','Planungsszenario').select('c10_173')
    visit(app, 'Automatische Schichtplanung')
    assert not app.exception and not app.error
    assert not app.date_input
    assert any('23.–29.11.2026' in w.value for w in app.markdown)
    field(app,'button','Wochenplan erstellen').click().run(timeout=300)
    assert not app.exception, [w.message for w in app.exception]
    assert 'planning_result' in app.session_state, [w.value for w in app.error]
    cached=app.session_state['planning_result'];_,p,r,_=cached
    assert p['scenario_id']==r['scenario_id']=='c10_173'
    assert r['reference_plan_used'] is False
    assert len(p['employees'])==173 and p['context'].reserve
    assert {k:dict(attributes=e.attributes,details=e.details) for k,e in p['employees'].items()}==selected_version(scenarios.DATABASE,'2026-11-23')['people']
    doc=json.loads(scenarios.C10_CONTEXT.read_text(encoding='utf8'))
    assert p['context'].leave_credits==doc['credit_minutes']
    assert sum(a.shift.minutes for a in p['context'].reserve)==57*60
    assert sum(map(len,p['adjacent_by_person'].values()))==607
    assert not errors(p,r['assignments'],check_contract=True)
    assert export_excel(p,r).startswith(b'PK')
    from restaurant_planning.ui.theme import number
    assert field(app,'metric','Personalabdeckung').value==number(r['metrics']['coverage_ratio']*100,2,' %')
    visit(app, 'Ausfall-Neuplanung')
    assert not any(w.label=='Ausgangsplan' for w in app.selectbox)
    assert 'phase4_loaded' in app.session_state
    duty=next(a for a in r['assignments'] if a.shift.start>=p['start']+timedelta(days=1))
    field(app,'selectbox','Ausgefallene Person').select(duty.employee)
    for key,value in [('notice',duty.shift.start-timedelta(hours=2)),('begin',duty.shift.start),('end',duty.shift.end)]:
        app.date_input(key=f'p4_{key}_day').set_value(value.date())
        app.time_input(key=f'p4_{key}_time').set_value(value.time())
    app.run()
    field(app,'button','Ausfall-Neuplanung starten').click().run(timeout=300)
    assert not app.exception, [w.message for w in app.exception]
    assert 'phase4_result' in app.session_state, [w.value for w in app.error]
    _,state,_,fixed=app.session_state['phase4_result']
    assert state['affected_keys'] and not audit_replan(state,fixed)['errors']
    for other in ('original173','demo199'):
        field(app,'selectbox','Planungsszenario').select(other).run()
        assert 'planning_result' not in app.session_state and 'phase4_result' not in app.session_state
        field(app,'selectbox','Planungsszenario').select('c10_173').run()
        assert app.session_state['planning_result'][1]['scenario_id']=='c10_173'
        if 'phase4_result' in app.session_state:
            restored=app.session_state['phase4_result']
            assert restored[1]['original_by_key']==state['original_by_key']
            assert restored[1]['absences']==state['absences']
            assert restored[3]['metrics']==fixed['metrics']
        assert app.session_state['_last_successful_repairs']['c10_173'][3]['metrics']==fixed['metrics']
