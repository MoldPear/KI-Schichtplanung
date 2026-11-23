import json
import pickle
from datetime import timedelta
from pathlib import Path

import pytest
from restaurant_planning.optimization import c10_audit
from restaurant_planning.optimization.replanning import prepare_replan, solve_replan
from restaurant_planning.optimization.replan_audit import comparison, audit_replan
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.replan_service import payload

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope='module')
def week():
    with (HERE/'fresh_inputs.pkl').open('rb') as source:
        problem = pickle.load(source)
    plan = json.loads((HERE/'runs/portfolio_igs60_s11/result.json').read_text(encoding='utf8'))
    problem['policy']['repair_seconds'] = 15
    return problem, read_assignments(plan)


def incident(week, employees):
    problem, old = week
    day = problem['start'] + timedelta(days=2)
    absent = {employee: [(day+timedelta(hours=12), day+timedelta(hours=36))] for employee in employees}
    return prepare_replan(problem, old, absent, day+timedelta(hours=10))


def test_saved_m0001_role_exchange(week):
    state = incident(week, ['M0001'])
    saved = json.loads((HERE/'fresh_outage_checks/M0001.json').read_text(encoding='utf8'))
    rows, metrics = comparison(state, read_assignments(saved))
    assert metrics['additional_role_gap_hours'] == 1
    swapped = [r for r in rows if r['branch_id']=='F01' and r['start'] in
               ('2026-11-19T06:00:00','2026-11-19T06:15:00')]
    assert len(swapped)==2
    assert all(r['additional_shortage_KUECHE']==1 and r['additional_shortage_KASSE']==0 for r in swapped)


@pytest.mark.parametrize('case,employees', [('M0001',['M0001']),('M0136',['M0136']),
                                           ('multiple',['M0136','M0138','M0139'])])
def test_real_c10_repair(week, case, employees, tmp_path):
    problem, old = week
    state = incident(week, employees)
    result = solve_replan(state)
    for phase in ('additions_only_stage_diagnostics','stage_diagnostics'):
        stages = result[phase]
        assert [s['stage'] for s in stages] == list(range(4))
        assert all(s['status'] in ('OPTIMAL','FEASIBLE') for s in stages)
    artifact = payload(state, result)
    target = tmp_path/(case+'.json')
    target.write_text(json.dumps(artifact,ensure_ascii=False),encoding='utf8')
    export = json.loads(target.read_text(encoding='utf8'))
    chosen = read_assignments(export)
    assert not audit_replan(state,dict(export,assignments=chosen))['errors']
    assert not c10_audit.verify_rows(problem,chosen,export['coverage'],state['absences'])
    before = c10_audit.coverage(problem,old)
    after = c10_audit.coverage(problem,chosen,state['absences'])
    totals = dict(staff=0,KASSE=0,KUECHE=0,minimum=0)
    for slot,b,a,row in zip(problem['slots'],before,after,export['coverage'],strict=True):
        for key,need,field in [('staff',slot.demand,'assigned'),('minimum',slot.minimum,'assigned'),
                               *((r,n,'role_'+r) for r,n in slot.roles.items())]:
            extra = max(0,min(need,b[field])-min(need,a[field]))
            totals[key] += extra*row['slot_hours']
            if key in slot.roles:
                assert row['additional_shortage_'+key] == extra
    metrics = export['metrics']
    for key,metric in zip(totals,['additional_gap_hours','additional_KASSE_gap_hours',
                                 'additional_KUECHE_gap_hours','additional_minimum_gap_hours']):
        assert totals[key]==metrics[metric]
    assert totals['KASSE']+totals['KUECHE']==metrics['additional_role_gap_hours']
    print(case,totals, flush=True)
