"""Refine the reviewed cell recommendation using fixed exports, never a search."""
from copy import deepcopy
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import csv
import json
import math
from review import (RUN, HERE, ROOT, EXP, AV, read, digest, source_tables, as_people,
                    same_people, apply_cells, map_changes, import_check, person_errors,
                    demand, check, audit, sc, canonical)


def main():
    out=HERE/'20261119T225450_984225Z'
    verification=read(out/'verification_extended.json')
    required=read(out/'C10_required_changes.json')
    changes=deepcopy(required['changes'])
    original_path=next((ROOT/'data/raw/Personaldaten').glob('Personalstammdaten*.xlsx'))
    tables=source_tables(original_path);original=as_people(tables)
    reconstructed,_=apply_cells(tables,required['cells'])
    reduced=as_people(reconstructed)
    folder=RUN/'C10_reduced_confirmed'
    snapshot=read(folder/'personnel.json');credits=read(folder/'leave_credits.json')
    fixed={p.stem:read(p) for p in folder.glob('cp_hybrid*.json')}
    assert len(fixed)==7
    protected_before=sc.protected()
    old_outputs={str(p):digest(p) for p in RUN.rglob('*') if p.is_file()}
    git_before={str(p):digest(p) for p in (ROOT.parent/'.git').rglob('*') if p.is_file()}
    refinements=[]
    for c in changes:
        if c.get('field')!='flex_obergrenze_stunden':continue
        i=c['employee_id']
        maximum=max(sum(r['net_hours'] for r in v['plan']+v['remaining_reserve'] if r['employee_id']==i)+credits[i]/60 for v in fixed.values())
        value=max(float(c['old']),math.ceil(maximum*2-1e-9)/2)
        if value<float(c['new']):
            trial=deepcopy(reduced[i]);trial['attributes'][c['field']]=value
            assert not person_errors(trial,i,fixed,credits)
            refinements.append(dict(employee_id=i,old_proposal=c['new'],reviewed_proposal=value,
                                    original=c['old'],maximum_budget_existing_cp_exports=maximum))
            c['new']=value;reduced[i]=trial
    proposed,logical=map_changes(tables,changes)
    altered,errors=apply_cells(tables,proposed)
    assert not errors and not same_people(as_people(altered),reduced,tables)
    imported=import_check(altered,original_path)
    assert not imported['quarantine'] and imported['employee_count']==173
    rows=demand()
    for name,v in fixed.items():
        base=fixed['cp_hybrid'] if name!='cp_hybrid' else None
        floor=base if name.endswith('_additions') else fixed[name.rsplit('_',1)[0]+'_additions'] if name.endswith('_bounded') else None
        replay=deepcopy(v)
        check(replay,reduced,credits,rows,base=base,floor=floor)
        assert replay['metrics']==v['metrics'] and replay.get('independent_repair')==v.get('independent_repair')
    changed_ids={c['employee_id'] for c in changes}
    minor_changes=[i for i in changed_ids if original[i]['attributes']['geburtsdatum'][:10]>'2008-11-16']
    call_changes=[dict(employee_id=i,fields=[c.get('field',c['sheet']) for c in changes if c['employee_id']==i])
                  for i in sorted(changed_ids) if original[i]['attributes']['arbeit_auf_abruf']=='Ja']
    assert not minor_changes
    compare=[];shortfalls={};raw_prod_violations={}
    for name in ['C9_availability_reserve','C10_reduced_confirmed']:
        f=RUN/name;people=read(f/'personnel.json');cr=read(f/'leave_credits.json');r=read(f/'cp_hybrid.json')
        held=read(f/'held_reserve.json')
        checked,_=audit(r['plan'],people,cr,r['remaining_reserve'])
        shortfalls[name]=dict(count=len(checked['contract_shortfalls']),
                             hours=sum(x['hours'] for x in checked['contract_shortfalls']),
                             details=checked['contract_shortfalls'],contract_minimum_hard=False)
        pp=deepcopy(people)
        for p in pp.values():p['_start_gap']=1440
        prod,_=audit(r['plan'],pp,cr,r['remaining_reserve'])
        raw_prod_violations[name]=prod['violations']
        compare.append(dict(scenario=name,**r['metrics']['All'],reserve_hours=sum(x['net_hours'] for x in held),
                            original_proposal_cells=len(read(f/'excel_changes_cumulative.json')['cells']),
                            start_gap_violations_base=len(prod['violations']),
                            base_affected_employees=len({x['employee'] for x in prod['violations']})))
    # Candidate generation is intentionally not repeated; diagnose only exported gaps.
    diagnostic_errors=[]
    for name in ['C9_availability_reserve','C10_reduced_confirmed']:
        f=RUN/name;people=read(f/'personnel.json');cr=read(f/'leave_credits.json');r=read(f/'cp_hybrid.json')
        _,counts=audit(r['plan'],people,cr,r['remaining_reserve'])
        need={(b,q):n for b,q,n in rows}
        with (f/'gap_diagnosis.csv').open(encoding='utf-8-sig',newline='') as h:diags=list(csv.DictReader(h))
        seen=set()
        for d in diags:
            b,q=d['branch'],int(d['slot']);seen.add((b,q))
            expected=dict(need=need[b,q],staff=counts[b,q,'staff'],quantity_gap=max(0,need[b,q]-counts[b,q,'staff']),
                          minimum_gap=max(0,2-counts[b,q,'staff']),cash_gap=int(counts[b,q,'KASSE']==0),
                          kitchen_gap=int(counts[b,q,'KUECHE']==0))
            if not all(float(d[k])==v for k,v in expected.items()):diagnostic_errors.append([name,b,q])
        expected_slots={(b,q) for b,q,n in rows if counts[b,q,'staff']<n or counts[b,q,'KASSE']==0 or counts[b,q,'KUECHE']==0}
        assert expected_slots==seen
    assert not diagnostic_errors
    assert protected_before==sc.protected()
    assert old_outputs=={str(p):digest(p) for p in RUN.rglob('*') if p.is_file()}
    assert git_before=={str(p):digest(p) for p in (ROOT.parent/'.git').rglob('*') if p.is_file()}
    def jwrite(name,value):
        with (out/name).open('x',encoding='utf8') as f:json.dump(value,f,ensure_ascii=False,indent=2)
    def cwrite(name,values):
        with (out/name).open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(values[0]));w.writeheader()
            w.writerows({k:canonical(v) if isinstance(v,(dict,list)) else v for k,v in r.items()} for r in values)
    jwrite('C10_ADJUSTMENTS_FINAL.json',dict(original_source_sha256=digest(original_path),
        scope='Sufficient for the seven existing C10 CP exports only, with unchanged 57h held reserve; no guarantee for new searches or the original Greedy exports',
        changes=changes,cells=proposed,removed=verification['reduction']['jointly_removed'],partial_cap_reductions=refinements,
        experiment_valid_from='2026-11-16',valid_from_not_representable_in_original_excel=True,
        separate_held_reserve=str(folder/'held_reserve.json')))
    cwrite('C10_ADJUSTMENTS_FINAL.csv',logical)
    cwrite('C10_CELLS_FINAL.csv',proposed)
    cwrite('C9_C10_comparison.csv',compare)
    jwrite('completion_supplement.json',dict(partial_cap_reductions=refinements,changes=len(changes),cells=len(proposed),
        fixed_cp_replays_passed=7,full_import_check=imported,diagnostic_errors=diagnostic_errors,
        minority_changes=minor_changes,changed_call_employees=call_changes,
        contract_shortfalls=shortfalls,base_start_gap_violations=raw_prod_violations,
        comparison=compare,protected_unchanged=True,existing_results_unchanged=True,git_unchanged=True,
        candidate_count_and_candidate_bounds_not_regenerated=True,
        no_new_planning_runs=True,verifier_sha256=digest(__file__),reviewed_at=datetime.now(timezone.utc).isoformat()))
    lines=[
        'Abschluss und Empfehlung aus vorhandenen Exporten',
        '',
        'Der ursprüngliche KeyError ist durch die bereits vorgefundene Korrektur der report-Funktion behoben.',
        'Der Unterschied zur archivierten Vorversion betrifft ausschließlich report; neue Qualifikationen werden vor Verfügbarkeitszeilen behandelt.',
        'Der Realdaten-Render wurde ohne Import des Runners und ohne Solver erneut geprüft. failure.json bleibt als historischer Nachweis erhalten.',
        '',
        '134 Planexporte aus C9, C10, S0-S5 und T6-T8 wurden samt Viertelstunden-CSV, Kennzahlen, Kosten, Reserve, Rollenpaarung und Krankheitsreparaturen erneut geprüft.',
        'Die aktuelle Szenariokonsistenz ist nachgewiesen. Kandidatenlisten und deren theoretische Untergrenzen wurden nicht neu erzeugt; kein Optimalitäts- oder Rechtsnachweis.',
        '',
        'Die ursprünglichen 955 Zellen sind adressierbar, widerspruchsfrei, ohne identische Doppelzeilen und importieren im Arbeitsspeicher ohne Quarantäne.',
        'Der Import erzeugt exakt den ursprünglichen C10-Snapshot mit 173 IDs. Die Originaldatei wurde nicht gespeichert oder geändert.',
        '56 Verfügbarkeitspaare überlappen sich; 16 Paare enthalten einander. Das sind Intervallvereinigungen, keine zusätzlich gezählten Personalstunden.',
        '',
        'Für die sieben vorhandenen C10-CP-Pläne einschließlich aller sechs Krankheitsreparaturen sind folgende drei vollständigen Änderungen entbehrlich:',
        '- M0018: Obergrenze bleibt bei original 35 statt 35,5 Stunden.',
        '- M0021: Obergrenze bleibt bei original 38 statt 39 Stunden.',
        '- M0099: Sonntag bleibt original 10:00-19:30 statt 07:00-19:30.',
        'Zwei weitere Erhöhungen können teilweise reduziert werden:',
        '- M0022: 36,5 statt 37 Stunden (Original 32).',
        '- M0079: 22,5 statt 23 Stunden (Original 18).',
        f'Die gemeinsam erneut geprüfte Empfehlung umfasst {len(changes)} logische Änderungen und {len(proposed)} Zellen: 29 Obergrenzen, 8 Nachtzusagen, 5 Wochenendzusagen, 16 Qualifikationen, 142 neue Verfügbarkeitszeilen und die Mitternachtskorrektur von M0066.',
        'Die Primärdateien sind C10_ADJUSTMENTS_FINAL.json/csv und C10_CELLS_FINAL.csv. Die frühere required-Liste ist nur ein Zwischenstand vor den zwei teilweisen Kürzungen.',
        'Alle verbleibenden vollständigen Änderungen sind in dieser geprüften Kombination durch mindestens einen festen Plan oder die gehaltene Reserve erforderlich.',
        'Das beweist weder globale Minimalität noch das gleiche Ergebnis einer erneuten zeitbegrenzten Suche. Die ursprünglichen Greedy-Exporte sind nach dieser Reduktion nicht sämtlich zulässig.',
        '',
        'C10 ist der bevorzugte Kandidat für eine mengenorientierte synthetische Basis: 90,6741% Abdeckung, 391,5h Mengenlücke, 11h Kasse, 17h Küche, 10h Mindestlücke, 63397,05 EUR Nettoarbeitslohn, 57h Reserve.',
        'C9: 90,1739%, 412,5h Mengenlücke, 12h Kasse, 13,5h Küche, 8,5h Mindestlücke, 63920,23 EUR, ebenfalls 57h Reserve.',
        'C10 gewinnt 21h Mengenabdeckung und kostet rechnerisch 523,18 EUR weniger, hat aber 2,5h mehr Rollen- und 1,5h mehr Mindestlücken. Bei Priorität Pflichtrollen/Mindestbesetzung ist C9 vorzuziehen.',
        'C10 verwendete den C9-Incumbent plus weitere Suchzeit; der Unterschied ist kein isolierter kausaler Nachweis einer besseren Personalbasis.',
        'Beide CP-Grundpläne: M0001 und M0136 sind mit Zusatzdiensten wiederherstellbar. Der Dreifachausfall lässt zunächst 1h Mengenlücke; nach einer begrenzten Grunddienständerung keine zusätzliche Mengen-/Rollen-/Mindestlücke.',
        '',
        'Wesentliche Übernahmehindernisse:',
        '- Produktive Konfiguration verlangt 1440 Minuten zwischen Dienststarts, das Experiment 0 zusätzlich zur 11h-Ruhe. Bereits die Grundpläne haben damit zahlreiche Unverträglichkeiten; beide Varianten sind nicht direkt produktiv nachgewiesen.',
        '- Excel speichert weder experiment_valid_from noch gehaltene Reserve. Gültigkeit ab 16.11.2026 und 57h Reserve müssen separat erhalten werden; sonst gehen Voraussetzungen der gemessenen Ergebnisse verloren.',
        '- Qualifikationen benötigen tatsächliche Schulungsnachweise; Schulungen selbst wurden nicht geändert. M0125 erhält eine Qualifikation, sein Abrufvertrag und seine Referenzfenster bleiben unverändert.',
        '- Keine Minderjährigenänderung, keine Änderungen an Urlaub/Schule/Abrufvereinbarungen, keine erhöhten Minijobobergrenzen; keine rechnerische Überschreitung der im Original hinterlegten 603-EUR-Regel bei regelmäßigem Ausschöpfen der effektiven Obergrenzen.',
        '- Vertragsuntergrenzen bleiben weiche Ziele; keine Zusage einer vollständigen Vertragserfüllung. Enge auf eine Planfamilie zugeschnittene Obergrenzen bieten wenig zusätzliche Robustheit.',
        '- Vor Übernahme ist ein echter Import einer ausdrücklich freigegebenen Excel-Kopie samt Metadaten/Reserve-Rundlauf und Validierung gegen das festgelegte Zielregelprofil erforderlich. Eine neue Optimierung, Wiederholung mit mehreren Seeds und erweiterten Ausfällen/Nachbarwochen wäre ein gesonderter nächster Auftrag.',
        '',
        '18.209 geschützte Dateien unverändert seit dem Lauf; während der Nachprüfung keine bestehenden Experimentdateien und keine Git-Dateien geändert.',
        'Historische Experimentänderungen vor dieser Nachprüfung: README.md sowie die bekannte Berichtskorrektur in run_personnel.py/test_final_personnel.py. Sie sind im Integritätsnachweis separat ausgewiesen.',
    ]
    with (out/'FINAL_REVIEW_REPORT.txt').open('x',encoding='utf8') as f:f.write('\n'.join(lines)+'\n')
    print(json.dumps(dict(output=str(out),partial_cap_reductions=refinements,logical_changes=len(changes),cells=len(proposed),
                          import_rejections=len(imported['quarantine']),minor_changes=minor_changes,call_changes=call_changes,
                          base_production_conflicts=[{k:r[k] for k in ['scenario','start_gap_violations_base','base_affected_employees']} for r in compare]),ensure_ascii=False))


if __name__=='__main__':main()
