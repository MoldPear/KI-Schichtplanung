"""Reserve stress test of the best NEW schedule, never the C10 reference."""
from pathlib import Path
from datetime import timedelta
import sys,json,pickle,time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import lab
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan
from restaurant_planning.optimization.replan_service import payload


def main():
    while not (HERE/'FOLLOWUP_COMPLETED.json').exists(): time.sleep(1)
    sys.addaudithook(lab.no_reference)
    with (HERE/'fresh_inputs.pkl').open('rb') as f: p=pickle.load(f)
    names=['portfolio_igs60_s11','portfolio_igs60_s23','portfolio_igs60_s37']
    runs=[json.loads((HERE/'runs'/n/'result.json').read_text(encoding='utf8')) for n in names]
    best=min(runs,key=lambda r:(r['metrics']['uncovered_staff_hours'],r['metrics']['unmet_role_staff_quarters'],r['metrics']['wage_cost_eur']))
    old=read_assignments(best); assert not lab.errors(p,old)
    p['policy']['repair_seconds']=15
    out=HERE/'fresh_outage_checks'; out.mkdir(exist_ok=False)
    records=[]; day=p['start']+timedelta(days=2)
    for label,ids in [('M0001',['M0001']),('M0136',['M0136']),('multiple',['M0136','M0138','M0139'])]:
        print('NEW PLAN OUTAGE',best['name'],label,flush=True)
        absent={i:[(day+timedelta(hours=12),day+timedelta(days=1,hours=12))] for i in ids}
        state=prepare_replan(p,old,absent,day+timedelta(hours=10))
        warm=greedy_replan(state); result=solve_replan(state,warm)
        assert not audit_replan(state,result)['errors']
        assert not lab.verify_rows(p,result['assignments'],result['coverage'],absent)
        lab.write(out/(label+'.json'),payload(state,result))
        records.append(dict(case=label,metrics=result['metrics'],
            additions_only=result['additions_only_metrics'],audit=result['audit']))
    lab.write(HERE/'FRESH_OUTAGE_RESULTS.json',dict(selected_plan=best['name'],
        selection='Best measured new 60s IGS plan; cases not used during fresh search',
        only_best_plan_tested=True,reference_plan_read=False,cases=records))
    print(json.dumps(dict(selected=best['name'],cases=[dict(case=r['case'],
        affected_duties=r['metrics']['absence_affected_duties'],outage_gap=r['metrics']['outage_added_gap_hours'],
        additional_gap=r['metrics']['additional_gap_hours'],additional_role=r['metrics']['additional_role_gap_hours'],
        additional_minimum=r['metrics']['additional_minimum_gap_hours']) for r in records])),flush=True)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8');main()
