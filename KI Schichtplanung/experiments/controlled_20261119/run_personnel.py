"""k=6 personnel experiments, with unchanged planning engine and independent audit."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from time import perf_counter
import argparse,hashlib,json,math,sys,traceback,unittest
import scenario as sc
import engine as en
import hybrid as hy
import role_strategy as rs
import personnel_scenarios as ps
from compare_roles import read,serialize,export
from audit_roles import check
from audit_hybrid import check_pair
from hybrid_analysis import gap_blocks
from run import csv_write,digest


def repair_all(folder,prefix,base,people,credits,gg,candidates,rows,seconds,results):
    chosen=[rs.from_row(r) for r in base['plan']];anchors=en.anchors()
    for case,ids in sc.SCENARIOS.items():
        absent={i:[(3600,5040)] for i in ids};aa=[];bb=[];ais={};bis={};locked=[];movable=[]
        affected={d.branch for d in chosen if d.employee in ids and en.overlaps(d.start,d.end,3600,5040)}
        for branch in sc.OPEN:
            old=[d for d in chosen if d.branch==branch]
            if branch not in affected:aa+=old;bb+=old;locked +=[d.key for d in old];continue
            rr=[r for r in rows if r[0]==branch];cc=[d for d in candidates if d.branch==branch];guard=[d for d in gg if d.branch==branch]
            explicit=[d for d in anchors if d.branch==branch]
            promise=next((d for d in sorted(old,key=lambda d:(d.start,d.employee)) if d.start>3480 and d.employee not in ids and d.key not in {v.key for v in explicit}),None)
            if promise:explicit.append(promise)
            (add,ai),(bounded,bi)=rs.repair(rr,cc,old,people,credits,guard,absent,seconds,explicit)
            aa+=add;bb+=bounded;ais[branch]=ai;bis[branch]=bi;locked+=bi['protected_keys'];movable+=bi['movable_keys']
        for scope,plan,details in [('additions',aa,ais),('bounded',bb,bis)]:
            info=dict(status='FEASIBLE' if all(v['status'] in ['FEASIBLE','OPTIMAL'] for v in details.values()) else 'FALLBACK',
                seconds=sum(v.get('method_seconds',v['seconds']) for v in details.values()),branches=details,global_weekly_optimality_proven=False)
            protection=dict(protected_keys=[d.key for d in chosen] if scope=='additions' else sorted(locked),
                movable_keys=[] if scope=='additions' else sorted(movable),max_changed_original=0 if scope=='additions' else 2)
            floor=base if scope=='additions' else results[f'{prefix}_{case}_additions']
            r,cv=serialize(f'{prefix}_{case}_{scope}',rows,plan,people,credits,gg,info,absent=absent,base=base,floor=floor,protection=protection)
            export(folder,r,cv);results[r['name']]=r
            print(json.dumps(dict(event='repair',name=r['name'],**r['independent_repair'])),flush=True)


def run_variant(folder,name,people,changes,extended,base_people,credits,forecast,args,results,guard_override=None,warm_override=None,delta_origin='experiment_baseline'):
    sub=folder/name;sub.mkdir();people=ps.clean(people);snapshot=ps.clean(people);gg=list(guard_override) if guard_override is not None else ps.guards(people,extended)
    ps.invariants(base_people,people,credits,gg);rows=en.demand_rows(forecast,6);anchors=en.anchors()
    assert delta_origin in ['experiment_baseline','original']
    sc.write_json(sub/'personnel.json',snapshot);sc.write_json(sub/f'changes_from_{delta_origin}.json',changes)
    sc.write_json(sub/'leave_credits.json',credits);sc.write_json(sub/'held_reserve.json',[d.row() for d in gg])
    started=perf_counter();candidates=en.candidates(people,gg,anchors,credits);candidate_seconds=perf_counter()-started
    sc.write_json(sub/'manifest.json',dict(k=6,forecast_hash=digest(forecast),demand_hash=digest(rows),personnel_hash=digest(snapshot),
        employee_ids=sorted(snapshot),candidate_hash=digest([d.key for d in candidates]),candidate_count=len(candidates),candidate_seconds=candidate_seconds,
        arguments=vars(args),reserve_hours=sum(d.net for d in gg)/60,unchanged_engine_sha256=hashlib.sha256((sc.HERE/'engine.py').read_bytes()).hexdigest(),
        comparison='Same people/candidates/anchors/reserve/rules for Greedy and CP-SAT; identical per-branch CP budget across fresh scenarios; '+('Greedy provides warm start, no previous scenario plan imported' if warm_override is None else 'Confirmation additionally reuses a validated prior CP incumbent; total search history is greater and disclosed'),
        personnel_delta_origin=delta_origin,prior_incumbent_hash=digest([d.key for d in warm_override]) if warm_override is not None else None,
        global_weekly_optimality_proven=False,synthetic_assumptions=True))
    greedy,gi=en.greedy(rows,candidates,anchors,people,credits,gg)
    gr,cv=serialize('greedy',rows,greedy,people,credits,gg,gi);export(sub,gr,cv);results[name+'_greedy']=gr
    gp,gri=hy.postprocess(rows,greedy,people,credits,gg,anchors,args.role_seconds)
    grh,cv=serialize('greedy_hybrid',rows,gp,people,credits,gg,dict(status='GREEDY',seconds=gi['seconds']+gri['seconds'],roles=gri))
    check_pair(gr,grh,people,credits,rows);export(sub,grh,cv);results[name+'_greedy_hybrid']=grh
    warm=greedy
    if warm_override is not None:
        assert ps.plan_ok(warm_override,people,credits,gg)
        def quality(ds):
            m=en.metrics(rows,ds,people)[0]['All']
            return (m['uncovered_hours'],m['role_gap_hours'],m['wage_cost_eur'])
        if quality(warm_override)<=quality(greedy):warm=warm_override
    cp=[];infos={}
    for branch in sc.OPEN:
        rr=[r for r in rows if r[0]==branch];cc=[d for d in candidates if d.branch==branch];ff=[d for d in anchors if d.branch==branch];guard=[d for d in gg if d.branch==branch]
        pp,ii=en.optimize_branch(branch,rr,cc,ff,people,credits,guard,[d for d in warm if d.branch==branch],args.seconds)
        cp+=pp;infos[branch]=ii
        print(json.dumps(dict(event='weekly_branch',scenario=name,branch=branch,metrics=en.metrics(rr,pp,people)[0]['All'],status=ii['status'],seconds=ii['seconds'])),flush=True)
    info=dict(status='FEASIBLE' if all(v['status'] in ['FEASIBLE','OPTIMAL'] for v in infos.values()) else 'FALLBACK_GREEDY',
        seconds=sum(v['seconds'] for v in infos.values()),branches=infos,global_weekly_optimality_proven=False)
    old,cv=serialize('cp_quantity',rows,cp,people,credits,gg,info);export(sub,old,cv);results[name+'_cp_quantity']=old
    pp,ri=hy.postprocess(rows,cp,people,credits,gg,anchors,args.role_seconds)
    result,cv=serialize('cp_hybrid',rows,pp,people,credits,gg,dict(status=info['status'],seconds=info['seconds']+ri['seconds'],planning=info,roles=ri,global_weekly_optimality_proven=False))
    check_pair(old,result,people,credits,rows);export(sub,result,cv);results[name+'_cp_hybrid']=result
    print(json.dumps(dict(event='scenario_result',scenario=name,changes=len(changes),greedy=grh['metrics']['All'],cp_sat=result['metrics']['All'])),flush=True)
    local={};repair_all(sub,'cp_hybrid',result,people,credits,gg,candidates,rows,args.repair_seconds,local)
    for key,r in local.items():results[name+'_'+key]=r
    analysis,capacity=ps.gap_analysis(result,people,credits,gg,candidates,rows)
    csv_write(sub/'gap_diagnosis.csv',analysis);sc.write_json(sub/'capacity_bounds.json',capacity);csv_write(sub/'gap_blocks.csv',gap_blocks(result,rows))
    if name=='S0_control':
        historical=read(ps.SOURCE/'hybrid_k6.json')
        old_analysis,old_capacity=ps.gap_analysis(historical,people,credits,gg,candidates,rows)
        csv_write(folder/'original_678_5h_gap_diagnosis.csv',old_analysis);sc.write_json(folder/'original_capacity_bounds.json',old_capacity)
        csv_write(folder/'original_678_5h_gap_blocks.csv',gap_blocks(historical,rows))
        grouped=defaultdict(lambda:dict(quantity_gap_hours=0,minimum_gap_hours=0,cash_gap_hours=0,kitchen_gap_hours=0,candidate_quantity_bound_hours=0,technical_boundary_gap_hours=0))
        for x in old_analysis:
            key=(x['branch'],sc.DAYS[x['day']],('night_23_06' if x['slot']%96<24 or x['slot']%96>=92 else 'day_06_23'))
            dest=grouped[key]
            for a,b in [('quantity_gap','quantity_gap_hours'),('minimum_gap','minimum_gap_hours'),('cash_gap','cash_gap_hours'),('kitchen_gap','kitchen_gap_hours'),('candidate_quantity_lower_bound','candidate_quantity_bound_hours')]:dest[b]+=x[a]/4
            if x['technical_week_start_fragment']:dest['technical_boundary_gap_hours']+=x['quantity_gap']/4
        csv_write(folder/'original_678_5h_by_branch_day_period.csv',[dict(branch=b,day=d,period=t,**v) for (b,d,t),v in sorted(grouped.items())])
    # All exported plans are read back and independently rechecked, with pairing/floors.
    reread={r['name']:read(sub/(r['name']+'.json')) for key,r in results.items() if key.startswith(name+'_')}
    for stem in ['greedy','cp_quantity']:check(reread[stem],snapshot,credits,rows)
    check_pair(reread['greedy'],reread['greedy_hybrid'],snapshot,credits,rows);check_pair(reread['cp_quantity'],reread['cp_hybrid'],snapshot,credits,rows)
    for key,r in reread.items():
        if key.endswith(('_additions','_bounded')):
            floor=reread['cp_hybrid'] if key.endswith('_additions') else reread[key.rsplit('_',1)[0]+'_additions']
            previous=deepcopy(r['independent_repair']);check(r,snapshot,credits,rows,base=reread['cp_hybrid'],floor=floor);assert previous==r['independent_repair']
    sc.write_json(sub/'verification.json',dict(plans=len(reread),all_passed=True,ids_unchanged=True,independent_rule_audit=True,safe_role_step=True,
        quantity_gaps_are_not_personnel_rule_violations=True,legally_released=False,global_weekly_optimality_proven=False))
    return snapshot,gg,result,local,capacity


def prune(base,people,changes,tested,credits,gg):
    """Remove each delta if ALL already solved week/repair plans remain valid.

    This is a constructive sufficiency test, not proof that any remaining delta
    is globally necessary: another schedule could avoid it.
    """
    p=ps.clean(people);kept=deepcopy(changes);removed=[]
    plans=[[rs.from_row(r) for r in result['plan']] for result in tested]
    for c in list(reversed(kept)):
        i=c['employee_id'];trial=ps.clean(p)
        if c['action']=='append':trial[i]['details'][c['sheet']].remove(c['new'])
        elif c['action']=='update':
            target=trial[i]['details'][c['sheet']];index=target.index(c['new']);target[index]=deepcopy(c['old'])
        else:trial[i]['attributes'][c['field']]=c['old']
        en.prepare_people(trial)
        if all(ps.plan_ok(plan,trial,credits,gg) for plan in plans):
            p=ps.clean(trial);kept.remove(c);removed.append(c)
    return p,kept,removed


def excel_mapping(folder,people,original):
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    source=next((sc.ROOT/'data/raw/Personaldaten').glob('Personalstammdaten*.xlsx'))
    wb=load_workbook(source,read_only=True,data_only=True);tables={s.title:list(s.values) for s in wb};wb.close()
    out=[];append_index={s:len(rr)+1 for s,rr in tables.items()}
    def emit(i,sheet,row,column,old,new,action):
        out.append(dict(employee_id=i,sheet=sheet,cell=f'{get_column_letter(column)}{row}',field=tables[sheet][0][column-1],old=old,new=new,action=action))
    for i,p in people.items():
        for col,field in enumerate(tables['Mitarbeitende'][0],1):
            if p['attributes'].get(field)==original[i]['attributes'].get(field):continue
            row=next(n for n,r in enumerate(tables['Mitarbeitende'],1) if r[0]==i)
            emit(i,'Mitarbeitende',row,col,tables['Mitarbeitende'][row-1][col-1],p['attributes'][field],'update')
        for cat in ['Qualifikationen',ps.AV]:
            fields=tables[cat][0];strip=lambda r:{k:r.get(k) for k in fields}
            old=[strip(r) for r in original[i]['details'].get(cat,[])];new=[strip(r) for r in p['details'].get(cat,[])]
            missing=[r for r in old if r not in new];added=[r for r in new if r not in old]
            for r in added:
                match=next((x for x in missing if x['qualifikation_code']==r['qualifikation_code']),None) if cat=='Qualifikationen' else next((x for x in missing if x['wochentag']==r['wochentag']),None)
                if match:
                    missing.remove(match);row=next(n for n,x in enumerate(tables[cat],1) if x[0]==i and x[1]==list(match.values())[1])
                    for col,k in enumerate(fields,1):
                        if r[k]!=match[k]:emit(i,cat,row,col,tables[cat][row-1][col-1],r[k],'update')
                else:
                    row=append_index[cat];append_index[cat]+=1
                    for col,k in enumerate(fields,1):emit(i,cat,row,col,None,r[k],'append_row')
            assert not missing,(i,cat,missing)
    csv_write(folder/'excel_changes_cumulative.csv',out)
    sc.write_json(folder/'excel_changes_cumulative.json',dict(source=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        scope='Cumulative from ORIGINAL Excel-derived data, INCLUDING all preexisting experiment deltas; not only this task',
        cells=out,append_rows_are_proposed_only=True,reserve_note='Availability is not a reserve booking. Hold the exported held_reserve.json as separate planning input; original workbook has no reserve worksheet. Do not alter Regeln, leave, school, call agreements or youth protection.'))


def report(folder,variants,results,removed):
    lines=['A. Tatsächlich erreichte Wochenabdeckung; k=6 unverändert, Bedarf 4198h, 173 IDs',
           'Alle neuen CP-Wochenpläne frisch gerechnet; gleiches Zeitbudget je Filiale, Greedy-Warmstart, kein Übernehmen vorheriger Szenariopläne. Kein globaler Optimalitätsnachweis.']
    for name,v in variants.items():
        r=v['result'];m=r['metrics']['All'];g=results[name+'_greedy_hybrid']['metrics']['All']
        lines.append(f"{name}: CP {100*m['coverage_ratio']:.2f}% ({m['covered_hours']:.2f}h), offen {m['uncovered_hours']:.2f}h; Greedy+Rollen {100*g['coverage_ratio']:.2f}%, CP-Vorteil {m['covered_hours']-g['covered_hours']:.2f}h; Kosten {m['wage_cost_eur']:.2f} EUR; Netto {m['net_hours']:.2f}h; Reserve {sum(d.net for d in v['guards'])/60:.2f}h; Zeit {r['search']['seconds']:.2f}s; Status {r['search']['status']}; zusätzliche Personaldeltas {len(v['changes'])}.")
    best=max(variants,key=lambda n:(variants[n]['result']['metrics']['All']['covered_hours'],-variants[n]['result']['metrics']['All']['role_gap_hours'],-len(variants[n]['changes'])))
    lines+=['B. Kassen-/Küchen-/Mindestbesetzungslücken je Filiale (Stunden)']
    for name,v in variants.items():
        for b,m in v['result']['metrics'].items():lines.append(f"{name} {b}: KASSE {m['cash_gap_hours']:.2f}; KUECHE {m['kitchen_gap_hours']:.2f}; Minimum {m['minimum_gap_hours']:.2f}; Menge {m['uncovered_hours']:.2f}.")
    lines+=['C. Krankheitsvertretung relativ zum jeweiligen Grundplan (Personal/Rollen/Mindeststunden zusätzlich)']
    for name,v in variants.items():
        for case in sc.SCENARIOS:
            a=v['repairs'][f'cp_hybrid_{case}_additions']['independent_repair'];b=v['repairs'][f'cp_hybrid_{case}_bounded']['independent_repair']
            full=all(b[k]==0 for k in ['additional_staff_gap_hours','additional_role_gap_hours','additional_minimum_gap_hours'])
            lines.append(f"{name} {case}: Ergänzungen {a['additional_staff_gap_hours']:.2f}/{a['additional_role_gap_hours']:.2f}/{a['additional_minimum_gap_hours']:.2f}; begrenzt {b['additional_staff_gap_hours']:.2f}/{b['additional_role_gap_hours']:.2f}/{b['additional_minimum_gap_hours']:.2f}; {'vollständig wiederhergestellt' if full else 'teilweise wiederhergestellt'}, {b['changed_original_duties']} Grunddienste geändert.")
    lines+=['D. Konkrete Mitarbeiteränderungen des Szenarios mit höchster gemessener Mengenabdeckung: '+best]
    for c in variants[best]['changes']:
        if c['sheet']=='Qualifikationen':desc=f"{c['new']['qualifikation_code']} Niveau {(c['old'] or {}).get('niveau','fehlt')} -> {c['new']['niveau']}"
        elif c['action']=='append':desc=f"{c['new']['wochentag']} {c['new']['verfuegbar_ab']}–{c['new']['verfuegbar_bis']} (Folgetag {c['new']['bis_folgetag']})"
        elif c['action']=='attribute':desc=f"{c['field']}: {c['old']} -> {c['new']}"
        else:desc=f"{c['new']['wochentag']}: {c['old']['verfuegbar_ab']}–{c['old']['verfuegbar_bis']} -> {c['new']['verfuegbar_ab']}–{c['new']['verfuegbar_bis']}, Folgetag {c['new']['bis_folgetag']}"
        lines.append(f"{c['employee_id']} {c['sheet']}: {desc}.")
    lines+=['E. Unverzichtbar / optional',f"{len(removed)} zusätzliche Deltas wurden als für sämtliche bereits gefundenen Pläne entbehrlich entfernt. Verbleibende Deltas sind für diese konkreten geprüften Pläne benötigt; globale Unverzichtbarkeit oder mathematische Minimalität ist nicht bewiesen.",
        'Die bereits bestehende Experimentbasis enthält ihrerseits 48 Verfügbarkeitszeilen, 13 Qualifikationsanpassungen und 7 Vertragsobergrenzenänderungen gegenüber Original. Diese sind nicht stillschweigend Originalbestand.',
        'F. Spätere Excel-Übernahme: pro Szenario excel_changes_cumulative.csv/json mit exakten Blättern, Zelladressen, Alt-/Neuwerten einschließlich bisheriger Basisänderungen. Original nur gelesen. Reserve separat als gehaltene Dienste exportiert, nicht mit Verfügbarkeit gleichsetzen.',
        'G. Empfehlung / Grenzen',f"Höchste gemessene Mengenabdeckung: {best}. Eine Projektübernahme erfordert zusätzlich akzeptable Pflichtrollen, reparierbare Krankheitsfälle und Nachbarwochen-/Vertragsprüfung; kein unvollständiger Plan ist freigabefähig."]
    for threshold in [.9,.95,1.]:
        reached=[n for n,v in variants.items() if v['result']['metrics']['All']['coverage_ratio']>=threshold]
        lines.append(f"Schwelle {100*threshold:.0f}%: {', '.join(reached) if reached else 'in keinem getesteten Szenario erreicht'}.")
    lines+=['Technische Grenze unverändert: Montag F02 00–02 und F04 00–01 sind kürzer als die Mindestdienstlänge; mindestens 6h Mindest-/Rollenfehlstunden ohne korrekt modellierten Vorwochendienst. Keine Schutzregel wurde aufgeweicht.',
        'Kandidatenuntergrenzen in gap_diagnosis.csv gelten nur für dieses Raster/Profil. Verbleibende Lücken ohne solche Untergrenze können Budgetkonkurrenz, feste Anker oder endliche Suche sein und beweisen keinen Personalmangel.',
        'Personalkosten sind Grundplan-Arbeitslohn, keine Vollkosten; gehaltene Reserve und nominaler Krankenlohn werden gesondert exportiert. Alle Exporte unabhängig regel-/deckungsgeprüft. Keine Rechtsfreigabe, kein globales Wochenoptimum.',
        f'Ergebnisse: {folder}']
    return '\n'.join(lines)+'\n'


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--seconds',type=float,default=60);ap.add_argument('--role-seconds',type=float,default=5);ap.add_argument('--repair-seconds',type=float,default=15)
    args=ap.parse_args();assert min(vars(args).values())>0
    folder=sc.HERE/'personnel_runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');folder.mkdir(parents=True)
    print(json.dumps(dict(event='start',folder=str(folder))),flush=True)
    protected=sc.protected();catalog={p.relative_to(sc.HERE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(folder)}
    sc.write_json(folder/'protected_before.json',protected);sc.write_json(folder/'preexisting_experiment_hashes.json',catalog)
    started=perf_counter();results={};variants={};removed=[]
    try:
        import test_personnel
        with (folder/'tests.txt').open('x',encoding='utf8') as f:tests=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_personnel))
        assert tests.wasSuccessful()
        original,forecast=sc.load();base=read(ps.SOURCE/'personnel.json');credits=read(ps.SOURCE/'leave_credits.json');rows=en.demand_rows(forecast,6)
        sc.write_json(folder/'manifest.json',dict(source=str(ps.SOURCE),arguments=vars(args),tests=tests.testsRun,forecast_hash=digest(forecast),code_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')},k=6,unchanged_173_ids=True))
        def execute(name,p,c,extended):
            snap,gg,r,rep,cap=run_variant(folder,name,p,c,extended,base,credits,forecast,args,results)
            variants[name]=dict(people=snap,guards=gg,result=r,repairs=rep,capacity=cap,changes=deepcopy(c),extended=extended)
            excel_mapping(folder/name,snap,original)
            return variants[name]
        execute('S0_control',base,[],False)
        p,c=ps.six(base);v=execute('S1_six',p,c,True)
        p=ps.clean(v['people']);c=deepcopy(v['changes']);p,_=ps.propose_windows(p,[rs.from_row(r) for r in v['result']['plan']],rows,credits,v['guards'],c,24,True)
        v=execute('S2_night_weekend',p,c,True)
        p=ps.clean(v['people']);c=deepcopy(v['changes']);p,_=ps.propose_windows(p,[rs.from_row(r) for r in v['result']['plan']],rows,credits,v['guards'],c,40,False)
        v=execute('S3_windows',p,c,True)
        p=ps.clean(v['people']);c=deepcopy(v['changes']);p=ps.propose_caps(p,[rs.from_row(r) for r in v['result']['plan']],rows,credits,v['guards'],c)
        v=execute('S4_caps',p,c,True)
        tested=[v['result']]+list(v['repairs'].values())
        p,c,removed=prune(base,v['people'],v['changes'],tested,credits,v['guards']);sc.write_json(folder/'pruned_optional_changes.json',removed)
        execute('S5_pruned',p,c,True)
        # Matched illness comparison on the final reduced scenario and control.
        for name in ['S0_control','S5_pruned']:
            v=variants[name];person=ps.clean(v['people']);en.prepare_people(person)
            cc=en.candidates(person,v['guards'],en.anchors(),credits)
            local={};repair_all(folder/name,'greedy_hybrid',results[name+'_greedy_hybrid'],person,credits,v['guards'],cc,rows,args.repair_seconds,local)
            for key,r in local.items():results[name+'_'+key]=r
            for key,r in local.items():
                copy=read(folder/name/(key+'.json'));floor=results[name+'_greedy_hybrid'] if key.endswith('_additions') else local[key.rsplit('_',1)[0]+'_additions']
                check(copy,v['people'],credits,rows,base=results[name+'_greedy_hybrid'],floor=floor);assert copy['independent_repair']==r['independent_repair']
        csv_write(folder/'summary.csv',[dict(scenario=n.rsplit('_',2)[0],name=n,branch=b,**m,status=r['search']['status'],seconds=r['search']['seconds']) for n,r in results.items() for b,m in r['metrics'].items()])
        sc.write_json(folder/'verification.json',dict(plans=len(results),scenarios=len(variants),tests=tests.testsRun,all_passed=True,global_weekly_optimality_proven=False))
        text=report(folder,variants,results,removed)
        with (folder/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf8') as f:f.write(text)
        print(text,flush=True)
    except Exception:
        sc.write_json(folder/'failure.json',dict(traceback=traceback.format_exc()));raise
    finally:
        after=sc.protected();changed=[k for k in set(protected)|set(after) if protected.get(k)!=after.get(k)]
        altered=[n for n,h in catalog.items() if not (sc.HERE/n).is_file() or hashlib.sha256((sc.HERE/n).read_bytes()).hexdigest()!=h]
        sc.write_json(folder/'integrity.json',dict(protected_files=len(protected),changed=changed,preexisting_experiment_files_changed=altered,seconds=perf_counter()-started,no_git_commands=True))
        assert not changed and not altered


if __name__=='__main__':sys.stdout.reconfigure(encoding='utf8');main()
