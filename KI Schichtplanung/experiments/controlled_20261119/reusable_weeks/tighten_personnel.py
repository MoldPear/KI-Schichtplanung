"""Last controlled widening: one fewer hire, all duty geometries movable."""
import pickle,logging,gc,json
from time import perf_counter
from refine_personnel import OUT,write,duty_search,export

def main():
    start=perf_counter()
    with (OUT/'refined_best.pkl').open('rb') as f:p,chosen,prior=pickle.load(f)
    records=[]
    for branch in sorted(p['schedule']):
        bounds=json.loads((OUT/'quarter_relaxation_bound.json').read_text(encoding='utf8'))
        lower=next(r['integer_extra_lower_bound'] for r in bounds['branches'] if r['branch']==branch)
        for attempt in range(3):
            old=len({a.employee for a in chosen if a.employee.startswith('SYN_') and p['employees'][a.employee].home==branch})
            if old<=lower:break
            trial,info=duty_search(p,chosen,branch,seconds=120,cap=old-1)
            records.append(info);logging.info('TIGHTEN %s',info)
            if info['status'] in ('FEASIBLE','OPTIMAL'):
                chosen=trial;n=len({a.employee for a in chosen if a.employee.startswith('SYN_')})
                report=export(p,chosen,info['status'],sum(r['solver_seconds'] for r in records),f'tightened_{n}')
                assert report['status']=='COMPLETE_VALIDATED';logging.info('VALIDATED %s extras',n)
                with (OUT/'tightened_best.pkl').open('wb') as f:pickle.dump((p,chosen,records),f)
            write('tightening_runs.json',records);gc.collect()
            if info['status'] not in ('FEASIBLE','OPTIMAL'):break
    write('tightening_summary.json',dict(seconds=perf_counter()-start,additional=len({a.employee for a in chosen if a.employee.startswith('SYN_')}),global_minimality_proven=False))
if __name__=='__main__':main()
