"""Additional budget/reliability trials, strictly after the first matrix."""
from pathlib import Path
from datetime import datetime,timezone
import os,sys,subprocess,time,json
HERE=Path(__file__).resolve().parent

def main():
    while not (HERE/'MATRIX_COMPLETED.json').exists():
        if (HERE/'MATRIX_FAILURE.json').exists(): raise RuntimeError('First matrix failed')
        time.sleep(1)
    env=dict(os.environ,PYTHONHASHSEED='0',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    cases=[('portfolio_igs60_s23','portfolio','igs',60,23),
           ('portfolio_igs60_s37','portfolio','igs',60,37),
           ('global_native120_s11','global','native',120,11)]
    rows=[]
    for name,heuristic,search,budget,seed in cases:
        cmd=[sys.executable,'-B',str(HERE/'lab.py'),'run','--name',name,'--heuristic',heuristic,
             '--search',search,'--budget',str(budget),'--seed',str(seed),'--group-size','6']
        start=datetime.now(timezone.utc).isoformat(); print('FOLLOWUP START',name,start,flush=True)
        r=subprocess.run(cmd,env=env)
        rows.append(dict(name=name,start=start,end=datetime.now(timezone.utc).isoformat(),returncode=r.returncode))
        if r.returncode: raise SystemExit(r.returncode)
    with (HERE/'FOLLOWUP_COMPLETED.json').open('x',encoding='utf8') as f: json.dump(rows,f,indent=2)

if __name__=='__main__':main()
