"""Regression: a resource-valid greedy roster is not necessarily a legal seed."""
from copy import deepcopy
import pytest
from datetime import timedelta
from test_optimization import employee,shift,START,NOW
from restaurant_planning.optimization.domain import Assignment,Slot,PlanningContext,load_policy
from restaurant_planning.optimization.c10_rules import profile
from restaurant_planning.optimization.c10_week_search import plan_week,Layout,global_greedy
from restaurant_planning.optimization.c10_audit import errors


def scenario():
    people={k:employee(k) for k in ('E0','E1','E2')}
    for e in people.values():
        e.attributes.update(vertragsstunden_woche=3,flex_untergrenze_stunden=3,flex_obergrenze_stunden=3)
    s=shift(length=3)
    p=profile(load_policy());p['enforce_contract_minimum']=True
    return dict(employees=people,assignments=[Assignment(k,s,r) for k in people for r in ('KASSE','KUECHE')],
        slots=[Slot('F03',s.start+timedelta(minutes=m),s.start+timedelta(minutes=m+15),2,2,{'KASSE':1,'KUECHE':1}) for m in range(0,180,15)],
        policy=p,context=PlanningContext(),start=START,end=START+timedelta(days=7),now=NOW,schedule={'F03':(0,0)},rejected={})


def test_contract_incomplete_greedy_reaches_weekly_cp_and_fulfils_all_minima(monkeypatch):
    p=scenario(); before=deepcopy(p['employees'])
    legacy=deepcopy(p);legacy['policy']['enforce_contract_minimum']=False
    greedy,_=global_greedy(legacy,Layout(legacy),53)
    assert errors(p,greedy,check_contract=True)  # two cover demand, third still needs a duty
    monkeypatch.setattr('restaurant_planning.optimization.c10_week_search.global_greedy',lambda *a,**kw:(greedy,{}))
    result,baseline=plan_week(p,rebuild_seconds=0,cp_seconds=3)
    assert result['complete'] and result['metrics']['coverage_ratio']==1
    assert not errors(p,result['assignments'],check_contract=True)
    assert len(result['assignments'])==3 and p['employees']==before
    branches=[d for d in result['start_diagnostics'] if 'branches' in d]
    assert branches and branches[0]['stage_diagnostics']
    assert result['restricted_candidate_search']


def test_impossible_minimum_returns_no_plan_instead_of_invalid_heuristic():
    p=scenario();p['employees']['E2'].attributes.update(vertragsstunden_woche=6,flex_untergrenze_stunden=6,flex_obergrenze_stunden=6)
    result,_=plan_week(p,rebuild_seconds=0,cp_seconds=1)
    assert result['status']=='NO_VALID_PLAN' and not result['assignments']
    assert any(d.get('global_infeasibility_proven') is False for d in result['start_diagnostics'])
    assert any('branches' in d for d in result['start_diagnostics'])  # cold weekly CP still attempted


def test_invalid_fixed_input_is_distinct_from_unfinished_start():
    import pytest
    p=scenario();p['context'].leave_credits['E0']=1000
    with pytest.raises(ValueError,match='Invalid C10 fixed inputs'):
        plan_week(p,rebuild_seconds=0,cp_seconds=1)
    p=scenario();p['employees']['E2'].attributes['flex_untergrenze_stunden']=4
    with pytest.raises(ValueError,match='contract_minimum_outside_cap'):
        plan_week(p,rebuild_seconds=0,cp_seconds=1)


def test_locked_incoming_coverage_and_hours_are_counted_once():
    p=scenario();e=p['employees']['E0']
    incoming=Assignment(e.id,shift(START-timedelta(days=1),hour=23,length=3),'KASSE')
    e.attributes.update(vertragsstunden_woche=2,flex_untergrenze_stunden=2,flex_obergrenze_stunden=2)
    p['context'].locked=[incoming]
    p['slots']=[Slot('F03',START,START+timedelta(minutes=15),1,1,{'KASSE':1})]
    p['assignments']=[]
    p['employees']={'E0':e}
    result,_=plan_week(p,rebuild_seconds=0,cp_seconds=1)
    assert result['complete'] and result['assignments']==[incoming]
    assert not errors(p,result['assignments'],check_contract=True)


def test_newly_computed_roster_sickness_without_spare_reports_real_gap():
    from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan
    from restaurant_planning.optimization.replan_audit import audit_replan
    p=scenario();p['employees'].pop('E2')
    p['assignments']=[a for a in p['assignments'] if a.employee!='E2']
    result,_=plan_week(p,rebuild_seconds=0,cp_seconds=1)
    assert result['complete']
    sick=result['assignments'][0]
    state=prepare_replan(p,result['assignments'],{sick.employee:[(START+timedelta(hours=9),START+timedelta(hours=11))]},START+timedelta(hours=8))
    repaired=greedy_replan(state)
    assert not repaired['complete'] and repaired['status']=='PARTIAL_NOT_RELEASABLE'
    assert sum(r['shortage']*r['slot_hours'] for r in repaired['coverage'])==2
    assert not audit_replan(state,repaired)['errors']


def test_credited_hours_requiring_quarter_grid_get_legal_candidates():
    p=scenario();p['employees'].pop('E2')
    p['assignments']=[a for a in p['assignments'] if a.employee!='E2']
    for e in p['employees'].values():
        e.attributes.update(vertragsstunden_woche=3.25,flex_untergrenze_stunden=3.25,flex_obergrenze_stunden=3.25)
    before=deepcopy(p['employees'])
    result,_=plan_week(p,rebuild_seconds=0,cp_seconds=2)
    assert result['complete'] and not errors(p,result['assignments'],check_contract=True)
    assert all(a.shift.minutes==195 for a in result['assignments'])
    assert p['employees']==before
    assert result['start_diagnostics'][0]['time_grid_completion']['added_candidates']==4


@pytest.mark.parametrize('require_complete',[False,True])
def test_bounded_coverage_recovery_reschedules_legal_seed_without_reference(require_complete):
    from restaurant_planning.optimization.c10_week_search import repair_coverage
    from restaurant_planning.optimization.c10_audit import coverage
    p=scenario();later=shift(START+timedelta(days=1),length=3)
    initial=[Assignment(k,later,'KASSE') for k in p['employees']]
    p['assignments'] += [Assignment(k,later,r) for k in p['employees'] for r in ('KASSE','KUECHE')]
    assert not errors(p,initial,check_contract=True)
    repaired,statistics=repair_coverage(p,initial,seconds=4,rounds=1,require_complete=require_complete)
    assert not errors(p,repaired,check_contract=True)
    assert all(r['shortage']==r['role_shortage']==0 for r in coverage(p,repaired))
    assert statistics[0]['accepted'] and statistics[0]['stage_diagnostics'][0]['workers']==4


def test_bounded_pool_preserves_opening_and_closing_options():
    from restaurant_planning.optimization.c10_contract_start import candidate_pool
    p=scenario()
    p['assignments']=[Assignment(k,shift(hour=h,length=3),r) for k in p['employees'] for h in range(22) for r in ('KASSE','KUECHE')]
    pooled=candidate_pool(p,Layout(p),[],2)
    for k in p['employees']:
        starts={a.shift.start.hour for a in pooled if a.employee==k}
        assert starts=={0,21}


def test_contract_aware_greedy_places_guaranteed_hours_after_demand_is_covered():
    p=scenario();chosen,_=global_greedy(p,Layout(p),53)
    assert len(chosen)==3
    assert not errors(p,chosen,check_contract=True)


def test_sickness_cp_validates_incoming_boundary_coverage_once():
    from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
    from restaurant_planning.optimization.replan_audit import audit_replan
    p=scenario();p['employees'].pop('E2');p['policy']['repair_seconds']=.1
    incoming=Assignment('E0',shift(START-timedelta(days=1),hour=23,length=3),'KASSE')
    p['employees']['E0'].attributes.update(vertragsstunden_woche=2,flex_untergrenze_stunden=2,flex_obergrenze_stunden=2)
    p['context'].locked=[incoming]
    regular=Assignment('E1',shift(length=3),'KUECHE')
    p['assignments']=[regular]
    p['slots']=[Slot('F03',START,START+timedelta(minutes=15),1,1,{'KASSE':1,'KUECHE':0}),Slot('F03',START+timedelta(hours=9),START+timedelta(hours=9,minutes=15),1,1,{'KASSE':0,'KUECHE':1})]
    state=prepare_replan(p,[regular],{'E1':[(START+timedelta(hours=9),START+timedelta(hours=11))]},START+timedelta(hours=8))
    result=solve_replan(state,warm=greedy_replan(state))
    assert result['coverage'][0]['assigned']==1
    assert result['coverage'][1]['shortage']==1
    assert not audit_replan(state,result)['errors']


def test_full_input_pool_addition_closes_gap_and_gets_cp_witness():
    from restaurant_planning.optimization.c10_contract_start import additive_completion,verify_cp_witness
    from restaurant_planning.optimization.c10_audit import coverage
    p=scenario();p['employees']['E2'].attributes['flex_untergrenze_stunden']=0
    p['slots']=[Slot(s.branch,s.start,s.end,s.minimum,3,s.roles) for s in p['slots']]
    chosen=[Assignment('E0',shift(length=3),'KASSE'),Assignment('E1',shift(length=3),'KUECHE')]
    repaired,info=additive_completion(p,chosen)
    assert info['added']==1 and all(r['shortage']==0 for r in coverage(p,repaired))
    assert not errors(p,repaired,check_contract=True)
    assert verify_cp_witness(p,repaired)['status']=='OPTIMAL'


def test_addition_failure_does_not_claim_full_coverage_or_global_infeasibility():
    from restaurant_planning.optimization.c10_contract_start import additive_completion,verify_cp_witness
    p=scenario();p['employees']['E2'].attributes['flex_untergrenze_stunden']=0
    p['slots']=[Slot(s.branch,s.start,s.end,s.minimum,3,s.roles) for s in p['slots']]
    chosen=[Assignment('E0',shift(length=3),'KASSE'),Assignment('E1',shift(length=3),'KUECHE')]
    p['assignments']=chosen
    repaired,info=additive_completion(p,chosen)
    assert info['added']==0 and not info['global_infeasibility_proven']
    assert verify_cp_witness(p,repaired)['status']=='INFEASIBLE'
