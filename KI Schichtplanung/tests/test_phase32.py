from ui_navigation import visit
"""Phase 3.2: neue Funktion und adversariale Nachprüfung, keine Produktionsdaten."""
from copy import deepcopy
from datetime import timedelta
from io import BytesIO
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook
from test_optimization import employee,shift,problem,START,NOW
from restaurant_planning.pipeline import ROOT
from restaurant_planning.capacity import CapacityAssumptions,staff_required
from restaurant_planning.optimization.domain import Assignment,Slot,PlanningContext,load_policy
from restaurant_planning.optimization.problem import build_problem
from restaurant_planning.optimization.partial import validate_assignments,finish
from restaurant_planning.optimization.solver import solve,baseline
from restaurant_planning.optimization.service import apply_test_scenario,week_rows,export_excel


@pytest.mark.parametrize('orders,hours,expected',[(0,0,0),(0,1,2),(48,4,2),(48.01,4,3),(48,2,4),(48,1,8)])
def test_new_capacity_default_opening_and_ceiling(orders,hours,expected):
    assert CapacityAssumptions().orders_per_employee_hour==6
    assert load_policy()['orders_per_employee_hour']==6
    assert staff_required(orders,hours,CapacityAssumptions())==expected


def test_alternative_capacities_are_monotone():
    assert [staff_required(100,4,CapacityAssumptions(r,2)) for r in [5,6,7,8]]==[5,5,4,4]


def test_complete_and_partial_both_independently_checked(problem):
    problem['policy']['allow_partial_plan']=True
    for planner in (solve,baseline):
        result=planner(problem)
        assert result['status']=='COMPLETE' and result['complete']
        assert result['metrics']['employees_scheduled']<=4
        assert not validate_assignments(problem,result['assignments'])
    problem.pop('_partial_baseline',None)
    problem['assignments']=[a for a in problem['assignments'] if a.employee=='E0']
    for planner in (solve,baseline):
        result=planner(problem)
        assert result['status']=='PARTIAL_NOT_RELEASABLE' and not result['complete']
        assert result['assignments'] and result['metrics']['coverage_ratio']==.5
        assert result['metrics']['uncovered_staff_hours']==20
        assert result['metrics']['unmet_role_staff_quarters']>0
        assert result['metrics']['personnel_rule_violations']==0
        assert not result['legally_released']


def test_no_availability_gives_explicit_empty_partial_plan(problem):
    problem['policy']['allow_partial_plan']=True
    problem['assignments']=[]
    for planner in (solve,baseline):
        result=planner(problem)
        assert result['status']=='PARTIAL_NOT_RELEASABLE'
        assert result['metrics']['coverage_ratio']==0
        assert result['metrics']['employees_scheduled']==0
        assert result['conflicts'] and not result['legally_released']


def test_strict_contract_cannot_be_relaxed_in_partial_mode(problem):
    problem['policy'].update(allow_partial_plan=True,enforce_contract_minimum=True)
    problem['employees']['E0'].attributes['flex_untergrenze_stunden']=40
    result=solve(problem)
    assert result['status']=='NO_PLAN_HARD_CONSTRAINT_CONFLICT' and not result['assignments']


@pytest.mark.parametrize('fault',['duplicate','unqualified','absence','overlap','weekly','unknown'])
def test_independent_audit_rejects_tampered_plans(problem,fault):
    a=problem['assignments'][0]; chosen=[a]
    if fault=='duplicate': chosen.append(a)
    if fault=='unqualified': problem['employees'][a.employee].details['Qualifikationen']=[]
    if fault=='absence': problem['employees'][a.employee].details['Abwesenheiten']=[dict(von='2026-11-16',bis='2026-11-16',status='Genehmigt')]
    if fault=='overlap': chosen.append(Assignment(a.employee,shift(hour=9),'KASSE'))
    if fault=='weekly': problem['employees'][a.employee].attributes['flex_obergrenze_stunden']=1
    if fault=='unknown': chosen=[Assignment(a.employee,shift(hour=6),'KASSE')]
    assert validate_assignments(problem,chosen)
    with pytest.raises(RuntimeError,match='Personalprüfung'): finish(problem,chosen,'tampered',0)


def test_support_qualification_does_not_create_a_mandatory_post():
    e=employee(); e.details['Qualifikationen']=[dict(qualifikation_code='LOBBY',status='Aktiv',niveau=2)]
    demand=pd.DataFrame([dict(branch_id='F03',timestamp=pd.Timestamp(START+timedelta(hours=8)),required_staff=3)])
    p=build_problem(demand,{'F03':(8*60,16*60)},{e.id:e},load_policy(),START,START+timedelta(days=7),NOW)
    assert p['assignments'] and {a.role for a in p['assignments']}=={'LOBBY'}
    assert all(s.roles=={'KASSE':1,'KUECHE':1} for s in p['slots'])
    assert solve(p)['status']=='PARTIAL_NOT_RELEASABLE'
    e.details['Qualifikationen'][0]['niveau']=1
    p=build_problem(demand,{'F03':(8*60,16*60)},{e.id:e},load_policy(),START,START+timedelta(days=7),NOW)
    assert not p['assignments']


def test_flexible_seven_hour_shift_fits_confirmed_window_with_break():
    e=employee(); e.details['Verfügbarkeit']=[dict(wochentag='Mo',verfuegbar_ab='08:00',verfuegbar_bis='15:30',bis_folgetag='Nein')]
    demand=pd.DataFrame([dict(branch_id='F03',timestamp=pd.Timestamp(START+timedelta(hours=8)),required_staff=3)])
    p=build_problem(demand,{'F03':(8*60,16*60)},{e.id:e},load_policy(),START,START+timedelta(days=7),NOW)
    seven=[a for a in p['assignments'] if a.shift.minutes==420]
    assert seven and all(sum((y-x).total_seconds()/60 for x,y in a.shift.breaks)>=30 for a in seven)
    assert all(a.shift.end<=START+timedelta(hours=15,minutes=30) for a in p['assignments'])


def test_unconfirmed_test_scenario_does_not_mutate_source_policy():
    policy=load_policy(); original=deepcopy(policy); schedule={'F01':(0,0)}
    p,s=apply_test_scenario(policy,schedule,{'opening_hours':{'F01':[360,120]},'role_requirements':{'KASSE':0,'KUECHE':1}})
    assert policy==original and schedule=={'F01':(0,0)}
    assert s['F01']==(360,120) and p['profile']=='UNCONFIRMED_TEST_SCENARIO'
    assert p['role_requirements']['KASSE']==0
    for key in ['adult_rest_minutes','adult_daily_minutes','confirmed_mobility','minimum_start_gap_minutes']:
        assert p[key]==policy[key]


@pytest.mark.parametrize('scenario',[{'adult_rest_minutes':0},{'opening_hours':{'F05':[0,0]}},{'opening_hours':{'F01':[0,1440]}},{'role_requirements':{'NEW':1}},{'role_requirements':{'KASSE':-1,'KUECHE':1}},[],{'opening_hours':[]},{'role_requirements':['KASSE','KUECHE']},{'role_requirements':{'KASSE':True,'KUECHE':1}}])
def test_bad_test_scenarios_rejected(scenario):
    with pytest.raises(ValueError): apply_test_scenario(load_policy(),{'F01':(0,0)},scenario)


def test_classic_week_and_excel_include_all_people_and_overnight(problem):
    a=Assignment('E0',shift(hour=22),'KASSE')
    result=dict(assignments=[a],coverage=[],employee_hours=[],conflicts=[],status='PARTIAL_NOT_RELEASABLE',release_blockers=[])
    rows=week_rows(problem,result)
    assert len(rows)==4 and '(+1)' in rows[0]['Mo 16.11.'] and rows[0]['Netto-Stunden']==4
    book=load_workbook(BytesIO(export_excel(problem,result)),read_only=False)
    assert book['Wochenübersicht'].max_row==7 and book['Wochenübersicht'].max_column==11
    assert 'NICHT FREIGABEFÄHIG' in book['Wochenübersicht']['A1'].value
    assert book['Wochenübersicht'].freeze_panes=='D4'
    book.close()


def test_immutable_sources_and_saved_models():
    manifest=json.loads((ROOT/'reports/phase3_2/immutable_inputs.json').read_text())
    assert len(manifest)==7
    for path,digest in manifest.items(): assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==digest


def test_availability_precheck_matches_unoptimized_candidate_filter():
    from restaurant_planning.optimization.eligibility import eligibility
    wide=employee(); limited=employee()
    limited.details['Verfügbarkeit']=[dict(wochentag='Mo',verfuegbar_ab=a,verfuegbar_bis=b,bis_folgetag='Nein') for a,b in [('08:00','12:00'),('12:00','16:00')]]
    policy=load_policy(); schedule={'F03':(8*60,16*60)}
    data=pd.DataFrame([dict(branch_id='F03',timestamp=pd.Timestamp(START+timedelta(hours=8)),required_staff=3)])
    full=build_problem(data,schedule,{wide.id:wide},policy,START,START+timedelta(days=7),NOW)
    expected={a.key for a in full['assignments'] if eligibility(limited,a.shift,a.role,policy,NOW,PlanningContext()) is None}
    actual=build_problem(data,schedule,{limited.id:limited},policy,START,START+timedelta(days=7),NOW)
    assert expected=={a.key for a in actual['assignments']} and expected


def test_actual_saved_week_is_consistent_and_never_claims_release(future_week,reference_staffing):
    from restaurant_planning.optimization.problem import load_employees
    from restaurant_planning.optimization.reporting32 import read_assignments
    people=load_employees(ROOT/'data/processed/planning.sqlite')
    assert len(people)==173
    for method in ['cp_sat','greedy']:
        r=json.loads((ROOT/f'reports/phase3_2/{method}/result.json').read_text(encoding='utf-8'))
        assert r['status']=='PARTIAL_NOT_RELEASABLE' and not r['legally_released']
        assert r['policy']==load_policy()
        meta=json.loads((ROOT/'reports/phase2/metadata.json').read_text(encoding='utf-8'))
        assert r['data_fingerprint']==meta['data_fingerprint']
        assert r['period_start']=='2026-11-16T00:00:00' and r['period_end']=='2026-11-23T00:00:00'
        expected=reference_staffing(future_week,r['policy']['orders_per_employee_hour'],r['policy']['minimum_staff'])
        # The old 3149h is not a rule. Independently check current demand at
        # every 15-minute slot, including partial opening and closed windows.
        coverage=pd.DataFrame(r['coverage'])
        assert not coverage.duplicated(['branch_id','start']).any()
        coverage['window']=pd.to_datetime(coverage.start).dt.floor('4h')
        joined=coverage.merge(expected[['branch_id','timestamp','expected_staff']],
            left_on=['branch_id','window'],right_on=['branch_id','timestamp'],how='left',validate='many_to_one')
        assert joined.expected_staff.notna().all()
        np.testing.assert_array_equal(joined.required,joined.expected_staff)
        duration=(pd.to_datetime(coverage.end)-pd.to_datetime(coverage.start)).dt.total_seconds()/3600
        np.testing.assert_array_equal(duration,coverage.slot_hours)
        actual_open=coverage.groupby(['branch_id','window']).slot_hours.sum()
        expected=expected.set_index(['branch_id','timestamp']).sort_index()
        np.testing.assert_array_equal(actual_open.reindex(expected.index,fill_value=0),expected.open_hours)
        assert r['metrics']['required_staff_hours']==expected.expected_staff_hours.sum()
        assert (coverage.required*coverage.slot_hours).sum()==expected.expected_staff_hours.sum()
        assignments=read_assignments(r)
        used={a.employee for a in assignments}
        assert len(used)==r['metrics']['employees_scheduled']<=173
        assert set(used)<=set(people)
        assert sum(a.shift.minutes for a in assignments)/60==r['metrics']['staff_hours']
        for identifier in used:
            duties=sorted([a for a in assignments if a.employee==identifier],key=lambda a:a.shift.start_utc)
            assert not people[identifier].minor(START.date())
            assert all(a.shift.branch==people[identifier].home for a in duties)
            assert sum(a.shift.minutes for a in duties)<=float(people[identifier].attributes['flex_obergrenze_stunden'])*60
            for a,b in zip(duties,duties[1:]):
                assert b.shift.start_utc-a.shift.end_utc>=660
                assert b.shift.start_utc-a.shift.start_utc>=1440
            for a in duties:
                assert any(q['qualifikation_code']==a.role and q['status']=='Aktiv' and q['niveau']>=2 for q in people[identifier].details['Qualifikationen'])
                assert a.shift.start>=START and a.shift.end<=START+timedelta(days=7)
        coverage=pd.DataFrame(r['coverage'])
        assert coverage.shortage.sum()*.25==r['metrics']['uncovered_staff_hours']
        assert r['metrics']['personnel_rule_violations']==0


def test_unknown_employee_is_reported_as_audit_error(problem):
    assert validate_assignments(problem,[Assignment('NOT_IN_DB',shift(),'KASSE')])==['NOT_IN_DB: unknown_employee']


def test_cp_neighborhood_keeps_personal_rules_and_coverage_priority(problem):
    from restaurant_planning.optimization.partial import refine_neighborhoods
    problem['policy'].update(allow_partial_plan=True,neighborhood_seconds=1)
    problem['assignments']=[a for a in problem['assignments'] if a.employee=='E0']
    initial=baseline(problem)
    repaired,stats=refine_neighborhoods(problem,initial['assignments'],min_candidates=0)
    result=finish(problem,repaired,'cp_neighborhood',0)
    assert stats and result['metrics']['covered_staff_hours']>=initial['metrics']['covered_staff_hours']
    assert not validate_assignments(problem,repaired) and not result['complete']


def test_ui_default_scenarios():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    assert not app.exception and not app.error
    pages=app.sidebar.radio[0].options
    assert len(pages)==5 and pages[:4]==['Dashboard','Daten & Personal','Nachfrageprognose','Schichtplanung']
    scenario=next(x for x in app.selectbox if x.label=='Planungsszenario')
    assert len(scenario.options)==3 and '173' in scenario.options[0] and '173' in scenario.options[1] and '199' in scenario.options[2]
    visit(app,'Schichtplanung')
    assert not app.exception and not app.error
    assert next(x for x in app.button if x.label=='Einstellungen')
    assert not any(x.label.startswith('Separates') for x in app.checkbox)
