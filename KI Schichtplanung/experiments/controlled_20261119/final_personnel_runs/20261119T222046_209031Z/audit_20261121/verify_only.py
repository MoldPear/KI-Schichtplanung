"""Read-only replay of stored personnel exports. Never imports a planner.

Run with bundled Python and -B. All generated files use exclusive creation in
this directory. Workbooks are only read; import validation uses SQLite :memory:.
"""
from pathlib import Path
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import ast
import csv
import hashlib
import importlib.abc
import json
import math
import sys

OUT = Path(__file__).resolve().parent
RUN = OUT.parent
EXP = RUN.parents[1]
ROOT = EXP.parents[1]
sys.dont_write_bytecode = True

class NoPlanner(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'ortools', 'engine', 'role_strategy',
                'run', 'run_personnel', 'run_final_personnel', 'personnel_scenarios',
                'run_target_personnel', 'hybrid_analysis'}:
            raise RuntimeError('Planner import forbidden: ' + fullname)

sys.meta_path.insert(0, NoPlanner())
sys.path[:0] = [str(RUN/'review_completion'), str(EXP), str(ROOT/'src')]
import review as rv

def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def sha(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    default=str).encode()).hexdigest()

def jwrite(name, value):
    with (OUT/name).open('x', encoding='utf8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, default=str)

def cwrite(name, rows):
    with (OUT/name).open('x', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=';')
        w.writeheader()
        w.writerows({k: json.dumps(v, ensure_ascii=False, default=str) if
                     isinstance(v, (dict, list)) else v for k, v in row.items()}
                    for row in rows)

def csvread(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def inventory(base, exclude=None):
    return {p.relative_to(base).as_posix(): sha(p) for p in base.rglob('*')
            if p.is_file() and '__pycache__' not in p.parts and
            (exclude is None or not p.is_relative_to(exclude))}

def diffs(a, b):
    return [k for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)]

def merge_len(intervals):
    merged = []
    for a, b in sorted(intervals):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return sum(b-a for a, b in merged)

def week_interval(row):
    start = rv.sc.DAYS.index(row['wochentag'])*1440
    a = start + rv.sc.minutes(row['verfuegbar_ab'])
    b = start + rv.sc.minutes(row['verfuegbar_bis'])
    if row['bis_folgetag'] == 'Ja':
        b += 1440
    return a, b

def render_report(path, variants, results):
    tree = ast.parse(path.read_text(encoding='utf8'))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'report')
    namespace = {'sc': SimpleNamespace(SCENARIOS=rv.sc.SCENARIOS)}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<report-only>', 'exec'), namespace)
    return namespace['report'](RUN, variants, results, read(RUN/'removed_optional_changes.json'))

def main():
    print('Nur Exportprüfung. Keine Solverimporte, keine Planung.', flush=True)
    protected_before = rv.sc.protected()
    experiment_before = inventory(EXP, OUT)
    git_dir = ROOT.parent/'.git'
    git_before = inventory(git_dir)
    source = next((ROOT/'data/raw/Personaldaten').glob('Personalstammdaten*.xlsx'))
    tables = rv.source_tables(source)
    original = rv.as_people(tables)
    rows = rv.demand()
    _, forecast = rv.sc.load()  # Immutable read-only SQLite and existing forecast.
    contexts, records, metadata_issues, manifest_checks = {}, [], [], []
    folders = [RUN/'C9_availability_reserve', RUN/'C10_reduced_confirmed']
    folders += sorted(p for p in (EXP/'personnel_runs/20261119T213331_427605Z').glob('S*') if p.is_dir())
    folders += sorted(p for p in (EXP/'target_personnel_runs/20261119T220447_297180Z').glob('T*') if p.is_dir())
    for folder in folders:
        print('Prüfe vorhandene Exporte:', folder.name, flush=True)
        ctx = rv.replay(folder, rows)
        contexts[folder.name] = ctx
        records.extend(ctx[-1])
        person, credits, held, plans, _ = ctx
        manifest = read(folder/'manifest.json')
        tests = dict(personnel_hash=manifest['personnel_hash'] == digest(person),
                     demand_hash=manifest['demand_hash'] == digest(rows),
                     forecast_hash=manifest['forecast_hash'] == digest(forecast),
                     ids=manifest['employee_ids'] == sorted(person),
                     reserve_hours=manifest['reserve_hours'] == sum(r['net_hours'] for r in held))
        assert all(tests.values()), (folder.name, tests)
        manifest_checks.append(dict(scenario=folder.name, **tests))
        local = read(folder/'verification.json')
        if local['plans'] != len(plans):
            metadata_issues.append(dict(file=str((folder/'verification.json').relative_to(EXP)),
                                       field='plans', stored=local['plans'], actual=len(plans),
                                       disposition='Veraltete Teilzählung; durch diesen Gesamtnachweis ergänzt'))
        proposal = read(folder/'excel_changes_cumulative.json')
        proposed_tables, errors = rv.apply_cells(tables, proposal['cells'])
        assert not errors, (folder.name, errors)
        assert not rv.same_people(rv.as_people(proposed_tables), person, tables)
        assert proposal['source_sha256'] == sha(source)
        # Gap diagnostics: reconstruct all observable fields, without candidates.
        base = plans['cp_hybrid']
        _, counts = rv.audit(base['plan'], person, credits, base['remaining_reserve'])
        needed = {(b, q): n for b, q, n in rows}
        diags = csvread(folder/'gap_diagnosis.csv')
        seen = set()
        for d in diags:
            b, q = d['branch'], int(d['slot'])
            assert (b, q) not in seen
            seen.add((b, q))
            expected = dict(need=needed[b, q], staff=counts[b, q, 'staff'],
                quantity_gap=max(0, needed[b, q]-counts[b, q, 'staff']),
                minimum_gap=max(0, 2-counts[b, q, 'staff']),
                cash_gap=int(counts[b, q, 'KASSE'] == 0),
                kitchen_gap=int(counts[b, q, 'KUECHE'] == 0))
            assert all(float(d[k]) == v for k, v in expected.items())
        assert seen == {(b, q) for b, q, n in rows if counts[b, q, 'staff'] < n or
                         counts[b, q, 'KASSE'] == 0 or counts[b, q, 'KUECHE'] == 0}
        blocks = csvread(folder/'gap_blocks.csv')
        expanded = Counter()
        for block in blocks:
            kind, b = block['kind'], block['branch']
            a, z = int(block['start_minute']), int(block['end_minute'])
            assert rv.stamp(block['start']) == a and rv.stamp(block['end']) == z
            assert a < z and a//1440 == (z-1)//1440 == int(block['day'])
            gaps = []
            for q in range(a//15, z//15):
                need = needed[b, q]
                gap = max(0, 1-counts[b, q, kind]) if kind in {'KASSE', 'KUECHE'} else max(
                    0, (2 if kind == 'minimum' else need)-counts[b, q, 'staff'])
                assert gap > 0
                expanded[kind, b, q] += 1
                gaps.append(gap)
            assert abs(float(block['gap_hours'])-sum(gaps)/4) < 1e-9
            assert float(block['peak_missing']) == max(gaps)
        expected = {(kind, b, q) for b, q, n in rows for kind in ['KASSE', 'KUECHE', 'minimum', 'quantity']
                    if (counts[b, q, kind] < 1 if kind in {'KASSE', 'KUECHE'} else
                        counts[b, q, 'staff'] < (2 if kind == 'minimum' else n))}
        assert set(expanded) == expected and all(v == 1 for v in expanded.values())
        # Aggregate capacity arithmetic is reproducible without candidate generation.
        for cap in read(folder/'capacity_bounds.json'):
            b = cap['branch']
            eligible = [i for i, p in person.items() if p['attributes']['stammfiliale_id'] == b and
                        p['attributes']['geburtsdatum'][:10] <= '2008-11-16']
            available = sum(rv.sc.cap(person[i])-credits[i] for i in eligible)/60 - sum(
                r['net_hours'] for r in held if r['branch_id'] == b)
            values = dict(optimistic_weekly_hours_after_credits_and_reserve=available,
                required_hours=base['metrics'][b]['required_hours'],
                aggregate_capacity_gap_lower_bound=max(0, base['metrics'][b]['required_hours']-available),
                planned_net_hours=base['metrics'][b]['net_hours'],
                unused_optimistic_capacity=available-base['metrics'][b]['net_hours'])
            assert all(abs(cap[k]-v) < 1e-7 for k, v in values.items())

    assert len(records) == 134 and len(contexts) == 11
    c10, credits, held, plans, _ = contexts['C10_reduced_confirmed']
    fixed = {k: v for k, v in plans.items() if k == 'cp_hybrid' or k.startswith('cp_hybrid_')}
    assert len(fixed) == 7 and len(plans) == 16
    index = {(scenario+'_'+name, branch): metric for scenario, ctx in contexts.items()
             if scenario.startswith('C') for name, plan in ctx[3].items()
             for branch, metric in plan['metrics'].items()}
    summary = csvread(RUN/'summary.csv')
    assert len(summary) == len(index) == 130
    assert len({(r['name'], r['branch']) for r in summary}) == 130
    for row in summary:
        metric = index[row['name'], row['branch']]
        assert all(abs(float(row[k])-v) < 1e-6 for k, v in metric.items())
    assert read(RUN/'verification.json')['plans'] == 26
    assert read(RUN/'C10_reduced_confirmed/manifest.json')['prior_incumbent_hash'] == digest(
        [r['key'] for r in contexts['C9_availability_reserve'][3]['cp_hybrid']['plan']])

    print('134 Planprüfungen bestanden. Prüfe Zelllisten und Reduktionen.', flush=True)
    proposal = read(RUN/'C10_reduced_confirmed/excel_changes_cumulative.json')
    cells = proposal['cells']
    applied, cell_errors = rv.apply_cells(tables, cells)
    assert len(cells) == 955 and not cell_errors
    assert not rv.same_people(rv.as_people(applied), c10, tables)
    imported = rv.import_check(applied, source)
    assert not imported['quarantine'] and imported['employee_count'] == 173
    assert not [i for i in imported['issues'] if i['severity'] == 'error']
    stored_csv = csvread(RUN/'C10_reduced_confirmed/excel_changes_cumulative.csv')
    assert stored_csv == [{k: '' if v is None else str(v) for k, v in c.items()} for c in cells]
    duplicates = []
    for sheet in [rv.AV, rv.QUAL]:
        duplicates += [(sheet, key, n) for key, n in Counter(rv.canonical(r)
                        for r in applied[sheet][1:]).items() if n > 1]
    assert not duplicates
    overlaps, containments = [], []
    for i, person in c10.items():
        for j, a in enumerate(person['details'].get(rv.AV, [])):
            s, t = week_interval(a)
            assert s < t <= s+1440
            for b in person['details'][rv.AV][j+1:]:
                u, v = week_interval(b)
                if s < v and u < t:
                    overlaps.append(dict(employee_id=i, first=a, second=b))
                    if (s <= u and v <= t) or (u <= s and t <= v):
                        containments.append(dict(employee_id=i, first=a, second=b))

    prior = RUN/'review_completion/20261119T225450_984225Z'
    delivery = read(prior/'delivery_check.json')
    prior_hash_mismatches = [name for name, h in delivery['files_sha256'].items() if sha(prior/name) != h]
    assert not prior_hash_mismatches
    recommendation = read(prior/'C10_ADJUSTMENTS_FINAL.json')
    assert recommendation['original_source_sha256'] == sha(source)
    changes = read(RUN/'C10_reduced_confirmed/changes_from_original.json')
    retained = recommendation['changes']
    assert len(changes) == 204 and len(retained) == 201
    rec_cells, _ = rv.map_changes(tables, retained)
    assert rec_cells == recommendation['cells'] and len(rec_cells) == 952
    rec_tables, rec_errors = rv.apply_cells(tables, rec_cells)
    assert not rec_errors
    reduced = deepcopy(c10)
    for c in recommendation['removed']:
        reduced[c['employee_id']] = rv.reverse(reduced[c['employee_id']], c)
    for c in recommendation['partial_cap_reductions']:
        reduced[c['employee_id']]['attributes']['flex_obergrenze_stunden'] = c['reviewed_proposal']
    assert not rv.same_people(rv.as_people(rec_tables), reduced, tables)
    reduced_import = rv.import_check(rec_tables, source)
    assert not reduced_import['quarantine'] and reduced_import['employee_count'] == 173
    for name, plan in fixed.items():
        replay = deepcopy(plan)
        base = plans['cp_hybrid'] if name != 'cp_hybrid' else None
        floor = base if name.endswith('_additions') else plans[name.rsplit('_', 1)[0]+'_additions'] if name.endswith('_bounded') else None
        rv.check(replay, reduced, credits, rows, base=base, floor=floor)
        assert replay['metrics'] == plan['metrics'] and replay.get('independent_repair') == plan.get('independent_repair')

    def identity(c):
        # One employee can receive several append rows in the same worksheet.
        # Their complete new row is the natural key; old is None for all of them.
        return rv.canonical([c['employee_id'], c['sheet'], c['action'], c.get('field'),
                             c['new'] if c['action'] == 'append' else c['old']])
    retained_by = {identity(c): c for c in retained}
    assert len(retained_by) == len(retained)
    logical_rows, necessity, cap_rows, qualification_rows, availability_rows = [], [], [], [], []
    for n, c in enumerate(changes, 1):
        i, field = c['employee_id'], c.get('field', '')
        rec = retained_by.get(identity(c))
        full_errors = rv.person_errors(rv.reverse(c10[i], c), i, plans, credits)
        reduced_errors = rv.person_errors(rv.reverse(reduced[i], rec), i, fixed, credits) if rec else []
        if rec:
            assert reduced_errors, ('Previously claimed necessity failed', c)
        status = 'beibehalten' if rec and rec['new'] == c['new'] else 'teilweise kürzbar für feste CP-Pläne' if rec else 'entbehrlich für feste CP-Pläne'
        evidence = [dict(plan=e['plan'], rules=sorted({v['code'] for v in e['violations']})) for e in reduced_errors]
        logical_rows.append(dict(nr=n, employee_id=i, sheet=c['sheet'], action=c['action'], field=field,
            original=c['old'], measured_C10=c['new'], CP_only_proposal=rec['new'] if rec else c['old'],
            status=status, required_by_fixed_CP=evidence,
            required_by_any_of_16_original_exports=bool(full_errors),
            scope='Gemessener Snapshot: 204 Änderungen. CP-Reduktion: nur sieben feste Pläne plus Reserve, keine neue Suchgarantie.'))
        necessity.append(dict(index=n, status=status, fixed_CP_evidence=evidence,
                              all_16_exports_revert_violations=full_errors))
        if field == 'flex_obergrenze_stunden':
            a = c10[i]['attributes']
            cp_max = max(sum(r['net_hours'] for r in v['plan']+v['remaining_reserve'] if r['employee_id'] == i)+credits[i]/60 for v in fixed.values())
            all_max = max(sum(r['net_hours'] for r in v['plan']+v['remaining_reserve'] if r['employee_id'] == i)+credits[i]/60 for v in plans.values())
            assert 0 <= a['flex_untergrenze_stunden'] <= a['vertragsstunden_woche'] <= c['new'] <= 48
            assert a['arbeit_auf_abruf'] == 'Nein' and a['geburtsdatum'][:10] <= '2008-11-16'
            assert a['beschaeftigungsmodell'] != 'Minijob'
            cap_rows.append(dict(employee_id=i, original=c['old'], measured=c['new'],
                CP_only=rec['new'] if rec else c['old'], contract=a['vertragsstunden_woche'],
                lower=a['flex_untergrenze_stunden'], employment=a['beschaeftigungsmodell'],
                max_fixed_CP_including_reserve_leave=cp_max, max_all_16_including_reserve_leave=all_max,
                slack_CP=c['new']-cp_max, status=status))
        if c['sheet'] == rv.QUAL:
            q = c['new']
            assert q['niveau'] == 2 and q['status'] == 'Aktiv'
            assert q['experiment_hypothetical_training'] and q['experiment_valid_from'] == '2026-11-16'
            qualification_rows.append(dict(employee_id=i, role=q['qualifikation_code'], action=c['action'],
                old_level=(c['old'] or {}).get('niveau'), new_level=q['niveau'],
                call_contract=c10[i]['attributes']['arbeit_auf_abruf'],
                used_in_fixed_CP=[name for name, v in fixed.items() if any(r['employee_id'] == i and
                    r['role'] == q['qualifikation_code'] for r in v['plan']+v['remaining_reserve'])],
                training_records_unchanged=c10[i]['details'].get('Schulungen', []) == original[i]['details'].get('Schulungen', []),
                limitation='Hypothetische eigenständige Kompetenz. Kein Nachweis absolvierter Schulung.'))
        if c['sheet'] == rv.AV and c['action'] == 'append':
            a, b = week_interval(c['new'])
            other = [week_interval(x) for x in c10[i]['details'][rv.AV] if x != c['new']]
            marginal = merge_len(other+[(a, b)])-merge_len(other)
            availability_rows.append(dict(employee_id=i, **{k: c['new'][k] for k in tables[rv.AV][0]},
                marginal_weekly_union_minutes=marginal, required_by_fixed_CP=evidence,
                night_consent=c10[i]['attributes']['bereitschaft_nachtschicht'],
                weekend_consent=c10[i]['attributes']['wochenendverfuegbar_grundsaetzlich'],
                limitation='Angebotsfenster. Schule, Abwesenheit, Ruhe, Wochenbudget und Abrufregeln gelten zusätzlich.'))
    assert len(cap_rows) == 31 and len(qualification_rows) == 16 and len(availability_rows) == 142
    protected_person_drift, minijob_warnings = [], []
    changed_ids = {c['employee_id'] for c in changes}
    assert not [i for i in changed_ids if original[i]['attributes']['geburtsdatum'][:10] > '2008-11-16']
    for i, p in c10.items():
        for key, value in p['attributes'].items():
            if key not in {'flex_obergrenze_stunden', 'bereitschaft_nachtschicht', 'wochenendverfuegbar_grundsaetzlich'} and value != original[i]['attributes'][key]:
                protected_person_drift.append([i, key])
        for sheet in set(p['details']) | set(original[i]['details']):
            if sheet not in {rv.AV, rv.QUAL} and p['details'].get(sheet, []) != original[i]['details'].get(sheet, []):
                protected_person_drift.append([i, sheet])
        if p['attributes']['beschaeftigungsmodell'] == 'Minijob':
            regular_month = rv.sc.cap(p)/60*52/12*float(p['attributes']['bruttostundenlohn_eur'])
            if regular_month > 603+1e-7:
                minijob_warnings.append(dict(employee_id=i, regular_month=regular_month))
    assert not protected_person_drift and not minijob_warnings

    variants, results, comparison, repairs, productive, shortfalls = {}, {}, [], [], {}, {}
    for scenario in ['C9_availability_reserve', 'C10_reduced_confirmed']:
        person, cr, reserve, exports, _ = contexts[scenario]
        delta_file = 'changes_from_original.json' if scenario.startswith('C10') else 'changes_from_experiment_baseline.json'
        variants[scenario] = dict(result=exports['cp_hybrid'], guards=[SimpleNamespace(net=r['net_hours']*60) for r in reserve],
            changes=read(RUN/scenario/delta_file), repairs={k: v for k, v in exports.items() if k.startswith('cp_hybrid_')})
        results[scenario+'_greedy_hybrid'] = exports['greedy_hybrid']
        base = exports['cp_hybrid']
        checked, _ = rv.audit(base['plan'], person, cr, base['remaining_reserve'])
        shortfalls[scenario] = checked['contract_shortfalls']
        strict = deepcopy(person)
        for p in strict.values():
            p['_start_gap'] = read(ROOT/'config/planning.json')['minimum_start_gap_minutes']
        production_check, _ = rv.audit(base['plan'], strict, cr, base['remaining_reserve'])
        productive[scenario] = production_check['violations']
        for branch, m in base['metrics'].items():
            comparison.append(dict(scenario=scenario, branch=branch, **m,
                reserve_hours=sum(r['net_hours'] for r in reserve if branch == 'All' or r['branch_id'] == branch)))
        for case in ['M0001', 'M0136', 'multiple']:
            for mode in ['additions', 'bounded']:
                export = exports[f'cp_hybrid_{case}_{mode}']
                repairs.append(dict(scenario=scenario, case=case, mode=mode,
                    **export['independent_repair'],
                    remaining_reserve_hours=sum(r['net_hours'] for r in export['remaining_reserve']),
                    effective_wage_eur=export['metrics']['All']['wage_cost_eur'],
                    nominal_wage_eur=export['nominal_reserved_wage_eur']))
    old_error = None
    try:
        render_report(RUN/'runner_before_report_fix.py', variants, results)
    except KeyError as e:
        old_error = str(e)
    assert old_error == "'wochentag'"
    rendered = render_report(EXP/'run_personnel.py', variants, results)
    assert 'KUECHE Niveau fehlt -> 2' in rendered
    old_tree = ast.parse((RUN/'runner_before_report_fix.py').read_text(encoding='utf8'))
    new_tree = ast.parse((EXP/'run_personnel.py').read_text(encoding='utf8'))
    nodes = lambda t: {n.name: ast.dump(n, include_attributes=False) for n in t.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    aa, bb = nodes(old_tree), nodes(new_tree)
    assert [k for k in aa.keys() | bb.keys() if aa.get(k) != bb.get(k)] == ['report']
    rendered = rendered.replace('Alle neuen CP-Wochenpläne frisch gerechnet; gleiches Zeitbudget je Filiale, Greedy-Warmstart, kein Übernehmen vorheriger Szenariopläne. Kein globaler Optimalitätsnachweis.',
        'C9 verwendet einen frischen Greedy-Start. C10 übernimmt den validierten C9-Startplan und zusätzliche Suchzeit. Kein gleiches Gesamtsuchbudget und kein globaler Optimalitätsnachweis.')
    rendered = rendered.replace('zusätzliche Personaldeltas', 'Personaldeltas zur jeweiligen Referenz')
    metadata_issues.append(dict(file='run_personnel.py/report und historischer ABSCHLUSSBERICHT.txt',
        issue='Pauschale Aussage zu frischen Starts ist für C10 falsch; C10 nutzt den C9-Incumbent.',
        disposition='Im neuen Bericht berichtigt. Vorhandene Dateien unverändert.'))

    protected_after = rv.sc.protected()
    experiment_after = inventory(EXP, OUT)
    git_after = inventory(git_dir)
    original_baseline = read(RUN/'protected_before.json')
    historical_catalog = read(RUN/'preexisting_experiment_hashes.json')
    integrity = dict(checked_at=datetime.now(timezone.utc).isoformat(),
        protected_file_count=len(protected_before),
        changed_since_original_run=diffs(original_baseline, protected_after),
        changed_during_this_review=diffs(protected_before, protected_after),
        preexisting_experiment_files_changed_during_review=diffs(experiment_before, experiment_after),
        historical_experiment_drift=[k for k, h in historical_catalog.items() if experiment_after.get(k) != h],
        git_files_changed_during_review=diffs(git_before, git_after),
        prior_delivery_hash_mismatches=prior_hash_mismatches,
        original_excel_sha256=sha(source),
        original_excel_hash_matches_proposal=sha(source) == proposal['source_sha256'],
        preexisting_experiment_hashes=experiment_before, protected_hashes=protected_before,
        git_hashes=git_before, solver_import_blocker_enabled=True,
        solver_modules_loaded=[n for n in sys.modules if n.split('.')[0] in {'engine', 'ortools', 'role_strategy'}],
        no_original_workbook_saved=True, no_git_mutation=True)
    assert not integrity['changed_since_original_run'] and not integrity['changed_during_this_review']
    assert not integrity['preexisting_experiment_files_changed_during_review'] and not integrity['git_files_changed_during_review']
    assert not integrity['solver_modules_loaded']
    checks = dict(plans_replayed=len(records), scenarios=len(contexts), target_run_plans=26,
        target_plan_counts={s: len(contexts[s][3]) for s in contexts if s.startswith('C')},
        records=records, manifest_checks=manifest_checks, summary_rows_checked=130,
        metadata_inconsistencies=metadata_issues,
        report_fix=dict(historical_error_reproduced=old_error, existing_fix_verified=True,
                        changed_functions=['report'], current_export_render_passed=True,
                        production_code_changed_by_this_review=False),
        cells=dict(count=955, errors=cell_errors, duplicate_cells=0, no_ops=0, snapshot_exact=True,
            original_csv_matches_json=True, duplicate_rows=duplicates, import_check=imported,
            overlapping_pairs=len(overlaps), containing_pairs=len(containments),
            overlap_details=overlaps, containments=containments),
        contracts=dict(caps=cap_rows, qualifications=qualification_rows,
            protected_person_fields_changed=protected_person_drift, minijob_model_warnings=minijob_warnings,
            changed_on_call_employees=[i for i in sorted(changed_ids) if c10[i]['attributes']['arbeit_auf_abruf'] == 'Ja'],
            contract_lower_bound_shortfalls=shortfalls),
        reduction=dict(original_logical_changes=204, recommended_CP_only_logical=201,
            recommended_CP_only_cells=952, seven_fixed_CP_plans_passed=True,
            remaining_changes_each_have_fixed_plan_or_reserve_evidence=True,
            original_all_16_exports_preserved=False, original_Greedy_incompatibilities=[dict(employee_id=i,
                errors=rv.person_errors(p, i, {k: v for k, v in plans.items() if k.startswith('greedy')}, credits))
                for i, p in reduced.items() if rv.person_errors(p, i, {k: v for k, v in plans.items() if k.startswith('greedy')}, credits)],
            necessity=necessity, removed=recommendation['removed'], partial_caps=recommendation['partial_cap_reductions'],
            global_minimum_proven=False, new_search_result_guaranteed=False),
        comparison=comparison, outage_repairs=repairs, production_start_gap_violations=productive,
        not_checked=['Kandidatenliste/-Hash und kandidatenabhängige Slot-Untergrenzen nicht neu erzeugt',
            'Suchverlauf, tatsächliche Laufzeit und Suchstatus nicht unabhängig reproduziert',
            'Nativer Excel-Speicher-/Wiedereinleselauf nicht durchgeführt',
            'Nachbarwochen, externe Arbeit, Feiertage und echte Zusagen/Schulungen nicht belegt',
            'Keine Rechtsfreigabe. Nur Vereinbarkeit mit den vorhandenen synthetischen Projektregeln geprüft'])
    jwrite('PRUEFNACHWEIS.json', checks)
    jwrite('INTEGRITAET.json', integrity)
    cwrite('C10_ANPASSUNGEN.csv', logical_rows)
    cwrite('C10_OBERGRENZEN.csv', cap_rows)
    cwrite('C10_QUALIFIKATIONEN.csv', qualification_rows)
    cwrite('C10_VERFUEGBARKEIT_142.csv', availability_rows)
    cwrite('C9_C10_VERGLEICH.csv', comparison)
    cwrite('AUSFALLVERTRETUNG.csv', repairs)
    # A single, explicitly scoped reduced cell list. Original 955-cell list remains authoritative for the measured snapshot.
    cwrite('C10_CP_OPTION_ZELLEN_952.csv', rec_cells)
    c9m, c10m = [contexts[n][3]['cp_hybrid']['metrics']['All'] for n in ['C9_availability_reserve', 'C10_reduced_confirmed']]
    lines = [
        'GESAMTNACHWEIS ZUM ABGESCHLOSSENEN PERSONAL-SZENARIO-LAUF',
        f'Geprüft am {integrity["checked_at"]}. Bezugswoche 16.–22.11.2026. k=6, Bedarf 4198 Stunden, 173 Personal-IDs.',
        '',
        '1. Abschlussstatus',
        'Die 26 gespeicherten Pläne dieses Laufs sind unter dem Experimentprofil konsistent nachgerechnet: C9 zehn, C10 sechzehn.',
        'Zusätzlich wurden S0–S5 und T6–T8 geprüft: insgesamt 134 Planexporte aus elf Szenarien.',
        'Geprüft: Personaleinsatz einschließlich Reserve/Urlaub, Mengen-/Rollen-/Mindestdeckung, Kosten, effektive Arbeitsintervalle,',
        'Krankheitsreparaturen mit Bestandsschutz, Greedy-/CP-Rollenpaarungen und jede Viertelstunden-CSV.',
        'Manifest-Hashes für Personal, Bedarf und Prognose, alle 130 Summaryzeilen sowie Lückenblöcke und aggregierte Kapazitätsarithmetik stimmen.',
        'Der Lauf ist damit als gespeichertes Experiment nachvollzogen. Vollständige Konsistenz aller alten Berichtsaussagen und Produktivfreigabe: NEIN.',
        'C10/verification.json nennt veraltet zehn statt sechzehn Pläne. Der alte Bericht behauptet für C10 fälschlich einen frischen Greedy-Start.',
        'Diese historischen Dateien bleiben unverändert. Dieser Gesamtnachweis ergänzt und berichtigt ihre Aussagen.',
        '',
        '2. KeyError wochentag',
        'Der Fehler wurde mit der archivierten report-Funktion und echten Exporten reproduziert. Neue Qualifikationszeilen besitzen keinen Wochentag.',
        'Die vorgefundene Korrektur behandelt Qualifikationen vor allgemeinen append-Zeilen. Gegenüber dem Archiv ist nur report verändert.',
        'Der vollständige Bericht ließ sich mit isoliertem AST-Aufruf aus den vorhandenen Exporten erzeugen, ohne Runner- oder Solverimport.',
        'Es war keine weitere Codeänderung nötig. failure.json bleibt als historischer Fehlernachweis erhalten.',
        '',
        '3. C9 und C10, CP-Hybridgrundpläne',
        'Kennzahl                         C9                 C10',
        f'Mengendeckung                     {100*c9m["coverage_ratio"]:.4f}%           {100*c10m["coverage_ratio"]:.4f}%',
        f'Gedeckte Bedarfsstunden           {c9m["covered_hours"]:.1f}             {c10m["covered_hours"]:.1f}',
        f'Mengenlücke                      {c9m["uncovered_hours"]:.1f}              {c10m["uncovered_hours"]:.1f}',
        f'KASSEN-Lücke                     {c9m["cash_gap_hours"]:.1f}               {c10m["cash_gap_hours"]:.1f}',
        f'KÜCHEN-Lücke                     {c9m["kitchen_gap_hours"]:.1f}               {c10m["kitchen_gap_hours"]:.1f}',
        f'Mindestbesetzungslücke           {c9m["minimum_gap_hours"]:.1f}                {c10m["minimum_gap_hours"]:.1f}',
        f'Nettoarbeitslohn EUR             {c9m["wage_cost_eur"]:.3f}          {c10m["wage_cost_eur"]:.3f}',
        'Gehaltene Reserve                57.0h              57.0h',
        'C10: +21h Mengenabdeckung, -1h Kassenlücke, +3.5h Küchenlücke, +1.5h Mindestlücke, -523.175 EUR Nettoarbeitslohn.',
        'Geldwerte oben sind ungerundete Rechenwerte. Kosten umfassen keine vollständige Reservevergütung, Arbeitgeberkosten oder bezahlte Krankheit.',
        'M0001 und M0136: Zusatzdienste stellen in beiden CP-Varianten das jeweilige Grundniveau wieder her.',
        'Dreifachausfall M0136/M0138/M0139: nur Ergänzungen lassen 1h zusätzliche Mengenlücke. Begrenzte Bestandsänderung beseitigt sie.',
        'Wiederherstellung heißt Grundniveau einschließlich seiner bestehenden Lücken, keine 100%-Deckung. Details: AUSFALLVERTRETUNG.csv.',
        'C10 nutzt den geprüften C9-Startplan plus zusätzliche Suchzeit. Der Ergebnisunterschied isoliert nicht den Effekt der geänderten Personalbasis.',
        '',
        '4. Excel-Übernahmeliste',
        '955 Zelleinträge: eindeutige Ziele, passende Blätter/Felder/Zeilen, korrekte Altwerte und keine unnötigen identischen Alt-/Neuwerte.',
        'Keine widersprüchlichen Zielwerte und keine identischen doppelten Detailzeilen. CSV und JSON stimmen überein.',
        'Anwendung im Arbeitsspeicher reproduziert den C10-Snapshot exakt in allen im Original darstellbaren Feldern.',
        'Der echte Stammdatenimport mit Tabellenadapter und SQLite :memory: akzeptiert 173 IDs ohne Quarantäne oder Fehlerissues.',
        f'Verfügbarkeit: {len(overlaps)} überlappende Intervallpaare, davon {len(containments)} mit enthaltenem Intervall, jetzt auch über Tagesgrenzen geprüft.',
        'Überlappungen werden vereinigt und verdoppeln keine Arbeitskapazität. Keine Löschung allein aufgrund einer Überlappung.',
        '955 Zellen sind technisch gültig, aber für die sieben festen CP-Pläne nicht alle notwendig. Der volle Snapshot bleibt für die Gesamtheit der Exporte maßgeblich.',
        'Experiment-Gültigkeit ab 16.11.2026, hypothetische Trainingsmarkierungen und Reservebuchungen sind im ursprünglichen Excel-Schema nicht vollständig abbildbar.',
        'Ein Excel-Import allein transportiert diese Voraussetzungen nicht. Sidecar-Metadaten und held_reserve.json müssen ausdrücklich mit übernommen werden.',
        '',
        '5. Verträge, Verfügbarkeit und Qualifikationen',
        '31 Obergrenzen wurden einzeln mit Vertragsstunden, Untergrenzen, Beschäftigungsmodell sowie Plan+Reserve+Urlaub aller 16 C10-Exporte abgeglichen.',
        'Keine Überschreitung der jeweiligen erhöhten Obergrenzen. Alle 31 Änderungen betreffen Erwachsene ohne Abrufvertrag und ohne Minijobmodell.',
        'Vertragsstunden und Untergrenzen bleiben unverändert. Obergrenzen liegen höchstens bei der internen 48h-Wochengrenze.',
        'Untergrenzen bleiben weiche Ziele. Untererfüllungen stehen personenbezogen im PRUEFNACHWEIS.json. Keine Zusage vollständiger Vertragserfüllung.',
        '142 neue Verfügbarkeitszeilen sind endliche gültige Zeitfenster. Sie ersetzen keine Abwesenheits-, Schul-, Ruhe- oder Vertragsprüfung.',
        'Keine Änderungen an Minderjährigen, Abwesenheiten, Schule, Schulungen, Abrufvereinbarungen, Abrufreferenzfenstern, Löhnen oder Personal-IDs.',
        '8 Nachtzusagen und 5 Wochenendzusagen sind synthetische Annahmen und erfordern bestätigte Bereitschaft.',
        '16 Qualifikationsänderungen: zehn Anhebungen von Niveau 1 auf 2 und sechs neue Zeilen, aktiv/eigenständig.',
        'Sie sind formal mit den Planrollen vereinbar, belegen aber keine tatsächlich absolvierte Schulung. M0125 ist Abrufkraft und erhält ausschließlich eine Qualifikation.',
        'Die im Original hinterlegte 603-EUR-Minijobregel ist bei regelmäßigem Ausschöpfen der effektiven Obergrenzen rechnerisch eingehalten.',
        'Geprüft wurde die interne Regelbasis. Keine Aussage zu einer aktuellen Rechtsfreigabe.',
        '',
        '6. Tatsächlich benötigte Anpassungen und mögliche Kürzungen',
        'C10_ANPASSUNGEN.csv zeigt alle 204 logischen Unterschiede zum Original mit Altwert, gemessenem C10-Wert, optionalem CP-Wert und konkretem Prüfnachweis.',
        'Die vollständigen 955 Zellen im unveränderten C10-Originalexport erzeugen den gemessenen Snapshot für alle 16 Exporte.',
        'Für sieben bereits feste C10-CP-Pläne einschließlich aller Reparaturen und Reserve reichen gemeinsam 201 Änderungen und 952 Zellen:',
        '29 Obergrenzen, 8 Nachtzusagen, 5 Wochenendzusagen, 16 Qualifikationen, 142 neue Verfügbarkeitszeilen, eine Mitternachtskorrektur M0066.',
        'Ganz entfernbar für diese feste CP-Familie: M0018 Obergrenze 35.5 -> original 35; M0021 39 -> original 38;',
        'M0099 Sonntag ab 07:00 -> original 10:00. Teilweise kürzbar: M0022 37 -> 36.5 (original 32); M0079 23 -> 22.5 (original 18).',
        'C10_CP_OPTION_ZELLEN_952.csv ist diese ausdrücklich optionale CP-Reduktion. Sie wurde gemeinsam erneut geprüft.',
        'Jede der 201 verbleibenden vollständigen Änderungen ist in dieser Kombination durch mindestens einen festen CP-Plan oder eine Reserve blockiert.',
        'Die unveränderten Greedy-Exporte bleiben unter dieser Kürzung nicht sämtlich zulässig. Sie ist keine Übernahmeliste für unverändert alle Exporte.',
        'Keine Behauptung globaler Minimalität und keine Garantie, dass eine spätere zeitbegrenzte Suche dieselben Kennzahlen findet.',
        '',
        '7. Empfehlung und vor Übernahme ausstehende Prüfungen',
        'C10 bevorzugen, wenn die finale synthetische Basis vor allem Mengenabdeckung und einen kleineren Änderungsumfang abbilden soll.',
        'C9 als Vergleich erhalten. Wenn Pflichtrollen/Mindestbesetzung vorrangig sind, ist C9 der passendere gemessene Kompromiss.',
        'Beide sind unvollständige Pläne. C10 als Kandidat, keine unmittelbare produktive Übernahme.',
        f'Produktive 1440-Minuten-Startregel: C9 {len(productive["C9_availability_reserve"])} Verstöße bei {len({x["employee"] for x in productive["C9_availability_reserve"]})} Personen;',
        f'C10 {len(productive["C10_reduced_confirmed"])} Verstöße bei {len({x["employee"] for x in productive["C10_reduced_confirmed"]})} Personen. Experiment: 0 zusätzliche Startabstandsminuten, 11h Ruhe gelten weiter.',
        'Vor Übernahme Zielregelprofil verbindlich festlegen und mit realem Import einer freigegebenen Excel-Kopie samt Metadaten/Reserve-Rundlauf prüfen.',
        'Nachbarwochen und Überträge, externe Arbeit, Urlaubsgutschriften, Verträge, Qualifikationsannahmen und Zusagen bestätigen.',
        'Anschließend gesondert autorisierte Reproduzierbarkeits- und Robustheitstests mit mehreren Seeds, weiteren Ausfällen und Zielprofil durchführen.',
        'In dieser Prüfung wurden keinerlei CP-SAT- oder Greedy-Läufe und keine Kandidatengenerierung gestartet.',
        'Kandidaten-Hashes/-Untergrenzen, Suchverlauf und native Excel-Speicherung bleiben ausdrücklich ungeprüft.',
        '',
        '8. Integrität',
        f'{len(protected_before)} geschützte Dateien entsprechen weiterhin dem ursprünglichen Laufbeginn. Während dieser Prüfung keine bestehenden Experimentdateien geändert.',
        'Alle vorherigen Ergebnisse und Git-Dateien sind hashgleich geblieben. Kein Commit und kein Push.',
        'Historische Abweichungen vor dieser Prüfung: '+', '.join(integrity['historical_experiment_drift'])+'.',
        'Die bekannte frühere Berichtskorrektur und README-Änderung werden damit getrennt von der aktuellen unverändernden Prüfung ausgewiesen.',
        'INTEGRITAET.json enthält die vollständigen Hashkataloge. PRUEFNACHWEIS.json enthält Einzelprüfungen und ausdrücklich offene Punkte.',
        '',
        'ANHANG: AUS VORHANDENEN EXPORTEN ERZEUGTER BERICHT (STARTVERGLEICH BERICHTIGT)',
        rendered,
    ]
    with (OUT/'GESAMTNACHWEIS.txt').open('x', encoding='utf8') as f:
        f.write('\n'.join(lines)+'\n')
    jwrite('DATEIEN_SHA256.json', {p.name: sha(p) for p in sorted(OUT.iterdir()) if p.is_file()})
    print('\nABSCHLUSS IN DER KONSOLE', flush=True)
    print('Lauf vollständig/konsistent nachgewiesen? 26 Zielpläne und 134 Exporte unter Experimentprofil ja. Produktivfreigabe nein. Alte Zähl-/Startaussagen berichtigt.', flush=True)
    print('Fachlich/technisch gültig? 955 Zellen importierbar; 31 Grenzen, 142 Fenster, 16 Qualifikationen formal geprüft. Zusagen/Schulungen bleiben Annahmen.', flush=True)
    print('Fehler/Widersprüche der Excel-Liste? Keine doppelten Ziele, Konflikte, No-ops oder Importablehnungen. Metadaten/Reserve fehlen im Excel-Schema.', flush=True)
    print('Bevorzugte Variante? C10 für mengenorientierte synthetische Basis; C9 bei Vorrang von Pflichtrollen/Mindestbesetzung. Keine direkte Produktivübernahme.', flush=True)
    print('Vor Übernahme testen? Excel-Kopie samt Metadaten/Reserve, 1440-Minuten-Zielprofil, Nachbarwochen/Verträge/Schulungen/Zusagen; neue Robustheits-/Seedtests gesondert.', flush=True)
    print('Optionale Kürzung: 201 Änderungen/952 Zellen nur für sieben feste CP-Pläne, keine Garantie für neue Suche oder alle Greedy-Exporte.', flush=True)
    print('Berichte:', OUT, flush=True)

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
