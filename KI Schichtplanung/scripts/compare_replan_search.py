"""Compare versioned repair searches on unchanged real Phase-4 scenarios."""
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
import argparse
import hashlib
import json
import os
import platform
import sys

import ortools
import pandas as pd

from restaurant_planning.optimization.replan_service import (
    ROOT,load_existing,default_scenarios,protected_inputs,write_scenario)
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')


def run(output,strategies,labels,repeats):
    output=output.resolve()
    if not output.is_relative_to((ROOT/'reports/phase4').resolve()) or output.exists():
        raise ValueError('A new reports/phase4 subdirectory is required')
    before=protected_inputs(exclude=output); output.mkdir(parents=True)
    write(output/'inputs_before.json',before)
    begin=perf_counter(); problem,original=load_existing(); preparation=perf_counter()-begin
    now=datetime(2026,11,18,10); start=datetime(2026,11,18,12); end=datetime(2026,11,19,12)
    scenarios={name:dict(absences={identifier:[(start,end)]},now=now)
               for name,identifier in [('M0001','M0001'),('M0136','M0136')]}
    multi=default_scenarios(problem,original)[1]; multi.pop('label')
    scenarios['multiple']=multi
    write(output/'environment.json',dict(python=platform.python_version(),ortools=ortools.__version__,
        command=sys.argv,hash_seed=os.environ.get('PYTHONHASHSEED'),workers=1,seed=problem['policy']['seed'],
        solver_budget_seconds=problem['policy']['solver_seconds'],preparation_seconds=preparation,
        provenance=problem['original_provenance'],
        source_sha256={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in (ROOT/'src').rglob('*.py')}))
    rows=[]
    for label in labels:
        state=prepare_replan(problem,original,**scenarios[label])
        warm=greedy_replan(state)
        for repeat in range(1,repeats+1):
            # Reverse order on alternate repeats to expose order/load dependence.
            for strategy in strategies if repeat%2 else strategies[::-1]:
                result=solve_replan(state,warm,strategy=strategy)
                write_scenario(state,[warm,result],output/label/f'repeat_{repeat}'/strategy)
                m=result['metrics']
                row=dict(scenario=label,repeat=repeat,strategy=strategy,
                    employees=sorted(state['absences']),solver_status=result['solver_status'],
                    primary_optimality_proven=result['primary_optimality_proven'],
                    assignment_changes_optimality_proven=result.get('assignment_changes_optimality_proven',False),
                    lexicographic_optimality_proven=result.get('lexicographic_optimality_proven',False),
                    outage_restored_hours=m['outage_added_gap_hours']-m['additional_gap_hours'],
                    greedy_additional_gap_hours=warm['metrics']['additional_gap_hours'],
                    greedy_changed_assignments=warm['metrics']['changed_assignments'],
                    greedy_seconds=warm['metrics']['seconds'],**m)
                rows.append(row); print(json.dumps(row),flush=True)
                write(output/'summary.json',rows)
                pd.DataFrame(rows).to_csv(output/'comparison.csv',index=False,encoding='utf-8-sig')
    after=protected_inputs(exclude=output)
    changed=[k for k in before if before[k]!=after.get(k)]
    write(output/'integrity.json',dict(unchanged=not changed,changed=changed,
          additional_paths=sorted(set(after)-set(before))))
    assert not changed,changed
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--strategies',nargs='+',choices=['legacy_v1','stable_v2'],default=['legacy_v1','stable_v2'])
    parser.add_argument('--scenarios',nargs='+',choices=['M0001','M0136','multiple'],default=['M0001','M0136','multiple'])
    parser.add_argument('--repeats',type=int,default=1)
    args=parser.parse_args()
    if args.repeats<1: parser.error('repeats must be positive')
    run(args.output,args.strategies,args.scenarios,args.repeats)


if __name__=='__main__': main()
