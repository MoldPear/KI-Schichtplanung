"""Reaudit completed C9/C10 exports and select an explicit operational tradeoff.

No solver reruns. Branches are independent (home branch only, unchanged IDs).
The selection examines 16 combinations of two already solved plans, subject to
at least90% coverage, then minimum gaps, role gaps, quantity and wages. It is not
a global optimization claim or a change to the quantity planning engine.
"""
from copy import deepcopy
from datetime import datetime,timezone
from itertools import product
from pathlib import Path
from time import perf_counter
import ast,hashlib,json,sys,unittest
import engine as en
import scenario as sc
import personnel_scenarios as ps
import role_strategy as rs
import run_personnel as rp
from compare_roles import read,serialize,export
from audit_roles import check
from audit_hybrid import check_pair
from hybrid_analysis import gap_blocks
from run import csv_write,digest


def functions(text):
    return {x.name:ast.dump(x,include_attributes=False) for x in ast.parse(text).body if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef))}


def main():
    source=sc.HERE/sys.argv[1];proof=read(source/'integrity.json');assert not proof['changed'] and not proof['preexisting_experiment_files_changed']
    old=(source/'runner_before_report_fix.py').read_text(encoding='utf8');current=(sc.HERE/'run_personnel.py').read_text(encoding='utf8')
    a,b=functions(old),functions(current);assert a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==['report']
    original,forecast=sc.load();rows=en.demand_rows(forecast,6);results={};variants={};count=0
    import test_final_personnel
    with (source/'report_fix_tests.txt').open('x',encoding='utf8') as f:tests=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_final_personnel))
    assert tests.wasSuccessful()
    for name in ['C9_availability_reserve','C10_reduced_confirmed']:
        sub=source/name;p=read(sub/'personnel.json');credits=read(sub/'leave_credits.json');gg=[rs.from_row(x) for x in read(sub/'held_reserve.json')]
        records={}
        for path in sub.glob('*.json'):
            value=read(path)
            if isinstance(value,dict) and 'plan' in value:records[value['name']]=value
        for stem in ['greedy','cp_quantity']:check(records[stem],p,credits,rows)
        check_pair(records['greedy'],records['greedy_hybrid'],p,credits,rows);check_pair(records['cp_quantity'],records['cp_hybrid'],p,credits,rows)
        for stem,r in records.items():
            if not stem.endswith(('_bounded','_additions')):continue
            parent='greedy_hybrid' if stem.startswith('greedy') else 'cp_hybrid'
            floor=records[parent] if stem.endswith('_additions') else records[stem.rsplit('_',1)[0]+'_additions']
            previous=deepcopy(r['independent_repair']);check(r,p,credits,rows,base=records[parent],floor=floor);assert previous==r['independent_repair']
        for stem,r in records.items():results[name+'_'+stem]=r
        changes=read(sub/('changes_from_original.json' if name.startswith('C10') else 'changes_from_experiment_baseline.json'))
        variants[name]=dict(people=p,guards=gg,result=records['cp_hybrid'],repairs={k:v for k,v in records.items() if k.startswith('cp_hybrid_')},changes=changes)
        count+=len(records)
    text=rp.report(source,variants,results,read(source/'removed_optional_changes.json'))
    text+='\nC10 deltas are cumulative against ORIGINAL, including older experiment assumptions. C10 is a warm confirmation with greater search history. The report-only KeyError was fixed without rerunning a solver; all26 exported plans were independently reaudited.\n'
    with (source/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf8') as f:f.write(text)
    after=sc.protected();before=read(source/'protected_before.json');changed=[k for k in set(before)|set(after) if before.get(k)!=after.get(k)];assert not changed
    catalog=read(source/'preexisting_experiment_hashes.json');altered=[k for k,h in catalog.items() if hashlib.sha256((sc.HERE/k).read_bytes()).hexdigest()!=h]
    assert set(altered)=={'run_personnel.py','test_final_personnel.py'}
    sc.write_json(source/'verification.json',dict(plans=count,scenarios=2,tests=tests.testsRun,previous_tests=44,all_passed=True,independent_audits=True,legally_released=False,global_weekly_optimality_proven=False))
    sc.write_json(source/'report_finalization.json',dict(report_error_fixed=True,no_solver_reruns=True,plans_independently_reaudited=count,protected_files=len(before),protected_changed=changed,
        authorized_experiment_code_changes=altered,runner_only_changed_function='report',original_runner_backup='runner_before_report_fix.py',original_failure_preserved=True))
    # Construct a second plan on exactly the reduced C10 data, so the modest
    # quantity-vs-mandatory-coverage tradeoff can be reviewed explicitly.
    folder=sc.HERE/'operational_personnel_runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');sub=folder/'R11_operational_selection';sub.mkdir(parents=True)
    print(json.dumps(dict(event='selection_start',folder=str(folder))),flush=True)
    selection_catalog={p.relative_to(sc.HERE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(folder)}
    parents={name:read(source/name/'cp_hybrid.json') for name in variants};p=ps.clean(variants['C10_reduced_confirmed']['people']);credits=read(source/'C10_reduced_confirmed/leave_credits.json');gg=variants['C10_reduced_confirmed']['guards']
    for parent in parents.values():check(parent,p,credits,rows)
    alternatives=[]
    for combo in product(parents,repeat=4):
        plan=[rs.from_row(r) for branch,name in zip(sc.OPEN,combo) for r in parents[name]['plan'] if r['branch_id']==branch]
        metrics=en.metrics(rows,plan,p)[0]['All']
        if metrics['coverage_ratio']>=.9:alternatives.append((combo,plan,metrics))
    combo,plan,mm=min(alternatives,key=lambda t:(t[2]['minimum_gap_hours'],t[2]['role_gap_hours'],t[2]['uncovered_hours'],t[2]['wage_cost_eur']))
    selected=dict(zip(sc.OPEN,combo));selection_started=perf_counter();en.prepare_people(p);assert ps.plan_ok(plan,p,credits,gg)
    sc.write_json(folder/'selection_alternatives.json',[dict(branch_sources=dict(zip(sc.OPEN,c)),metrics=m) for c,_,m in alternatives])
    for filename in ['personnel.json','leave_credits.json','held_reserve.json','changes_from_original.json']:
        with (sub/filename).open('xb') as f:f.write((source/'C10_reduced_confirmed'/filename).read_bytes())
    manifest=deepcopy(read(source/'C10_reduced_confirmed/manifest.json'));manifest.update(comparison='Selection among16 existing independent-branch combinations under identical reduced C10 data, >=90% quantity floor, then minimum/role/quantity/wage. No new solver; inherited greater search history.',branch_sources=selected,prior_incumbent_hash=digest([d.key for d in plan]),no_new_solver_calls=True)
    sc.write_json(sub/'manifest.json',manifest);sc.write_json(folder/'manifest.json',dict(source=str(source),branch_sources=selected,no_new_solver_calls=True,enumerated_combinations=16,global_weekly_optimality_proven=False))
    info=dict(status='FEASIBLE',seconds=sum(r['search']['seconds'] for r in parents.values()),inherited_source_seconds=True,no_new_solver_calls=True,branch_sources=selected,global_weekly_optimality_proven=False)
    base,cv=serialize('cp_hybrid',rows,plan,p,credits,gg,info);export(sub,base,cv);exported={'cp_hybrid':base}
    for case,ids in sc.SCENARIOS.items():
        absent={i:[(3600,5040)] for i in ids}
        for scope in ['additions','bounded']:
            duties=[];locked=[];movable=[];branchinfo={}
            for branch,name in selected.items():
                r=read(source/name/f'cp_hybrid_{case}_{scope}.json');keys={x['key'] for x in parents[name]['plan'] if x['branch_id']==branch}
                duties +=[rs.from_row(x) for x in r['plan'] if x['branch_id']==branch]
                locked +=[k for k in r['protection']['protected_keys'] if k in keys];movable +=[k for k in r['protection']['movable_keys'] if k in keys]
                if branch in r['search'].get('branches',{}):branchinfo[branch]=r['search']['branches'][branch]
            protection=dict(protected_keys=sorted(locked),movable_keys=sorted(movable),max_changed_original=0 if scope=='additions' else 2)
            floor=base if scope=='additions' else exported[f'cp_hybrid_{case}_additions']
            r,cv=serialize(f'cp_hybrid_{case}_{scope}',rows,duties,p,credits,gg,dict(status='FEASIBLE',seconds=sum(v.get('method_seconds',v.get('seconds',0)) for v in branchinfo.values()),branches=branchinfo,no_new_solver_calls=True),absent=absent,base=base,floor=floor,protection=protection)
            export(sub,r,cv);exported[r['name']]=r
    for stem in ['greedy_hybrid']+[f'greedy_hybrid_{case}_{scope}' for case in sc.SCENARIOS for scope in ['additions','bounded']]:
        r=read(source/'C10_reduced_confirmed'/(stem+'.json'));floor=None;base_g=None
        if stem!='greedy_hybrid':
            base_g=exported['greedy_hybrid'];floor=base_g if stem.endswith('_additions') else exported[stem.rsplit('_',1)[0]+'_additions']
        check(r,p,credits,rows,base=base_g,floor=floor);cv=en.coverage(rows,[rs.from_row(x) for x in r['plan']],r.get('absent',{}));export(sub,r,cv);exported[stem]=r
    for name,r in exported.items():
        rr=read(sub/(name+'.json'))
        if name in ['cp_hybrid','greedy_hybrid']:check(rr,p,credits,rows);continue
        parent='greedy_hybrid' if name.startswith('greedy') else 'cp_hybrid';floor=exported[parent] if name.endswith('_additions') else exported[name.rsplit('_',1)[0]+'_additions']
        check(rr,p,credits,rows,base=exported[parent],floor=floor);assert rr['independent_repair']==r['independent_repair']
    candidates=en.candidates(p,gg,en.anchors(),credits)
    assert digest([d.key for d in candidates])==manifest['candidate_hash']
    diagnosis,capacity=ps.gap_analysis(base,p,credits,gg,candidates,rows)
    csv_write(sub/'gap_diagnosis.csv',diagnosis);csv_write(sub/'gap_blocks.csv',gap_blocks(base,rows));sc.write_json(sub/'capacity_bounds.json',capacity);rp.excel_mapping(sub,ps.clean(p),original)
    sc.write_json(sub/'verification.json',dict(plans=len(exported),all_passed=True,independent_audits=True,no_new_solver_calls=True))
    sc.write_json(folder/'verification.json',dict(plans=len(exported),scenarios=1,distinct_new_personnel_datasets=0,all_passed=True,tests_inherited=48,global_weekly_optimality_proven=False))
    after=sc.protected();changed=[k for k in set(before)|set(after) if before.get(k)!=after.get(k)]
    altered=[k for k,h in selection_catalog.items() if hashlib.sha256((sc.HERE/k).read_bytes()).hexdigest()!=h]
    sc.write_json(folder/'integrity.json',dict(protected_files=len(before),changed=changed,preexisting_experiment_files_changed=altered,seconds=perf_counter()-selection_started,no_git_commands=True));assert not changed and not altered
    print(json.dumps(dict(event='selected',folder=str(folder),branch_sources=selected,metrics=mm,cases={case:exported[f'cp_hybrid_{case}_bounded']['independent_repair'] for case in sc.SCENARIOS})),flush=True)


if __name__=='__main__':sys.stdout.reconfigure(encoding='utf8');main()
