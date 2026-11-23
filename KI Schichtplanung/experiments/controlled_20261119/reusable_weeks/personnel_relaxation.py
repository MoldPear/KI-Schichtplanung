"""Optimistic continuous quarter-hour allocation: a genuine global lower bound.

No shifts, rest, pauses, replacement rest or contract floors imposed. Every
legal roster maps to this relaxation; fractional extra employments allowed.
"""
import pickle,json,math
from collections import defaultdict
from datetime import datetime,timedelta
from personnel_bounds import HERE,OUT,write,weekly_intervals,merge_intervals,week_cap
from ortools.linear_solver import pywraplp

def solve(p):
    allinfo=[]
    for branch in sorted(p['schedule']):
        solver=pywraplp.Solver.CreateSolver('GLOP');inf=solver.infinity()
        people={k:e for k,e in p['employees'].items() if e.home==branch}
        active={k:solver.NumVar(0,1,'active_'+k) for k in people if k.startswith('SYN_')}
        mandatory={a.employee for a in p['context'].locked+p['context'].reserve}
        for k in active:
            if k in mandatory:solver.Add(active[k]==1)
        supply=defaultdict(list);role_supply=defaultdict(list);work=defaultdict(list)
        for k,e in people.items():
            if e.attributes.get('status')!='Aktiv':continue
            windows=merge_intervals(weekly_intervals(e,'Verfügbarkeit',p['start'],p['end']))
            quals={q['qualifikation_code'] for q in e.details.get('Qualifikationen',[]) if q['status']=='Aktiv' and float(q['niveau'])>=p['policy']['qualification_min_level'] and q['qualifikation_code'] in p['policy']['assignment_roles']}
            if not quals:continue
            locked=[a for a in p['context'].locked if a.employee==k]
            for j,s in enumerate(p['slots']):
                if s.branch!=branch:continue
                if e.minor(s.start.date()) and (not p['policy']['include_minors'] or k not in p['policy']['confirmed_youth_eligibility']):continue
                fixed=any(a.shift.covers(s) for a in locked)
                if not fixed:
                    if not any(lo<=s.start and hi>=s.end for lo,hi in windows):continue
                    if e.attributes.get('bereitschaft_nachtschicht')!='Ja' and (s.start.hour<6 or s.start.hour>=23):continue
                    if s.start.weekday()>=5 and e.attributes.get('wochenendverfuegbar_grundsaetzlich')!='Ja':continue
                    if any(r['status']=='Genehmigt' and datetime.fromisoformat(r['von'][:10])<=s.start<datetime.fromisoformat(r['bis'][:10])+timedelta(days=1) for r in e.details.get('Abwesenheiten',[])):continue
                roles=sorted(quals&set(s.roles))
                if quals-set(s.roles):roles+=['OTHER']
                vars=[]
                for r in roles:
                    x=solver.NumVar(0,1,f'x_{k}_{j}_{r}');vars.append(x);supply[j].append(x);work[k].append(x)
                    if r!='OTHER':role_supply[j,r].append(x)
                solver.Add(sum(vars)<=(active[k] if k in active else 1))
            cap=week_cap(e,p['policy'],p['start'].date())-p['context'].leave_credits.get(k,0)
            solver.Add(sum(work[k])*15<=(cap*active[k] if k in active else cap))
        for j,s in enumerate(p['slots']):
            if s.branch!=branch:continue
            solver.Add(sum(supply[j])>=max(s.demand,s.minimum))
            for r,n in s.roles.items():solver.Add(sum(role_supply[j,r])>=n)
        solver.Minimize(sum(active.values()));status=solver.Solve()
        value=solver.Objective().Value() if status==solver.OPTIMAL else None
        allinfo.append(dict(branch=branch,status='OPTIMAL' if status==solver.OPTIMAL else str(status),fractional_extra_lower_bound=value,integer_extra_lower_bound=math.ceil(value-1e-7) if value is not None else None,milliseconds=solver.wall_time(),variables=solver.NumVariables()))
    write('quarter_relaxation_bound.json',dict(branches=allinfo,additional_people_lower_bound=sum(r['integer_extra_lower_bound'] for r in allinfo) if all(r['status']=='OPTIMAL' for r in allinfo) else None,scope='Global optimistic continuous allocation, including optional reserve activation. No shift, pause, rest or minimum-contract restrictions. No mobility allowed by unchanged input. Bound does not establish attainability.'))
    print(json.dumps(allinfo,indent=2))
if __name__=='__main__':
    with (HERE/'contract_consistency_test/search_inputs.pkl').open('rb') as f:p=pickle.load(f)
    solve(p)
