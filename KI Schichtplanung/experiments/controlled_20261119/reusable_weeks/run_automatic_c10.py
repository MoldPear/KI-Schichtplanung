"""Fresh automatic C10 run. A file guard prohibits solved reference inputs."""
import sys,json,pickle,logging,traceback,hashlib
from pathlib import Path
from time import perf_counter
HERE=Path(__file__).resolve().parent;SOURCE=HERE/'contract_consistency_test';OUT=HERE/('automatic_c10_final' if 'final' in sys.argv else 'automatic_c10_test');OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(HERE.parents[2]/'src'))
from restaurant_planning.optimization.problem import build_problem
from restaurant_planning.optimization.week_context import boundary_conflict
from restaurant_planning.optimization.c10_week_search import plan_week
from restaurant_planning.optimization.service import plan_rows
from restaurant_planning.optimization.c10_audit import errors,verify_rows,coverage
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s')
blocked=[]
def guard(event,args):
 if event!='open':return
 path=str(args[0]).replace('\\','/').lower()
 if any(s in path for s in ['full_plan.json','final.pkl','phase1.pkl','phase2.pkl','repair.pkl','rebuild.pkl','result_23.json','minimum_slack_plan','reference_plan','fresh_plan.json']):
  blocked.append(path);raise RuntimeError('Reference plan access prohibited: '+path)
sys.addaudithook(guard)
t=perf_counter();report=dict(reference_plan_imported=False,blocked_reference_reads=blocked)
try:
 with (SOURCE/'search_inputs.pkl').open('rb') as f:p=pickle.load(f)
 assert not p['assignments'] and not p['context'].previous_keys
 report['input_sha256']=hashlib.sha256((SOURCE/'search_inputs.pkl').read_bytes()).hexdigest()
 cache=HERE/'automatic_c10_test/generated_input_candidates.pkl'
 if cache.exists():
  with cache.open('rb') as f:cached_hash,candidates=pickle.load(f)
  assert cached_hash==report['input_sha256'];p['assignments']=candidates
 else:
  q=build_problem(p['demand_frame'],p['schedule'],p['employees'],p['policy'],p['start'],p['end'],p['now'],p['context'])
  p['assignments']=[a for a in q['assignments'] if not boundary_conflict(p,a)]
  del q
  with cache.open('wb') as f:pickle.dump((report['input_sha256'],p['assignments']),f)
 logging.info('Fresh input candidates: %s',len(p['assignments']))
 report.update(candidates=len(p['assignments']),employees=len(p['employees']))
 result,baseline=plan_week(p,seed=53,rebuild_seconds=10,cp_seconds=160)
 issues=errors(p,result['assignments'],check_contract=True)
 report.update(status=result['status'],metrics=result['metrics'],personnel_errors=issues,start_diagnostics=result.get('start_diagnostics'),restricted_candidate_search=result.get('restricted_candidate_search'))
 if result['assignments'] and not issues:
  known={a.key for a in p['assignments']}
  p=dict(p,assignments=p['assignments']+[a for a in result['assignments'] if a.key not in known]);del known
  assert not verify_rows(p,result['assignments'],result['coverage'])
  export={k:v for k,v in result.items() if k!='assignments'}|{'plan':plan_rows(p,result)}
  (OUT/'solver_plan.json').write_text(json.dumps(export,ensure_ascii=False,indent=2,default=str),encoding='utf8')
  with (OUT/'solver_output.pkl').open('wb') as f:pickle.dump((p,result),f)
except Exception as exc:report.update(status='FAILED',error=str(exc),traceback=traceback.format_exc())
finally:
 report['seconds']=perf_counter()-t
 (OUT/'run_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
 print(json.dumps(report,ensure_ascii=False,indent=2,default=str),flush=True)
