"""Sequential trials: one process/CP worker at a time, fixed environment."""
from pathlib import Path
from datetime import datetime,timezone
import subprocess,sys,json,os
HERE=Path(__file__).resolve().parent
CASES=[
 ('baseline_chrono_native40_s11','chronological','native',40,11),
 ('global_native40_s11','global','native',40,11),
 ('portfolio_igs15_s11','portfolio','igs',15,11),
 ('portfolio_igs60_s11','portfolio','igs',60,11),
 ('fresh_hybrid30_native40_s11','portfolio','igs_native',40,11),
 ('fresh_hybrid30_native40_s23','portfolio','igs_native',40,23),
 ('fresh_hybrid30_native40_s37','portfolio','igs_native',40,37),
]

def main():
    results=[]; environment=dict(os.environ,PYTHONHASHSEED='0',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    for name,heuristic,search,budget,seed in CASES:
        command=[sys.executable,'-B',str(HERE/'lab.py'),'run','--name',name,'--heuristic',heuristic,
                 '--search',search,'--budget',str(budget),'--seed',str(seed),'--group-size','6']
        start=datetime.now(timezone.utc).isoformat()
        print('MATRIX START',name,start,flush=True)
        result=subprocess.run(command,env=environment)
        results.append(dict(name=name,command=command,start=start,end=datetime.now(timezone.utc).isoformat(),returncode=result.returncode))
        if result.returncode:
            with (HERE/'MATRIX_FAILURE.json').open('x',encoding='utf8') as f: json.dump(results,f,indent=2)
            raise SystemExit(result.returncode)
    with (HERE/'MATRIX_COMPLETED.json').open('x',encoding='utf8') as f: json.dump(results,f,indent=2)
    print('Sequential matrix completed.',flush=True)

if __name__=='__main__':main()
