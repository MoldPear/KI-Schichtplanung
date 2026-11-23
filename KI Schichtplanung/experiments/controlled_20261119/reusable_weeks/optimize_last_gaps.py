"""Move this run's own duties; never read the known full reference roster."""
import sys,pickle,json,logging,gc,hashlib
from pathlib import Path
from time import perf_counter
HERE=Path(__file__).resolve().parent;OUT=HERE/'targeted_c10';OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(HERE.parents[2]/'src'))
from restaurant_planning.optimization.c10_local_moves import move_duties
from restaurant_planning.optimization.c10_audit import errors,coverage
from restaurant_planning.optimization.c10_contract_start import verify_cp_witness
from restaurant_planning.optimization.partial import finish
from restaurant_planning.optimization.service import plan_rows
logging.basicConfig(level=logging.INFO,stream=sys.stdout,format='%(asctime)s %(message)s')
def guard(event,args):
 if event=='open' and any(k in str(args[0]).replace('\\','/').lower() for k in ['full_plan.json','final.pkl','phase1.pkl','phase2.pkl','repair.pkl','rebuild.pkl','result_23.json','minimum_slack_plan','reference_plan']):raise RuntimeError('Reference access prohibited')
sys.addaudithook(guard)
t=perf_counter()
with (HERE/'automatic_c10_final/solver_output.pkl').open('rb') as f:p,previous=pickle.load(f)
chosen=previous['assignments'];assert len(p['employees'])==223 and not errors(p,chosen,check_contract=True)
original=list(chosen);input_hash=hashlib.sha256(pickle.dumps((p['employees'],p['policy'],p['context'],p['slots']))).hexdigest()
input_candidates=len(p['assignments']);p['assignments']=chosen;gc.collect()
stages=[]
for radius,move,all_week,budget in [(12,60,False,45),(24,180,False,90),(168,240,True,120)]:
 for branch in ['F01','F02']:
  chosen,info=move_duties(p,chosen,branch,radius_hours=radius,max_move_minutes=move,all_week=all_week,seconds=budget)
  stages.append(info);logging.info('%s',info)
  (OUT/'stages.json').write_text(json.dumps(stages,ensure_ascii=False,indent=2),encoding='utf8')
 if all(r['shortage']==r['minimum_shortage']==r['role_shortage']==0 for r in coverage(p,chosen)):break
if any(r['shortage'] or r['minimum_shortage'] or r['role_shortage'] for r in coverage(p,chosen)):
 for branch in ['F01','F02']:
  chosen,info=move_duties(p,chosen,branch,radius_hours=168,max_move_minutes=90,all_week=True,length_change_minutes=120,seconds=120)
  stages.append(info);logging.info('%s',info)
  (OUT/'stages.json').write_text(json.dumps(stages,ensure_ascii=False,indent=2),encoding='utf8')
if any(r['shortage'] or r['minimum_shortage'] or r['role_shortage'] for r in coverage(p,chosen)):
 for branch in ['F01','F02']:
  chosen,info=move_duties(p,chosen,branch,radius_hours=168,max_move_minutes=60,all_week=True,day_relocations=True,seconds=150)
  stages.append(info);logging.info('%s',info)
  (OUT/'stages.json').write_text(json.dumps(stages,ensure_ascii=False,indent=2),encoding='utf8')
assert hashlib.sha256(pickle.dumps((p['employees'],p['policy'],p['context'],p['slots']))).hexdigest()==input_hash
p['assignments']=chosen
result=finish(p,chosen,'c10_targeted_duty_moves',perf_counter()-t)
oldkeys={a.key for a in original};newkeys={a.key for a in chosen}
witness=verify_cp_witness(p,chosen) if result['complete'] else None
if result['complete']:assert witness['status'] in ('OPTIMAL','FEASIBLE')
report=dict(status=result['status'],metrics=result['metrics'],stages=stages,cp_witness=witness,
 input_sha256=hashlib.sha256((HERE/'contract_consistency_test/search_inputs.pkl').read_bytes()).hexdigest(),
 employees=223,input_candidates=input_candidates,reference_plan_used=False,input_data_unchanged=True,
 removed_shifts=plan_rows(p,dict(assignments=[a for a in original if a.key not in newkeys])),
 added_shifts=plan_rows(p,dict(assignments=[a for a in chosen if a.key not in oldkeys])))
(OUT/'run_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
(OUT/'solver_plan.json').write_text(json.dumps({k:v for k,v in result.items() if k!='assignments'}|{'plan':plan_rows(p,result)},ensure_ascii=False,indent=2,default=str),encoding='utf8')
with (OUT/'solver_output.pkl').open('wb') as f:pickle.dump((p,result),f)
print(json.dumps(result['metrics'],indent=2),flush=True)
