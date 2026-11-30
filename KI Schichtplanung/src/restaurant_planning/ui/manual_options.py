"""Read-only gap selection and candidate checks against the current draft."""
from collections import Counter, defaultdict
from copy import copy

from .manual_state import personnel_errors


def open_needs(workspace, branch='Alle', day=None):
    rows = []
    for index, (slot, row) in enumerate(zip(workspace.problem['slots'], workspace.result['coverage'], strict=True)):
        roles = {r: max(0, n-row.get('role_'+r, 0)) for r, n in slot.roles.items()}
        missing = max(0, slot.demand-row['assigned'], slot.minimum-row['assigned'])
        if not missing and not any(roles.values()):
            continue
        if branch != 'Alle' and slot.branch != branch:
            continue
        if day is not None and slot.start.date() != day:
            continue
        rows.append(dict(index=index, indices=[index], slot=slot, end=slot.end,
                         required=max(slot.minimum, slot.demand), assigned=row['assigned'], missing=missing, roles=roles))
    windows=[]
    for row in sorted(rows,key=lambda r:(r['slot'].branch,r['slot'].start)):
        last=windows[-1] if windows else None
        if (last and last['slot'].branch==row['slot'].branch and last['end']==row['slot'].start
                and last['slot'].start.date()==row['slot'].start.date()
                and all(last[k]==row[k] for k in ('required','assigned','missing','roles'))):
            last['end']=row['end']
            last['indices'].extend(row['indices'])
        else:
            windows.append(row)
    return sorted(windows, key=lambda r: (r['slot'].start, -sum(r['roles'].values()), -r['missing'], r['slot'].branch))


def exclusion_reason(errors):
    text = ' '.join(errors)
    groups = [
        (('inactive',), 'Person ist nicht aktiv'),
        (('duplicate',), 'Dienst bereits eingeplant'),
        (('qualification', 'skill', 'role'), 'Qualifikation reicht nicht aus'),
        (('weekly', 'daily', 'workdays', 'contract'), 'Arbeitszeit- oder Vertragsgrenze'),
        (('rest', 'overlap', 'start_gap', 'locked_conflict'), 'Dienstüberschneidung oder Ruhezeit'),
        (('absence', 'unavailable', 'illness', 'leave'), 'Abwesenheit oder fehlende Verfügbarkeit'),
        (('break', 'continuous'), 'Pausenregel'),
        (('mobility', 'transition', 'branch'), 'Restaurantzugehörigkeit oder fehlende Wechselbestätigung'),
    ]
    return next((label for codes, label in groups if any(code in text for code in codes)),
                'Weitere verbindliche Personalregel')


def suitable_assignments(workspace, need=None, old=None, *, branch=None, day=None):
    """Use the same audits as preview; no solver, changed inputs or relaxed rules.

    Duties cover the first open quarter of a window and may close it partially.
    Rules are employee-local. Audit each candidate locally, and one surviving
    candidate per person against the whole draft to detect unrelated blockers.
    The final preview and apply still audit the entire selected plan afresh.
    """
    p = workspace.problem
    if old is not None and old.key in {a.key for a in p['context'].locked}:
        return [], Counter({'Bestätigter Randdienst ist gesperrt': 1})
    chosen = [a for a in workspace.result['assignments'] if old is None or a.key != old.key]
    by_person = defaultdict(list)
    for a in chosen:
        by_person[a.employee].append(a)
    candidates = defaultdict(list)
    missing_roles = {r for r, n in need['roles'].items() if n} if need else set()
    for a in p['assignments']:
        if branch is not None and a.shift.branch != branch:
            continue
        if day is not None and a.shift.start.date() != day:
            continue
        if need and (a.shift.branch != need['slot'].branch or not a.shift.covers(need['slot'])):
            continue
        if missing_roles and a.role not in missing_roles:
            continue
        if old is not None and a == old:
            continue
        candidates[a.employee].append(a)
    valid = []
    excluded = Counter()
    for person, options in candidates.items():
        context = copy(p['context'])
        context.locked = [a for a in context.locked if a.employee == person]
        context.reserve = [a for a in context.reserve if a.employee == person]
        context.leave_credits = {k: v for k, v in context.leave_credits.items() if k == person}
        local = dict(p, employees={person: p['employees'][person]}, assignments=options + by_person[person], context=context)
        whole_checked = False
        reasons = set()
        for a in options:
            errors = personnel_errors(local, [*by_person[person], a])
            if not errors and not whole_checked:
                errors = personnel_errors(p, [*chosen, a])
                if errors:
                    reasons.add(exclusion_reason(errors))
                    break  # Other employees' errors cannot be fixed by this person.
                whole_checked = True
            if errors:
                reasons.add(exclusion_reason(errors))
            else:
                valid.append(a)
        if not whole_checked:
            excluded.update(reasons)
    without_options = len(p['employees']) - len(candidates)
    if without_options:
        excluded['Kein geprüfter Dienst für Zeit, Restaurant und benötigte Rolle'] += without_options
    return sorted(valid, key=lambda a: (a.employee, a.shift.start, a.shift.end, a.role, a.key)), excluded
