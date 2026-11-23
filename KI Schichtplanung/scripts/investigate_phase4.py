"""Read-only source-data investigation of real Phase-4 replacement candidates.

Writes only a new reports/phase4 subdirectory. No production rules are changed.
Run with the project's virtual-environment Python.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
import argparse
import hashlib
import json
import os
import platform
import sys

import ortools

from restaurant_planning.optimization.domain import Assignment
from restaurant_planning.optimization.eligibility import eligibility, incompatible, overlap, week_cap
from restaurant_planning.optimization.replan_audit import coverage, footprint, effective_work, personnel_errors
from restaurant_planning.optimization.replanning import prepare_replan, greedy_replan, solve_replan
from restaurant_planning.optimization.replan_service import ROOT, load_existing, protected_inputs, write_scenario
from restaurant_planning.optimization.service import plan_rows


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def snapshot(output):
    result = protected_inputs(exclude=output)
    for directory in ('src', 'tests'):
        result.update({p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in (ROOT / directory).rglob('*.py')})
    return result


def employee_state(state, identifier):
    """Small audit scope, preserving all rules and the employee's known history."""
    return dict(state, problem=dict(state['problem'], employees={identifier: state['problem']['employees'][identifier]}),
                fixed_by_key={k: a for k, a in state['fixed_by_key'].items() if a.employee == identifier},
                boundary=[a for a in state['boundary'] if a.employee == identifier])


def candidate_markdown(detail, label):
    """A readable index into the complete per-person JSON evidence."""
    reason_names={None:'Einzelfilter bestanden', 'qualification':'Kassenqualifikation fehlt / Niveau <2',
        'availability':'Dienst nicht vollständig im Verfügbarkeitsfenster',
        'youth_unconfirmed':'Jugendliche im unveränderten Profil ausgeschlossen',
        'scenario_unavailable':'Krankheit', 'on_call_notice':'Abruffrist nicht erfüllt',
        'mobility_unconfirmed':'Kein bestätigter Filialwechsel'}
    branches={r['branch_id'] for r in detail['affected_duties']}
    lines=[f'# Kandidatenprüfung: {label}', '',
        'Die direkte Prüfung bezieht sich auf die vollständige ursprüngliche Schicht einschließlich ihrer Rolle. '
        'Sie liefert den ersten Ablehnungsgrund des Produktionsfilters. Zusätzlich werden zeitliche Konflikte '
        'mit dem ganzen bestehenden Plan und das Stundenbudget ausgewiesen. Ein Konflikt kann durch '
        'zulässige Umplanung entfallen; die Tabelle beweist deshalb keine Unmöglichkeit einer Dienstkette.', '',
        'Die gesondert enumerierten neuen Vorlagen schneiden tatsächlich verschlechterte Bedarfs-, Mindest- '
        'oder Rollenzeitfenster. Eine zulässige Hinzufügung besteht zusätzlich die unabhängige Personalprüfung. '
        'Andere Tätigkeiten können die Kopfzahl verbessern, ersetzen aber keine fehlende Pflichtrolle.', '',
        '| ID / Name | KASSE aktiv Niveau ≥2 | Explizite Fenster am Ausfalltag / Folgetag | '
        'Woche h / Grenze h | Direkter Filter | Konflikte mit Altplan | Neue deckende Vorlagen / zulässige Hinzufügungen |',
        '|---|---|---|---:|---|---:|---:|']
    for r in detail['people']:
        if r['home'] not in branches: continue
        qualification=any(q['qualifikation_code']=='KASSE' and q['status']=='Aktiv' and q['niveau']>=2
                          for q in r['details'].get('Qualifikationen',[]))
        windows='; '.join(f"{v['wochentag']} {v['verfuegbar_ab']}–{v['verfuegbar_bis']}"+
                         (' (+1)' if v.get('bis_folgetag')=='Ja' else '')
                         for v in r['details'].get('Verfügbarkeit',[]) if v['wochentag'] in ('Mi','Do')) or 'keine'
        exact=r['exact_replacement'][0]
        reason=reason_names.get(exact['eligibility'],exact['eligibility'])
        lines.append(f"| {r['employee']} {r['name']} | {'Ja' if qualification else 'Nein'} | {windows} | "
                     f"{r['weekly_hours']:g} / {r['week_cap_hours']:g} | {reason} | {len(exact['conflicts'])} | "
                     f"{r['new_covering_candidate_count']} / {len(r['additive_valid_keys'])} |")
    outside=Counter(r['home'] for r in detail['people'] if r['home'] not in branches)
    lines += ['', 'Andere Stammfilialen: '+', '.join(f'{k}: {v} Personen' for k,v in sorted(outside.items()))+
              '. Alle sind mangels bestätigter Mobilität ausgeschlossen.', '',
              'Konkrete Konfliktdienste, Vertragsdaten, Qualifikationen, Abwesenheiten und jeder einzelne '
              'Vorlagen-Ausschluss stehen im gleichnamigen Kandidaten-JSON. Die Quelldaten wurden nicht geändert.', '']
    return '\n'.join(lines)


def inspect(state):
    p = state['problem']; old = state['original']
    before = coverage(p, old); outage = coverage(p, old, state['absences'])
    lost = [s for s, a, b in zip(p['slots'], before, outage)
            if b['shortage'] > a['shortage'] or b['minimum_shortage'] > a['minimum_shortage']
            or b['role_shortage'] > a['role_shortage']]
    affected = [a for a in old if a.key in state['affected_keys']]
    # All originally admitted templates, freshly rechecked against incident/fixed history.
    new = [a for a in state['candidate_by_key'].values() if a.key not in state['original_by_key']
           and any(a.shift.branch == s.branch and a.shift.covers(s) for s in lost)]
    candidate_rows = []; people = []
    for identifier, e in sorted(p['employees'].items()):
        history = [a for a in old if a.employee == identifier]
        sub = employee_state(state, identifier)
        exact = []
        for duty in affected:
            a = Assignment(identifier, duty.shift, duty.role)
            reason = eligibility(e, a.shift, a.role, p['policy'], state['now_aware'], state['new_context'])
            clashes = [b.key for b in history if incompatible(a, b, e, p['policy'])]
            exact.append(dict(duty=duty.key, eligibility=reason, conflicts=clashes,
                              weekly_hours_after_addition=(sum(b.shift.minutes for b in history)+a.shift.minutes)/60))
        options = [a for a in new if a.employee == identifier]
        valid = []
        for a in options:
            errors = personnel_errors(sub, history+[a], check_contract=False)
            row = dict(key=a.key, employee=identifier, role=a.role, start=a.shift.start, end=a.shift.end,
                       breaks=a.shift.breaks, net_hours=a.shift.minutes/60, additive_errors=errors)
            candidate_rows.append(row)
            if not errors: valid.append(a.key)
        people.append(dict(employee=identifier, name=e.attributes['vorname']+' '+e.attributes['nachname'],
                           home=e.home, attributes=e.attributes, details=e.details,
                           weekly_hours=sum(a.shift.minutes for a in history)/60,
                           week_cap_hours=week_cap(e,p['policy'],p['start'].date())/60,
                           original_duties=plan_rows(p,dict(assignments=history)), exact_replacement=exact,
                           new_covering_candidate_count=len(options), additive_valid_keys=valid))
    # Optimistic per-slot upper bound: ignore all competition among remaining variables.
    # If even this bound cannot restore a slot, no longer search can do so.
    fixed_rows = coverage(p, list(state['fixed_by_key'].values()), state['absences'])
    bounds = []
    for s, a, b, fixed in zip(p['slots'], before, outage, fixed_rows):
        if b['shortage'] <= a['shortage'] and b['minimum_shortage'] <= a['minimum_shortage'] and b['role_shortage'] <= a['role_shortage']:
            continue
        covering = [c for c in state['candidate_by_key'].values()
                    if c.shift.branch == s.branch and c.shift.covers(s)]
        upper = fixed['assigned'] + len({c.employee for c in covering})
        bounds.append(dict(branch=s.branch, start=s.start, original_assigned=a['assigned'],
                           outage_assigned=b['assigned'], required=s.demand, minimum=s.minimum,
                           optimistic_max_assigned=upper, possible_candidate_keys=[c.key for c in covering],
                           irreducible_additional_shortage=max(0,max(0,s.demand-upper)-a['shortage'])))
    return dict(affected_duties=plan_rows(p,dict(assignments=affected)), people=people,
                new_covering_candidates=candidate_rows, slot_upper_bounds=bounds,
                lost_slot_count=len(lost), candidate_count=len(state['candidate_by_key']))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args=parser.parse_args(); output=args.output.resolve()
    if not output.is_relative_to((ROOT/'reports/phase4').resolve()) or output.exists():
        raise ValueError('Choose a new reports/phase4 subdirectory')
    before=snapshot(output); output.mkdir(parents=True); write(output/'inputs_before.json',before)
    started=perf_counter(); p,old=load_existing()
    write(output/'environment.json',dict(python=platform.python_version(),ortools=ortools.__version__,
          command=sys.argv, hash_seed=os.environ.get('PYTHONHASHSEED'), policy=p['policy'],
          provenance=p['original_provenance'], preparation_seconds=perf_counter()-started))
    now=datetime(2026,11,18,10); begin=datetime(2026,11,18,12); end=datetime(2026,11,19,12)
    summary=[]
    # F04 M0136 is the deterministically ID-selected actual worker used by Phase 4.
    # Same incident timing, no extra protected promises for either scenario.
    for label,identifier in [('manual_M0001','M0001'),('alternative_M0136','M0136')]:
        state=prepare_replan(p,old,{identifier:[(begin,end)]},now)
        detail=inspect(state); write(output/(label+'_candidates.json'),detail)
        (output/(label+'_candidates.md')).write_text(candidate_markdown(detail,label),encoding='utf-8')
        print(json.dumps(dict(scenario=label,affected=detail['affected_duties'],
              new_covering_candidates=len(detail['new_covering_candidates']),
              additive_valid_people=[r['employee'] for r in detail['people'] if r['additive_valid_keys']]),default=str),flush=True)
        warm=greedy_replan(state); repaired=solve_replan(state,warm,strategy='legacy_v1')
        write_scenario(state,[warm,repaired],output/label)
        for result in (warm,repaired):
            row=dict(scenario=label,method=result['method'],metrics=result['metrics'],
                     stages=result.get('stage_diagnostics'),audit=result['audit'])
            summary.append(row); print(json.dumps(row,default=str),flush=True)
    write(output/'summary.json',summary)
    after=snapshot(output)
    changed=[k for k in before if before[k]!=after.get(k)]
    write(output/'integrity.json',dict(unchanged=not changed,
          changed=changed, additional_paths=sorted(set(after)-set(before)),
          elapsed_seconds=perf_counter()-started))
    assert not changed, 'Source inputs, rules, code, tests or historical reports changed'


if __name__=='__main__':
    main()
