"""Synthetic, dated week context and cross-week check using isolated C10 inputs."""
import json
import pickle
import sys
from argparse import Namespace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / 'fresh_search_20261121'
sys.path.insert(0, str(LAB))
import lab
from restaurant_planning.optimization.domain import PlanningContext
from restaurant_planning.optimization.personnel_basis import selected_version, from_export
from restaurant_planning.optimization.reporting32 import read_assignments

DB = HERE.parent/'integration_20261121/run_final_30s/c10_test.sqlite'
PRIOR = LAB/'runs/final_native_s53/result.json'
START = datetime(2026,11,23)
BRANCHES = ['F01','F02','F03','F04']


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def build():
    version = selected_version(DB, START.date())
    people = version['people']
    assert len(people) == 173
    credits = {}
    credited_days = {}
    for identifier, employee in people.items():
        dates = set()
        for row in employee['details'].get('Abwesenheiten', []):
            if row['status'] != 'Genehmigt' or not any(t in row['typ'].lower() for t in ('urlaub','fortbildung')):
                continue
            for offset in range(7):
                day = START.date()+timedelta(days=offset)
                if row['von'][:10] <= day.isoformat() <= row['bis'][:10]:
                    dates.add(day.isoformat())
        # Synthetic five-day equivalent, including weekend leave in restaurant work.
        target = employee['attributes']['vertragsstunden_woche']
        credits[identifier] = round(float(target)*60*min(1,len(dates)/5)/15)*15
        if dates:
            credited_days[identifier] = sorted(dates)
    context = PlanningContext(leave_credits=credits)
    def week_input(database,start,branches):
        if Path(database).resolve()!=DB.resolve() or start!=START or set(branches)!=set(BRANCHES):
            raise ValueError('No matching synthetic week context')
        return context, dict(name='C10', week_start=str(START.date()), synthetic=True, activated=False)
    policy = lab.profile(lab.load_policy())
    with patch('restaurant_planning.optimization.personnel_basis.version_context',week_input):
        p = lab.prepare(str(START.date()),BRANCHES,policy=policy,
                        now=datetime(2026,11,18,12,tzinfo=ZoneInfo('Europe/Berlin')),database=DB)
    previous = read_assignments(read(PRIOR))
    previous += [from_export(row) for row in version['metadata']['held_reserve']]
    latest = {}
    for duty in sorted(previous,key=lambda a:a.shift.end):
        assert duty.shift.end<=START
        latest[duty.employee] = duty
    def crosses_boundary(a):
        return a.employee in latest and lab.incompatible(latest[a.employee],a,p['employees'][a.employee],policy)
    eligible = [a for a in p['assignments'] if not crosses_boundary(a)]
    blocked = len(p['assignments'])-len(eligible)
    # Match the previous week's reserve time/role profile to legal candidates.
    # Prefer previous volunteer only if still eligible; otherwise use a new synthetic volunteer.
    held = []
    unmatched = []
    for row in version['metadata']['held_reserve']:
        template = from_export(row)
        options = [a for a in eligible if a.shift.branch==template.shift.branch and a.role==template.role
                   and a.shift.start==template.shift.start+timedelta(days=7)
                   and a.shift.minutes==template.shift.minutes and a.shift.end==template.shift.end+timedelta(days=7)]
        for a in sorted(options,key=lambda a:(a.employee!=template.employee,a.employee,a.key)):
            if not lab.errors(p,held+[a]):
                held.append(a)
                break
        else:
            unmatched.append(row)
    assert held and len({a.key for a in held})==len(held)
    context.reserve=held
    p['assignments']=[a for a in eligible if not any(a.employee==b.employee and
                      lab.incompatible(a,b,p['employees'][a.employee],policy) for b in held)]
    assert not lab.errors(p,[],check_contract=True)
    lab.write(HERE/'week_context.json',dict(synthetic=True,week_start=str(START.date()),
              credit_minutes=credits,credited_dates=credited_days,reserve=lab.plan_rows(p,dict(assignments=held)),
              unmatched_reserve_templates=unmatched,previous_plan=str(PRIOR.relative_to(lab.ROOT)),
              previous_plan_sha256=lab.hashlib.sha256(PRIOR.read_bytes()).hexdigest(),
              previous_duties_and_bookings=len(previous),excluded_boundary_candidates=blocked,
              following_week_known=False,confirmed_history_complete=False))
    with (HERE/'fresh_inputs.pkl').open('xb') as stream:
        pickle.dump(p,stream,protocol=5)
    lab.write(HERE/'fresh_inputs_manifest.json',lab.invariants(p))
    return p,previous


def main():
    p, previous = build()
    lab.HERE=HERE
    args=Namespace(name='week2_native_s53',seed=53,heuristic='portfolio',search='igs_native',
                   budget=40,heuristic_budget=60,group_size=6,group_scheme='balanced',
                   parameters='lp',chunk_seconds=5,role_seconds=3)
    lab.run(args)
    result=read(HERE/'runs'/args.name/'result.json')
    actual=read_assignments(result)
    assert not lab.errors(p,actual,check_contract=True)
    assert not any(lab.incompatible(a,b,p['employees'][a.employee],p['policy'])
                   for a in actual+p['context'].reserve for b in previous if a.employee==b.employee)
    candidates = set(p['assignments'])
    assert all(a in candidates for a in actual)
    rows=lab.coverage(p,actual)
    metrics=result['metrics']
    gaps={r:sum(max(0,s.roles.get(r,0)-row.get('role_'+r,0)) for s,row in zip(p['slots'],rows))/4 for r in ('KASSE','KUECHE')}
    assert gaps['KASSE']==metrics['cash_gap_hours'] and gaps['KUECHE']==metrics['kitchen_gap_hours']
    assert sum(row['minimum_shortage'] for row in rows)==metrics['unmet_minimum_staff_quarters']
    assert sum(row['shortage'] for row in rows)/4==metrics['uncovered_staff_hours']
    lab.write(HERE/'audit.json',dict(metrics=metrics,personnel_errors=[],previous_rest_conflicts=[],
              following_boundary_checked=False,week1_comparator=read(PRIOR)['metrics']))


if __name__=='__main__':
    main()
