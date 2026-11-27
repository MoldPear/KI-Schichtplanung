"""Isolierte Prüffälle erzeugen keine zusätzlichen Produktions-/Rohdaten."""
from copy import deepcopy
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from io import BytesIO
import json
import pytest
from openpyxl import load_workbook
from restaurant_planning.optimization.domain import Employee,Shift,Slot,Assignment,PlanningContext,load_policy
from restaurant_planning.optimization.eligibility import eligibility,incompatible,mobility,week_cap
from restaurant_planning.optimization.solver import solve,baseline,audit
from restaurant_planning.optimization.service import export_excel,prepare

NOW=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin'))
START=datetime(2026,11,16)


def employee(identifier='E1'):
    return Employee(identifier,dict(stammfiliale_id='F03',vorname='Test',nachname=identifier,status='Aktiv',
        geburtsdatum='1990-01-01',vertrag_seit='2025-01-01',vertrag_befristet_bis=None,
        vertragsstunden_woche=40,flex_untergrenze_stunden=0,flex_obergrenze_stunden=40,
        bruttostundenlohn_eur=15,filialwechsel_grundsaetzlich='Nein',bereitschaft_nachtschicht='Ja',
        wochenendverfuegbar_grundsaetzlich='Ja',praferenz='',arbeit_auf_abruf='Nein'),
        {'Qualifikationen':[dict(qualifikation_code=role,status='Aktiv',niveau=2) for role in ['KASSE','KUECHE']],
         'Verfügbarkeit':[dict(wochentag=d,verfuegbar_ab='00:00',verfuegbar_bis='00:00',bis_folgetag='Ja') for d in ['Mo','Di','Mi','Do','Fr','Sa','So']]})


def shift(day=START,hour=8,length=4,branch='F03',breaks=()):
    start=day+timedelta(hours=hour)
    return Shift(f'{branch}|{start}|{length}|{breaks}',branch,start,start+timedelta(hours=length),breaks)


@pytest.fixture
def problem():
    policy=load_policy(); policy['solver_seconds']=3; policy['allow_partial_plan']=False
    employees={f'E{i}':employee(f'E{i}') for i in range(4)}
    slots=[]; assignments=[]
    for d in range(5):
        s=shift(START+timedelta(days=d))
        slots.append(Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1}))
        assignments.extend(Assignment(e.id,s,r) for e in employees.values() for r in ['KASSE','KUECHE'])
    return dict(slots=slots,assignments=assignments,employees=employees,policy=policy,context=PlanningContext(),
                start=START,end=START+timedelta(days=7),now=NOW,rejected={})


def test_weekly_solver_and_baseline_feasible(problem):
    for planner in (solve,baseline):
        result=planner(problem)
        assert result['status'] in ('OPTIMAL','FEASIBLE','BASELINE_FEASIBLE')
        assert result['metrics']['coverage_ratio']==1 and result['metrics']['rule_violations']==0
        assert len(result['assignments'])==10
        assert not audit(problem,result['assignments'])
        assert result['metrics']['wage_cost_eur']==600


@pytest.mark.parametrize('change,expected',[
    ({'status':'Inaktiv'},'inactive'),({'vertrag_seit':'2026-12-01'},'contract_start'),
    ({'vertrag_befristet_bis':'2026-11-15'},'contract_end'),
    ({'bereitschaft_nachtschicht':'Nein'},'night_consent')])
def test_employee_flags(change,expected):
    e=employee(); e.attributes.update(change)
    s=shift(hour=0 if expected=='night_consent' else 8)
    assert eligibility(e,s,'KASSE',load_policy(),NOW,PlanningContext())==expected


def test_qualification_must_be_independent():
    e=employee(); e.details['Qualifikationen'][0]['niveau']=1
    assert eligibility(e,shift(),'KASSE',load_policy(),NOW,PlanningContext())=='qualification'


def test_approved_absence_and_pending_request():
    e=employee(); e.details['Abwesenheiten']=[dict(von='2026-11-16',bis='2026-11-16',status='Genehmigt')]
    assert eligibility(e,shift(),'KASSE',load_policy(),NOW,PlanningContext())=='approved_absence'
    e.details['Abwesenheiten'][0]['status']='Beantragt'
    assert eligibility(e,shift(),'KASSE',load_policy(),NOW,PlanningContext()) is None


def test_overnight_checks_following_absence_day():
    e=employee(); e.details['Abwesenheiten']=[dict(von='2026-11-17',bis='2026-11-17',status='Genehmigt')]
    # Two source weekly windows do not silently form one overnight availability.
    e.details['Verfügbarkeit']=[dict(wochentag='Mo',verfuegbar_ab='19:00',verfuegbar_bis='02:00',bis_folgetag='Ja')]
    assert eligibility(e,shift(hour=22),'KASSE',load_policy(),NOW,PlanningContext())=='approved_absence'


def test_availability_and_school_day():
    e=employee(); e.details['Verfügbarkeit']=[]
    assert eligibility(e,shift(),'KASSE',load_policy(),NOW,PlanningContext())=='availability'
    e=employee(); e.details['Schulzeiten']=[dict(wochentag='Mo',unterricht_von='08:00',unterricht_bis='13:00')]
    assert eligibility(e,shift(hour=16),'KASSE',load_policy(),NOW,PlanningContext())=='school_day'


def test_mobility_requires_confirmations():
    e=employee(); p=load_policy()
    e.attributes['filialwechsel_grundsaetzlich']='Ja'
    e.details['Standortwechsel']=[dict(ziel_filiale_id='F02',theoretisch_einsetzbar='Ja',angenommene_zusatzwegzeit_minuten=1)]
    assert not mobility(e,'F02',p)
    p['confirmed_mobility']['E1|F03|F02']=dict(confirmed_by='test-only',available_confirmed=True,minutes=20)
    assert mobility(e,'F02',p)
    assert eligibility(e,shift(branch='F02'),'KASSE',p,NOW,PlanningContext()) is None
    del p['confirmed_mobility']['E1|F03|F02']['confirmed_by']
    assert not mobility(e,'F02',p)


def test_overlap_rest_and_conservative_24h_start_gap():
    e=employee(); p=load_policy()
    a=Assignment(e.id,shift(hour=16,length=6),'KASSE')
    b=Assignment(e.id,shift(START+timedelta(days=1),hour=6),'KASSE')
    assert incompatible(a,b,e,p)
    c=Assignment(e.id,shift(START+timedelta(days=1),hour=16),'KASSE')
    assert not incompatible(a,c,e,p)
    p['confirmed_mobility']['E1|F03|F02']=dict(confirmed_by='test-only',available_confirmed=True,minutes=1200)
    c=Assignment(e.id,shift(START+timedelta(days=1),hour=16,branch='F02'),'KASSE')
    assert incompatible(a,c,e,p)


def test_breaks_and_daily_maximum():
    e=employee(); p=load_policy()
    assert eligibility(e,shift(length=8),'KASSE',p,NOW,PlanningContext())=='break_duration'
    pause=((START+timedelta(hours=12),START+timedelta(hours=12,minutes=30)),)
    assert eligibility(e,shift(length=8.5,breaks=pause),'KASSE',p,NOW,PlanningContext()) is None
    assert eligibility(e,shift(length=9,breaks=pause),'KASSE',p,NOW,PlanningContext())=='daily_limit'


def test_break_not_counted_as_coverage():
    pause=((START+timedelta(hours=12),START+timedelta(hours=12,minutes=30)),)
    s=shift(length=8.5,breaks=pause)
    assert s.minutes==480
    assert not s.covers(Slot('F03',pause[0][0],pause[0][1],1,1,{}))


def test_invalid_break_order_rejected():
    with pytest.raises(ValueError): shift(breaks=((START+timedelta(hours=7),START+timedelta(hours=9)),))


def test_dst_ambiguous_endpoint_rejected():
    with pytest.raises(ValueError,match='Zeitumstellung'):
        Shift('dst','F03',datetime(2026,10,24,22),datetime(2026,10,25,2))


def test_dst_real_duration_not_wall_clock():
    s=Shift('dst','F03',datetime(2026,10,24,22),datetime(2026,10,25,6))
    assert s.minutes==540
    s=Shift('spring','F03',datetime(2026,3,28,22),datetime(2026,3,29,6))
    assert s.minutes==420


def test_youth_default_exclusion_and_verified_restricted_path():
    e=employee(); e.attributes['geburtsdatum']='2009-01-01'; p=load_policy()
    assert eligibility(e,shift(),'KASSE',p,NOW,PlanningContext())=='youth_unconfirmed'
    p['include_minors']=True; p['confirmed_youth_eligibility']=[e.id]
    assert eligibility(e,shift(),'KASSE',p,NOW,PlanningContext()) is None
    assert eligibility(e,shift(hour=18),'KASSE',p,NOW,PlanningContext())=='minor_hours'
    assert eligibility(e,shift(length=6),'KASSE',p,NOW,PlanningContext())=='break_duration'
    assert eligibility(e,shift(START+timedelta(days=5)),'KASSE',p,NOW,PlanningContext())=='minor_weekend_holiday'


def test_on_call_notice_reference_and_min_duration():
    e=employee(); e.attributes['arbeit_auf_abruf']='Ja'
    e.details['Abrufvereinbarungen']=[dict(gueltig_ab='2026-11-01',gesetzliche_ankundigungsfrist_tage=4,
        vereinbarte_mindest_einsatzdauer_stunden=3,max_abrufstunden_woche=20)]
    e.details['Abruf-Referenzfenster']=[dict(wochentag='Mo',referenzzeit_von='08:00',referenzzeit_bis='18:00',bis_folgetag='Nein')]
    assert eligibility(e,shift(),'KASSE',load_policy(),NOW,PlanningContext()) is None
    assert eligibility(e,shift(),'KASSE',load_policy(),NOW+timedelta(days=2),PlanningContext())=='on_call_notice'
    assert eligibility(e,shift(length=2),'KASSE',load_policy(),NOW,PlanningContext())=='on_call_min_duration'
    assert eligibility(e,shift(hour=7),'KASSE',load_policy(),NOW,PlanningContext())=='on_call_reference'
    assert week_cap(e,load_policy(),START.date())==1200


def test_no_past_plan_or_horizon_extension():
    with pytest.raises(ValueError,match='heutigen'): prepare('2026-11-09',['F03'],now=NOW)
    with pytest.raises(ValueError,match='horizont'): prepare('2026-11-30',['F03'],now=NOW)


def test_cp_weekly_cap_conflict(problem):
    for e in problem['employees'].values(): e.attributes['flex_obergrenze_stunden']=4
    result=solve(problem)
    assert result['status']=='INFEASIBLE' and not result['assignments']


def test_role_exclusivity_no_double_count(problem):
    problem['assignments']=[a for a in problem['assignments'] if a.employee=='E0']
    problem['slots']=[Slot(s.branch,s.start,s.end,1,2,s.roles) for s in problem['slots']]
    assert solve(problem)['status']=='INFEASIBLE'


def test_scenario_unavailability_and_change_architecture(problem):
    first=solve(problem)
    problem['context'].previous_keys={a.key for a in first['assignments']}
    second=solve(problem)
    assert {a.key for a in second['assignments']}==problem['context'].previous_keys
    e=employee(); context=PlanningContext(unavailable={'E1':[(START,START+timedelta(days=1))]})
    assert eligibility(e,shift(),'KASSE',load_policy(),NOW,context)=='scenario_unavailable'


def test_strict_contract_minimum_is_hard(problem):
    problem['policy']['enforce_contract_minimum']=True
    problem['employees']['E0'].attributes['flex_untergrenze_stunden']=40
    assert solve(problem)['status']=='INFEASIBLE'


def test_sunday_replacement_rest_audit(problem):
    # Every day with one shift leaves no 35h replacement interval.
    assignments=[Assignment('E0',shift(START+timedelta(days=d)),'KASSE') for d in range(7)]
    errors=audit(problem,assignments,check_coverage=False)
    assert any('sunday_replacement' in e for e in errors)
    assert any('max_workdays' in e for e in errors)


def test_missing_coverage_produces_conflict_not_invalid_plan(problem):
    problem['assignments']=[]
    result=solve(problem)
    assert result['status']=='INFEASIBLE' and result['conflicts']
    assert result['metrics']['rule_violations'] is None and not result['assignments']


def test_excel_export_roundtrip(problem):
    result=solve(problem)
    workbook=load_workbook(BytesIO(export_excel(problem,result)),read_only=True,data_only=False)
    assert workbook.sheetnames==['Wochenübersicht','Dienstplan','Besetzung','Stunden','Konflikte','Hinweise']
    assert workbook['Dienstplan'].max_row==11
    assert workbook['Wochenübersicht']['A1'].value.startswith('VOLLSTÄNDIGES SZENARIO')
    assert all(c.data_type!='f' for s in workbook for row in s for c in row)
    workbook.close()


def test_real_data_f01_unstaffable_overnight():
    policy=load_policy(); policy['allow_partial_plan']=False
    p=prepare('2026-11-16',['F01'],policy=policy,now=NOW)
    result=solve(p)
    assert result['status']=='INFEASIBLE'
    assert any(r['rule']=='minimum_staff' and 'T02:' in r['start'] and r['available']==0 for r in result['conflicts'])


def test_planning_ui_and_infeasible_export():
    from streamlit.testing.v1 import AppTest
    from restaurant_planning.pipeline import ROOT
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=240).run()
    app.sidebar.radio[0].set_value('Automatische Schichtplanung').run()
    next(x for x in app.selectbox if x.label=='Planungsmodus').set_value('Erweiterte Planung / bisherige Funktionen').run()
    next(x for x in app.checkbox if x.label=='Testwoche mit simuliertem Planungszeitpunkt wiederholen').check().run()
    assert not app.exception and not app.error
    next(x for x in app.selectbox if x.label=='Planungsrestaurant').set_value('F03')
    next(x for x in app.selectbox if x.label=='Bedarfsmethode').set_value('random_forest')
    app.date_input[0].set_value(START.date())
    app.button[0].click().run()
    assert not app.exception
    assert app.error  # Kein falscher fertiger Plan bei echten Datenkonflikten.
    assert any('NICHT FREIGABEFÄHIG' in e.value for e in app.error)
    _,problem,result,_=app.session_state['planning_result']
    assert {s.branch for s in problem['slots']}=={'F03'}
    assert problem['forecast_method']=='random_forest'
    assert result['status']=='PARTIAL_NOT_RELEASABLE' and result['assignments']
    assert app.get('download_button'), [e.value for e in app.error]


def test_optional_demand_shortfall_does_not_break_hard_minima(problem):
    problem['assignments']=[a for a in problem['assignments'] if a.employee in ['E0','E1']]
    problem['slots']=[Slot(s.branch,s.start,s.end,2,3,s.roles) for s in problem['slots']]
    for planner in (solve,baseline):
        result=planner(problem)
        assert result['status'] in ('OPTIMAL','FEASIBLE','BASELINE_FEASIBLE')
        assert result['metrics']['coverage_ratio']==pytest.approx(2/3)
        assert result['metrics']['rule_violations']==0


def test_all_four_restaurants_feasible_fixture(problem):
    assignments=[]; employees={}; slots=[]
    for branch in ['F01','F02','F03','F04']:
        s=shift(branch=branch)
        slots.append(Slot(branch,s.start,s.end,2,2,{'KASSE':1,'KUECHE':1}))
        for i in range(2):
            e=employee(f'{branch}E{i}'); e.attributes['stammfiliale_id']=branch; employees[e.id]=e
            assignments.extend(Assignment(e.id,s,r) for r in ['KASSE','KUECHE'])
    problem.update(assignments=assignments,employees=employees,slots=slots)
    for planner in (solve,baseline):
        result=planner(problem)
        assert result['status'] in ('OPTIMAL','FEASIBLE','BASELINE_FEASIBLE')
        assert len(result['assignments'])==8 and result['metrics']['coverage_ratio']==1
        assert result['metrics']['rule_violations']==0


def test_sunday_replacement_is_cp_constraint(problem):
    problem['policy']['adult_max_workdays']=7
    employees={k:e for k,e in problem['employees'].items() if k in ['E0','E1']}
    shifts=[shift(START+timedelta(days=d)) for d in range(7)]
    problem.update(employees=employees,
        slots=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1}) for s in shifts],
        assignments=[Assignment(e.id,s,r) for e in employees.values() for s in shifts for r in ['KASSE','KUECHE']])
    assert solve(problem)['status']=='INFEASIBLE'
