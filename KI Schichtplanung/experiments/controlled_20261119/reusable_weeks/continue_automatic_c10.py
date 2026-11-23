"""Continue only this task's own fresh CP incumbent; never import reference."""
import sys,json,pickle,logging
from pathlib import Path
from time import perf_counter
HERE=Path(__file__).resolve().parent;OUT=HERE/('automatic_c10_final' if 'final' in sys.argv else 'automatic_c10_test')
sys.path.insert(0,str(HERE.parents[2]/'src'))
from restaurant_planning.optimization.c10_week_search import repair_coverage
from restaurant_planning.optimization.c10_contract_start import complete_time_grid
from restaurant_planning.optimization.c10_contract_start import additive_completion,verify_cp_witness
from restaurant_planning.optimization.role_refinement import refine
from restaurant_planning.optimization.c10_audit import errors
from restaurant_planning.optimization.partial import finish
from restaurant_planning.optimization.service import plan_rows
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s')
def guard(event,args):
 if event=='open' and any(k in str(args[0]).replace('\\','/').lower() for k in ['full_plan.json','final.pkl','phase1.pkl','phase2.pkl','repair.pkl','rebuild.pkl','result_23.json','minimum_slack_plan','reference_plan','fresh_plan.json']):raise RuntimeError('Reference access prohibited')
sys.addaudithook(guard)
t=perf_counter()
with (OUT/'solver_output.pkl').open('rb') as f:p,previous=pickle.load(f)
assert not errors(p,previous['assignments'],check_contract=True)
p,grid=complete_time_grid(p);keys={a.key for a in p['assignments']}
p=dict(p,assignments=p['assignments']+[a for a in p['context'].locked if a.key not in keys]);del keys
if 'additive' in sys.argv:
 chosen,info=additive_completion(p,previous['assignments']);stats=[info]
 chosen,roles=refine(p,chosen,3)
 from restaurant_planning.optimization.c10_audit import coverage
 if all(r['shortage']==r['role_shortage']==r['minimum_shortage']==0 for r in coverage(p,chosen)):
  witness=verify_cp_witness(p,chosen);assert witness['status'] in ('OPTIMAL','FEASIBLE');stats.append(dict(final_cp_witness=witness))
else:
 chosen,stats=repair_coverage(p,previous['assignments'],seconds=320 if 'hard' in sys.argv else 160,rounds=next((int(a) for a in sys.argv[1:] if a.isdigit()),2),require_complete='hard' in sys.argv)
assert not errors(p,chosen,check_contract=True)
result=finish(p,chosen,'c10_fresh_cp_sat',previous['metrics']['seconds']+perf_counter()-t,
 dict(start_diagnostics=previous.get('start_diagnostics'),coverage_repair=stats,restricted_candidate_search=True,continued_own_fresh_incumbent=True))
report=json.loads((OUT/'run_result.json').read_text(encoding='utf8'))
report.update(status=result['status'],metrics=result['metrics'],coverage_repair=stats,continued_own_fresh_incumbent=True,seconds=report['seconds']+perf_counter()-t)
(OUT/'run_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
(OUT/'solver_plan.json').write_text(json.dumps({k:v for k,v in result.items() if k!='assignments'}|{'plan':plan_rows(p,result)},ensure_ascii=False,indent=2,default=str),encoding='utf8')
with (OUT/'solver_output.pkl').open('wb') as f:pickle.dump((p,result),f)
print(json.dumps(result['metrics'],indent=2),flush=True)
