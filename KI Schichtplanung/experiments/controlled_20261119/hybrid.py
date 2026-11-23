"""Quantity-first planning followed by loss-free, fixed-geometry role assignment.

Neither the legacy planner nor the rejected full roles-first search is changed.
The latter's general CP model is reused only with exactly one choice per fixed
duty and per-quarter coverage floors; its temporal search is never invoked.
"""
from dataclasses import replace
from time import perf_counter
import engine as en
import role_strategy as rs


def postprocess(rows,plan,people,credits,guards,protected=(),seconds=5):
    begun=perf_counter();fixed=[];choices=[];groups=[];locked={d.key for d in protected}
    for d in plan:
        if d.key in locked:fixed.append(d);continue
        ids=[]
        options=[d.role]+[r for r in ['KASSE','KUECHE'] if r!=d.role and r in en.qualified(people[d.employee])]
        for role in options:
            ids.append(len(choices));choices.append(replace(d,role=role))
        groups.append(ids)
    out,search=rs.solve(rows,choices,fixed,people,credits,guards,plan,seconds,
                        groups=groups,floors=en.coverage(rows,plan))
    search.update(seconds=perf_counter()-begun,
        scope='Role assignment only; exact employees/branches/times/breaks/net hours fixed',
        coverage_policy='Staff counts equal; existing KASSE/KUECHE coverage at least 1 preserved in every quarter; reserve unchanged',
        roles_only_optimality_proven=bool(search['stages'] and search['stages'][0]['status']=='OPTIMAL'),
        global_weekly_optimality_proven=False,
        changed_role_assignments=sum(1 for d in out if d.key not in {v.key for v in plan}))
    return out,search


def plan_then_roles(branch,rows,candidates,fixed,people,credits,guards,warm,
                    planning_seconds=60,role_seconds=5):
    """The actual combined entry point; the first step is the unchanged engine."""
    base,planning=en.optimize_branch(branch,rows,candidates,fixed,people,credits,guards,warm,planning_seconds)
    out,roles=postprocess(rows,base,people,credits,guards,fixed,role_seconds)
    return out,dict(planning=planning,roles=roles,seconds=planning['seconds']+roles['seconds'],
                   status=planning['status'],global_weekly_optimality_proven=False)
