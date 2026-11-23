"""Existing C10 plan_week, fresh candidates, audited file-access guard."""
import sys,pickle,json,traceback
from pathlib import Path
from time import perf_counter
HERE=Path(__file__).resolve().parent;OUT=HERE/'contract_consistency_test'
sys.path.insert(0,str(HERE.parents[2]/'src'))
from restaurant_planning.optimization.problem import build_problem
from restaurant_planning.optimization.week_context import boundary_conflict
from restaurant_planning.optimization.c10_week_search import plan_week
from restaurant_planning.optimization.service import plan_rows
from restaurant_planning.optimization.c10_audit import errors
blocked=[]
def guard(event,args):
 if event!='open':return
 path=str(args[0]).replace('\\','/').lower()
 if any(s in path for s in ['full_plan.json','final.pkl','phase1.pkl','phase2.pkl','repair.pkl','rebuild.pkl','result_23.json','minimum_slack_plan','reference_plan']):
  blocked.append(path);raise RuntimeError('Reference plan access prohibited: '+path)
sys.addaudithook(guard)
t=perf_counter();report=dict(reference_plan_imported=False,fresh_candidate_generation=True,policy_strategy='existing c10_week_search.plan_week unchanged',rebuild_seconds=5,cp_seconds=20)
try:
 with (OUT/'search_inputs.pkl').open('rb') as f:p=pickle.load(f)
 assert not p['assignments'] and not p['context'].previous_keys
 q=build_problem(p['demand_frame'],p['schedule'],p['employees'],p['policy'],p['start'],p['end'],p['now'],p['context'])
 p['assignments']=[a for a in q['assignments'] if not boundary_conflict(p,a)]
 report.update(candidates=len(p['assignments']),employees=len(p['employees']),fixed_incoming_duties=len(p['context'].locked),note='Only declared incoming fixed duties retained as scenario input; no solved weekly assignments or hints.')
 result,baseline=plan_week(p,seed=53,rebuild_seconds=5,cp_seconds=20)
 report.update(status=result['status'],metrics=result['metrics'],personnel_errors=errors(p,result['assignments'],check_contract=True))
 (OUT/'fresh_plan.json').write_text(json.dumps({k:v for k,v in result.items() if k!='assignments'}|{'plan':plan_rows(p,result)},ensure_ascii=False,indent=2,default=str),encoding='utf8')
except Exception as exc:
 report.update(status='FAILED',error=str(exc),traceback=traceback.format_exc())
finally:
 report.update(seconds=perf_counter()-t,blocked_reference_reads=blocked)
 (OUT/'fresh_search_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
 print(json.dumps(report,indent=2),flush=True)
