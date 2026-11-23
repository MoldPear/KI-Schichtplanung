"""Final availability sensitivity and a concrete late-Wednesday reserve.

The wider sensitivity is deliberately separated from a minimal recommendation.
All offers are finite shift families, not blanket 24/7 availability. The reduced
confirmation reuses a verified incumbent; this extra search history is disclosed.
"""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime,timezone
from time import perf_counter
import argparse,hashlib,json,sys,traceback,unittest
import scenario as sc
import engine as en
import personnel_scenarios as ps
import role_strategy as rs
import run_personnel as rp
import run_target_personnel as target
from compare_roles import read
from run import csv_write,digest


def late_reserve(people,changes,gg):
    p=ps.clean(people);gg=list(gg)
    for index,d in enumerate(gg):
        if d.employee=='M0033' and d.start//1440==2 and d.net==180:
            # Cover the reporting interval from noon, rather than only the
            # previous search's particular 13:00 residual. Same reserve hours.
            if not en.contains(sc.weekly(p[d.employee]),3600,3780):
                ps.window(p,d.employee,2,720,900,changes,'Align existing three-hour Wednesday reserve with illness start at12:00; unchanged reserve net hours')
            gg[index]=replace(d,start=3600,end=3780,breaks=())
    i='M0167';a=p[i]['attributes']
    assert a['geburtsdatum'][:10]<='2008-11-16' and a['arbeit_auf_abruf']=='Nein' and a['flex_obergrenze_stunden']==9
    ps.window(p,i,2,1140,1380,changes,'Explicit held Wednesday 19-23 reserve for measured F04 triple-outage quantity deficit; unchanged 9h ceiling')
    duty=en.Duty(i,'F04','SERVICE',2*1440+1140,2*1440+1380)
    assert duty.role in en.qualified(p[i])
    return p,gg+[duty]


def cumulative_deltas(original,people):
    """Include the older 48 windows/13 trainings/7 ceilings in pruning too."""
    changes=[]
    for i,p in people.items():
        for field,value in p['attributes'].items():
            old=original[i]['attributes'][field]
            if old!=value:
                assert field in ['flex_obergrenze_stunden','bereitschaft_nachtschicht','wochenendverfuegbar_grundsaetzlich']
                changes.append(dict(employee_id=i,sheet='Mitarbeitende',action='attribute',field=field,old=old,new=value,reason='Cumulative synthetic assumption versus original personnel workbook'))
        oldq={x['qualifikation_code']:x for x in original[i]['details']['Qualifikationen']}
        for q in p['details']['Qualifikationen']:
            old=oldq.get(q['qualifikation_code']);strip=lambda r:{k:v for k,v in r.items() if not k.startswith('experiment_')}
            if old is not None and strip(old)==strip(q):continue
            changes.append(dict(employee_id=i,sheet='Qualifikationen',action='append' if old is None else 'update',old=deepcopy(old),new=deepcopy(q),reason='Cumulative hypothetical independently competent qualification'))
        old=deepcopy(original[i]['details'].get(ps.AV,[]));new=[]
        key=lambda r:tuple((k,v) for k,v in r.items() if not k.startswith('experiment_'))
        for r in p['details'].get(ps.AV,[]):
            same=next((x for x in old if dict(key(x))==dict(key(r))),None)
            if same is not None:old.remove(same)
            else:new.append(deepcopy(r))
        for r in new:
            match=next((x for x in old if x['wochentag']==r['wochentag']),None)
            if match is not None:old.remove(match)
            changes.append(dict(employee_id=i,sheet=ps.AV,action='append' if match is None else 'update',old=match,new=r,reason='Cumulative finite synthetic availability offer; subject to real consent'))
        assert not old,(i,old)
    return changes


def main():
    ap=argparse.ArgumentParser();ap.add_argument('source');ap.add_argument('--seconds',type=float,default=60);ap.add_argument('--role-seconds',type=float,default=5);ap.add_argument('--repair-seconds',type=float,default=15);ap.add_argument('--offers',type=int,default=64)
    args=ap.parse_args();source=sc.HERE/args.source;assert read(source/'verification.json')['all_passed'] and not read(source/'integrity.json')['changed']
    folder=sc.HERE/'final_personnel_runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');folder.mkdir(parents=True)
    print(json.dumps(dict(event='start',folder=str(folder))),flush=True)
    protected=sc.protected();catalog={p.relative_to(sc.HERE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(folder)}
    sc.write_json(folder/'protected_before.json',protected);sc.write_json(folder/'preexisting_experiment_hashes.json',catalog)
    started=perf_counter();variants={};results={}
    try:
        import test_final_personnel
        with (folder/'tests.txt').open('x',encoding='utf8') as f:
            tests=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_final_personnel))
        assert tests.wasSuccessful()
        original,forecast=sc.load();base=read(ps.SOURCE/'personnel.json');credits=read(ps.SOURCE/'leave_credits.json');rows=en.demand_rows(forecast,6)
        before=read(source/'T8_reduced_confirmed/cp_hybrid.json');p=read(source/'T8_reduced_confirmed/personnel.json');c=read(source/'T8_reduced_confirmed/changes_from_experiment_baseline.json')
        gg=[rs.from_row(x) for x in read(source/'T8_reduced_confirmed/held_reserve.json')]
        p,gg=late_reserve(p,c,gg)
        p,selected=ps.propose_windows(p,[rs.from_row(x) for x in before['plan']],rows,credits,gg,c,args.offers,False)
        sc.write_json(folder/'manifest.json',dict(source=str(source),arguments=vars(args),new_offers=len(selected),
            code_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')},
            late_reserve='M0167 Wed19-23 SERVICE; weekly cap9 unchanged, regular work must fit within remaining5h',
            comparison='C9 fresh Greedy start and common 60s/branch; C10 confirmation explicitly warm-started from verified C9 plan after pruning, extra search history disclosed'))
        def execute(name,person,changes,guardlist,warm=None,delta_origin='experiment_baseline'):
            reference=target.validate_consents(base,person,changes)
            snap,guard,r,rep,cap=rp.run_variant(folder,name,person,changes,True,reference,credits,forecast,args,results,guard_override=guardlist,warm_override=warm,delta_origin=delta_origin)
            variants[name]=dict(people=snap,guards=guard,result=r,repairs=rep,capacity=cap,changes=deepcopy(changes),extended=True)
            rp.excel_mapping(folder/name,snap,original)
            return variants[name]
        v=execute('C9_availability_reserve',p,c,gg)
        tested=[v['result']]+list(v['repairs'].values());c=cumulative_deltas(original,v['people'])
        p,c,removed=rp.prune(original,v['people'],c,tested,credits,gg)
        p,c,adjust=target.trim_caps(p,c,tested,credits,gg);c=target.compact_attributes(c)
        en.prepare_people(p);assert all(ps.plan_ok([rs.from_row(x) for x in r['plan']],p,credits,gg) for r in tested)
        sc.write_json(folder/'removed_optional_changes.json',removed);sc.write_json(folder/'trimmed_cap_increments.json',adjust)
        v=execute('C10_reduced_confirmed',p,c,gg,[rs.from_row(x) for x in v['result']['plan']],delta_origin='original')
        person=ps.clean(v['people']);en.prepare_people(person);cc=en.candidates(person,gg,en.anchors(),credits)
        local={};rp.repair_all(folder/'C10_reduced_confirmed','greedy_hybrid',results['C10_reduced_confirmed_greedy_hybrid'],person,credits,gg,cc,rows,args.repair_seconds,local)
        for key,r in local.items():
            results['C10_reduced_confirmed_'+key]=r
            rr=read(folder/'C10_reduced_confirmed'/(key+'.json'));floor=results['C10_reduced_confirmed_greedy_hybrid'] if key.endswith('_additions') else local[key.rsplit('_',1)[0]+'_additions']
            rp.check(rr,v['people'],credits,rows,base=results['C10_reduced_confirmed_greedy_hybrid'],floor=floor);assert rr['independent_repair']==r['independent_repair']
        csv_write(folder/'summary.csv',[dict(name=n,branch=b,**m,status=r['search']['status'],seconds=r['search']['seconds']) for n,r in results.items() for b,m in r['metrics'].items()])
        text=rp.report(folder,variants,results,removed)
        text+='\nC10 uses the independently validated C9 incumbent after removing unnecessary data changes, then another common per-branch CP search budget. It is a confirmation with additional search history, not an independent equal-total-budget causal comparison. C9 is the fresh-start comparison. C10 changes_from_original.json is cumulative versus ORIGINAL, including pruning of the older experiment assumptions; its delta count is not additional versus the previous experiment basis.\n'
        with (folder/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf8') as f:f.write(text)
        sc.write_json(folder/'verification.json',dict(plans=len(results),scenarios=2,tests=tests.testsRun,previous_tests=44,all_passed=True,independent_audits=True,legally_released=False,global_weekly_optimality_proven=False))
        print(text,flush=True)
    except Exception:sc.write_json(folder/'failure.json',dict(traceback=traceback.format_exc()));raise
    finally:
        after=sc.protected();changed=[k for k in set(protected)|set(after) if protected.get(k)!=after.get(k)]
        altered=[n for n,h in catalog.items() if not (sc.HERE/n).is_file() or hashlib.sha256((sc.HERE/n).read_bytes()).hexdigest()!=h]
        sc.write_json(folder/'integrity.json',dict(protected_files=len(protected),changed=changed,preexisting_experiment_files_changed=altered,seconds=perf_counter()-started,no_git_commands=True));assert not changed and not altered


if __name__=='__main__':sys.stdout.reconfigure(encoding='utf8');main()
