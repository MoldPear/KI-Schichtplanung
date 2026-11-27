"""Sparse week selection and LP prices; C10 still certifies every real duty."""
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta
from time import perf_counter

import numpy as np
from scipy.optimize import Bounds,LinearConstraint,linprog,milp
from scipy.sparse import coo_matrix,vstack

from .c10_audit import coverage,errors
from .eligibility import eligibility
from .eligibility import preparation_cache
from .role_refinement import geometry,refine


def select_weeks(problem,library,branch,warm,seconds,forbidden=()):
    with preparation_cache():
        return _select_weeks(problem,library,branch,warm,seconds,forbidden)


def _select_weeks(problem,library,branch,warm,seconds,forbidden=()):
    started=perf_counter();records=[];person_columns=defaultdict(list)
    refs=defaultdict(list);possible=defaultdict(list);union=defaultdict(list);role_cache={}
    lookup={(s.branch,s.start):j for j,s in enumerate(problem['slots'])}
    required={r for r,n in problem['policy']['role_requirements'].items() if n>0}
    for k,data in library.items():
        for n,items in enumerate(data['patterns']):
            col=len(records);records.append((k,n,items));person_columns[k].append(col)
            staff_ids=set();union_ids=set();role_ids=defaultdict(set)
            for a in items:
                g=geometry(a)
                if g not in role_cache:
                    role_cache[g]=[r for r in required if not eligibility(problem['employees'][k],a.shift,r,problem['policy'],problem['now'],problem['context'])]
                for lo,hi in a.shift.work:
                    t=lo
                    while t<hi:
                        j=lookup.get((branch,t))
                        if j is not None and a.shift.covers(problem['slots'][j]):
                            staff_ids.add(j)
                            if role_cache[g]:union_ids.add(j)
                            for r in role_cache[g]:role_ids[r].add(j)
                        t+=timedelta(minutes=15)
            for j in staff_ids:refs[j].append(col)
            for j in union_ids:union[j].append(col)
            for r,ids in role_ids.items():
                for j in ids:possible[j,r].append(col)
    rows=[]
    for j,s in enumerate(problem['slots']):
        if s.branch!=branch:continue
        rows.extend([(j,'staff',max(s.demand,s.minimum),refs[j]),
                     (j,'union',sum(s.roles.values()),union[j])])
        rows.extend((j,r,n,possible[j,r]) for r,n in s.roles.items())
    count=len(records);size=count+len(rows)
    eq_r=[];eq_c=[]
    for i,cols in enumerate(person_columns.values()):
        eq_r.extend([i]*len(cols));eq_c.extend(cols)
    equality=coo_matrix((np.ones(len(eq_r)),(eq_r,eq_c)),shape=(len(person_columns),size)).tocsc()
    rr=[];cc=[];targets=[]
    for i,(_,_,target,cols) in enumerate(rows):
        rr.extend([i]*(len(cols)+1));cc.extend(cols+[count+i]);targets.append(target)
    cover=coo_matrix((np.ones(len(rr)),(rr,cc)),shape=(len(rows),size)).tocsc()
    index={(k,n):i for i,(k,n,_) in enumerate(records)}
    cr=[];cx=[];cut_bounds=[]
    for selection in forbidden:
        i=len(cut_bounds);cols=[index[k,n] for k,n in selection.items()]
        cr.extend([i]*len(cols));cx.extend(cols);cut_bounds.append(len(cols)-1)
    cuts=coo_matrix((np.ones(len(cr)),(cr,cx)),shape=(len(cut_bounds),size)).tocsc()
    objective=np.r_[np.zeros(count),np.ones(len(rows))]
    upper=np.r_[np.ones(count),np.full(len(rows),np.inf)]
    bounds=Bounds(np.zeros(size),upper)
    matrix=vstack([equality,cover,cuts],format='csc')
    lower=np.r_[np.ones(len(person_columns)),targets,np.full(len(cut_bounds),-np.inf)]
    limit=np.r_[np.ones(len(person_columns)),np.full(len(rows),np.inf),cut_bounds]
    result=milp(objective,integrality=np.r_[np.ones(count),np.zeros(len(rows))],bounds=bounds,
                constraints=LinearConstraint(matrix,lower,limit),options={'time_limit':float(seconds),'mip_rel_gap':0.0})
    chosen=list(warm);selection={};good=result.x is not None
    if good:
        selected=[i for i in range(count) if result.x[i]>.5]
        good=all(sum(i in selected for i in cols)==1 for cols in person_columns.values())
        if good:
            chosen=[]
            for i in selected:
                k,n,items=records[i];selection[k]=n;library[k]['selected']=n;chosen.extend(items)
            options=[]
            for a in chosen:
                for r in {a.role}|required:
                    if not eligibility(problem['employees'][a.employee],a.shift,r,problem['policy'],problem['now'],problem['context']):options.append(replace(a,role=r))
            chosen,_=refine(dict(problem,assignments=options),chosen,seconds=3)
    # The LP shadow prices expose scarce covered windows as well as visible
    # holes. Individual C10 pricing can then generate compensating week swaps.
    duals=None
    relaxed=linprog(objective,A_ub=vstack([-cover,cuts],format='csc'),
                    b_ub=np.r_[-np.asarray(targets),cut_bounds],A_eq=equality,b_eq=np.ones(len(person_columns)),
                    bounds=list(zip(np.zeros(size),upper)),method='highs',options={'time_limit':min(5.,float(seconds))})
    if relaxed.success:
        duals={label:[0.]*len(problem['slots']) for label in ['staff','union',*problem['policy']['role_requirements']]}
        for (j,label,_,_),value in zip(rows,-relaxed.ineqlin.marginals[:len(rows)]):
            duals[label][j]=max(0.,float(value))
    actual=[r for r in coverage(problem,chosen) if r['branch_id']==branch]
    sub=dict(problem,employees={k:problem['employees'][k] for k in library},slots=[s for s in problem['slots'] if s.branch==branch])
    if errors(sub,chosen,check_contract=True):raise RuntimeError('Wochenmuster-Auswahl verletzt C10-Personalregeln')
    return chosen,dict(branch=branch,status='OPTIMAL' if good and result.status==0 else 'FEASIBLE' if good else 'NO_SOLUTION',
                       seconds=perf_counter()-started,patterns=count,duties=len(chosen),
                       gap_quarters=sum(r['shortage']+r['minimum_shortage']+r['role_shortage'] for r in actual),
                       relaxed_gap_quarters=float(result.fun) if good else None,
                       lp_bound=float(relaxed.fun) if relaxed.success else None,
                       all_contracts_retained=True,global_optimality_proven=False,
                       _selection=selection,_pricing_duals=duals)
