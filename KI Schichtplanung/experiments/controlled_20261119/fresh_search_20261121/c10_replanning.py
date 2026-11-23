"""Isolated corrected C10 repair objective helpers for regression testing.

This module mirrors only the repair objective accounting; it does not replace
the production module or start a planning scenario.
"""


def additional_role_gaps(before, after, roles):
    """Return non-cancellable added gaps by role, at one time window."""
    return {role: max(0, after.get(role, 0) - before.get(role, 0)) for role in roles}


def additional_role_gap_total(before, after, roles):
    """Consistent objective / bound / result value: sum positive role deltas."""
    return sum(additional_role_gaps(before, after, roles).values())


def role_gap_objective_value(slot_rows):
    """Each slot row has before/after mappings keyed by required role."""
    return sum(additional_role_gap_total(row['before'], row['after'], row['roles'])
               for row in slot_rows)


def stage_bounds(rows):
    """Values to constrain the next lexicographic stage from retained incumbent."""
    return {
        'additional_role_gap': role_gap_objective_value(rows),
        'assignment_changes': sum(row.get('assignment_changes', 0) for row in rows),
        'total_role_gap': sum(sum(row['after'].get(role, 0) for role in row['roles'])
                              for row in rows),
    }


def role_gap_report(rows):
    """Keep role/time-window details; never net improvements across roles."""
    report=[]
    for row in rows:
        delta=additional_role_gaps(row['before'], row['after'], row['roles'])
        report.append({'branch':row['branch'], 'start':row['start'],
                       'additional_by_role':delta,
                       'additional_total':sum(delta.values())})
    return report
