"""Replay exports and audit proposed cells. No planner/solver is imported or called.

Original workbooks are opened read-only. Import checks use sqlite :memory: and
an in-memory workbook adapter; no workbook or production database is saved.
Run with the bundled interpreter and -B. Every output uses exclusive creation.
"""
from pathlib import Path
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, date, time, timezone
from types import SimpleNamespace
import ast
import csv
import hashlib
import json
import math
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
RUN = HERE.parent
EXP = RUN.parents[1]
ROOT = EXP.parents[1]
sys.path[:0] = [str(EXP), str(ROOT / 'src')]
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter
import scenario as sc
from audit import audit, stamp, windows
from audit_roles import check
from audit_hybrid import check_pair
from restaurant_planning.pipeline import Importer
from restaurant_planning.storage import SCHEMA

AV = 'Verf\u00fcgbarkeit'
QUAL = 'Qualifikationen'
LIMITED = (AV, QUAL)
OUT = HERE / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')


def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))


def digest(p):
    with Path(p).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def canonical(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, default=str)


def scalar(x):
    return x.isoformat() if isinstance(x, (date, datetime, time)) else x


def rows_of(table):
    return [dict(zip(table[0], row)) for row in table[1:] if any(x is not None for x in row)]


def source_tables(path):
    wb = load_workbook(path, read_only=True, data_only=False)
    try:
        return {s.title: [[scalar(x) for x in row] for row in s.values] for s in wb}
    finally:
        wb.close()


def as_people(tables):
    people = {r['mitarbeiter_id']: dict(attributes=r, details={}) for r in rows_of(tables['Mitarbeitende'])}
    for sheet in ['Qualifikationen', AV, 'Abwesenheiten', 'Schulzeiten', 'Standortwechsel',
                  'Schulungen', 'Abrufvereinbarungen', 'Abruf-Referenzfenster']:
        for row in rows_of(tables[sheet]):
            row = {k: v for k, v in row.items() if k is not None}
            people[row['mitarbeiter_id']]['details'].setdefault(sheet, []).append(row)
    return people


def same_people(a, b, tables):
    errors = []
    if set(a) != set(b):
        errors.append('Employee ID sets differ')
    for i in set(a) & set(b):
        if a[i]['attributes'] != b[i]['attributes']:
            errors.append(f'{i}: attributes differ')
        for sheet in set(a[i]['details']) | set(b[i]['details']):
            fields = [k for k in tables[sheet][0] if k is not None]
            norm = lambda r: canonical({k: r.get(k) for k in fields})
            if Counter(norm(r) for r in a[i]['details'].get(sheet, [])) != Counter(norm(r) for r in b[i]['details'].get(sheet, [])):
                errors.append(f'{i}: {sheet} multiset differs')
    return errors


def apply_cells(tables, cells):
    out = deepcopy(tables)
    errors = []
    seen = {}
    for n, c in enumerate(cells):
        key = (c['sheet'], c['cell'])
        if key in seen:
            errors.append(dict(index=n, code='DUPLICATE_TARGET_CELL', cell=key,
                               conflicting=seen[key] != c['new']))
        seen[key] = c['new']
        if c['sheet'] not in out:
            errors.append(dict(index=n, code='MISSING_SHEET')); continue
        r, col = coordinate_to_tuple(c['cell'])
        t = out[c['sheet']]
        if r <= 1 or col > len(t[0]) or t[0][col-1] != c['field']:
            errors.append(dict(index=n, code='HEADER_OR_COORDINATE_MISMATCH')); continue
        original = tables[c['sheet']]
        old = original[r-1][col-1] if r <= len(original) else None
        if old != c['old']:
            errors.append(dict(index=n, code='OLD_VALUE_MISMATCH', cell=key, actual=old, declared=c['old']))
        if c['action'] == 'append_row' and r <= len(original):
            errors.append(dict(index=n, code='APPEND_OVER_ORIGINAL_ROW', cell=key))
        if isinstance(c['new'], str) and c['new'].startswith('='):
            errors.append(dict(index=n, code='UNEXPECTED_FORMULA', cell=key))
        while len(t) < r:
            t.append([None] * len(t[0]))
        t[r-1][col-1] = c['new']
        if c['old'] == c['new']:
            errors.append(dict(index=n, code='NO_OP_CELL', cell=key))
    return out, errors


def import_check(tables, path):
    """Run the actual master importer, replacing only its workbook reader."""
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    imp = Importer(db)
    def memory_workbook(_path, kind):
        sid = db.execute('INSERT INTO sources(path,sha256,kind) VALUES(?,?,?)',
                         (str(path), digest(path), kind)).lastrowid
        rows = {s: [(n, row) for n, row in enumerate(rr, 1) if any(x is not None for x in row)] for s, rr in tables.items()}
        return sid, rows
    imp.workbook = memory_workbook
    imp.master(path)
    result = dict(employee_count=db.execute('SELECT COUNT(*) FROM employees').fetchone()[0],
                  quarantine=[dict(r) for r in db.execute('SELECT location,reason,payload FROM quarantine')],
                  issues=[dict(r) for r in db.execute('SELECT severity,code,location,message FROM issues')],
                  counts=dict(imp.counts), database=':memory:', workbook_saved=False)
    db.close()
    return result


def demand():
    with (ROOT/'reports/staffing_review/capacity_window_scenarios.csv').open(encoding='utf-8-sig', newline='') as f:
        forecast = [r for r in csv.DictReader(f) if float(r['orders_per_employee_hour']) == 6]
    out = []
    for r in forecast:
        h = float(r['open_hours'])
        n = max(2, math.ceil(float(r['predicted_orders'])/(6*h))) if h else 0
        for t in range(stamp(r['timestamp']), stamp(r['timestamp'])+240, 15):
            a, b = sc.OPEN[r['branch_id']]
            m = t % 1440
            if a == b or (a <= m < b if a < b else m >= a or m < b):
                out.append((r['branch_id'], t//15, n))
    return sorted(out)


def replay(folder, rows):
    people = read(folder/'personnel.json'); credits = read(folder/'leave_credits.json')
    held = read(folder/'held_reserve.json'); held_by = {r['key']:r for r in held}
    assert len(held_by) == len(held)
    files = {}
    for p in folder.glob('*.json'):
        v = read(p)
        if isinstance(v, dict) and 'plan' in v:
            files[p.stem] = v
    assert len(people) == 173 and set(people) == {f'M{i:04}' for i in range(1,174)}
    records = []
    for name, v in sorted(files.items()):
        before = deepcopy(v.get('independent_repair'))
        base = floor = None
        if name.endswith(('_additions','_bounded')):
            prefix = 'greedy_hybrid' if name.startswith('greedy_hybrid_') else 'cp_hybrid'
            base = files[prefix]
            floor = base if name.endswith('_additions') else files[name.rsplit('_',1)[0]+'_additions']
        check(v, people, credits, rows, base=base, floor=floor)
        assert v.get('independent_repair') == before, (name, 'Repair metrics changed')
        _, counts = audit(v['plan'], people, credits, v['remaining_reserve'], v.get('absent'))
        for branch, m in v['metrics'].items():
            rr = [r for r in rows if branch == 'All' or r[0] == branch]
            need = sum(n for b,q,n in rr)/4
            short = sum(max(0,n-counts[b,q,'staff']) for b,q,n in rr)/4
            mini = sum(max(0,2-counts[b,q,'staff']) for b,q,n in rr)/4
            role = sum(max(0,1-counts[b,q,r]) for b,q,n in rr for r in ['KASSE','KUECHE'])/4
            for k, x in dict(required_hours=need, covered_hours=need-short, uncovered_hours=short,
                             minimum_gap_hours=mini, role_gap_hours=role, coverage_ratio=(need-short)/need).items():
                assert abs(m[k]-x) < 1e-7, (name, branch, k)
            assert m['duties'] == len([x for x in v['plan'] if branch == 'All' or x['branch_id'] == branch])
        keys = {r['key'] for r in v['plan']}
        expected = {k for k in held_by if k not in keys}
        assert {r['key'] for r in v['remaining_reserve']} == expected, (name,'held reserve mismatch')
        for r in v['remaining_reserve']:
            assert r == held_by[r['key']]
        for r in v['plan']:
            s,t = stamp(r['start']),stamp(r['end'])
            br = tuple((stamp(a),stamp(b)) for a,b in r['breaks'])
            assert r['key'] == f"{r['employee_id']}|{r['branch_id']}|{r['role']}|{s}|{t}|{br}"
        nominal = sum(float(r['net_hours'])*float(people[r['employee_id']]['attributes']['bruttostundenlohn_eur']) for r in v['plan'])
        assert abs(nominal-v['nominal_reserved_wage_eur'])<1e-6
        with (folder/(name+'_coverage.csv')).open(encoding='utf-8-sig',newline='') as f:
            coverage = list(csv.DictReader(f))
        assert len(coverage)==len(rows)
        for cv,(b,q,n) in zip(coverage,rows):
            expected_cv = dict(slot=q,required=n,assigned=counts[b,q,'staff'],KASSE=counts[b,q,'KASSE'],
                               KUECHE=counts[b,q,'KUECHE'],shortage=max(0,n-counts[b,q,'staff']),
                               minimum_gap=max(0,2-counts[b,q,'staff']),
                               role_gap=sum(max(0,1-counts[b,q,r]) for r in ['KASSE','KUECHE']))
            assert cv['branch']==b and stamp(cv['start'])==q*15
            assert all(float(cv[k])==x for k,x in expected_cv.items()), (name,cv)
        records.append(dict(scenario=folder.name,plan=name,passed=True,metrics=v['metrics']['All'],
                            repair=v.get('independent_repair'),reserve_hours=sum(r['net_hours'] for r in held)))
    for a,b in [('greedy','greedy_hybrid'),('cp_quantity','cp_hybrid')]:
        check_pair(files[a],files[b],people,credits,rows)
    return people,credits,held,files,records


def person_errors(person, i, plans, credits, start_gap=0):
    p = deepcopy(person)
    p['_start_gap'] = start_gap
    errors = []
    for name,r in plans.items():
        old = plans['cp_hybrid'] if name.startswith('cp_hybrid_') else plans.get('greedy_hybrid')
        keys = {x['key'] for x in old['plan']} if old else set()
        new = [x['key'] for x in r['plan'] if x['key'] not in keys] if name.endswith(('_additions','_bounded')) else []
        result,_ = audit([x for x in r['plan'] if x['employee_id']==i],{i:p},{i:credits[i]},
                         [x for x in r['remaining_reserve'] if x['employee_id']==i],r.get('absent'),3480,new)
        if result['violations']:
            errors.append(dict(plan=name,violations=result['violations']))
    return errors


def reverse(person, c):
    out = deepcopy(person)
    if c['action']=='attribute':out['attributes'][c['field']]=deepcopy(c['old'])
    elif c['action']=='append':out['details'][c['sheet']].remove(c['new'])
    else:
        rr=out['details'][c['sheet']];rr[rr.index(c['new'])]=deepcopy(c['old'])
    return out


def map_changes(original_tables, changes):
    cells=[];logical=[];nextrow={s:len(rr)+1 for s,rr in original_tables.items()}
    for c in changes:
        sheet=c['sheet'];fields=original_tables[sheet][0];i=c['employee_id']
        if c['action']=='attribute':
            row=next(n for n,r in enumerate(original_tables[sheet],1) if r[0]==i)
            values={c['field']:c['new']};action='update'
        elif c['action']=='append':
            row=nextrow[sheet];nextrow[sheet]+=1;values={k:c['new'].get(k) for k in fields};action='append_row'
        else:
            old={k:c['old'].get(k) for k in fields}
            row=next(n for n,r in enumerate(original_tables[sheet],1) if dict(zip(fields,r))==old)
            values={k:c['new'].get(k) for k in fields if c['new'].get(k)!=old[k]};action='update'
        addresses=[]
        for field,value in values.items():
            col=fields.index(field)+1;addr=f'{get_column_letter(col)}{row}';addresses.append(addr)
            before=original_tables[sheet][row-1][col-1] if row<=len(original_tables[sheet]) else None
            cells.append(dict(employee_id=i,sheet=sheet,cell=addr,field=field,old=before,new=value,action=action))
        logical.append(dict(employee_id=i,sheet=sheet,action=c['action'],field=c.get('field',''),
                            addresses=','.join(addresses),old=c['old'],new=c['new']))
    return cells,logical


def main():
    assert not OUT.exists()
    initial_exp={p.relative_to(EXP).as_posix():digest(p) for p in EXP.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(HERE)}
    baseline=read(RUN/'protected_before.json')
    current_protected=sc.protected()
    protected_diff=[k for k in baseline.keys()|current_protected.keys() if baseline.get(k)!=current_protected.get(k)]
    gitpaths=[p for p in (ROOT.parent/'.git').rglob('*') if p.is_file()]
    git_before={str(p):digest(p) for p in gitpaths}
    prior_catalog=read(RUN/'preexisting_experiment_hashes.json')
    historical_drift=[k for k,h in prior_catalog.items() if not (EXP/k).is_file() or digest(EXP/k)!=h]
    print('Integrity snapshot recorded; replaying existing exports only.',flush=True)
    original_path=next((ROOT/'data/raw/Personaldaten').glob('Personalstammdaten*.xlsx'))
    tables=source_tables(original_path);original=as_people(tables)
    rows=demand();records=[];contexts={}
    folders=[RUN/'C9_availability_reserve',RUN/'C10_reduced_confirmed']
    folders += sorted(p for p in (EXP/'personnel_runs/20261119T213331_427605Z').glob('S*') if p.is_dir())
    folders += sorted(p for p in (EXP/'target_personnel_runs/20261119T220447_297180Z').glob('T*') if p.is_dir())
    for folder in folders:
        print('Replaying',folder.name,flush=True)
        ctx=replay(folder,rows);contexts[folder.name]=ctx;records+=ctx[-1]
    c10,credits,held,plans,_=contexts['C10_reduced_confirmed']
    c9=contexts['C9_availability_reserve']
    proposal=read(RUN/'C10_reduced_confirmed/excel_changes_cumulative.json')
    cells=proposal['cells'];assert len(cells)==955
    applied,cell_errors=apply_cells(tables,cells)
    roundtrip_errors=same_people(as_people(applied),c10,tables)
    import_result=import_check(applied,original_path)
    # Compare physical row signatures, independent of the importer's checks.
    duplicates=[];contained=[];overlaps=[]
    for sheet in LIMITED:
        counts=Counter(canonical(r) for r in applied[sheet][1:] if any(x is not None for x in r))
        duplicates += [dict(sheet=sheet,row=json.loads(r),count=n) for r,n in counts.items() if n>1]
    for i,p in c10.items():
        rr=p['details'].get(AV,[])
        for j,r in enumerate(rr):
            s=int(r['verfuegbar_ab'][:2])*60+int(r['verfuegbar_ab'][3:])
            t=int(r['verfuegbar_bis'][:2])*60+int(r['verfuegbar_bis'][3:])+(1440 if r['bis_folgetag']=='Ja' else 0)
            for k,z in enumerate(rr):
                if j>=k or z['wochentag']!=r['wochentag']:continue
                a=int(z['verfuegbar_ab'][:2])*60+int(z['verfuegbar_ab'][3:])
                b=int(z['verfuegbar_bis'][:2])*60+int(z['verfuegbar_bis'][3:])+(1440 if z['bis_folgetag']=='Ja' else 0)
                if s<b and a<t:
                    overlaps.append(dict(employee_id=i,first=r,second=z))
                    if (s<=a and b<=t) or (a<=s and t<=b):contained.append(dict(employee_id=i,first=r,second=z))
    changes=read(RUN/'C10_reduced_confirmed/changes_from_original.json')
    fixed={k:v for k,v in plans.items() if k=='cp_hybrid' or k.startswith('cp_hybrid_')}
    individual=[]
    for n,c in enumerate(changes):
        errors=person_errors(reverse(c10[c['employee_id']],c),c['employee_id'],fixed,credits)
        individual.append(dict(index=n,employee_id=c['employee_id'],sheet=c['sheet'],action=c['action'],field=c.get('field'),
                               removable_alone_for_fixed_cp_family=not errors,blocking_rules=sorted({v['code'] for e in errors for v in e['violations']})))
    reduced=deepcopy(c10);retained=deepcopy(changes);removed=[]
    # Constructive joint reduction, never interpreted as a new optimization run.
    for c in list(reversed(retained)):
        trial=reverse(reduced[c['employee_id']],c)
        if not person_errors(trial,c['employee_id'],fixed,credits):
            reduced[c['employee_id']]=trial;retained.remove(c);removed.append(c)
    for p in reduced.values():p.pop('_start_gap',None)
    reduced_cells,logical=map_changes(tables,retained)
    reduced_tables,reduced_cell_errors=apply_cells(tables,reduced_cells)
    reduced_roundtrip=same_people(as_people(reduced_tables),reduced,tables)
    reduced_import=import_check(reduced_tables,original_path)
    assert not any(person_errors(p,i,fixed,credits) for i,p in reduced.items())
    # Audit the proposed reduced people against every full fixed CP export again.
    for name,r in fixed.items():
        base=plans['cp_hybrid'] if name!='cp_hybrid' else None
        floor=base if name.endswith('_additions') else plans[name.rsplit('_',1)[0]+'_additions'] if name.endswith('_bounded') else None
        v=deepcopy(r);check(v,reduced,credits,rows,base=base,floor=floor)
        assert v['metrics']==r['metrics'] and v.get('independent_repair')==r.get('independent_repair')
    print('All stored plans replayed. Checking contract profiles and report fix.',flush=True)
    cap_rows=[]
    for c in changes:
        if c.get('field')!='flex_obergrenze_stunden':continue
        i=c['employee_id'];p=c10[i];a=p['attributes'];used={}
        for name,r in fixed.items():
            used[name]=sum(x['net_hours'] for x in r['plan']+r['remaining_reserve'] if x['employee_id']==i)+credits[i]/60
        cap_rows.append(dict(employee_id=i,old=c['old'],new=c['new'],employment_model=a['beschaeftigungsmodell'],
                             contract_hours=a['vertragsstunden_woche'],lower_bound=a['flex_untergrenze_stunden'],
                             max_fixed_cp_budget=max(used.values()),slack=float(c['new'])-max(used.values()),
                             budget_by_plan=used,call_work=a['arbeit_auf_abruf'],
                             age_protected=a['geburtsdatum'][:10]>'2008-11-16'))
    protected_person_changes=[]
    for i,p in c10.items():
        b=original[i]
        for cat in set(p['details'])|set(b['details']):
            if cat not in LIMITED and p['details'].get(cat,[])!=b['details'].get(cat,[]):protected_person_changes.append([i,cat])
        for field in set(p['attributes'])|set(b['attributes']):
            if field not in ['flex_obergrenze_stunden','bereitschaft_nachtschicht','wochenendverfuegbar_grundsaetzlich'] and p['attributes'].get(field)!=b['attributes'].get(field):protected_person_changes.append([i,field])
    prod=read(ROOT/'config/planning.json');prod_gap=prod['minimum_start_gap_minutes']
    prod_violations={name:[dict(employee_id=i,checks=person_errors(p,i,ctx[3],ctx[1],prod_gap)) for i,p in ctx[0].items()
                           if person_errors(p,i,ctx[3],ctx[1],prod_gap)] for name,ctx in contexts.items() if name.startswith('C')}
    # Report function is extracted as an AST: no runner, solver, candidates or tests are invoked.
    live_ast=ast.parse((EXP/'run_personnel.py').read_text(encoding='utf8'))
    old_ast=ast.parse((RUN/'runner_before_report_fix.py').read_text(encoding='utf8'))
    nodes=lambda tree:{x.name:ast.dump(x,include_attributes=False) for x in tree.body if isinstance(x,(ast.FunctionDef,ast.ClassDef))}
    newnodes,oldnodes=nodes(live_ast),nodes(old_ast)
    changed_functions=[n for n in newnodes.keys()|oldnodes.keys() if newnodes.get(n)!=oldnodes.get(n)]
    report_node=next(x for x in live_ast.body if isinstance(x,ast.FunctionDef) and x.name=='report')
    ns={'sc':SimpleNamespace(SCENARIOS=sc.SCENARIOS)}
    exec(compile(ast.Module(body=[report_node],type_ignores=[]),'<report-only>','exec'),ns)
    variants={};results={}
    for name in ['C9_availability_reserve','C10_reduced_confirmed']:
        ctx=contexts[name]
        ch=read(RUN/name/('changes_from_original.json' if name.startswith('C10') else 'changes_from_experiment_baseline.json'))
        variants[name]=dict(result=ctx[3]['cp_hybrid'],guards=[SimpleNamespace(net=x['net_hours']*60) for x in ctx[2]],
                            changes=ch,repairs={k:v for k,v in ctx[3].items() if k.startswith('cp_hybrid_')})
        results[name+'_greedy_hybrid']=ctx[3]['greedy_hybrid']
    rendered=ns['report'](RUN,variants,results,read(RUN/'removed_optional_changes.json'))
    assert 'KUECHE Niveau fehlt -> 2' in rendered
    report_fix=dict(changed_functions_since_backup=changed_functions,real_export_render_passed=True,
                    new_qualification_rows_handled=True,no_planner_imported=True,
                    original_failure_preserved=(RUN/'failure.json').is_file())
    # Profiles are checked against the workbook's own rules, not a legal opinion.
    minijob=[]
    for i,p in c10.items():
        a=p['attributes']
        if a['beschaeftigungsmodell']!='Minijob':continue
        ceiling=float(a['flex_obergrenze_stunden'])
        if a['arbeit_auf_abruf']=='Ja':ceiling=min(ceiling,float(p['details']['Abrufvereinbarungen'][0]['max_abrufstunden_woche']))
        monthly=ceiling*52/12*float(a['bruttostundenlohn_eur'])
        if monthly>603+1e-7:minijob.append(dict(employee_id=i,ceiling_hours=ceiling,hypothetical_monthly_at_cap=monthly,
                                               original_ceiling=original[i]['attributes']['flex_obergrenze_stunden']))
    optional_greedy=[]
    for i,p in reduced.items():
        e=person_errors(p,i,{k:v for k,v in plans.items() if k.startswith('greedy')},credits)
        if e:optional_greedy.append(dict(employee_id=i,blocking_rules=sorted({v['code'] for x in e for v in x['violations']})))
    # Check input summary rows against independent JSON replay.
    summary_errors=[]
    index={(x['scenario']+'_'+x['plan'],b):m for x in records if x['scenario'].startswith('C')
           for b,m in contexts[x['scenario']][3][x['plan']]['metrics'].items()}
    with (RUN/'summary.csv').open(encoding='utf-8-sig',newline='') as f:
        summary=list(csv.DictReader(f))
    for r in summary:
        key=(r['name'],r['branch'])
        if key not in index:summary_errors.append(dict(code='UNKNOWN_SUMMARY_PLAN',key=key));continue
        for k,v in index[key].items():
            if k in r and abs(float(r[k])-v)>1e-6:summary_errors.append(dict(key=key,field=k))
    assert len(summary)==len(index)
    current_after=sc.protected()
    changed_during=[k for k in current_protected.keys()|current_after.keys() if current_protected.get(k)!=current_after.get(k)]
    exp_after={p.relative_to(EXP).as_posix():digest(p) for p in EXP.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(HERE)}
    changed_exp=[k for k in initial_exp.keys()|exp_after.keys() if initial_exp.get(k)!=exp_after.get(k)]
    git_after={str(p):digest(p) for p in (ROOT.parent/'.git').rglob('*') if p.is_file()}
    assert not changed_during and not changed_exp and git_before==git_after
    integrity=dict(protected_count=len(baseline),changed_since_original_run=protected_diff,changed_during_review=changed_during,
                   preexisting_experiment_files_changed_during_review=changed_exp,git_files_unchanged=git_before==git_after,
                   historical_experiment_drift=historical_drift,source_excel_sha256=digest(original_path),
                   source_excel_matches_proposal=digest(original_path)==proposal['source_sha256'],
                   checked_at=datetime.now(timezone.utc).isoformat(),verifier_sha256=digest(__file__),no_planning_runs=True)
    result=dict(plans_replayed=len(records),scenario_count=len(contexts),all_existing_plan_checks_passed=True,
                records=records,summary_errors=summary_errors,report_fix=report_fix,
                excel=dict(cell_count=len(cells),cell_errors=cell_errors,roundtrip_errors=roundtrip_errors,
                           duplicate_rows=duplicates,availability_overlaps=overlaps,availability_containments=contained,
                           import_check=import_result,protected_person_changes=protected_person_changes,
                           cap_checks=cap_rows,minijob_at_ceiling_warnings=minijob),
                reduction=dict(original_logical_changes=len(changes),retained=len(retained),removed=len(removed),
                               individuals=individual,jointly_removed=removed,retained_logical=logical,
                               cells=len(reduced_cells),cell_errors=reduced_cell_errors,roundtrip_errors=reduced_roundtrip,
                               import_check=reduced_import,fixed_cp_plans=len(fixed),fixed_cp_family_preserved=True,
                               original_greedy_family_not_preserved=optional_greedy,
                               no_new_search_performed=True,global_minimality_proven=False,new_run_reproducibility_proven=False),
                productive_profile=dict(minimum_start_gap_minutes=prod_gap,experiment_start_gap_minutes=0,
                                        existing_plan_violations=prod_violations),integrity=integrity)
    OUT.mkdir(parents=True,exist_ok=False)
    def write_json(name,value):
        with (OUT/name).open('x',encoding='utf8') as f:json.dump(value,f,ensure_ascii=False,indent=2)
    def write_csv(name,values):
        if not values:return
        with (OUT/name).open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(values[0]));w.writeheader()
            w.writerows({k:canonical(v) if isinstance(v,(dict,list)) else v for k,v in x.items()} for x in values)
    write_json('verification_extended.json',result)
    write_json('integrity_extended.json',integrity)
    write_json('C10_required_changes.json',dict(scope='Joint reduction for the seven existing C10 CP exports only; no guarantee for new search or original Greedy exports',changes=retained,cells=reduced_cells))
    write_csv('C10_required_changes.csv',logical)
    write_csv('C10_required_cells.csv',reduced_cells)
    write_csv('C10_cap_review.csv',cap_rows)
    write_csv('C10_optional_changes.csv',individual)
    lines=['Nachprüfung und Abschluss des vorhandenen Personalszenario-Laufs',
           'Keine neue CP-SAT-/Greedy-Suche. Originaldateien, alte Ergebnisse und Git unverändert.',
           f'{len(records)} Pläne aus {len(contexts)} Szenarien unabhängig erneut geprüft; alle Planprüfungen bestanden.',
           f'Zellliste: {len(cells)} Einträge, {len(cell_errors)} Zellfehler, {len(roundtrip_errors)} Snapshotabweichungen, {len(import_result["quarantine"])} Importablehnungen.',
           f'Exakte doppelte Zeilen: {len(duplicates)}; überlappende Verfügbarkeitspaare: {len(overlaps)}; davon enthaltene Intervalle: {len(contained)}.',
           'Überlappung ist eine Verfügbarkeitsvereinigung, keine doppelte Arbeitskapazität.',
           f'Gemeinsam entfernbare logische Änderungen: {len(removed)}; verbleibend {len(retained)}, {len(reduced_cells)} Zellen.',
           'Die Reduktion erhält nur die sieben vorhandenen CP-Pläne einschließlich Reserve und Krankheitsreparaturen. Kein neuer Planungsnachweis und kein globales Minimum.',
           f'Produktive Konfiguration: {prod_gap} Minuten Startsperre; Experiment: 0. Siehe Einzelverletzungen im Gesamtnachweis.',
           f'Historische Änderungen seit Laufbeginn: {historical_drift}. Während dieser Prüfung: keine.',
           'Kosten = produktive Nettozeit x Stundenlohn; keine vollständigen Reserve-/Arbeitgeberkosten.',
           'C10 hat die höchste gemessene Mengenabdeckung; C9 weniger Rollen-/Mindestlücken. C10 nutzte C9 als Startplan und zusätzliche Suchzeit.',
           'Vor Übernahme: Original-Excel nur an Kopie importieren; gültig-ab und Reserven separat sichern; produktives Regelprofil, Nachbarwochen, Urlaubsgutschrift, Qualifikationen und freiwillige Zusagen prüfen.',
           'Die aktuelle report-Funktion verarbeitet neue Qualifikationszeilen ohne wochtentag-Zugriff; vollständiger Realdaten-Render wurde ohne Solver geprüft.',
           'Der vorhandene historische Abschlussbericht behauptet pauschal frische Greedy-Starts; das trifft auf C10 nicht zu. Die Manifestangabe zum warmen C9-Start ist maßgeblich.',
           'Keine Betriebs-/Rechtsfreigabe, kein globaler Optimalitätsnachweis.']
    lines += ['','Vergleich der CP-Hybridgrundpläne:']
    for name,ctx in contexts.items():
        m=ctx[3]['cp_hybrid']['metrics']['All']
        lines.append(f'{name}: {100*m["coverage_ratio"]:.4f}%, gedeckt {m["covered_hours"]}h, offen {m["uncovered_hours"]}h, Kasse {m["cash_gap_hours"]}h, Küche {m["kitchen_gap_hours"]}h, Minimum {m["minimum_gap_hours"]}h, Lohn {m["wage_cost_eur"]:.2f} EUR, Reserve {sum(x["net_hours"] for x in ctx[2])}h.')
    with (OUT/'ABSCHLUSSPRUEFUNG.txt').open('x',encoding='utf8') as f:f.write('\n'.join(lines)+'\n')
    print(json.dumps(dict(output=str(OUT),plans=len(records),cell_errors=len(cell_errors),roundtrip_errors=roundtrip_errors,
                          duplicate_rows=len(duplicates),quarantine=len(import_result['quarantine']),
                          individual_removable=sum(x['removable_alone_for_fixed_cp_family'] for x in individual),
                          jointly_removed=len(removed),retained=len(retained),required_cells=len(reduced_cells),
                          production_conflicting_employees={k:len(v) for k,v in prod_violations.items()},
                          historical_drift=historical_drift,protected_diff=protected_diff),ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
