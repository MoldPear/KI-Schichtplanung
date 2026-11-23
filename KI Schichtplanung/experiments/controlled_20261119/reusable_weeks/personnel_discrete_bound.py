"""Exact CP bound from optimistic instantaneous eligibility inequalities."""
import pickle,json
from datetime import datetime,timedelta
from collections import Counter
from personnel_bounds import HERE,OUT,write,weekly_intervals,merge_intervals
from ortools.sat.python import cp_model

def main():
    with (HERE/'contract_consistency_test/search_inputs.pkl').open('rb') as f:p=pickle.load(f)
    assert not p['policy']['confirmed_mobility']
    windows={k:merge_intervals(weekly_intervals(e,'Verfügbarkeit',p['start'],p['end'])) for k,e in p['employees'].items()}
    quals={k:{r['qualifikation_code'] for r in e.details.get('Qualifikationen',[]) if r['status']=='Aktiv' and float(r['niveau'])>=p['policy']['qualification_min_level'] and r['qualifikation_code'] in p['policy']['assignment_roles']} for k,e in p['employees'].items()}
    mandatory={a.employee for a in p['context'].locked+p['context'].reserve}
    records=[]
    for branch in sorted(p['schedule']):
        people={k:e for k,e in p['employees'].items() if e.home==branch}
        model=cp_model.CpModel();y={k:model.NewBoolVar(k) for k in people if k.startswith('SYN_')};constraints=[]
        for k in y:
            if k in mandatory:model.Add(y[k]==1)
        for s in p['slots']:
            if s.branch!=branch:continue
            orig=[];extras=[];origroles=Counter();extraroles={r:[] for r in s.roles}
            for k,e in people.items():
                if e.attributes.get('status')!='Aktiv' or not quals[k]:continue
                if e.minor(s.start.date()) and (not p['policy']['include_minors'] or k not in p['policy']['confirmed_youth_eligibility']):continue
                locked=any(a.employee==k and a.shift.covers(s) for a in p['context'].locked)
                if not locked:
                    if not any(lo<=s.start and s.end<=hi for lo,hi in windows[k]):continue
                    if e.attributes.get('bereitschaft_nachtschicht')!='Ja' and (s.start.hour<6 or s.start.hour>=23):continue
                    if s.start.weekday()>=5 and e.attributes.get('wochenendverfuegbar_grundsaetzlich')!='Ja':continue
                    if any(r['status']=='Genehmigt' and datetime.fromisoformat(r['von'][:10])<=s.start<datetime.fromisoformat(r['bis'][:10])+timedelta(days=1) for r in e.details.get('Abwesenheiten',[])):continue
                if k in y:
                    extras.append(k)
                    for role in extraroles:
                        if role in quals[k]:extraroles[role].append(k)
                else:orig.append(k);origroles.update(quals[k])
            for role,n,ids in [('PERSONAL',max(s.demand,s.minimum)-len(orig),extras)]+[(r,n-origroles[r],extraroles[r]) for r,n in s.roles.items()]:
                if n>0:
                    model.Add(sum(y[k] for k in ids)>=n)
                    constraints.append(dict(start=s.start,role=role,minimum_active=n,eligible_optional_ids=ids))
        model.Minimize(sum(y.values()));solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=15;solver.parameters.num_search_workers=1
        status=solver.Solve(model)
        records.append(dict(branch=branch,status=solver.StatusName(status),seconds=solver.WallTime(),bound=solver.BestObjectiveBound(),objective=solver.ObjectiveValue() if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else None,necessary_constraints=constraints))
    write('discrete_eligibility_bound.json',dict(branches=records,additional_people_lower_bound=sum(round(r['bound']) for r in records),global_shift_minimality_proven=False,scope='Exact integer activation bound on optimistic per-quarter eligibility only. Ignores shift geometry, hours, rest and contract floors; every legal roster satisfies these necessary inequalities. Locked employees must remain active.'))
    print([(r['branch'],r['status'],r['bound']) for r in records])
if __name__=='__main__':main()
