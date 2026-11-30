from ui_navigation import visit
"""Ausfallreparatur: echte CP-SAT-Suche und unabhängige adversariale Prüfungen."""
from copy import deepcopy
from datetime import timedelta
import json

import pytest
from ortools.sat.python import cp_model
from test_optimization import employee,shift,START,NOW
from restaurant_planning.optimization.domain import Assignment,Slot,PlanningContext,load_policy
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan,coverage,footprint,personnel_errors


@pytest.fixture
def repair_problem():
    policy=load_policy(); policy['solver_seconds']=3
    employees={f'E{i}':employee(f'E{i}') for i in range(4)}
    s=shift(); slots=[Slot('F03',s.start+timedelta(minutes=15*i),s.start+timedelta(minutes=15*(i+1)),
                         2,2,{'KASSE':1,'KUECHE':1}) for i in range(16)]
    assignments=[Assignment(e.id,s,r) for e in employees.values() for r in ['KASSE','KUECHE']]
    original=[Assignment('E0',s,'KASSE'),Assignment('E1',s,'KUECHE')]
    problem=dict(slots=slots,assignments=assignments,employees=employees,policy=policy,context=PlanningContext(),
                 start=START,end=START+timedelta(days=7),now=NOW,rejected={})
    return problem,original


def state_for(fixture,**kwargs):
    p,old=fixture
    return prepare_replan(p,old,{'E0':[(START+timedelta(hours=9),START+timedelta(hours=11))]},
                          START+timedelta(hours=7),**kwargs)


def test_context_commitment_in_original_is_fixed_and_counted_once(repair_problem):
    p,old=repair_problem
    p['context'].locked=[old[1]]
    state=state_for(repair_problem)
    assert not state['boundary']
    assert state['fixed_by_key'][old[1].key]==old[1]
    result=solve_replan(state)
    assert result['metrics']['original_staff_hours']==8
    assert not audit_replan(state,result)['errors']
    assert old[1] in result['assignments']
    with pytest.raises(ValueError,match='Randdienst doppelt'):
        state_for(repair_problem,boundary=[old[1]])


def test_incoming_c10_commitment_remains_valid_during_sickness(repair_problem):
    from restaurant_planning.optimization.c10_rules import profile
    p,old=repair_problem
    p['policy']=profile(p['policy'])
    incoming=Assignment('E3',shift(START-timedelta(days=1),hour=23,length=3),'KASSE')
    p['context'].locked=[incoming]
    p['assignments'].append(incoming)
    old.append(incoming)
    state=state_for(repair_problem)
    assert not state['boundary']
    result=solve_replan(state)
    assert result['metrics']['original_staff_hours']==10
    assert incoming in result['assignments']
    assert not audit_replan(state,result)['errors']


def test_partial_interval_preserves_unaffected_work_and_original(repair_problem):
    p,old=repair_problem; before=deepcopy((p,old))
    state=state_for(repair_problem,protected_keys=[old[1].key])
    direct=coverage(p,old,state['absences'])
    assert [r['assigned'] for r in direct]==[2]*4+[1]*8+[2]*4
    warm=greedy_replan(state); result=solve_replan(state,warm)
    for result in [warm,result]:
        assert result['complete'] and not result['legally_released']
        assert result['metrics']['original_uncovered_hours']==0
        assert result['metrics']['outage_added_gap_hours']==2
        assert result['metrics']['restored_hours']==2
        assert result['metrics']['additional_gap_hours']==0
        assert result['metrics']['absence_hours']==2
        assert result['metrics']['changed_assignments']==1
        assert result['metrics']['changed_duties_including_absence']==2
        assert all(a in result['assignments'] for a in old)
        assert not audit_replan(state,result)['errors']
    assert result['stage_diagnostics'] and result['method']=='cp_sat_repair'
    assert all(r['workers']==1 and r['seed']==42 for r in result['stage_diagnostics'])
    assert (p,old)==before


def test_multiple_absences_and_insufficient_staff_are_honest_partial_plans(repair_problem):
    p,old=repair_problem
    p['employees']={k:v for k,v in p['employees'].items() if k in ['E0','E1']}
    p['assignments']=[a for a in p['assignments'] if a.employee in p['employees']]
    absent={k:[(START+timedelta(hours=9),START+timedelta(hours=11))] for k in p['employees']}
    state=prepare_replan(p,old,absent,START+timedelta(hours=8))
    for planner in [greedy_replan,solve_replan]:
        result=planner(state)
        assert result['status']=='PARTIAL_NOT_RELEASABLE' and not result['complete']
        assert result['metrics']['additional_gap_hours']==4
        assert result['metrics']['remaining_role_gap_hours']==4
        assert result['conflicts'] and not result['audit']['errors']
        assert result['assignments']==old


def test_original_gaps_are_never_erased_from_comparison(repair_problem):
    p,old=repair_problem
    p['slots']=[Slot(s.branch,s.start,s.end,2,3,s.roles) for s in p['slots']]
    state=state_for(repair_problem); result=solve_replan(state)
    assert result['metrics']['original_uncovered_hours']==4
    assert all(r['original_shortage']==1 for r in result['coverage'])
    assert result['metrics']['uncovered_staff_hours']<=result['metrics']['outage_uncovered_hours']
    assert all(r['shortage']<=r['outage_shortage'] for r in result['coverage'])


def test_started_completed_and_promised_duties_are_preserved(repair_problem):
    p,old=repair_problem
    past=Assignment('E2',shift(START-timedelta(days=1),hour=8),'KASSE')
    # Fixed outside-week assignments are context, never re-scheduled variables.
    state=prepare_replan(p,old,{'E0':[(START+timedelta(hours=9),START+timedelta(hours=11))]},
                          START+timedelta(hours=9),protected_keys=[old[1].key],boundary=[past])
    assert set(state['fixed_by_key'])=={a.key for a in old}
    assert not state['candidate_by_key']  # Replacement cannot start retroactively at 08:00.
    result=solve_replan(state)
    assert set(result['assignments'])==set(old) and result['metrics']['additional_gap_hours']==2
    assert result['audit']['checked_boundary_assignments']==1
    assert not result['boundary_context_complete']


def test_previous_sunday_minutes_count_toward_current_week(repair_problem):
    p,old=repair_problem
    s=shift(START+timedelta(days=1),hour=12)
    p['slots']=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1})]
    p['employees'].pop('E3')
    p['assignments']=[Assignment(e,s,r) for e in p['employees'] for r in ['KASSE','KUECHE']]
    old=[Assignment('E0',s,'KASSE'),Assignment('E1',s,'KUECHE')]
    prior=Assignment('E2',shift(START-timedelta(days=1),hour=22),'KASSE')
    assert footprint(prior)[START.date()]==120
    p['employees']['E2'].attributes['flex_obergrenze_stunden']=4
    state=prepare_replan(p,old,{'E0':[(s.start,s.end)]},s.start-timedelta(hours=1),boundary=[prior])
    result=solve_replan(state)
    assert result['metrics']['additional_gap_hours']==4
    replacement=Assignment('E2',s,'KASSE')
    assert any('weekly_limit' in e for e in personnel_errors(state,result['assignments']+[replacement]))
    assert replacement not in result['assignments']
    assert result['metrics']['staff_hours']==10  # 8h original + 2h carried into Monday.


@pytest.mark.parametrize('side',['previous','following'])
def test_rest_and_24h_start_gap_across_week_boundaries(repair_problem,side):
    p,old=repair_problem; p['employees'].pop('E3')
    day=START if side=='previous' else START+timedelta(days=6)
    s=shift(day,hour=8)
    p['slots']=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1})]
    p['assignments']=[Assignment(e,s,r) for e in p['employees'] for r in ['KASSE','KUECHE']]
    old=[Assignment('E0',s,'KASSE'),Assignment('E1',s,'KUECHE')]
    adjacent=shift(START-timedelta(days=1),hour=22) if side=='previous' else shift(START+timedelta(days=7),hour=1)
    boundary=Assignment('E2',adjacent,'KASSE')
    state=prepare_replan(p,old,{'E0':[(s.start,s.end)]},s.start-timedelta(hours=1),boundary=[boundary])
    result=solve_replan(state)
    assert not any(a.employee=='E2' for a in result['assignments'])
    assert result['metrics']['additional_gap_hours']==4


def test_original_on_call_notice_is_not_reannounced_but_new_replacement_needs_notice(repair_problem):
    p,old=repair_problem
    for identifier in ['E1','E2','E3']:
        e=p['employees'][identifier]; e.attributes['arbeit_auf_abruf']='Ja'
        e.details['Abrufvereinbarungen']=[dict(gueltig_ab='2026-11-01',gesetzliche_ankundigungsfrist_tage=4,
             vereinbarte_mindest_einsatzdauer_stunden=3,max_abrufstunden_woche=20)]
        e.details['Abruf-Referenzfenster']=[dict(wochentag='Mo',referenzzeit_von='00:00',referenzzeit_bis='00:00',bis_folgetag='Ja')]
    state=state_for(repair_problem); result=solve_replan(state)
    assert old[1] in result['assignments']
    assert not any(a.employee in ['E2','E3'] for a in result['assignments'])
    assert result['metrics']['additional_gap_hours']==2


@pytest.mark.parametrize('fault',['cost','coverage','protected','duplicate','unqualified','unavailable','false_complete'])
def test_independent_audit_rejects_tampering(repair_problem,fault):
    p,old=repair_problem; state=state_for(repair_problem,protected_keys=[old[1].key])
    result=deepcopy(greedy_replan(state))
    if fault=='cost': result['metrics']['wage_cost_eur']=0
    if fault=='coverage': result['coverage'][0]['assigned']=0
    if fault=='protected': result['assignments'].remove(old[1])
    if fault=='duplicate': result['assignments'].append(result['assignments'][-1])
    if fault=='unqualified':
        p['employees'][result['assignments'][-1].employee].details['Qualifikationen']=[]
    if fault=='unavailable':
        p['employees'][result['assignments'][-1].employee].details['Verfügbarkeit']=[]
    if fault=='false_complete': result['complete']=False
    assert audit_replan(state,result)['errors']


def test_unknown_solver_status_retains_valid_incumbent(repair_problem,monkeypatch):
    state=state_for(repair_problem); original=cp_model.CpSolver
    class NoTime:
        def __init__(self):
            self.inner=original(); self.parameters=self.inner.parameters
        def __getattr__(self,name): return getattr(self.inner,name)
        def Solve(self,model):
            self.parameters.max_time_in_seconds=0
            return self.inner.Solve(model)
    monkeypatch.setattr(cp_model,'CpSolver',NoTime)
    result=solve_replan(state)
    assert result['solver_status']=='WARM_START_ONLY' and result['complete']
    assert all(s['status']=='UNKNOWN' for s in result['stage_diagnostics'])
    assert not result['primary_optimality_proven'] and not result['audit']['errors']


def test_invalid_solver_model_is_a_visible_technical_error(repair_problem,monkeypatch):
    state=state_for(repair_problem); original=cp_model.CpSolver
    class InvalidModel:
        def __init__(self):
            self.inner=original(); self.parameters=self.inner.parameters
        def __getattr__(self,name): return getattr(self.inner,name)
        def Solve(self,model): return cp_model.MODEL_INVALID
        def ResponseProto(self):
            return type('Response',(),{'solution_info':'controlled invalid model'})()
    monkeypatch.setattr(cp_model,'CpSolver',InvalidModel)
    with pytest.raises(RuntimeError,match='MODEL_INVALID'):
        solve_replan(state)


@pytest.mark.parametrize('kind',['past','zero','unknown_employee','unknown_lock','off_grid'])
def test_invalid_incident_is_rejected(repair_problem,kind):
    p,old=repair_problem; now=START+timedelta(hours=7); begin=START+timedelta(hours=9); end=begin+timedelta(hours=2)
    person='E0'; locks=[]
    if kind=='past': begin=now-timedelta(hours=1)
    if kind=='zero': end=begin
    if kind=='unknown_employee': person='not_an_employee'
    if kind=='unknown_lock': locks=['not_a_duty']
    if kind=='off_grid': begin+=timedelta(minutes=1)
    with pytest.raises(ValueError): prepare_replan(p,old,{person:[(begin,end)]},now,protected_keys=locks)


def test_cp_sat_can_repair_a_greedy_dead_end(repair_problem):
    p,_=repair_problem; p['employees']['E2'].attributes['flex_obergrenze_stunden']=4
    p['employees']['E2'].attributes['bruttostundenlohn_eur']=10
    p['employees']['E3'].details['Verfügbarkeit']=[r for r in p['employees']['E3'].details['Verfügbarkeit'] if r['wochentag']=='Mo']
    shifts=[shift(START+timedelta(days=d)) for d in range(2)]
    p['slots']=[Slot('F03',s.start+timedelta(minutes=15*i),s.start+timedelta(minutes=15*(i+1)),2,2,{'KASSE':1,'KUECHE':1})
                for s in shifts for i in range(16)]
    p['assignments']=[Assignment(e,s,r) for e in p['employees'] for s in shifts for r in ['KASSE','KUECHE']]
    old=[Assignment(e,s,r) for s in shifts for e,r in [('E0','KASSE'),('E1','KUECHE')]]
    state=prepare_replan(p,old,{'E0':[(shifts[0].start,shifts[-1].end)]},START+timedelta(hours=7),
                          protected_keys=[a.key for a in old if a.employee=='E1'])
    warm=greedy_replan(state); result=solve_replan(state,warm)
    assert warm['metrics']['additional_gap_hours']==4
    assert result['metrics']['additional_gap_hours']==0 and result['complete']
    assert result['metrics']['changed_assignments']==2
    assert result['stage_diagnostics'][0]['status']=='OPTIMAL'
    assert not result['audit']['errors']


def test_minimal_changes_take_priority_over_saving_cost(repair_problem):
    p,old=repair_problem; old=old+[Assignment('E2',old[0].shift,'KASSE')]
    state=prepare_replan(p,old,{'E0':[(START+timedelta(hours=9),START+timedelta(hours=11))]},START+timedelta(hours=7))
    result=solve_replan(state)
    assert result['metrics']['additional_gap_hours']==0
    assert result['metrics']['changed_assignments']==0
    assert set(result['assignments'])==set(old)


@pytest.mark.parametrize('planner',[greedy_replan,solve_replan])
def test_restoration_then_minimal_edits_before_improving_legacy_gaps(repair_problem,planner):
    p,old=repair_problem
    p['slots']=[Slot(s.branch,s.start,s.end,2,3,s.roles) for s in p['slots']]
    state=state_for(repair_problem,protected_keys=[old[1].key])
    result=planner(state)
    assert result['metrics']['additional_gap_hours']==0
    # One replacement restores all LOST coverage. A second would only fill
    # pre-existing gaps and must not outrank keeping changes minimal.
    assert result['metrics']['changed_assignments']==1
    assert result['metrics']['original_uncovered_hours']==4
    assert result['metrics']['uncovered_staff_hours']==2


def test_contradictory_fixed_boundary_is_blocked(repair_problem):
    p,old=repair_problem
    adjacent=Assignment('E1',shift(START-timedelta(days=1),hour=22),'KASSE')
    with pytest.raises(ValueError,match='overlap_or_rest'):
        state_for(repair_problem,boundary=[adjacent])


def test_reports_are_separate_roundtrip_audited_and_not_overwritten(repair_problem,tmp_path,monkeypatch):
    from restaurant_planning.optimization import replan_service as service
    from restaurant_planning.optimization.reporting32 import read_assignments
    state=state_for(repair_problem); result=solve_replan(state)
    monkeypatch.setattr(service,'ROOT',tmp_path)
    directory=tmp_path/'reports/phase4/test_run'
    service.write_scenario(state,[result],directory)
    saved=json.loads((directory/'cp_sat_repair/result.json').read_text(encoding='utf-8'))
    reread={**saved,'assignments':read_assignments(saved)}
    assert not audit_replan(state,reread)['errors']
    changed=deepcopy(reread); changed['plan'][0]['effective_work_intervals']=[]
    assert 'export_illness_coverage_mismatch' in audit_replan(state,changed)['errors']
    changed=deepcopy(reread); changed['absences']={}
    assert 'export_absences_mismatch' in audit_replan(state,changed)['errors']
    assert any(r['illness_affected'] and r['effective_hours']==2 for r in saved['plan'])
    before={p:p.read_bytes() for p in directory.rglob('*') if p.is_file()}
    with pytest.raises(FileExistsError): service.write_scenario(state,[result],directory)
    assert all(p.read_bytes()==data for p,data in before.items())
    with pytest.raises(ValueError,match='phase4'): service.write_scenario(state,[result],tmp_path/'reports/phase3_2')
    with pytest.raises(ValueError,match='Neuplanungsmethode'):
        service.write_scenario(state,[dict(result,method='../../phase3_2')],tmp_path/'reports/phase4/unsafe')


def test_ui_can_simulate_both_modes_and_invalidates_old_results(repair_problem,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from restaurant_planning.pipeline import ROOT
    from restaurant_planning.ui import replanning as ui
    monkeypatch.setattr(ui,'load_existing',lambda:repair_problem)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    fixture_problem,fixture_original=repair_problem
    from restaurant_planning.optimization.partial import finish
    fixture_result=finish(fixture_problem,fixture_original,'fixture',0)
    app.session_state['manual_latest_plans']={'original173':(('fixture',ui.input_revision()),fixture_problem,fixture_result,None)}
    app.session_state['scenario_preferences']={'original173':{'week':fixture_problem['start'].date()}}
    visit(app, 'Ausfall-Neuplanung')
    assert not app.exception and not app.error
    assert not app.exception and not app.error
    # Fixture shifts are Monday, so simulate the exact fixture interval.
    next(v for v in app.date_input if v.label=='Meldedatum').set_value(START.date())
    next(v for v in app.time_input if v.label=='Meldezeit').set_value((START+timedelta(hours=7)).time())
    next(v for v in app.date_input if v.label=='Ausfall ab Datum').set_value(START.date())
    next(v for v in app.time_input if v.label=='Ausfall ab Uhrzeit').set_value((START+timedelta(hours=9)).time())
    next(v for v in app.date_input if v.label=='Ausfall bis Datum').set_value(START.date())
    next(v for v in app.time_input if v.label=='Ausfall bis Uhrzeit').set_value((START+timedelta(hours=11)).time())
    next(b for b in app.button if b.label=='Ausfall-Neuplanung starten').click().run()
    assert not app.exception and app.session_state['phase4_result'][3]['complete']
    assert not app.get('download_button')
    assert any(b.label=='Technische Nachweise und Exporte öffnen' for b in app.button)
    next(b for b in app.button if b.label=='Technische Nachweise und Exporte öffnen').click().run()
    assert not app.exception and len(app.get('download_button'))>=2
    next(b for b in app.button if b.label=='Zurück zum Planvorschlag').click().run()
    next(r for r in app.radio if r.label=='Ausfallszenario').set_value('Mehrere gleichzeitige Ausfälle').run()
    assert 'phase4_result' not in app.session_state
    next(b for b in app.button if b.label=='Ausfall-Neuplanung starten').click().run()
    assert not app.exception
    assert len(app.session_state['phase4_result'][1]['absences'])==2  # Two originally assigned fixture people.
    assert not app.session_state['phase4_result'][3]['audit']['errors']


def test_recovered_employee_is_not_excluded_for_the_entire_week(repair_problem):
    p,_=repair_problem; shifts=[shift(START+timedelta(days=d)) for d in range(2)]
    p['slots']=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1}) for s in shifts]
    p['assignments']=[Assignment(e,s,r) for e in p['employees'] for s in shifts for r in ['KASSE','KUECHE']]
    old=[Assignment('E0',shifts[0],'KASSE'),Assignment('E1',shifts[0],'KUECHE'),
         Assignment('E2',shifts[1],'KASSE'),Assignment('E1',shifts[1],'KUECHE')]
    state=prepare_replan(p,old,{'E0':[(shifts[0].start,shifts[0].end)],'E2':[(shifts[1].start,shifts[1].end)]},
                          START+timedelta(hours=7))
    recovered=Assignment('E0',shifts[1],'KASSE')
    assert recovered.key in state['candidate_by_key']
    result=solve_replan(state)
    assert not result['metrics']['additional_gap_hours'] and not result['audit']['errors']


def test_max_workdays_and_sunday_rest_are_hard_in_repair(repair_problem):
    p,_=repair_problem; p['employees'].pop('E3')
    s=shift(START+timedelta(days=6))
    p['slots']=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1})]
    p['assignments']=[Assignment(e,s,r) for e in p['employees'] for r in ['KASSE','KUECHE']]
    old=[Assignment('E0',s,'KASSE'),Assignment('E1',s,'KUECHE')]
    fixed=[Assignment('E2',shift(START+timedelta(days=d)),'KASSE') for d in range(6)]
    state=prepare_replan(p,old,{'E0':[(s.start,s.end)]},s.start-timedelta(hours=1),boundary=fixed)
    result=solve_replan(state)
    assert result['metrics']['additional_gap_hours']==4
    bad=result['assignments']+[Assignment('E2',s,'KASSE')]
    errors=personnel_errors(state,bad)
    assert any('max_workdays' in e for e in errors) and any('sunday_replacement' in e for e in errors)
