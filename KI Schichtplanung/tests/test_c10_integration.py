"""C10 regressions: no production writes, no implicit activation."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime,timedelta
from pathlib import Path
import hashlib
import json
import sqlite3
import pytest
from test_optimization import employee,shift,problem,START,NOW
from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization.domain import Assignment,Slot,PlanningContext,load_policy,validate_policy
from restaurant_planning.optimization.c10_rules import profile
from restaurant_planning.optimization.c10_audit import errors,coverage,verify_rows
from restaurant_planning.optimization.personnel_basis import import_c10,version_context
from restaurant_planning.optimization.problem import load_employees
from restaurant_planning.optimization.solver import solve,audit
from restaurant_planning.optimization.eligibility import eligibility,incompatible,weekly_intervals
from restaurant_planning.optimization.partial import finish,validate_assignments
from restaurant_planning.optimization.role_refinement import refine
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan

RUN=ROOT/'experiments/controlled_20261119/final_personnel_runs/20261119T222046_209031Z'
EXCEL=RUN/'c10_excel_20261121/Personalstammdaten_für_vier_Restaurants_C10_203_954.xlsx'
META=RUN/'c10_excel_20261121/C10_ERFORDERLICHE_METADATEN.json'


@pytest.fixture
def c10_problem(problem):
    problem['policy']=profile(problem['policy'])
    problem['policy'].update(neighborhood_seconds=0,solver_seconds=.5,repair_seconds=.2,role_refinement_seconds=.2)
    return problem


def test_profile_is_opt_in_and_does_not_weaken_rest_or_breaks():
    old=load_policy(); before=deepcopy(old); new=profile(old)
    assert old==before and old['minimum_start_gap_minutes']==1440 and new['minimum_start_gap_minutes']==0
    assert new['adult_rest_minutes']==660 and new['adult_daily_minutes']==480
    for k in ['adult_break_minutes','minor_rest_minutes','minor_break_threshold_minutes','qualification_min_level','adult_weekly_minutes']:
        assert new[k]==old[k]
    with pytest.raises(ValueError): validate_policy(dict(old,minimum_start_gap_minutes=0))
    with pytest.raises(ValueError): validate_policy(dict(new,minimum_start_gap_minutes=-1))
    with pytest.raises(ValueError): validate_policy(dict(new,adult_rest_minutes=659))


def test_under_24h_start_spacing_is_admitted_only_after_11h_rest(c10_problem):
    e=c10_problem['employees']['E0']; day=START+timedelta(days=1)
    a=Assignment(e.id,shift(hour=14,length=4),'KASSE')
    b=Assignment(e.id,shift(day,hour=6,length=4),'KASSE')
    assert incompatible(a,b,e,load_policy())
    assert not incompatible(a,b,e,c10_problem['policy'])
    assert not errors(c10_problem,[a,b])
    early=Assignment(e.id,shift(day,hour=4,length=4),'KASSE')
    assert any('rest_or_overlap' in x for x in errors(c10_problem,[a,early]))


def test_solver_and_independent_audit_agree_on_early_start(c10_problem):
    people={k:v for k,v in c10_problem['employees'].items() if k in {'E0','E1'}}
    duties=[shift(hour=14,length=4),shift(START+timedelta(days=1),hour=6,length=4)]
    c10_problem.update(employees=people,
        slots=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1}) for s in duties],
        assignments=[Assignment(i,s,r) for i in people for s in duties for r in ['KASSE','KUECHE']])
    result=solve(c10_problem)
    assert result['complete'] and len(result['assignments'])==4
    assert all(stage['complete_hint'] for branch in result['branch_solver_statistics'] for stage in branch['stage_diagnostics'])
    assert not audit(c10_problem,result['assignments']) and not errors(c10_problem,result['assignments'])


def test_calendar_day_replacement_can_start_before_midnight(c10_problem):
    # Tue 13 -> Thu 00 contains a complete Wed plus 11h rest. No fixed midnight
    # 35h start fits because every alternative touches a duty or approved leave.
    e=c10_problem['employees']['E0']
    duties=[Assignment(e.id,shift(START+timedelta(days=d),hour=h,length=3),'KASSE')
            for d,h in [(0,8),(1,10),(3,0),(4,8),(5,8),(6,8)]]
    assert not errors(c10_problem,duties)
    # Removing a whole-hour from the free block must fail the independent audit.
    duties[1]=Assignment(e.id,shift(START+timedelta(days=1),hour=11,length=3),'KASSE')
    assert any('replacement' in x for x in errors(c10_problem,duties))


def test_reserve_uses_weekly_budget_without_covering_any_slot(c10_problem):
    e=c10_problem['employees']['E0']; e.attributes['flex_obergrenze_stunden']=4
    held=Assignment(e.id,shift(START+timedelta(days=2),hour=8,length=4),'KASSE')
    c10_problem['context']=PlanningContext(reserve=[held])
    assert all(r['assigned']==0 for r in coverage(c10_problem,[]))
    a=Assignment(e.id,shift(),'KASSE')
    assert any('weekly_limit_with_reserve' in x for x in errors(c10_problem,[a]))
    assert not errors(c10_problem,[held])  # activation is counted once


def test_leave_credit_is_also_reserved(c10_problem):
    e=c10_problem['employees']['E0']; e.attributes['flex_obergrenze_stunden']=4
    c10_problem['context'].leave_credits[e.id]=60
    assert any('weekly_limit' in x for x in errors(c10_problem,[Assignment(e.id,shift(),'KASSE')]))


def test_contract_audit_checks_unscheduled_people_in_nonempty_roster(c10_problem):
    p=c10_problem
    p['policy']['enforce_contract_minimum']=True
    p['employees']['E0'].attributes['flex_untergrenze_stunden']=0
    p['employees']['E1'].attributes['flex_untergrenze_stunden']=3
    chosen=[Assignment('E0',shift(),'KASSE')]
    assert 'E1: contract_minimum' in errors(p,chosen,check_contract=True)
    p['context'].leave_credits['E1']=180
    assert 'E1: contract_minimum' not in errors(p,chosen,check_contract=True)
    p['context'].leave_credits['E1']=100000
    assert 'E1: weekly_limit_with_reserve_leave' in errors(p,chosen,check_contract=True)


def test_cp_model_cannot_spend_reserved_hours_twice(c10_problem):
    s=shift(); people={i:c10_problem['employees'][i] for i in ['E0','E1']}
    people['E0'].attributes['flex_obergrenze_stunden']=4
    held=Assignment('E0',shift(START+timedelta(days=2)),'KASSE')
    c10_problem.update(employees=people,context=PlanningContext(reserve=[held]),
        slots=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1})],
        assignments=[Assignment('E0',s,'KASSE'),Assignment('E1',s,'KUECHE')])
    result=solve(c10_problem)
    assert result['metrics']['staff_hours']==4 and result['metrics']['coverage_ratio']==.5
    assert held not in result['assignments'] and not errors(c10_problem,result['assignments'])


def test_strict_minimum_uses_the_same_reserve_and_credit_budget_as_model(c10_problem):
    c10_problem['policy']['enforce_contract_minimum']=True
    c10_problem['employees']['E0'].attributes['flex_untergrenze_stunden']=4
    c10_problem['context'].reserve=[Assignment('E0',shift(START+timedelta(days=2)),'KASSE')]
    assert not validate_assignments(c10_problem,[])
    c10_problem['context'].reserve=[]
    c10_problem['context'].leave_credits={'E0':240}
    assert not validate_assignments(c10_problem,[])


def test_safe_role_refinement_preserves_geometry_and_every_existing_role(c10_problem):
    s=shift(); c10_problem['slots']=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1})]
    c10_problem['assignments']=[Assignment(i,s,r) for i in ['E0','E1'] for r in ['KASSE','KUECHE']]
    chosen=[Assignment(i,s,'KASSE') for i in ['E0','E1']]
    result,info=refine(c10_problem,chosen,1)
    assert info['geometry_preserved'] and info['no_new_role_gaps']
    assert {a.role for a in result}=={'KASSE','KUECHE'}
    assert [a.shift for a in result]==[s,s]
    assert not errors(c10_problem,result)


def test_role_timeout_retains_valid_incumbent(c10_problem):
    chosen=solve(c10_problem)['assignments']
    result,info=refine(c10_problem,chosen,0)
    assert result==chosen and info['solver_status']=='UNKNOWN'


def test_future_qualification_and_availability_never_apply_retroactively():
    e=employee(); p=profile(load_policy())
    e.details['Qualifikationen'][0]['experiment_valid_from']='2026-11-17'
    assert eligibility(e,shift(),'KASSE',p,NOW,PlanningContext())=='qualification'
    e.details['Verfügbarkeit']=[dict(wochentag='So',verfuegbar_ab='19:00',verfuegbar_bis='06:00',
                                    bis_folgetag='Ja',experiment_valid_from='2026-11-16')]
    windows=list(weekly_intervals(e,'Verfügbarkeit',START,START+timedelta(days=1)))
    assert windows and min(a for a,b in windows)>=START


def test_tampered_independent_coverage_is_detected(c10_problem):
    result=solve(c10_problem); rows=deepcopy(result['coverage']); rows[0]['assigned']+=1
    assert verify_rows(c10_problem,result['assignments'],rows)


def test_role_exchange_keeps_kitchen_loss_through_all_repair_stages(c10_problem):
    day = START + timedelta(days=2)
    duty = shift(day, hour=12, length=4)
    kitchen = Assignment('E1', duty, 'KUECHE')
    cashier = Assignment('E2', duty, 'KASSE')
    slots = [Slot('F03', duty.start + timedelta(minutes=i),
                  duty.start + timedelta(minutes=i+15), 1, 1, {'KASSE':1,'KUECHE':1})
             for i in range(0,240,15)]
    c10_problem.update(slots=slots, assignments=[kitchen,cashier])
    c10_problem['policy']['repair_seconds'] = 2
    state = prepare_replan(c10_problem,[kitchen],{'E1':[(duty.start,duty.end)]},
                           day + timedelta(hours=10))
    result = solve_replan(state)
    for metrics, stages in [(result['metrics'],result['stage_diagnostics']),
                            (result['additions_only_metrics'],result['additions_only_stage_diagnostics'])]:
        assert metrics['additional_gap_hours'] == metrics['additional_minimum_gap_hours'] == 0
        assert metrics['additional_KASSE_gap_hours'] == 0
        assert metrics['additional_KUECHE_gap_hours'] == metrics['additional_role_gap_hours'] == 4
        assert stages[0]['objective_value'] == stages[0]['retained_bound'] == 16
        assert [s['status'] for s in stages] == ['OPTIMAL']*4


def test_reserve_activation_repairs_illness_without_double_booking(c10_problem):
    wednesday=START+timedelta(days=2)
    s=shift(wednesday,hour=12,length=4)
    original=[Assignment('E0',s,'KASSE'),Assignment('E1',s,'KUECHE')]
    held=Assignment('E2',s,'KASSE')
    c10_problem.update(slots=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1})],assignments=original)
    c10_problem['context']=PlanningContext(reserve=[held])
    state=prepare_replan(c10_problem,original,{'E0':[(s.start,s.end)]},wednesday+timedelta(hours=10))
    warm=greedy_replan(state); result=solve_replan(state,warm)
    assert result['metrics']['additional_gap_hours']==0
    assert result['metrics']['activated_reserve_hours']==4 and result['metrics']['remaining_reserve_hours']==0
    assert held in result['assignments'] and original[0] in result['assignments']
    assert not audit_replan(state,result)['errors']


@pytest.fixture(scope='module')
def versioned_database(tmp_path_factory):
    directory=tmp_path_factory.mktemp('c10_snapshot'); target=directory/'c10.sqlite'
    if not EXCEL.exists(): pytest.skip('Geprüfte C10-Artefakte fehlen')
    result=import_c10(EXCEL,META,target,ROOT/'data/processed/planning.sqlite')
    assert result['employees']==173 and not result['activated']
    return target


def test_native_import_keeps_173_ids_and_legacy_history(versioned_database):
    before=load_employees(versioned_database,as_of='2026-11-15')
    after=load_employees(versioned_database,as_of='2026-11-16')
    original=load_employees(ROOT/'data/processed/planning.sqlite')
    assert len(before)==len(after)==173 and set(before)==set(after)==set(original)
    assert before==original
    assert load_employees(versioned_database)==original  # explicit legacy fallback
    assert before['M0079'].attributes['flex_obergrenze_stunden']==18
    assert after['M0079'].attributes['flex_obergrenze_stunden']==22.5
    assert after['M0018'].attributes['flex_obergrenze_stunden']==35
    for table in ['historical_entries','historical_observations','demand']:
        with sqlite3.connect(versioned_database) as db,sqlite3.connect(ROOT/'data/processed/planning.sqlite') as baseline:
            assert db.execute('select * from '+table).fetchall()==baseline.execute('select * from '+table).fetchall()


def test_reserve_and_metadata_survive_database_roundtrip(versioned_database):
    context,basis=version_context(versioned_database,START,['F01','F02','F03','F04'])
    assert sum(a.shift.minutes for a in context.reserve)==57*60 and basis['personnel_count']==173
    assert context.leave_credits
    people=load_employees(versioned_database,as_of=START.date())
    assert any(q.get('experiment_valid_from')=='2026-11-16' for q in people['M0058'].details['Qualifikationen'])
    with pytest.raises(ValueError,match='ausschließlich'): version_context(versioned_database,START+timedelta(days=7),['F03'])
    with pytest.raises(ValueError,match='Keine gültige'): version_context(versioned_database,START-timedelta(days=7),['F03'])


def test_import_refuses_overwrite_activation_and_bad_hash(tmp_path,versioned_database):
    with pytest.raises(ValueError): import_c10(EXCEL,META,ROOT/'data/processed/planning.sqlite',versioned_database)
    with pytest.raises(ValueError): import_c10(EXCEL,META,versioned_database,versioned_database)
    meta=json.loads(META.read_text(encoding='utf8')); meta['excel_sha256']='invalid'
    bad=tmp_path/'bad.json'; bad.write_text(json.dumps(meta),encoding='utf8')
    with pytest.raises(ValueError,match='Hash'): import_c10(EXCEL,bad,tmp_path/'bad.sqlite',versioned_database)


def test_streamlit_legacy_remains_available_without_implicit_activation():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    app.sidebar.radio[0].set_value('Automatische Schichtplanung').run()
    next(x for x in app.selectbox if x.label=='Planungsmodus').set_value('Erweiterte Planung / bisherige Funktionen').run()
    select=next(x for x in app.selectbox if x.label=='Planungsstrategie')
    assert select.value=='Bisherige Strategie'
    select.set_value('C10 – isolierte Vorschau').run()
    assert not app.exception and not app.error
    assert next(x for x in app.text_input if x.label=='C10-Testdatenbank').value==''


def test_c10_export_retains_reserve_and_validity(c10_problem):
    from io import BytesIO
    from openpyxl import load_workbook
    from restaurant_planning.optimization.service import export_excel
    held=Assignment('E3',shift(START+timedelta(days=2)),'KASSE')
    c10_problem['context'].reserve=[held]
    c10_problem['personnel_basis']=dict(name='C10',effective_from='2026-11-16',activated=False)
    result=solve(c10_problem)
    wb=load_workbook(BytesIO(export_excel(c10_problem,result)),read_only=True)
    assert wb['Reserve'].max_row==2 and wb['Reserve']['A2'].value=='E3'
    assert any(row[0]=='personnel_basis' and '2026-11-16' in str(row[1]) for row in wb['Hinweise'].values)
    wb.close()
