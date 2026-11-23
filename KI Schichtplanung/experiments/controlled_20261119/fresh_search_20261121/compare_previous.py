"""Read-only comparison, intentionally separate from fresh search workers."""
from pathlib import Path
from collections import Counter
import sys,json,pickle,hashlib
HERE=Path(__file__).resolve().parent; ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'src'))
from restaurant_planning.optimization.role_refinement import geometry
from restaurant_planning.optimization.personnel_basis import from_export
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.eligibility import eligibility


def main():
    with (HERE/'fresh_inputs.pkl').open('rb') as f: p=pickle.load(f)
    prior=ROOT/'experiments/controlled_20261119/integration_20261121/run_final_30s'
    fresh=json.loads((prior/'fresh_plan.json').read_text(encoding='utf8'))
    confirmed=json.loads((prior/'confirmed_plan.json').read_text(encoding='utf8'))
    archive=ROOT/'experiments/controlled_20261119/final_personnel_runs/20261119T222046_209031Z/C10_reduced_confirmed/cp_hybrid.json'
    saved=json.loads(archive.read_text(encoding='utf8'))
    reference=[from_export(r) for r in saved['plan']]
    keys={a.key for a in p['assignments']}; geometries={geometry(a) for a in p['assignments']}
    addition={}; missing=[]
    for a in reference:
        if geometry(a) not in geometries:
            missing.append(dict(employee=a.employee,branch=a.shift.branch,start=a.shift.start.isoformat(),
                end=a.shift.end.isoformat(),breaks=a.shift.breaks,hours=a.shift.minutes/60,
                reason='start off 30-minute grid' if a.shift.start.minute%30 else 'break/end template absent'))
        from dataclasses import replace
        for role in sorted({a.role}|set(p['policy']['role_requirements'])):
            b=replace(a,role=role)
            if eligibility(p['employees'][a.employee],b.shift,b.role,p['policy'],p['now'],p['context']) is None:
                if b.key not in keys: addition[b.key]=b
    def stats(result):
        return dict(metrics=result['metrics'],branches=[dict(branch=b['branch'],stage_values=b['stage_values'],
            stages=[{k:s.get(k) for k in ['stage','status','time_limit_seconds','elapsed_seconds','complete_hint','objective','best_bound','branches','conflicts','solution_info']} for s in b['stage_diagnostics']])
            for b in result['branch_solver_statistics']])
    canonical={(geometry(a),a.role) for a in p['assignments']}
    output=dict(common_inputs=dict(people=173,demand=4198,reserve=57,extra_start_gap_minutes=0,adult_rest_minutes=660),
        native_candidates=len(keys),native_geometries=len(geometries),
        confirmed_additional_assignment_keys=len(addition),confirmed_total_candidate_count=len(keys|set(addition)),
        confirmed_new_feasible_role_geometries=len({(geometry(a),a.role) for a in addition.values()}-canonical),
        reference_duties=len(reference),reference_geometries_absent_from_native=len(missing),
        absent_reference_duty_hours=sum(r['hours'] for r in missing),missing_reference_geometries=missing,
        absent_by_reason=dict(Counter(r['reason'] for r in missing)),
        original_search_parameters=dict(workers=1,seed=42,presolve=False,linearization_level=0,
            branching='HINT_SEARCH',branch_budget_seconds=30,phase_shares=[.55,.15,.30],neighborhood_seconds=0),
        fresh=stats(fresh),confirmed=stats(confirmed),
        inference='The prior comparison changed incumbent and added assignment-key aliases. All reference duty geometries already existed; aliases add symmetry rather than missing shifts.',
        no_search_executed=True,no_warm_start_exported=True)
    with (HERE/'PREVIOUS_RUN_CANONICAL_COMPARISON.json').open('x',encoding='utf8') as f: json.dump(output,f,ensure_ascii=False,indent=2,default=str)
    print(json.dumps({k:v for k,v in output.items() if k not in {'fresh','confirmed','missing_reference_geometries'}},ensure_ascii=False),flush=True)

if __name__=='__main__': main()
