"""Isolated adapter for dated synthetic contexts. Supply both known adjacent schedules."""
from datetime import timedelta
from unittest.mock import patch

from scenario import lab, read, read_assignments, PlanningContext, selected_version


def prepare_week(database, monday, branches, now, context_file, adjacent):
    document = read(context_file)
    if not document.get('synthetic') or document['week_start'] != monday.date().isoformat():
        raise ValueError('Synthetic context date does not match requested week')
    people = selected_version(database, monday.date())
    if not people or people['name'] != 'C10':
        raise ValueError('No effective C10 personnel version')
    credits = document['credit_minutes']
    if set(credits)!=set(people['people']) or any(type(n) is not int or n<0 or n%15 for n in credits.values()):
        raise ValueError('Expected quarter-hour credits for every employee ID')
    held = read_assignments({'plan':document['reserve']})
    end = monday + timedelta(days=7)
    if len({a.key for a in held})!=len(held) or any(
        a.employee not in credits or not monday<=a.shift.start<a.shift.end<=end for a in held
    ):
        raise ValueError('Invalid dated reserve')
    if any(a.employee not in credits or (a.shift.end>monday and a.shift.start<end) for a in adjacent):
        raise ValueError('Unknown employee or overlapping boundary duty requires explicit carry-in accounting')
    context = PlanningContext(reserve=[a for a in held if a.shift.branch in branches],
        leave_credits={i:n for i,n in credits.items() if people['people'][i]['attributes']['stammfiliale_id'] in branches})
    with patch('restaurant_planning.optimization.personnel_basis.version_context',
               return_value=(context,dict(name='C10',synthetic=True,week_start=document['week_start'],activated=False))):
        problem=lab.prepare(monday.date().isoformat(),branches,policy=lab.profile(lab.load_policy()),now=now,database=database)
    # Nearest booked interval on either side controls the rest boundary for a single-site plan.
    by_employee={}
    for a in adjacent:
        by_employee.setdefault(a.employee,[]).append(a)
    def conflict(a):
        return any(lab.incompatible(a,b,problem['employees'][a.employee],problem['policy'])
                   for b in by_employee.get(a.employee,()))
    if any(conflict(a) for a in context.reserve) or lab.errors(problem,[],check_contract=False):
        raise ValueError('Invalid reserve or adjacent commitments')
    problem['assignments']=[a for a in problem['assignments'] if not conflict(a)]
    return problem
