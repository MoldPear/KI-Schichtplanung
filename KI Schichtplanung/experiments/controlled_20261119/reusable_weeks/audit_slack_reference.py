"""Recover an audited external upper bound if search returned no incumbent."""
from diagnose_100_slack import *

def main():
 out=json.loads((HERE/'minimum_slack_result.json').read_text(encoding='utf8'))
 if out['status'] in ('FEASIBLE','OPTIMAL'): return
 start=datetime(2026,11,23)
 p=prepare(start,['F01','F02','F03','F04'],policy=profile(load_policy()),database=DB,
  week_document=json.loads((HERE/'context_23.json').read_text(encoding='utf8')),
  now=(start-timedelta(days=5)+timedelta(hours=12)).replace(tzinfo=ZoneInfo('Europe/Berlin')))
 old=read_assignments({'plan':json.loads((HERE/'result_23.json').read_text(encoding='utf8'))['plan']})
 issues=audit(p,old,check_contract=True)
 assert not issues,issues
 candidate_keys={a.key for a in p['assignments']}
 assert all(a.key in candidate_keys for a in old)
 result=finish(p,old,'audited_external_reference_not_solver_incumbent',0)
 assert not verify_rows(p,old,result['coverage'])
 rows=coverage(p,old)
 out.update(solution_source='independently_audited_result_23_not_solver_incumbent',
  available_objective=sum(r['shortage'] for r in rows),
  total_missing_person_hours=sum(r['shortage']*.25 for r in rows),
  missing_minimum_hours=sum(r['minimum_shortage']*.25 for r in rows),
  missing_cash_hours=sum(max(0,s.roles.get('KASSE',0)-r.get('role_KASSE',0))*.25 for r,s in zip(rows,p['slots'])),
  missing_kitchen_hours=sum(max(0,s.roles.get('KUECHE',0)-r.get('role_KUECHE',0))*.25 for r,s in zip(rows,p['slots'])),
  personnel_errors=issues,coverage_mismatches=[],boundary_complete=p['personnel_basis']['boundary_complete'])
 (HERE/'minimum_slack_plan.json').write_text(json.dumps({**result,'plan':plan_rows(p,result)},ensure_ascii=False,indent=2,default=str),encoding='utf8')
 (HERE/'minimum_slack_result.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(out,indent=2))
if __name__=='__main__':main()
