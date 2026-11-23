"""Paired fresh legacy/new runs with exactly the stored 173-person snapshot."""
from pathlib import Path
from datetime import datetime,timezone
from time import perf_counter
import argparse
import hashlib
import json
import sys
import traceback
import unittest
import engine as en
import scenario as sc
import role_strategy as rs
from audit_roles import check
from run import csv_write,digest

SOURCE=sc.HERE/'runs/20261119T094306_631684Z'


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def serialize(name,rows,plan,people,credits,guards,info,*,absent=None,base=None,floor=None,protection=None):
    keys={d.key for d in plan};rr=[]
    for d in plan:
        r=d.row();r['effective_work_intervals']=[[en.local(a).isoformat(),en.local(b).isoformat()] for a,b in en.effective(d,absent or {})];rr.append(r)
    mm,cov=en.metrics(rows,plan,people,absent)
    result=dict(name=name,metrics=mm,plan=rr,remaining_reserve=[d.row() for d in guards if d.key not in keys],
                absent=absent or {},search=info,protection=protection or {},legally_released=False,
                fully_covered=mm['All']['role_gap_hours']==0 and mm['All']['uncovered_hours']==0,
                nominal_reserved_wage_eur=sum(d.net/60*float(people[d.employee]['attributes']['bruttostundenlohn_eur']) for d in plan))
    return check(result,people,credits,rows,base=base,floor=floor),cov


def export(folder,result,cov):
    sc.write_json(folder/(result['name']+'.json'),result)
    csv_write(folder/(result['name']+'_coverage.csv'),cov)


def console_report(results,diagnosis,folder):
    lines=['A. Alte und neue Gesamtdeckung (frische gepaarte Läufe)',
           '173 identische IDs und unveränderte Personaldaten; 48h Reserve und alle bisherigen Personalregeln.']
    for k in [6,7,8]:
        a=results[f'old_k{k}'];b=results[f'new_k{k}'];am=a['metrics']['All'];bm=b['metrics']['All']
        lines.append(f"k={k}: alt {am['covered_hours']:.2f}/{am['required_hours']:.2f}h ({100*am['coverage_ratio']:.2f}%), neu {bm['covered_hours']:.2f}h ({100*bm['coverage_ratio']:.2f}%). Offen {am['uncovered_hours']:.2f} -> {bm['uncovered_hours']:.2f}h.")
        lines.append(f"  Mindestlücken {am['minimum_gap_hours']:.2f} -> {bm['minimum_gap_hours']:.2f}h; Lohn {am['wage_cost_eur']:.2f} -> {bm['wage_cost_eur']:.2f} EUR; Zeit {a['search']['seconds']:.2f} -> {b['search']['seconds']:.2f}s; Status alt/neu {a['search']['status']}/{b['search']['status']}.")
        if bm['covered_hours']<am['covered_hours']:
            lines.append(f"  ZIELKONFLIKT: {am['covered_hours']-bm['covered_hours']:.2f}h weniger Mengenabdeckung. Rollenverbesserung ist kein uneingeschränkter Erfolg.")
    lines+=['B. Alte und neue Kassen-/Küchenlücken je Filiale (Stunden)']
    for k in [6,7,8]:
        for branch in ['F01','F02','F03','F04','All']:
            a=results[f'old_k{k}']['metrics'][branch];b=results[f'new_k{k}']['metrics'][branch]
            lines.append(f"k{k} {branch}: KASSE {a['cash_gap_hours']:.2f} -> {b['cash_gap_hours']:.2f}; KUECHE {a['kitchen_gap_hours']:.2f} -> {b['kitchen_gap_hours']:.2f}; Menge gedeckt {a['covered_hours']:.2f} -> {b['covered_hours']:.2f}h.")
    lines+=['C. Nachweis der sieben diagnostizierten Umwidmungen',
            f"Historischer k6-Plan: Rollenlücken {diagnosis['original_role_gap_hours']:.2f} -> {diagnosis['seven_role_gap_hours']:.2f}h; Verbesserung {diagnosis['improvement_hours']:.2f}h. Menge, Dienstgeometrie, Stunden, Kosten und Reserve unverändert; unabhängig exportgeprüft.",
            f"Zusätzliche CP-Rollenoptimierung auf denselben historischen Diensten: {results['historical_roles_cp']['metrics']['All']['role_gap_hours']:.2f}h Rollenlücken. Optimum nur innerhalb unveränderter Dienstzeiten, kein globales Wochenoptimum.",
            'D. Krankheitsfälle: zusätzliche Personal-/Rollen-/Mindeststunden, gegenüber eigenem Grundplan']
    for k in [6,7,8]:
        for strategy in ['old','new']:
            for case in ['M0001','M0136','multiple']:
                aa=results[f'{strategy}_k{k}_{case}_additions'];bb=results[f'{strategy}_k{k}_{case}_bounded']
                a=aa['independent_repair'];b=bb['independent_repair']
                lines.append(f"k{k} Grundplan {strategy}, {case}: nur Ergänzungen {a['additional_staff_gap_hours']:.2f}/{a['additional_role_gap_hours']:.2f}/{a['additional_minimum_gap_hours']:.2f}h; begrenzt verschoben {b['additional_staff_gap_hours']:.2f}/{b['additional_role_gap_hours']:.2f}/{b['additional_minimum_gap_hours']:.2f}h; {b['changed_original_duties']} Grunddienste geändert; Status {bb['search']['status']}.")
    lines+=['Beide Reparaturvarianten nutzen dieselbe rollenorientierte Zielreihenfolge. Die begrenzte Reparatur erhält zusätzlich ein eigenes gleich großes Suchbudget und darf keine zuvor erreichte Viertelstunden-/Rollendeckung verschlechtern.',
            'E. Verbleibende Probleme',
            'Zeitlich fehlende qualifizierte Nacht-/Wochenendbesetzung, reservierte Ersatzfenster und Wochenrand-Kandidaten bleiben bestehen. Mindestdienstlänge 3h, feste historische Vergleichsanker, endliche Zeit-/Pausenraster und höchstens vier freie Mitarbeiter je Nachbarschaft begrenzen die Suche.',
            'Krankheitsverschiebungen: höchstens zwei von maximal acht zugelassenen zukünftigen Grunddiensten; Zeit-/Nettoänderungen höchstens 120 Minuten. Begonnene, ausdrücklich geschützte, Abruf- und krankheitsbetroffene Grunddienste bleiben unverändert.',
            'F. Eignung für spätere Übernahme',
            'Die konsistente Rollenpriorität und eine separate Rollenoptimierung sind zur weiteren Integration geeignet. Eine Produktivfreigabe erfordert Prüfung der Zielkonflikte, größere Such-/Kandidatenkontrollen und die bestehenden fachlichen Nachweise.',
            'Kein produktiver Code oder Personaldatensatz wurde geändert. Kein globaler Optimalitätsnachweis. Alle Pläne bleiben ohne Rechtsfreigabe; Personalregelverletzungen und betriebliche Besetzungslücken werden getrennt ausgewiesen.',
            f'Ergebnisse: {folder}']
    return '\n'.join(lines)+'\n'


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--seconds',type=float,default=60);ap.add_argument('--repair-seconds',type=float,default=15)
    args=ap.parse_args();assert args.seconds>0 and args.repair_seconds>0
    folder=sc.HERE/'role_runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');folder.mkdir(parents=True,exist_ok=False)
    print(json.dumps(dict(event='start',folder=str(folder))),flush=True)
    protected_files=sc.protected();old_files={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(folder)}
    index=sc.ROOT.parent/'.git/index';index_hash=hashlib.sha256(index.read_bytes()).hexdigest()
    sc.write_json(folder/'protected_before.json',protected_files)
    sc.write_json(folder/'preexisting_experiment_hashes.json',{p.relative_to(sc.HERE).as_posix():h for p,h in old_files.items()})
    results={};started=perf_counter()
    try:
        import test_roles
        with (folder/'tests.txt').open('x',encoding='utf-8') as f:
            suite=unittest.defaultTestLoader.loadTestsFromModule(test_roles)
            tests=unittest.TextTestRunner(stream=f,verbosity=2).run(suite)
        assert tests.wasSuccessful()
        personnel_bytes=(SOURCE/'targeted_caps_personnel.json').read_bytes()
        with (folder/'personnel.json').open('xb') as f:f.write(personnel_bytes)
        people=json.loads(personnel_bytes);credits=read(SOURCE/'targeted_caps_leave_credits.json')
        _,forecast=sc.load();assert len(people)==173 and set(people)==set(credits)
        raw_digest=digest(people);en.prepare_people(people);guards=en.guards(people);anchors=en.anchors()
        candidates=en.candidates(people,guards,anchors,credits);candidate_hash=digest([d.key for d in candidates])
        sc.write_json(folder/'manifest.json',dict(arguments=vars(args),git_index_hash=index_hash,personnel_sha256=hashlib.sha256(personnel_bytes).hexdigest(),
            person_ids=sorted(people),candidate_hash=candidate_hash,candidate_count=len(candidates),forecast_hash=digest(forecast),source=str(SOURCE),
            source_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')},
            legacy_engine_sha256=hashlib.sha256((sc.HERE/'engine.py').read_bytes()).hexdigest(),
            rules=read(SOURCE/'manifest.json')['policy'],base_priority=['roles','minimum','staff','wage'],
            repair_priority=['additional_roles','additional_minimum','additional_staff','changes'],
            repair_budget_note='Each bounded search has its own additional budget, starts at additions result; reports cumulative time',
            paired_order={'6':['old','new'],'7':['new','old'],'8':['old','new']},tests=tests.testsRun))
        sc.write_json(folder/'leave_credits.json',credits)
        historical=[rs.from_row(r) for r in read(SOURCE/'targeted_caps_k6_cp_sat.json')['plan']]
        rows=en.demand_rows(forecast,6);seven=rs.seven_relabels(historical,people)
        original_m,_=en.metrics(rows,historical,people);new_m,_=en.metrics(rows,seven,people)
        diagnosis=dict(original_role_gap_hours=original_m['All']['role_gap_hours'],seven_role_gap_hours=new_m['All']['role_gap_hours'],
            improvement_hours=original_m['All']['role_gap_hours']-new_m['All']['role_gap_hours'],assignments=rs.SEVEN)
        assert diagnosis['improvement_hours']==17 and original_m['All']['covered_hours']==new_m['All']['covered_hours']
        assert original_m['All']['net_hours']==new_m['All']['net_hours'] and original_m['All']['wage_cost_eur']==new_m['All']['wage_cost_eur']
        sc.write_json(folder/'diagnosis.json',diagnosis)
        result,cov=serialize('diagnostic_seven',rows,seven,people,credits,guards,dict(status='ANALYTIC_REASSIGNMENT',seconds=0))
        export(folder,result,cov);results[result['name']]=result
        roleplan,info=rs.relabel(rows,seven,people,credits,guards,anchors,5)
        result,cov=serialize('historical_roles_cp',rows,roleplan,people,credits,guards,info)
        export(folder,result,cov);results[result['name']]=result
        for k in [6,7,8]:
            rows=en.demand_rows(forecast,k);gp,gi=en.greedy(rows,candidates,anchors,people,credits,guards)
            for strategy in (['new','old'] if k==7 else ['old','new']):
                chosen=[];branches={}
                for branch in sc.OPEN:
                    rr=[r for r in rows if r[0]==branch];cc=[d for d in candidates if d.branch==branch]
                    ff=[d for d in anchors if d.branch==branch];gg=[d for d in guards if d.branch==branch];warm=[d for d in gp if d.branch==branch]
                    print(json.dumps(dict(event='solve_start',k=k,strategy=strategy,branch=branch)),flush=True)
                    method=en.optimize_branch if strategy=='old' else rs.optimize
                    dd,info=method(branch,rr,cc,ff,people,credits,gg,warm,args.seconds)
                    chosen+=dd;branches[branch]=info
                    print(json.dumps(dict(event='solve_done',k=k,strategy=strategy,branch=branch,metrics=en.metrics(rr,dd,people)[0]['All'],seconds=info['seconds'],status=info['status'])),flush=True)
                info=dict(status='FEASIBLE' if all(v['status'] in ['OPTIMAL','FEASIBLE'] for v in branches.values()) else 'FALLBACK',
                    branches=branches,seconds=gi['seconds']+sum(v['seconds'] for v in branches.values()),common_warm_seconds=gi['seconds'],candidate_hash=candidate_hash,global_optimality_proven=False)
                name=f'{strategy}_k{k}';base,cov=serialize(name,rows,chosen,people,credits,guards,info)
                export(folder,base,cov);results[name]=base
                for case,ids in sc.SCENARIOS.items():
                    absent={i:[(3600,5040)] for i in ids};alladd=[];allbounded=[];ais={};bis={};protected=[];movable=[]
                    affected={d.branch for d in chosen if d.employee in ids and en.overlaps(d.start,d.end,3600,5040)}
                    for branch in sc.OPEN:
                        bb=[d for d in chosen if d.branch==branch]
                        if branch not in affected:alladd+=bb;allbounded+=bb;protected += [d.key for d in bb];continue
                        rr=[r for r in rows if r[0]==branch];cc=[d for d in candidates if d.branch==branch];gg=[d for d in guards if d.branch==branch]
                        explicit=[d for d in anchors if d.branch==branch]
                        promised=next((d for d in sorted(bb,key=lambda d:(d.start,d.employee)) if d.start>3480 and d.employee not in ids and d.key not in {a.key for a in explicit}),None)
                        if promised:explicit.append(promised)
                        (aa,ai),(bd,bi)=rs.repair(rr,cc,bb,people,credits,gg,absent,args.repair_seconds,explicit)
                        alladd+=aa;allbounded+=bd;ais[branch]=ai;bis[branch]=bi
                        protected+=bi['protected_keys'];movable+=bi['movable_keys']
                    for scope,plan,details in [('additions',alladd,ais),('bounded',allbounded,bis)]:
                        search=dict(status='FEASIBLE' if all(v['status'] in ['FEASIBLE','OPTIMAL'] for v in details.values()) else 'FALLBACK',branches=details,
                            seconds=sum(v.get('method_seconds',v['seconds']) for v in details.values()),global_optimality_proven=False)
                        protection=dict(protected_keys=sorted(d.key for d in chosen) if scope=='additions' else sorted(protected),
                            movable_keys=[] if scope=='additions' else sorted(movable),max_changed_original=0 if scope=='additions' else 2)
                        floor=base if scope=='additions' else results[f'{name}_{case}_additions']
                        result,cov=serialize(f'{name}_{case}_{scope}',rows,plan,people,credits,guards,search,absent=absent,base=base,floor=floor,protection=protection)
                        export(folder,result,cov);results[result['name']]=result
                        print(json.dumps(dict(event='repair',name=result['name'],**result['independent_repair'])),flush=True)
        # Reload every artifact for the independent audit; do not trust objects used by the search.
        for name in results:
            result=read(folder/(name+'.json'));k=6 if name in ['diagnostic_seven','historical_roles_cp'] else int(name.split('_k')[1][0])
            rows=en.demand_rows(forecast,k);base=None;floor=None
            if '_M0001_' in name or '_M0136_' in name or '_multiple_' in name:
                parent='_'.join(name.split('_')[:2]);base=read(folder/(parent+'.json'))
                floor=base if name.endswith('_additions') else read(folder/(name.rsplit('_',1)[0]+'_additions.json'))
            prior_repair=result.get('independent_repair')
            check(result,json.loads(personnel_bytes),credits,rows,base=base,floor=floor)
            assert prior_repair==result.get('independent_repair')
        assert digest(read(folder/'personnel.json'))==raw_digest
        sc.write_json(folder/'verification.json',dict(plans=len(results),tests=tests.testsRun,all_passed=True,personnel_unchanged=True,global_optimality_proven=False))
        summary=[]
        for name,r in results.items():
            for branch,m in r['metrics'].items():summary.append(dict(name=name,branch=branch,**m,status=r['search']['status'],seconds=r['search']['seconds'],personnel_violations=0))
        csv_write(folder/'summary.csv',summary)
        text=console_report(results,diagnosis,folder)
        with (folder/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf-8') as f:f.write(text)
        print(text,flush=True)
    except Exception:
        sc.write_json(folder/'failure.json',dict(traceback=traceback.format_exc()));raise
    finally:
        after=sc.protected();changed=[k for k in set(protected_files)|set(after) if protected_files.get(k)!=after.get(k)]
        altered=[str(p.relative_to(sc.HERE)) for p,h in old_files.items() if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=h]
        same_index=hashlib.sha256(index.read_bytes()).hexdigest()==index_hash
        sc.write_json(folder/'integrity.json',dict(protected_files=len(protected_files),changed=changed,preexisting_experiment_files_changed=altered,git_index_unchanged=same_index,seconds=perf_counter()-started))
        assert not changed and not altered and same_index


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');main()
