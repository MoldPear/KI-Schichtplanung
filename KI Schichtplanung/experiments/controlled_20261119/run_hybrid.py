"""Controlled replay of quantity-first plans plus coverage-preserving role step."""
from datetime import datetime,timezone
from pathlib import Path
from time import perf_counter
from copy import deepcopy
import argparse
import hashlib
import json
import sys
import traceback
import unittest
import scenario as sc
import engine as en
import role_strategy as rs
import hybrid as hy
from audit_roles import check
from audit_hybrid import check_pair
from compare_roles import serialize,export,read
from hybrid_analysis import gap_blocks,recommendations
from run import csv_write,digest

SOURCE=sc.HERE/'role_runs/20261119T105615_910146Z'


def write_report(folder,results,blocks,proposals):
    lines=['A. Gesamtdeckung vor/nach sicherer Rollennachoptimierung',
        'Unveränderte gespeicherte mengenorientierte CP-SAT-Pläne aus role_runs/20261119T105615_910146Z. Kein erneuter Wochenplanungslauf; Vergleich exakt derselben Dienste.']
    for k in [6,7,8]:
        before=results[f'baseline_k{k}'];after=results[f'hybrid_k{k}'];a=before['metrics']['All'];b=after['metrics']['All']
        lines.append(f"k={k}: {a['covered_hours']:.2f} -> {b['covered_hours']:.2f} / {a['required_hours']:.2f}h; {100*a['coverage_ratio']:.2f}% -> {100*b['coverage_ratio']:.2f}%; offen {a['uncovered_hours']:.2f} -> {b['uncovered_hours']:.2f}h.")
        lines.append(f"  Mindestlücken {a['minimum_gap_hours']:.2f} -> {b['minimum_gap_hours']:.2f}h; Netto {a['net_hours']:.2f} -> {b['net_hours']:.2f}h; Kosten {a['wage_cost_eur']:.2f} -> {b['wage_cost_eur']:.2f} EUR; Reserve unverändert 48h.")
        lines.append(f"  Wochenplanung: zuvor gemessene {before['search']['seconds']:.2f}s, Status {before['search']['status']}. Zusätzlicher Rollenschritt: neu gemessene {after['search']['roles']['seconds']:.2f}s, Status {after['search']['roles']['status']}; kein globales Wochenoptimum.")
    lines+=['B. Kassen- und Küchenlücken (Stunden; vorher -> nachher)']
    for k in [6,7,8]:
        for branch in ['F01','F02','F03','F04','All']:
            a=results[f'baseline_k{k}']['metrics'][branch];b=results[f'hybrid_k{k}']['metrics'][branch]
            lines.append(f"k{k} {branch}: KASSE {a['cash_gap_hours']:.2f} -> {b['cash_gap_hours']:.2f}; KUECHE {a['kitchen_gap_hours']:.2f} -> {b['kitchen_gap_hours']:.2f}.")
    if 'historical_safe' in results:
        r=results['historical_safe'];lines.append(f"Strenger Gegencheck des ursprünglichen k6-Plans: 102,50 -> {r['metrics']['All']['role_gap_hours']:.2f}h Rollenlücken; jede vorher besetzte Pflichtrolle bleibt in jeder Viertelstunde besetzt. Frühere 23,5h ohne diese Zusatzbedingung sind keine vorausgesetzte Erfolgsquote.")
    lines+=['C. Krankheitsfälle; zusätzliche Personal-/Rollenstunden relativ zum jeweiligen Grundplan']
    for k in [6,7,8]:
        for strategy in ['baseline','hybrid']:
            for case in ['M0001','M0136','multiple']:
                a=results[f'{strategy}_k{k}_{case}_additions']['independent_repair'];b=results[f'{strategy}_k{k}_{case}_bounded']['independent_repair']
                full=b['additional_staff_gap_hours']==b['additional_role_gap_hours']==b['additional_minimum_gap_hours']==0
                lines.append(f"k{k} {strategy} {case}: nur Ergänzungen {a['additional_staff_gap_hours']:.2f}/{a['additional_role_gap_hours']:.2f}h; begrenzte Änderung {b['additional_staff_gap_hours']:.2f}/{b['additional_role_gap_hours']:.2f}h; {b['changed_original_duties']} Grunddienste geändert; {'vollständig wiederhergestellt' if full else 'teilweise wiederhergestellt'}.")
    lines+=['Wiederherstellung bezieht sich auf den Grundplan, nicht auf vollständige Wochenbesetzung. Begrenzte Änderungen erhalten ein zusätzliches eigenes Suchbudget; deren Schutz- und Deckungsbedingungen sind unabhängig geprüft.',
            'D. Größte verbleibende Besetzungslücken (Auswahl; vollständige Liste remaining_gaps.csv)']
    for k in [6,7,8]:
        for branch in sc.OPEN:
            for kind in ['KASSE','KUECHE','quantity']:
                rr=sorted([r for r in blocks[k] if r['branch']==branch and r['kind']==kind],key=lambda r:-r['gap_hours'])[:1]
                for r in rr:lines.append(f"k{k} {branch} {kind}: {r['start']} bis {r['end']}; {r['gap_hours']:.2f} offene Stunden, Spitze {r['peak_missing']} fehlende Personen/Rollen.")
    lines+=['Nacht-/Wochenendverfügbarkeit, gleichzeitiger Bedarf, feste Reserve, Ruhe-/Wochenbudgets und Wochenrand-Kandidaten bleiben unverändert. Rollenzuweisung allein kann keine fehlende Anwesenheit ersetzen.',
            'E. Konkrete Vorschläge für endgültige Personaldaten (nicht umgesetzt)']
    for p in proposals:
        lines.append(f"{p['employee_id']}: {p['field']} {p['current']} -> {p['proposed']}; {p['condition']}.")
        if isinstance(p['evidence'],dict):
            for k,dd in p['evidence'].items():
                if dd:lines.append(f"  k{k}: rechnerisches Rollenpotenzial in bereits geplanten Diensten {sum(d['potential_role_hours'] for d in dd):.2f}h; Details recommendations.json.")
        else:lines.append('  '+p['evidence'])
    lines+=['Erst tatsächliche Schulung/Zustimmung bestätigen. Verfügbarkeitserweiterungen benötigen einen neuen vollständigen Wochen- und Krankheitsvergleich; keine pauschale Vertragsobergrenzenerhöhung. Nicht gemessene DRIVE-/SERVICE-Mindestbesetzung ebenfalls fachlich klären.',
            'F. Produktive Übernahme',
            'Technisch ist der sichere Rollenschritt als nachgelagerte Ergänzung geeignet: keine veränderte Dienstgeometrie, keine zusätzliche Personalstunde, keine neue Pflichtrollenlücke. Die vollständige rollenpriorisierte Wochenstrategie wird nicht verwendet.',
            'Noch keine Betriebs-/Rechtsfreigabe: offene Grundplanlücken, teilweise unvollständige Krankheitsreparaturen und bisher fehlende Nachbarwochen-/Feiertags-/Vertragsnachweise bleiben. OPTIMAL gilt höchstens für die Rollenwahl bei diesen festen Diensten, nicht für die gesamte Wochenplanung.',
            'Personaldaten und 173 IDs unverändert. Kein produktiver Code, Modell, aktive Konfiguration oder historische Schichtdatei geändert. Keine Git-Befehle.',
            f'Ergebnisordner: {folder}']
    return '\n'.join(lines)+'\n'


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--role-seconds',type=float,default=5);ap.add_argument('--repair-seconds',type=float,default=15)
    args=ap.parse_args();assert args.role_seconds>0 and args.repair_seconds>0
    folder=sc.HERE/'hybrid_runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');folder.mkdir(parents=True,exist_ok=False)
    print(json.dumps(dict(event='start',folder=str(folder))),flush=True)
    protected_files=sc.protected()
    catalog={p.relative_to(sc.HERE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(folder)}
    sc.write_json(folder/'protected_before.json',protected_files);sc.write_json(folder/'preexisting_experiment_hashes.json',catalog)
    results={};started=perf_counter()
    try:
        import test_hybrid
        with (folder/'tests.txt').open('x',encoding='utf-8') as f:
            tests=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_hybrid))
        assert tests.wasSuccessful()
        assert read(SOURCE/'final_verification.json')['all_passed']
        personnel_bytes=(SOURCE/'personnel.json').read_bytes();people=json.loads(personnel_bytes);credits=read(SOURCE/'leave_credits.json')
        assert len(people)==173 and set(people)==set(credits)
        with (folder/'personnel.json').open('xb') as f:f.write(personnel_bytes)
        sc.write_json(folder/'leave_credits.json',credits)
        en.prepare_people(people);guards=en.guards(people);anchors=en.anchors();_,forecast=sc.load()
        candidates=en.candidates(people,guards,anchors,credits)
        old_manifest=read(SOURCE/'manifest.json');assert digest([d.key for d in candidates])==old_manifest['candidate_hash']
        assert hashlib.sha256((sc.HERE/'engine.py').read_bytes()).hexdigest()==old_manifest['legacy_engine_sha256']
        sc.write_json(folder/'manifest.json',dict(source=str(SOURCE),arguments=vars(args),tests=tests.testsRun,
            personnel_sha256=hashlib.sha256(personnel_bytes).hexdigest(),person_ids=sorted(people),
            candidate_hash=digest([d.key for d in candidates]),forecast_hash=digest(forecast),
            baseline_source_hashes={f'old_k{k}.json':hashlib.sha256((SOURCE/f'old_k{k}.json').read_bytes()).hexdigest() for k in [6,7,8]},
            code_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')},
            comparison='Exact replay of verified quantity-first plans, followed by fixed-geometry role optimization; no rerun of quantity planning',
            role_floor='Every previously filled KASSE/KUECHE quarter stays filled; surplus role headcounts may be reassigned',
            repairs='Paired reruns on before/after plans: same pool, seed 42, 1 worker, 15s per affected branch per scope; bounded budget is additional',
            global_weekly_optimality_proven=False))
        rows_by_k={k:en.demand_rows(forecast,k) for k in [6,7,8]}
        for k,rows in rows_by_k.items():
            source=read(SOURCE/f'old_k{k}.json');baseline=deepcopy(source);baseline['name']=f'baseline_k{k}'
            baseline['search']['replayed']=True;check(baseline,people,credits,rows)
            bplan=[rs.from_row(r) for r in baseline['plan']];cov=en.coverage(rows,bplan)
            export(folder,baseline,cov);results[baseline['name']]=baseline
            plan,roles=hy.postprocess(rows,bplan,people,credits,guards,anchors,args.role_seconds)
            search=dict(status=baseline['search']['status'],planning_recorded_seconds=baseline['search']['seconds'],roles=roles,
                seconds=roles['seconds'],global_weekly_optimality_proven=False,
                timing_note='seconds is added role-step wall time; planning_recorded_seconds is historical and not rerun')
            result,cov=serialize(f'hybrid_k{k}',rows,plan,people,credits,guards,search)
            check_pair(baseline,result,people,credits,rows);export(folder,result,cov);results[result['name']]=result
            print(json.dumps(dict(event='hybrid_metrics',k=k,before=baseline['metrics']['All'],after=result['metrics']['All'],role_search=roles)),flush=True)
            for strategy,base,chosen in [('baseline',baseline,bplan),('hybrid',result,plan)]:
                for case,ids in sc.SCENARIOS.items():
                    absent={i:[(3600,5040)] for i in ids};alladd=[];allbounded=[];ais={};bis={};locked_keys=[];movable_keys=[]
                    affected={d.branch for d in chosen if d.employee in ids and en.overlaps(d.start,d.end,3600,5040)}
                    for branch in sc.OPEN:
                        bb=[d for d in chosen if d.branch==branch]
                        if branch not in affected:alladd+=bb;allbounded+=bb;locked_keys += [d.key for d in bb];continue
                        rr=[r for r in rows if r[0]==branch];cc=[d for d in candidates if d.branch==branch];gg=[d for d in guards if d.branch==branch]
                        explicit=[d for d in anchors if d.branch==branch]
                        promised=next((d for d in sorted(bb,key=lambda d:(d.start,d.employee)) if d.start>3480 and d.employee not in ids and d.key not in {v.key for v in explicit}),None)
                        if promised:explicit.append(promised)
                        (aa,ai),(bd,bi)=rs.repair(rr,cc,bb,people,credits,gg,absent,args.repair_seconds,explicit)
                        alladd+=aa;allbounded+=bd;ais[branch]=ai;bis[branch]=bi;locked_keys+=bi['protected_keys'];movable_keys+=bi['movable_keys']
                    for scope,dd,details in [('additions',alladd,ais),('bounded',allbounded,bis)]:
                        info=dict(status='FEASIBLE' if all(v['status'] in ['FEASIBLE','OPTIMAL'] for v in details.values()) else 'FALLBACK',
                            seconds=sum(v.get('method_seconds',v['seconds']) for v in details.values()),branches=details,global_weekly_optimality_proven=False)
                        protection=dict(protected_keys=[d.key for d in chosen] if scope=='additions' else sorted(locked_keys),
                            movable_keys=[] if scope=='additions' else sorted(movable_keys),max_changed_original=0 if scope=='additions' else 2)
                        floor=base if scope=='additions' else results[f'{strategy}_k{k}_{case}_additions']
                        r,cv=serialize(f'{strategy}_k{k}_{case}_{scope}',rows,dd,people,credits,guards,info,absent=absent,base=base,floor=floor,protection=protection)
                        export(folder,r,cv);results[r['name']]=r
                        print(json.dumps(dict(event='repair',name=r['name'],**r['independent_repair'])),flush=True)
        # Same stricter role-floor check on the historical plan behind the 23.5h claim.
        historical_source=sc.HERE/'runs/20261119T094306_631684Z/targeted_caps_k6_cp_sat.json'
        historical=read(historical_source);history=[rs.from_row(r) for r in historical['plan']]
        pp,info=hy.postprocess(rows_by_k[6],history,people,credits,guards,anchors,args.role_seconds)
        safe,cv=serialize('historical_safe',rows_by_k[6],pp,people,credits,guards,dict(seconds=info['seconds'],status=info['status'],roles=info))
        check_pair(historical,safe,people,credits,rows_by_k[6]);export(folder,safe,cv);results['historical_safe']=safe
        block_data={k:gap_blocks(results[f'hybrid_k{k}'],rows_by_k[k]) for k in [6,7,8]}
        csv_write(folder/'remaining_gaps.csv',[dict(k=k,**r) for k,rr in block_data.items() for r in rr])
        proposals=recommendations({k:results[f'hybrid_k{k}'] for k in [6,7,8]},rows_by_k,people)
        sc.write_json(folder/'recommendations.json',proposals)
        # Read back all exports, independently reconstruct metrics, protection and exact pair invariants.
        replay={name:read(folder/(name+'.json')) for name in results}
        raw_people=json.loads(personnel_bytes)
        for k in [6,7,8]:check_pair(replay[f'baseline_k{k}'],replay[f'hybrid_k{k}'],raw_people,credits,rows_by_k[k])
        for name,r in replay.items():
            if name=='historical_safe':check_pair(historical,r,raw_people,credits,rows_by_k[6]);continue
            if name.count('_')==1:continue
            parent='_'.join(name.split('_')[:2]);k=int(parent[-1]);base=replay[parent]
            floor=base if name.endswith('_additions') else replay[name.rsplit('_',1)[0]+'_additions']
            prior=r['independent_repair'];check(r,raw_people,credits,rows_by_k[k],base=base,floor=floor);assert prior==r['independent_repair']
        assert (folder/'personnel.json').read_bytes()==personnel_bytes
        sc.write_json(folder/'verification.json',dict(plans=len(replay),tests=tests.testsRun,all_passed=True,
            personnel_unchanged=True,geometry_and_staff_counts_exact=True,no_new_role_gap=True,global_weekly_optimality_proven=False))
        csv_write(folder/'summary.csv',[dict(name=name,branch=b,**m,status=r['search']['status'],seconds=r['search']['seconds']) for name,r in results.items() for b,m in r['metrics'].items()])
        text=write_report(folder,results,block_data,proposals)
        with (folder/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf-8') as f:f.write(text)
        print(text,flush=True)
    except Exception:
        sc.write_json(folder/'failure.json',dict(traceback=traceback.format_exc()));raise
    finally:
        after=sc.protected();changed=[k for k in set(protected_files)|set(after) if protected_files.get(k)!=after.get(k)]
        altered=[n for n,h in catalog.items() if not (sc.HERE/n).is_file() or hashlib.sha256((sc.HERE/n).read_bytes()).hexdigest()!=h]
        sc.write_json(folder/'integrity.json',dict(protected_files=len(protected_files),changed=changed,preexisting_experiment_files_changed=altered,seconds=perf_counter()-started,no_git_commands=True))
        assert not changed and not altered


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');main()
