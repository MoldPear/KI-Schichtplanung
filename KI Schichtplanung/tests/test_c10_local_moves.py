from copy import deepcopy
import pytest
from datetime import timedelta
from test_optimization import employee,shift,START,NOW
from restaurant_planning.optimization.domain import Assignment,Slot,PlanningContext,load_policy
from restaurant_planning.optimization.c10_rules import profile
from restaurant_planning.optimization.c10_audit import errors,coverage
from restaurant_planning.optimization.c10_local_moves import move_duties

def problem(count,late_hour,cap=3):
    people={f'E{i}':employee(f'E{i}') for i in range(count)}
    for e in people.values():e.attributes.update(vertragsstunden_woche=3,flex_untergrenze_stunden=3,flex_obergrenze_stunden=cap)
    chosen=[Assignment(k,shift(length=3),'KASSE' if i%2==0 else 'KUECHE') for i,k in enumerate(people)]
    slots=[Slot('F03',START+timedelta(hours=h,minutes=m),START+timedelta(hours=h,minutes=m+15),2,2,{'KASSE':1,'KUECHE':1}) for h in [8,late_hour] for m in range(0,60,15)]
    policy=profile(load_policy());policy['enforce_contract_minimum']=True
    return dict(employees=people,assignments=chosen,slots=slots,policy=policy,context=PlanningContext(),start=START,end=START+timedelta(days=7),now=NOW,schedule={'F03':(0,0)},rejected={}),chosen

def test_adjacent_moves_preserve_coverage_elsewhere_and_all_contracts():
    p,chosen=problem(4,12);before=deepcopy(p['employees'])
    unchanged,small=move_duties(p,chosen,'F03',max_move_minutes=60,seconds=2)
    assert small['status']=='INFEASIBLE' and not small['global_infeasibility_proven']
    moved,large=move_duties(p,chosen,'F03',max_move_minutes=120,seconds=3)
    assert large['status'] in ('FEASIBLE','OPTIMAL')
    assert all(r['shortage']==r['minimum_shortage']==r['role_shortage']==0 for r in coverage(p,moved))
    assert not errors(p,moved,check_contract=True)
    assert sum(a.shift.minutes for a in moved)==sum(a.shift.minutes for a in chosen)
    assert p['employees']==before

def test_explicit_length_variants_keep_caps_hard():
    p,chosen=problem(2,11,cap=4);before=deepcopy(p['employees'])
    _,pure=move_duties(p,chosen,'F03',max_move_minutes=120,seconds=2)
    assert pure['status']=='INFEASIBLE'
    moved,reshaped=move_duties(p,chosen,'F03',max_move_minutes=0,length_change_minutes=60,seconds=3)
    assert reshaped['status'] in ('FEASIBLE','OPTIMAL')
    assert all(a.shift.minutes==240 for a in moved)
    assert not errors(p,moved,check_contract=True)
    assert all(r['shortage']==r['role_shortage']==0 for r in coverage(p,moved))
    assert p['employees']==before

def test_calendar_day_relocation_is_explicit_and_preserves_weekly_hours():
    p,chosen=problem(2,11)
    p['slots']=[Slot('F03',START+timedelta(days=1,hours=8,minutes=m),START+timedelta(days=1,hours=8,minutes=m+15),2,2,{'KASSE':1,'KUECHE':1}) for m in range(0,60,15)]
    _,same_day=move_duties(p,chosen,'F03',max_move_minutes=240,all_week=True,seconds=2)
    assert same_day['status']=='INFEASIBLE'
    moved,relocated=move_duties(p,chosen,'F03',max_move_minutes=60,all_week=True,day_relocations=True,seconds=3)
    assert relocated['status'] in ('FEASIBLE','OPTIMAL')
    assert all(r['shortage']==r['role_shortage']==0 for r in coverage(p,moved))
    assert sum(a.shift.minutes for a in moved)==sum(a.shift.minutes for a in chosen)
    assert not errors(p,moved,check_contract=True)

def test_controlled_completion_reaches_day_swaps_without_changing_inputs():
    from restaurant_planning.optimization.c10_local_moves import targeted_completion
    p,chosen=problem(2,11)
    p['slots']=[Slot('F03',START+timedelta(days=1,hours=8,minutes=m),START+timedelta(days=1,hours=8,minutes=m+15),2,2,{'KASSE':1,'KUECHE':1}) for m in range(0,60,15)]
    before=deepcopy(p['employees'])
    result,stages=targeted_completion(p,chosen,seconds=4)
    assert stages[-1]['day_relocations']
    assert all(r['shortage']==r['role_shortage']==r['minimum_shortage']==0 for r in coverage(p,result))
    assert not errors(p,result,check_contract=True) and p['employees']==before

@pytest.mark.parametrize('protected_kind',['locked','reserve'])
def test_fixed_duties_and_reserve_bookings_are_not_relocated(protected_kind):
    p,chosen=problem(2,11)
    setattr(p['context'],protected_kind,[chosen[0]])
    p['slots']=[Slot('F03',START+timedelta(days=1,hours=8,minutes=m),START+timedelta(days=1,hours=8,minutes=m+15),2,2,{'KASSE':1,'KUECHE':1}) for m in range(0,60,15)]
    result,info=move_duties(p,chosen,'F03',all_week=True,day_relocations=True,seconds=2)
    assert info['status']=='INFEASIBLE' and result==chosen
    assert getattr(p['context'],protected_kind)==[chosen[0]]
