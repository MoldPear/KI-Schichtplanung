"""Isolated reproducible experiment. All outputs remain below HERE/runs."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv
import hashlib
import json
import platform
from time import perf_counter
import traceback
import ortools
import scenario as sc
import engine as en
from audit import audit, verify_metrics
from rules import POLICY, BLOCKERS


def csv_write(path, rows):
    rows=list(rows)
    if not rows:return
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def save_plan(folder, name, rows, chosen, people, credits, guards, info, absent=None, base=None):
    chosenrows=[d.row() for d in chosen];keys={d.key for d in chosen}
    unactivated=[d.row() for d in guards if d.key not in keys]
    oldkeys={d.key for d in base or []}
    newkeys=keys-oldkeys if base is not None else set()
    checked,counts=audit(chosenrows,people,credits,unactivated,absent,3480,newkeys)
    mm,cov=en.metrics(rows,chosen,people,absent)
    verify_metrics(rows,counts,mm)
    if checked['violation_count']:raise AssertionError(checked['violations'])
    # Export effective intervals explicitly; original sick duties remain reservations.
    for d,row in zip(chosen,chosenrows):
        row['effective_work_intervals']=[[en.local(a).isoformat(),en.local(b).isoformat()] for a,b in en.effective(d,absent or {})]
    used={d.employee for d in chosen}
    eligible={i for i,p in people.items() if p['attributes']['status']=='Aktiv' and p['attributes']['geburtsdatum'][:10]<='2008-11-16' and p['_windows']}
    reserve=dict(held_hours=sum(d.net for d in guards)/60,
                 active_hours=sum(d.net for d in guards if d.key in keys)/60,
                 remaining_held_hours=sum(d['net_hours'] for d in unactivated),
                 reserved_people=len({d.employee for d in guards}),
                 unused_eligible_people=len(eligible-used),
                 unused_cap_hours=checked['unused_cap_hours'],
                 warning='Unused cap is not time-specific feasible reserve; held reserve is tested jointly with all duties.')
    result=dict(name=name,search=info,metrics=mm,reserve=reserve,audit=checked,
                plan=chosenrows,remaining_reserve=unactivated,
                absent=absent or {},fully_covered=mm['All']['uncovered_hours']==0 and mm['All']['role_gap_hours']==0,
                legally_released=False)
    if base is not None:
        before,_=en.metrics(rows,base,people)
        direct,_=en.metrics(rows,base,people,absent)
        orig=en.coverage(rows,base);after=en.coverage(rows,chosen,absent);directcov=en.coverage(rows,base,absent)
        worse=[]
        for old,new,di in zip(orig,after,directcov):
            if new['shortage']>di['shortage'] or any(max(0,1-new[r])>max(0,1-di[r]) for r in ['KASSE','KUECHE']):worse.append(new)
        result['repair']=dict(
            lost_productive_hours=before['All']['net_hours']-direct['All']['net_hours'],
            direct_additional_staff_gap_hours=direct['All']['uncovered_hours']-before['All']['uncovered_hours'],
            remaining_additional_staff_gap_hours=sum(max(0,b['shortage']-a['shortage']) for a,b in zip(orig,after))/4,
            remaining_additional_role_gap_hours=sum(sum(max(0,max(0,1-b[r])-max(0,1-a[r])) for r in ['KASSE','KUECHE']) for a,b in zip(orig,after))/4,
            restored_staff_hours=direct['All']['uncovered_hours']-mm['All']['uncovered_hours'],
            added_duties=len(keys-oldkeys),removed_duties=len(oldkeys-keys),
            added_keys=sorted(keys-oldkeys),unaffected_slots_worsened=len(worse),
            all_original_assignments_preserved=oldkeys<=keys,
            repair_scope='Additions only, all original duties frozen; no global rearrangement',
            nominal_reserved_wage_eur=sum(d.net/60*float(people[d.employee]['attributes']['bruttostundenlohn_eur']) for d in chosen))
        assert not worse and oldkeys<=keys
    sc.write_json(folder/(name+'.json'),result)
    csv_write(folder/(name+'_coverage.csv'),cov)
    return result


def diagnose(rows,cands,fixed,guards,people,credits):
    possible=defaultdict(set);roles=defaultdict(set)
    for d in cands+fixed:
        for q in d.slots:possible[d.branch,q].add(d.employee);roles[d.branch,q,d.role].add(d.employee)
    output=[]
    for b,q,n in rows:
        output.append(dict(branch=b,start=en.local(q*15).isoformat(),required=n,
                           individually_possible_people=len(possible[b,q]),
                           staff_gap_lower_bound=max(0,n-len(possible[b,q])),
                           cash_possible=len(roles[b,q,'KASSE']),kitchen_possible=len(roles[b,q,'KUECHE'])))
    bounds={}
    for b in sc.OPEN:
        ids=[i for i,p in people.items() if p['attributes']['stammfiliale_id']==b and p['attributes']['geburtsdatum'][:10]<='2008-11-16' and p['attributes']['status']=='Aktiv']
        capacity=sum(max(0,sc.cap(people[i])-credits[i]-sum(d.net for d in guards if d.employee==i)) for i in ids)/60
        need=sum(n for bb,q,n in rows if b==bb)/4
        bounds[b]=dict(optimistic_cap_after_leave_and_reserve_hours=capacity,
                       aggregate_gap_lower_bound_hours=max(0,need-capacity),
                       individual_window_gap_lower_bound_hours=sum(r['staff_gap_lower_bound'] for r in output if r['branch']==b)/4,
                       warning='Optimistic bounds ignore mutual competition, breaks and rest; candidate-family bounds only.')
    return output,bounds


def repair(folder,label,rows,cands,base,people,credits,guards,seconds,summary):
    now=2*1440+600;ill_start=2*1440+720;ill_end=3*1440+720
    basekeys={d.key for d in base};occupied=defaultdict(list)
    for d in base+guards:occupied[d.employee].append(d)
    for case,ids in sc.SCENARIOS.items():
        absent={i:[(ill_start,ill_end)] for i in ids}
        # Same additions for both repair algorithms. Existing duties are never moved.
        pool=[]
        for d in cands:
            if d.key in basekeys or not en.overlaps(d.start,d.end,ill_start,ill_end):continue
            if not en.static_ok(d,people[d.employee],now,absent):continue
            if en.compatible_person(occupied[d.employee]+[d],people[d.employee],credits[d.employee]):pool.append(d)
        for d in guards:
            if en.overlaps(d.start,d.end,ill_start,ill_end) and en.static_ok(d,people[d.employee],now,absent,True):pool.append(d)
        affected={d.branch for d in base if d.employee in ids and en.overlaps(d.start,d.end,ill_start,ill_end)}
        gp,gi=en.greedy(rows,pool,base,people,credits,guards,absent,base)
        cp=[];bi={}
        for b in sc.OPEN:
            bb=[d for d in base if d.branch==b]
            if b not in affected:cp+=bb;continue
            rr=[r for r in rows if r[0]==b];cc=[d for d in pool if d.branch==b];gg=[d for d in guards if d.branch==b]
            warm=[d for d in gp if d.branch==b]
            chosen,info=en.solve_branch(b,rr,cc,bb,people,credits,gg,warm,seconds,absent,bb)
            cp+=chosen;bi[b]=info
        for method,plan,info in [('greedy',gp,gi),('cp_sat',cp,dict(branches=bi,seconds=sum(i['seconds'] for i in bi.values())) )]:
            name=f'{label}_{case}_{method}'
            out=save_plan(folder,name,rows,plan,people,credits,guards,info,absent,base)
            summary.append(dict(type='repair',variant=label,case=case,method=method,
                                **out['metrics']['All'],**out['repair']))
            print(json.dumps(dict(event='repair',variant=label,case=case,method=method,**out['repair'])),flush=True)


def report(summary,results,folder):
    lines=['A. Nach dem Abbruch fertiggestellt',
           'Vorhandene scenario.py/engine.py weiterverwendet; Runner, unabhängiger Export-Audit, Tests, Dateischutz, Solver-Fallback und Krankheitsversuche ergänzt.',
           '173 unveränderte IDs; keine produktiven Daten/Modelle/Konfigurationen geändert.',
           'B. Tatsächlich erreichte Personaldeckung (Stunden; Pflichtrollen separat)']
    for r in summary:
        if r['type']=='base':
            lines.append(f"{r['variant']} {r['method']}: {r['covered_hours']:.2f}/{r['required_hours']:.2f} h = {100*r['coverage_ratio']:.2f}%; offen {r['uncovered_hours']:.2f} h; Kasse {r['cash_gap_hours']:.2f} h; Küche {r['kitchen_gap_hours']:.2f} h; {r['employees']} Personen; EUR {r['wage_cost_eur']:.2f}; {r['seconds']:.2f}s; {r['status']}")
    lines+=['C. CP-SAT gegen Greedy unter identischen Bedingungen']
    for label,methods in results.items():
        cp=methods['cp_sat'];gr=methods['greedy']
        lines.append(f"{label}: CP-SAT deckt {cp['metrics']['All']['covered_hours']-gr['metrics']['All']['covered_hours']:.2f} h mehr; Status je Filiale: "+', '.join(b+':'+i['status'] for b,i in cp['search']['branches'].items()))
    lines+=['FEASIBLE/UNKNOWN und Greedy-Rückfälle belegen keine maximal mögliche Deckung. OPTIMAL gilt nur für die dokumentierte Kandidatenfamilie und die jeweilige Zielstufe.',
            'D. Krankheitsvertretung auf jedem jeweiligen neuen Grundplan']
    for r in summary:
        if r['type']=='repair':lines.append(f"{r['variant']} {r['case']} {r['method']}: Ausfall {r['lost_productive_hours']:.2f} h; zusätzliche offene Personalstunden {r['remaining_additional_staff_gap_hours']:.2f}; zusätzliche Rollenlücken {r['remaining_additional_role_gap_hours']:.2f} h; Ersatzdienste {r['added_duties']}; verschlechterte andere Slots {r['unaffected_slots_worsened']}.")
    lines+=['E. Hindernisse',
            'Bedarfsspitzen, bestätigte Zeitfenster, Rollenqualifikation, Nacht-/Wochenendzustimmung, Stammfilialbindung sowie Vertrags-, Urlaubs-, Ruhe- und Reservebudgets begrenzen die Deckung. Details: diagnostics_*.csv/json und Coverage-CSV.',
            'Vertragsuntergrenzen bleiben weiche Ziele; Unterschreitungen stehen personenbezogen im Audit. Pflichtrollen-/Mindestbesetzungslücken machen den Plan betrieblich unvollständig.',
            'Alle exportierten Pläne sind unabhängig geprüft; keine Freigabe: Nachbarwochen, Fremdarbeit, Feiertagsbundesländer/Jahressonntage, Vertrags-/Tarifauslegung und reale Zustimmungen fehlen.',
            'F. Übernahme in einen endgültigen Datensatz',
            'Nur nach Bestätigung: einzeln protokollierte Schulungen, Verfügbarkeiten und Vertragsobergrenzen aus personnel_changes.json. Reserve separat vereinbaren; sie zählt nicht zur Grunddeckung. 173 IDs, Urlaub und Jugendschutz beibehalten.',
            'Keine Produktivübernahme in diesem Auftrag. k=7/8 sind geringere hypothetische Bedarfe, keine nachgewiesene Produktivitätsverbesserung. Regelprofil erst nach fachlicher Freigabe übernehmen.',
            f'Ergebnisordner: {folder}']
    return '\n'.join(lines)+'\n'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--seconds',type=float,default=60,help='CP method wall budget per branch incl. model construction, identical across k')
    parser.add_argument('--repair-seconds',type=float,default=15)
    parser.add_argument('--ablations',action='store_true',help='Also k=6 without cap increases and with 24h starts')
    parser.add_argument('--extended',action='store_true',help='Separate optimistic availability sensitivity, all k')
    args=parser.parse_args()
    if args.seconds<=0 or args.repair_seconds<=0:parser.error('positive budgets required')
    folder=sc.HERE/'runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    folder.mkdir(parents=True,exist_ok=False);started=perf_counter()
    print(json.dumps(dict(event='protection_hash_start',folder=str(folder))),flush=True)
    protected=sc.protected();sc.write_json(folder/'protected_before.json',protected)
    print(json.dumps(dict(event='protection_hash_done',files=len(protected))),flush=True)
    # Protect raw deletions and the Git index as well; do not invoke a mutating Git command.
    index=sc.ROOT.parent/'.git/index'
    index_before=hashlib.sha256(index.read_bytes()).hexdigest() if index.exists() else None
    summary=[];results={}
    try:
        original,forecast=sc.load();credits=sc.leave_credit(original)
        sc.write_json(folder/'manifest.json',dict(arguments=vars(args),policy=POLICY,blockers=BLOCKERS,
            python=platform.python_version(),ortools=ortools.__version__,platform=platform.platform(),
            forecast_hash=digest(forecast),original_people_hash=digest(original),git_index_hash=index_before,
            experiment_sources={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')},
            baseline_announcement='2026-11-11T12:00:00+01:00',illness_report='2026-11-18T10:00:00+01:00',
            illness_interval=['2026-11-18T12:00:00','2026-11-19T12:00:00'],
            fixed_anchor_source='reports/phase3_2/cp_sat/result.json, 5 unchanged duties for non-vacuous illness comparison',
            comparison='Same personnel/candidate pool/fixed duties/reserve/credits/soft-role objectives for CP-SAT and Greedy',
            base_search='1 worker, seed 42; full model attempt up to 5 solver seconds, then deterministic 4-employee neighborhoods within method wall budget; each subsearch uses stage shares 65% / 65% remaining / remainder',
            repair_scope='All base duties frozen, additions only; full original illness duty still consumes cap/rest'))
        variants=[('targeted_caps',True,'targeted',0,[6,7,8])]
        if args.ablations:variants += [('targeted_no_caps',False,'targeted',0,[6]),('targeted_caps_24h',True,'targeted',1440,[6])]
        if args.extended:variants += [('extended_caps',True,'extended',0,[6,7,8])]
        for variant,caps,breadth,startgap,ks in variants:
            people,changes=sc.snapshot(original,caps,breadth)
            for p in people.values():p['_start_gap']=startgap
            sc.write_json(folder/(variant+'_personnel.json'),{i:dict(attributes=p['attributes'],details=p['details']) for i,p in people.items()})
            sc.write_json(folder/(variant+'_personnel_changes.json'),changes)
            sc.write_json(folder/(variant+'_leave_credits.json'),credits)
            en.prepare_people(people);guards=en.guards(people);fixed=en.anchors()
            assert all(en.static_ok(d,people[d.employee]) for d in guards+fixed)
            aa,_=audit([d.row() for d in fixed],people,credits,[d.row() for d in guards])
            if aa['violations']:
                # A comparison must keep all reserve promises. Do not silently
                # drop a reserve window to make the old start-gap rule feasible.
                branch=people[aa['violations'][0]['employee']]['attributes']['stammfiliale_id']
                rr=[r for r in en.demand_rows(forecast,ks[0]) if r[0]==branch]
                ff=[d for d in fixed if d.branch==branch];gg=[d for d in guards if d.branch==branch]
                _,proof=en.solve_branch(branch,rr,[],ff,people,credits,gg,ff,2)
                sc.write_json(folder/(variant+'_rejected.json'),dict(variant=variant,
                    status=proof['last_search_status'],violations=aa['violations'],proof=proof,
                    reason='Unchanged reserve promises incompatible with this rule profile; no plan exported'))
                print(json.dumps(dict(event='profile_rejected',variant=variant,violations=aa['violations'])),flush=True)
                continue
            candidates=en.candidates(people,guards,fixed,credits)
            candidate_hash=digest([d.key for d in candidates])
            for k in ks:
                label=f'{variant}_k{k}';rows=en.demand_rows(forecast,k)
                diag,bounds=diagnose(rows,candidates,fixed,guards,people,credits)
                csv_write(folder/('diagnostics_'+label+'.csv'),diag)
                sc.write_json(folder/('diagnostics_'+label+'.json'),bounds)
                gp,gi=en.greedy(rows,candidates,fixed,people,credits,guards)
                gi.update(candidate_hash=candidate_hash,candidates=len(candidates))
                gr=save_plan(folder,label+'_greedy',rows,gp,people,credits,guards,gi)
                cp=[];bi={}
                for b in sc.OPEN:
                    print(json.dumps(dict(event='solve_start',variant=label,branch=b)),flush=True)
                    rr=[r for r in rows if r[0]==b];cc=[d for d in candidates if d.branch==b]
                    ff=[d for d in fixed if d.branch==b];gg=[d for d in guards if d.branch==b]
                    warm=[d for d in gp if d.branch==b]
                    plan,info=en.optimize_branch(b,rr,cc,ff,people,credits,gg,warm,args.seconds)
                    cp+=plan;bi[b]=info
                    print(json.dumps(dict(event='solve_done',variant=label,branch=b,**info)),flush=True)
                ci=dict(branches=bi,seconds=sum(i['seconds'] for i in bi.values())+gi['seconds'],warm_start_seconds=gi['seconds'],candidate_hash=candidate_hash,
                        status='OPTIMAL' if all(i['lexicographic_optimality_proven'] for i in bi.values()) else ('FEASIBLE' if all(i['status'] in ['OPTIMAL','FEASIBLE'] for i in bi.values()) else 'FALLBACK_GREEDY'))
                cr=save_plan(folder,label+'_cp_sat',rows,cp,people,credits,guards,ci)
                results[label]=dict(greedy=gr,cp_sat=cr)
                for method,out in results[label].items():
                    for branch,m in out['metrics'].items():
                        summary.append(dict(type='base',variant=label,method=method,branch=branch,**m,
                            seconds=out['search']['seconds'],status=out['search']['status'],violations=out['audit']['violation_count']))
                print(json.dumps(dict(event='base_metrics',variant=label,greedy=gr['metrics']['All'],cp_sat=cr['metrics']['All'])),flush=True)
                # Illness tests required for both algorithms' own base plan, all three k.
                if variant=='targeted_caps' or variant=='extended_caps':
                    repair(folder,label+'_base_greedy',rows,candidates,gp,people,credits,guards,args.repair_seconds,summary)
                    repair(folder,label+'_base_cp_sat',rows,candidates,cp,people,credits,guards,args.repair_seconds,summary)
        sc.write_json(folder/'summary.json',summary)
        csv_write(folder/'base_summary.csv',[r for r in summary if r['type']=='base'])
        csv_write(folder/'repair_summary.csv',[r for r in summary if r['type']=='repair'])
        # Console report only totals; branch table is in base_summary.csv.
        console_rows=[r for r in summary if r['type']!='base' or r['branch']=='All']
        text=report(console_rows,results,folder)
        (folder/'REPORT.txt').write_text(text,encoding='utf-8')
        print(text,flush=True)
    except Exception:
        sc.write_json(folder/'failure.json',dict(traceback=traceback.format_exc()))
        raise
    finally:
        after=sc.protected();index_after=hashlib.sha256(index.read_bytes()).hexdigest() if index.exists() else None
        changed=[p for p in set(protected)|set(after) if protected.get(p)!=after.get(p)]
        sc.write_json(folder/'protection_check.json',dict(changed=changed,git_index_unchanged=index_before==index_after,seconds=perf_counter()-started))
        assert not changed and index_before==index_after,(changed,'protected files or index changed')
    print('PROTECTED FILES AND GIT INDEX UNCHANGED',flush=True)


if __name__=='__main__':main()
