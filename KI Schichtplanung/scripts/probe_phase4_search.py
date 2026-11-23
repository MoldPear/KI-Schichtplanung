"""Controlled search-only sensitivity probe; unchanged data and hard constraints."""
from datetime import datetime
from pathlib import Path
import argparse
import json

from ortools.sat.python import cp_model
from restaurant_planning.optimization import replanning
from restaurant_planning.optimization.replan_service import ROOT, load_existing, write_scenario
from investigate_phase4 import snapshot, write


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--mode',choices=['extended','original-budget'],default='extended')
    args=parser.parse_args(); output=args.output.resolve()
    if not output.is_relative_to((ROOT/'reports/phase4').resolve()) or output.exists():
        raise ValueError('Choose a new reports/phase4 subdirectory')
    before=snapshot(output); output.mkdir(parents=True); write(output/'inputs_before.json',before)
    p,old=load_existing()
    state=replanning.prepare_replan(p,old,{'M0001':[(datetime(2026,11,18,12),datetime(2026,11,19,12))]},datetime(2026,11,18,10))
    warm=replanning.greedy_replan(state)
    original_solver=cp_model.CpSolver
    variants=([('longer_same_search',False),('presolve_same_model',True)]
              if args.mode=='extended' else [('presolve_original_budget',True)])
    for label,presolve in variants:
        settings=[]
        class ProbeSolver(original_solver):
            def Solve(self,model,*solve_args,**kwargs):
                # Only diagnostic solver parameters change. No personnel, coverage,
                # candidate, objective or hard-constraint edits occur.
                if args.mode=='extended':
                    self.parameters.max_time_in_seconds=60 if not settings else 10
                if presolve:
                    self.parameters.cp_model_presolve=True
                    self.parameters.linearization_level=2
                    self.parameters.search_branching=cp_model.AUTOMATIC_SEARCH
                settings.append(str(self.parameters))
                return super().Solve(model,*solve_args,**kwargs)
        cp_model.CpSolver=ProbeSolver
        try:
            result=replanning.solve_replan(state,warm,strategy='legacy_v1')
        finally:
            cp_model.CpSolver=original_solver
        result['diagnostic_search_settings']=settings
        write_scenario(state,[warm,result],output/label)
        print(json.dumps(dict(probe=label,metrics=result['metrics'],stages=result['stage_diagnostics'])),flush=True)
    after=snapshot(output)
    changed=[k for k in before if before[k]!=after.get(k)]
    write(output/'integrity.json',dict(unchanged=not changed,changed=changed,
          additional_paths=sorted(set(after)-set(before))))
    assert not changed


if __name__=='__main__':
    main()
