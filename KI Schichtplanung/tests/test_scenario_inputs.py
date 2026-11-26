"""Input and forecast contracts independent of optimizer success."""
import json
from datetime import date
import pandas as pd
import pytest
from restaurant_planning.optimization.scenarios import forecast_week, DEMO


def test_demo_input_has_exact_documented_staff_and_no_solved_roster():
    doc=json.loads(DEMO.read_text(encoding='utf8'))
    assert len(doc['people'])==199
    assert sum(k.startswith('SYN_') for k in doc['people'])==26
    assert not {'assignments','plan','coverage','slots'} & set(doc)
    assert set(doc['credit_minutes']) <= set(doc['people'])
    assert len(doc['locked'])==4
    assert sum((pd.Timestamp(r['end'])-pd.Timestamp(r['start'])).total_seconds()/3600-
               sum((pd.Timestamp(b)-pd.Timestamp(a)).total_seconds()/3600 for a,b in r['breaks'])
               for r in doc['reserve'])==57


@pytest.mark.parametrize('week,extrapolation',[(date(2026,11,23),False),(date(2027,1,4),True)])
def test_free_week_forecast_has_full_grid_and_honest_provenance(week,extrapolation):
    frame,schedule,_=forecast_week(week)
    assert len(frame)==168
    assert not frame[['branch_id','timestamp']].duplicated().any()
    assert set(frame.branch_id)==set(schedule)
    assert frame.timestamp.min()==pd.Timestamp(week)
    assert frame.timestamp.max()==pd.Timestamp(week)+pd.Timedelta(days=6,hours=20)
    assert frame.simulation_extrapolation.eq(extrapolation).all()
    assert frame.predicted_orders.ge(0).all()
    assert frame.loc[frame.open_hours==0,'predicted_orders'].eq(0).all()


def test_computed_quarter_shifts_remain_valid_for_downstream_use(monkeypatch):
    from test_c10_contract_start import scenario
    from restaurant_planning.optimization import scenarios
    from restaurant_planning.optimization.partial import validate_assignments
    p=scenario()
    p['employees'].pop('E2')
    p['assignments']=[a for a in p['assignments'] if a.employee!='E2']
    for employee in p['employees'].values():
        employee.attributes.update(vertragsstunden_woche=3.25,flex_untergrenze_stunden=3.25,flex_obergrenze_stunden=3.25)
    monkeypatch.setattr(scenarios,'prepare_scenario',lambda *args,**kwargs:p)
    problem,result,_=scenarios.compute_scenario(None,'original173',rebuild_seconds=0,cp_seconds=2)
    assert result['complete']
    assert all(a.shift.minutes==195 for a in result['assignments'])
    assert not validate_assignments(problem,result['assignments'])


def test_week_view_displays_incoming_duty_in_monday_cell():
    from test_optimization import employee, START, shift
    from restaurant_planning.optimization.domain import Assignment
    from restaurant_planning.optimization.service import week_rows
    from datetime import timedelta
    # The opening coverage is real even though the fixed duty started on Sunday.
    e=employee()
    duty=Assignment(e.id,shift(START-timedelta(days=1),hour=23,length=3),'KASSE')
    rows=week_rows(dict(start=START,employees={e.id:e}),dict(assignments=[duty]))
    assert 'eingehender Randdienst' in rows[0]['Mo 16.11.']
    assert '23:00' in rows[0]['Mo 16.11.'] and '02:00' in rows[0]['Mo 16.11.']
    assert rows[0]['Netto-Stunden']==3


def test_scenario_costs_and_hours_exclude_previous_sunday():
    from test_optimization import employee,START,shift
    from datetime import timedelta
    from restaurant_planning.optimization.domain import Assignment
    from restaurant_planning.optimization.scenarios import week_metrics
    from restaurant_planning.optimization.service import week_rows
    e=employee();duty=Assignment(e.id,shift(START-timedelta(days=1),hour=23,length=3),'KASSE')
    p=dict(start=START,end=START+timedelta(days=7),employees={e.id:e},scenario_id='demo199')
    result=dict(assignments=[duty],metrics=dict(covered_staff_hours=2),
                employee_hours=[dict(employee_id=e.id,contract_hours=40)])
    week_metrics(p,result)
    assert result['metrics']['staff_hours']==2
    assert result['metrics']['wage_cost_eur']==30
    assert result['employee_hours'][0]['planned_hours']==2
    assert week_rows(p,result)[0]['Netto-Stunden']==2


@pytest.mark.parametrize('wages',[(10.02,10.02,10.02),(10.01,10.02,10.03)])
def test_base_and_repair_costs_round_integer_total_once(wages):
    from decimal import Decimal
    from datetime import timedelta
    from test_optimization import employee,START,shift
    from restaurant_planning.optimization.domain import Assignment,load_policy
    from restaurant_planning.optimization.scenarios import week_metrics
    from restaurant_planning.optimization.replan_audit import comparison
    people={str(i):employee(str(i)) for i in range(3)}
    for e,wage in zip(people.values(),wages):e.attributes['bruttostundenlohn_eur']=wage
    duties=[Assignment(k,shift(length=3.25),'KASSE') for k in people]
    p=dict(start=START,end=START+timedelta(days=7),employees=people,slots=[],policy=load_policy())
    expected=float((sum(Decimal(str(w)) for w in wages)*Decimal('3.25')).quantize(Decimal('.01')))
    for chosen in (duties,list(reversed(duties))):
        result=dict(assignments=chosen,metrics=dict(covered_staff_hours=0),
                    employee_hours=[dict(employee_id=k,contract_hours=40) for k in people])
        week_metrics(p,result)
        state=dict(problem=p,original=duties,boundary=[],absences={},affected_keys=set())
        _,metrics=comparison(state,chosen)
        assert result['metrics']['wage_cost_eur']==metrics['original_wage_cost_eur']==metrics['wage_cost_eur']==expected
        assert metrics['cost_delta_eur']==0


def test_original_scenario_uses_only_original_personnel_even_without_demo_files(monkeypatch,tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from restaurant_planning.optimization import scenarios
    from restaurant_planning.optimization.problem import load_employees
    from restaurant_planning.pipeline import ROOT
    monkeypatch.setattr(scenarios,'DEMO',tmp_path/'absent.json')
    monkeypatch.setattr(scenarios,'DATABASE',tmp_path/'absent.sqlite')
    # Only skip candidate enumeration here; input loading and RF remain real.
    monkeypatch.setattr(scenarios,'build_problem',lambda demand,schedule,employees,policy,start,end,now,context:
                        dict(assignments=[],employees=employees,context=context))
    p=scenarios.prepare_scenario(date(2026,11,23),'original173',now=datetime(2026,11,18,12,tzinfo=ZoneInfo('Europe/Berlin')))
    assert p['employees']==load_employees(ROOT/'data/processed/planning.sqlite')
    assert len(p['employees'])==173
    assert not p['context'].reserve and not p['context'].leave_credits
    assert scenarios.scenario_revision('original173')==()


def test_whole_branch_recovery_can_add_duties_without_weakening_contracts():
    from test_c10_contract_start import scenario
    from test_optimization import START, shift
    from datetime import timedelta
    from restaurant_planning.optimization.domain import Assignment,Slot
    from restaurant_planning.optimization.scenario_completion import complete_branches
    from restaurant_planning.optimization.c10_audit import coverage,errors
    p=scenario()
    p['employees'].pop('E2')
    for e in p['employees'].values(): e.attributes['flex_obergrenze_stunden']=6
    early=shift(length=3)
    later=shift(START+timedelta(days=1),length=3)
    p['slots']=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1}) for s in (early,later)]
    p['assignments']=[Assignment(k,s,r) for k in p['employees'] for s in (early,later) for r in ('KASSE','KUECHE')]
    chosen=[Assignment('E0',early,'KASSE'),Assignment('E1',early,'KUECHE')]
    result,stats=complete_branches(p,chosen,seconds=3,limits=(256,))
    assert stats[0]['accepted'] and len(result)==4
    assert not errors(p,result,check_contract=True)
    assert all(not(r['shortage'] or r['role_shortage']) for r in coverage(p,result))


def test_exact_quarter_hour_availability_is_usable_in_recovery():
    from test_c10_contract_start import scenario
    from test_optimization import START
    from datetime import timedelta
    from restaurant_planning.optimization.domain import Slot
    from restaurant_planning.optimization.scenario_completion import complete_branches
    from restaurant_planning.optimization.c10_audit import errors
    p=scenario();p['employees'].pop('E2')
    for e in p['employees'].values():
        e.details['Verfügbarkeit']=[dict(wochentag='Mo',verfuegbar_ab='08:15',verfuegbar_bis='11:15',bis_folgetag='Nein')]
    begin=START+timedelta(hours=8,minutes=15)
    p.update(assignments=[],slots=[Slot('F03',begin,begin+timedelta(hours=3),2,2,{'KASSE':1,'KUECHE':1})])
    chosen,stats=complete_branches(p,[],seconds=3,limits=(256,))
    assert stats[0]['accepted'] and stats[0]['availability_edge_candidates']>0
    assert len(chosen)==2 and all(a.shift.start==begin for a in chosen)
    assert not errors(p,chosen,check_contract=True)


def test_fresh_employee_patterns_add_missing_work_without_changing_employment():
    from test_c10_contract_start import scenario
    from test_optimization import START,shift
    from datetime import timedelta
    from restaurant_planning.optimization.domain import Assignment,Slot
    from restaurant_planning.optimization.scenario_patterns import complete_by_patterns
    from restaurant_planning.optimization.c10_audit import errors,coverage
    p=scenario();p['employees'].pop('E2')
    for e in p['employees'].values():e.attributes['flex_obergrenze_stunden']=6
    early=shift(length=3);later=shift(START+timedelta(days=1),length=3)
    p['slots']=[Slot('F03',s.start,s.end,2,2,{'KASSE':1,'KUECHE':1}) for s in (early,later)]
    p['assignments']=[Assignment(k,s,r) for k in p['employees'] for s in (early,later) for r in ('KASSE','KUECHE')]
    warm=[Assignment('E0',early,'KASSE'),Assignment('E1',early,'KUECHE')]
    chosen,stats=complete_by_patterns(p,warm,cycles=2,price_seconds=.2,master_seconds=2)
    assert len(chosen)==4 and stats[-1]['gap_quarters']==0
    assert stats[-1]['all_contracts_retained']
    assert not errors(p,chosen,check_contract=True)
    assert all(not(r['shortage'] or r['role_shortage']) for r in coverage(p,chosen))


def test_demo_week_rebases_test_contracts_and_bookings_without_old_week_leakage(monkeypatch):
    from datetime import datetime,timedelta
    from zoneinfo import ZoneInfo
    from restaurant_planning.optimization import scenarios
    monkeypatch.setattr(scenarios,'build_problem',lambda demand,schedule,employees,policy,start,end,now,context:
                        dict(assignments=[],employees=employees,context=context,start=start,end=end))
    p=scenarios.prepare_scenario(date(2026,11,30),'demo199',now=datetime(2026,11,25,12,tzinfo=ZoneInfo('Europe/Berlin')))
    assert len(p['employees'])==199 and p['personnel_basis']['extrapolation']
    for k,e in p['employees'].items():
        if k.startswith('SYN_'):
            assert e.attributes['vertrag_seit']=='2026-11-29'
            assert e.attributes['vertrag_befristet_bis']=='2026-12-06'
    assert all(p['start']<=a.shift.start<a.shift.end<=p['end'] for a in p['context'].reserve)
    assert len(p['context'].locked)==4
    assert all(a.shift.start<p['start']<a.shift.end for a in p['context'].locked)
    assert all(a.shift.end<=p['start'] or a.shift.start>=p['end'] for items in p['adjacent_by_person'].values() for a in items)


def test_patterns_can_use_interior_quarter_starts_without_extending_availability():
    from test_c10_contract_start import scenario
    from test_optimization import START,shift
    from datetime import timedelta
    from restaurant_planning.optimization.domain import Assignment,Slot
    from restaurant_planning.optimization.scenario_patterns import complete_by_patterns
    from restaurant_planning.optimization.c10_audit import coverage,errors
    p=scenario();p['employees'].pop('E2')
    early=shift(length=3);late=shift(hour=8.5,length=3)
    begin=START+timedelta(hours=8,minutes=15)
    p['slots']=[Slot('F03',begin+timedelta(minutes=i*15),begin+timedelta(minutes=(i+1)*15),2,2,{'KASSE':1,'KUECHE':1}) for i in range(12)]
    p['assignments']=[Assignment(k,s,r) for k in p['employees'] for s in (early,late) for r in ('KASSE','KUECHE')]
    warm=[Assignment('E0',early,'KASSE'),Assignment('E1',early,'KUECHE')]
    result,stats=complete_by_patterns(p,warm,cycles=3,price_seconds=.3,master_seconds=2)
    assert stats[-1]['gap_quarters']==0
    assert all(a.shift.start==begin for a in result)
    assert not errors(p,result,check_contract=True)
    assert all(not(r['shortage'] or r['role_shortage']) for r in coverage(p,result))
