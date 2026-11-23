"""Regression checks on unmodified saved Phase-3.2 inputs, not synthetic staff."""
from datetime import datetime

import pytest

from restaurant_planning.optimization import replan_service as service
from restaurant_planning.optimization.replanning import prepare_replan, greedy_replan, solve_replan
from restaurant_planning.optimization.replan_audit import personnel_errors, audit_replan


@pytest.fixture(scope='module')
def saved_problem():
    before=service.protected_inputs()
    problem,original=service.load_existing()
    yield problem,original
    assert service.protected_inputs()==before


def incident(saved_problem,identifier):
    problem,original=saved_problem
    return prepare_replan(problem,original,
        {identifier:[(datetime(2026,11,18,12),datetime(2026,11,19,12))]},datetime(2026,11,18,10))


def scoped(state,identifier):
    return dict(state,problem=dict(state['problem'],employees={identifier:state['problem']['employees'][identifier]}),
        fixed_by_key={k:a for k,a in state['fixed_by_key'].items() if a.employee==identifier},
        boundary=[a for a in state['boundary'] if a.employee==identifier])


def test_manual_m0001_has_one_affected_duty_and_no_additive_repair(saved_problem):
    state=incident(saved_problem,'M0001')
    duties=[a for a in state['original'] if a.key in state['affected_keys']]
    assert len(duties)==1
    duty=duties[0]
    assert (duty.role,duty.shift.start,duty.shift.end)==('KASSE',datetime(2026,11,19,6),datetime(2026,11,19,14,30))
    warm=greedy_replan(state)
    assert warm['metrics']['absence_hours']==5.5
    assert warm['metrics']['original_uncovered_hours']==1263.5
    assert warm['metrics']['additional_gap_hours']==4.5
    assert warm['metrics']['restored_hours']==0
    # Verify the absence of ANY legal addition independently of Greedy's ordering.
    lost=[s for s,r in zip(state['problem']['slots'],warm['coverage'])
          if r['additional_shortage'] or r['additional_minimum_shortage'] or r['additional_role_shortage']]
    checked=0
    for a in state['candidate_by_key'].values():
        if a.key in state['original_by_key']: continue
        if not any(a.shift.branch==s.branch and a.shift.covers(s) for s in lost): continue
        checked+=1
        history=[b for b in state['original'] if b.employee==a.employee]
        assert personnel_errors(scoped(state,a.employee),history+[a],check_contract=False),a.key
    assert checked>0


def test_real_alternative_has_a_qualified_available_replacement(saved_problem):
    state=incident(saved_problem,'M0136')
    key='M0159|F04|2026-11-18T16:00:00|2026-11-18T19:00:00|None|0|KASSE'
    replacement=state['candidate_by_key'][key]
    assert not personnel_errors(state,state['original']+[replacement])
    warm=greedy_replan(state)
    assert replacement in warm['assignments']
    assert warm['metrics']['restored_hours']==1.5
    assert warm['metrics']['additional_gap_hours']==1.5
    assert warm['metrics']['original_uncovered_hours']==1263.5
    result=solve_replan(state,warm)
    # Wall-time limited CP results may vary. Require admissibility and the
    # actual lexicographic guarantee; measured advantages live in run artifacts.
    def priority(r):
        return (sum(c['additional_shortage']+c['additional_minimum_shortage']+c['additional_role_shortage']
                    for c in r['coverage']),r['metrics']['changed_assignments'])
    assert priority(result)<=priority(warm)
    assert not audit_replan(state,result)['errors']
    assert result['legally_released'] is False
