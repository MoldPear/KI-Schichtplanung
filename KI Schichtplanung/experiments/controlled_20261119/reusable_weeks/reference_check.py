"""Replay both synthetic weeks through the reusable service, including a real repair."""
import json
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from restaurant_planning.optimization.service import prepare,plan_rows
from restaurant_planning.optimization.personnel_basis import selected_version
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.c10_rules import profile
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.c10_week_search import plan_week
from restaurant_planning.optimization import c10_audit
from restaurant_planning.optimization.replanning import prepare_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan

HERE=Path(__file__).resolve().parent
PROJECT_ROOT=Path(__file__).resolve().parents[3]
DB=HERE.parent/'integration_20261121/run_final_30s/c10_test.sqlite'
BRANCHES=['F01','F02','F03','F04']

def read(path):
    return json.loads(path.read_text(encoding='utf8'))

def write(name, data):
    with (HERE/name).open('x',encoding='utf8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2,default=str)

def export(duties):
    return [dict(employee_id=a.employee,role=a.role,branch_id=a.shift.branch,
                 start=a.shift.start.isoformat(),end=a.shift.end.isoformat(),
                 breaks=[[b.isoformat(),e.isoformat()] for b,e in a.shift.breaks]) for a in duties]

def run(day):
    start=datetime(2026,11,day)
    meta=selected_version(DB,start.date())['metadata']
    doc=dict(week_start=start.date().isoformat(),boundary_complete=False,adjacent=[],
             confirmations=dict.fromkeys(('reserve','leave','boundary'),'Übernahme des geprüften synthetischen Referenzkontexts'))
    if day==16:
        doc.update(reserve=meta['held_reserve'],credit_minutes=meta['leave_credits'])
    else:
        second=read(HERE.parent/'week_context_20261123/week_context.json')
        first_path=(PROJECT_ROOT/second['previous_plan']).resolve()
        if not first_path.is_relative_to(PROJECT_ROOT):
            raise ValueError('Vorwochenplan verweist außerhalb des Projektordners')
        first=read(first_path)
        doc.update(reserve=export(read_assignments({'plan':second['reserve']})),credit_minutes=second['credit_minutes'],
                   adjacent=export(read_assignments(first))+meta['held_reserve'])
    write(f'context_{day}.json',doc)
    p=prepare(start,BRANCHES,policy=profile(load_policy()),database=DB,week_document=doc,
              now=(start-timedelta(days=5)+timedelta(hours=12)).replace(tzinfo=ZoneInfo('Europe/Berlin')))
    result,_=plan_week(p)
    rows=plan_rows(p,result)
    checked=read_assignments(dict(plan=rows))
    assert not c10_audit.errors(p,checked,check_contract=True)
    assert not c10_audit.verify_rows(p,checked,result['coverage'])
    gaps={role:sum(max(0,s.roles.get(role,0)-r.get('role_'+role,0)) for s,r in zip(p['slots'],result['coverage']))/4
          for role in ('KASSE','KUECHE')}
    # Choose an actually staffed afternoon duty so the repair exercises capacity loss.
    duty=next(a for a in checked if a.shift.start.date()==(start+timedelta(days=2)).date() and a.shift.start.hour>=12)
    state=prepare_replan(p,checked,{duty.employee:[(duty.shift.start,duty.shift.end)]},duty.shift.start-timedelta(hours=2))
    repair=solve_replan(state)
    assert not audit_replan(state,repair)['errors']
    assert not c10_audit.verify_rows(p,repair['assignments'],repair['coverage'],state['absences'])
    report=dict(metrics=result['metrics'],role_gaps=gaps,repair_metrics=repair['metrics'],affected=duty.employee,
                audit=repair['audit'],reserve_hours=p['personnel_basis']['reserve_hours'],employees=len(p['employees']))
    write(f'result_{day}.json',dict(plan=rows,repair=plan_rows(p,repair),**report))
    print(day,report,flush=True)

if __name__=='__main__':
    import sys
    for day in ([int(sys.argv[1])] if len(sys.argv)>1 else (16,23)):
        run(day)
