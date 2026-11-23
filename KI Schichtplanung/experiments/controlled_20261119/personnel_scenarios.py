"""Auditable synthetic personnel deltas. Never writes the source workbook."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
import engine as en
import scenario as sc
import role_strategy as rs

SOURCE=sc.HERE/'hybrid_runs/20261119T200911_092906Z'
AV='Verf\u00fcgbarkeit'


def clean(people):
    return {i:{'attributes':deepcopy(p['attributes']),'details':deepcopy(p['details'])} for i,p in people.items()}


def qualification(people,i,role,changes):
    p=people[i];rows=p['details']['Qualifikationen']
    q=next((r for r in rows if r['qualifikation_code']==role),None)
    assert q is not None and float(q['niveau'])==1, (i,role,q)
    old=deepcopy(q);q.update(niveau=2,niveau_beschreibung='Eigenst\u00e4ndig',status='Aktiv',experiment_hypothetical_training=True,experiment_valid_from='2026-11-16')
    changes.append(dict(employee_id=i,sheet='Qualifikationen',action='update',old=old,new=deepcopy(q),reason='Supervised training completed before independent role assignment (synthetic assumption)'))


def window(people,i,day,start,end,changes,reason):
    assert 0<=start<1440 and start<end<=2880
    row=dict(mitarbeiter_id=i,wochentag=sc.DAYS[day],verfuegbar_ab=f'{start//60:02}:{start%60:02}',
             verfuegbar_bis=f'{end%1440//60:02}:{end%60:02}',bis_folgetag='Ja' if end>=1440 else 'Nein',
             praeferenz='M\u00f6glich',experiment_valid_from='2026-11-16')
    people[i]['details'].setdefault(AV,[]).append(row)
    changes.append(dict(employee_id=i,sheet=AV,action='append',old=None,new=deepcopy(row),reason=reason))


def six(base):
    p=clean(base);changes=[]
    for i,r in [('M0025','KUECHE'),('M0153','KASSE'),('M0080','KASSE')]:qualification(p,i,r,changes)
    for i,day,field,value,following in [('M0099','So','verfuegbar_ab','07:00',None),('M0066','So','verfuegbar_bis','00:00','Ja'),('M0012','Do','verfuegbar_bis','12:00',None)]:
        q=next(r for r in p[i]['details'][AV] if r['wochentag']==day)
        old=deepcopy(q);q[field]=value;q['experiment_valid_from']='2026-11-16'
        if following:q['bis_folgetag']=following
        changes.append(dict(employee_id=i,sheet=AV,action='update',old=old,new=deepcopy(q),reason='Explicit targeted voluntary availability extension; M0012 held as reserve'))
    return p,changes


def guards(people,extended=False):
    gg=en.guards(people)
    if extended:gg=[replace(d,end=3*1440+720) if d.employee=='M0012' else d for d in gg]
    assert sum(d.net for d in gg)==(50 if extended else 48)*60
    return gg


def invariants(base,people,credits,gg):
    assert len(people)==173 and set(people)==set(base)==set(credits)
    for i,p in people.items():
        a=p['attributes'];b=base[i]['attributes']
        assert set(a)==set(b)
        assert all(a[k]==b[k] for k in b if k!='flex_obergrenze_stunden')
        assert sc.cap(p)<=2880
        for cat in set(base[i]['details'])|set(p['details']):
            if cat not in [AV,'Qualifikationen']:assert p['details'].get(cat)==base[i]['details'].get(cat)
        if a['geburtsdatum'][:10]>'2008-11-16' or a['arbeit_auf_abruf']=='Ja':assert p==base[i]
    en.prepare_people(people)
    for d in gg:assert en.static_ok(d,people[d.employee]),d.key
    for i,p in people.items():assert en.compatible_person([d for d in gg+en.anchors() if d.employee==i],p,credits[i]),i


def plan_ok(plan,people,credits,gg):
    duties=list({d.key:d for d in plan+gg}.values())
    return all(en.static_ok(d,people[d.employee]) for d in duties) and all(en.compatible_person([d for d in duties if d.employee==i],p,credits[i]) for i,p in people.items())


def propose_windows(people,plan,rows,credits,gg,changes,count,night_weekend_only=True):
    """Rank finite shift-family offers by measured gaps and unused weekly budget.

    A proposal is an availability offer, not a claimed feasible shift or gain.
    Willingness, call contracts, school and approved absences are never changed.
    At most two new offers per employee across both rounds; each <=9.5h.
    """
    p=clean(people);en.prepare_people(p);anchors=en.anchors()
    cov=en.coverage(rows,plan);residual={(r['branch'],r['slot']):float(r['shortage']) for r in cov}
    role_gaps={(r['branch'],r['slot']):[r['KASSE']==0,r['KUECHE']==0] for r in cov}
    used={i:sum(d.net for d in plan+gg if d.employee==i)+credits[i] for i in p}
    additions=defaultdict(int)
    for c in changes:
        if c['action']=='append' and c.get('reason','').startswith('Targeted'):additions[c['employee_id']]+=1
    options=[]
    for i,person in p.items():
        a=person['attributes'];branch=a['stammfiliale_id']
        if a['geburtsdatum'][:10]>'2008-11-16' or a['arbeit_auf_abruf']=='Ja':continue
        # Employees with some unused budget are preferred; at-cap employees may
        # still redistribute a day into a night without raising their ceiling.
        slack=max(0,(sc.cap(person)-used[i])/60)
        for day in range(7):
            if day>=5 and a['wochenendverfuegbar_grundsaetzlich']!='Ja':continue
            families=[(360,870),(600,1110),(870,1380)]
            if a['bereitschaft_nachtschicht']=='Ja':
                families+= {'F01':[(1290,1800),(0,510)],'F02':[(1050,1560)],'F03':[],'F04':[(990,1500)]}[branch]
            for start,end in families:
                s=day*1440+start;t=min(day*1440+end,10080)
                if night_weekend_only and day<5 and not (start<360 or end>1380):continue
                if t-s<180 or en.contains(person['_windows'],s,t):continue
                # Opening hours may trim an offer at its edges, never bridge a closure.
                slots=sorted(q for q in range(s//15,t//15) if q in person['_open'])
                if not slots:continue
                s=slots[0]*15;t=(slots[-1]+1)*15
                if t-s>570 or t-s<180 or any(q not in person['_open'] for q in range(s//15,t//15)):continue
                candidate=None
                for gross in [510,480,360,240,180]:
                    z=min(t,s+gross);br=((s+180,s+210),) if z-s>360 else ()
                    role=next((r for r in ['KASSE','KUECHE'] if r in en.qualified(person)),None) or en.qualified(person)[0]
                    d=en.Duty(i,branch,role,s,z,br);temp=dict(person,_windows=[(-1440,11520)])
                    if en.static_ok(d,temp) and en.compatible_person([d]+[v for v in gg+anchors if v.employee==i],person,credits[i]):candidate=d;break
                if candidate:options.append((i,day,s-day*1440,t-day*1440,candidate,slack))
    selected=[]
    for _ in range(count):
        best=None;score=0
        for item in options:
            i,day,start,end,d,slack=item
            if additions[i]>=2:continue
            raw=sum(min(1,residual.get((d.branch,q),0)) for q in d.slots)/4
            roles=sum(any(role_gaps.get((d.branch,q),[False,False])[j] and role in en.qualified(p[i]) for j,role in enumerate(['KASSE','KUECHE'])) for q in d.slots)/4
            value=raw*(.3+.7*min(8,max(2,slack))/8)+.3*roles
            if value>score:score=value;best=item
        if best is None or score<.75:break
        i,day,start,end,d,slack=best
        window(p,i,day,start,end,changes,'Targeted measured night/weekend gap' if night_weekend_only else 'Targeted measured remaining gap and unused weekly capacity')
        changes[-1]['ranking_score']=round(score,4);changes[-1]['unused_weekly_hours_before_offer']=round(slack,4)
        selected.append(changes[-1]);additions[i]+=1;options.remove(best)
        # Diversity heuristic only; does NOT assert that this offer is scheduled.
        for q in d.slots:residual[d.branch,q]=max(0,residual.get((d.branch,q),0)-.65)
    return clean(p),selected


def propose_caps(people,plan,rows,credits,gg,changes,maximum=24):
    p=clean(people);en.prepare_people(p);cov=en.coverage(rows,plan)
    gap={(r['branch'],r['slot']):r['shortage'] for r in cov};proposals=[]
    for i,x in p.items():
        a=x['attributes'];old=float(a['flex_obergrenze_stunden'])
        if a['geburtsdatum'][:10]>'2008-11-16' or a['arbeit_auf_abruf']=='Ja' or old<16 or old>=40:continue
        used=sum(d.net for d in plan+gg if d.employee==i)+credits[i]
        if used<sc.cap(x)-90:continue
        slots={q for s,t in x['_windows'] for q in range(max(0,s)//15,min(10080,t)//15) if q in x['_open'] and not any(en.overlaps(q*15,q*15+15,u,v) for u,v in x['_absence'])}
        potential=sum(gap.get((a['stammfiliale_id'],q),0)>0 for q in slots)/4
        if potential<6:continue
        value=min(40,old+4)
        proposals.append((potential,i,old,value,used/60))
    for potential,i,old,value,used in sorted(proposals,key=lambda x:(-x[0],x[1]))[:maximum]:
        p[i]['attributes']['flex_obergrenze_stunden']=value
        changes.append(dict(employee_id=i,sheet='Mitarbeitende',action='attribute',field='flex_obergrenze_stunden',old=old,new=value,
            reason='Measured weekly utilization within 1.5h of ceiling and >=6h overlapping unmet demand; voluntary temporary +4h, never above 40h',used_in_preceding_plan_hours=used,gap_window_potential_hours=potential))
    return clean(p)


def gap_analysis(result,people,credits,gg,candidates,rows):
    plan=[rs.from_row(r) for r in result['plan']];cov=en.coverage(rows,plan);by=defaultdict(set);qualified=defaultdict(set)
    for d in candidates:
        for q in d.slots:
            by[d.branch,q].add(d.employee)
            qualified[d.branch,q,d.role].add(d.employee)
    out=[]
    for r in cov:
        if not (r['shortage'] or r['role_gap'] or r['minimum_gap']):continue
        branch,q=r['branch'],r['slot'];supply=by[branch,q]|{d.employee for d in plan if d.branch==branch and q in d.slots}
        boundary=(branch=='F02' and q<8) or (branch=='F04' and q<4)
        bound=max(0,r['required']-len(supply))
        out.append(dict(branch=branch,day=q//96,time=en.local(q*15).isoformat(),slot=q,need=r['required'],staff=r['assigned'],quantity_gap=r['shortage'],
            minimum_gap=r['minimum_gap'],cash_gap=int(r['KASSE']==0),kitchen_gap=int(r['KUECHE']==0),candidate_people=len(supply),
            candidate_quantity_lower_bound=bound,technical_week_start_fragment=boundary,
            no_cash_candidate=not qualified[branch,q,'KASSE'],no_kitchen_candidate=not qualified[branch,q,'KUECHE'],
            cause='Week-start fragment shorter than minimum 3h; no carry-in modeled' if boundary else ('Insufficient simultaneous candidate supply (availability/absence/reserve/static profile)' if bound else 'Competition for weekly/daily/rest/replacement budgets, fixed anchors or finite search; not proven personnel infeasibility')))
    capacity=[]
    for branch in sc.OPEN:
        eligible=[i for i,p in people.items() if p['attributes']['stammfiliale_id']==branch and p['attributes']['geburtsdatum'][:10]<='2008-11-16']
        cap=sum(sc.cap(people[i])-credits[i] for i in eligible)/60-sum(d.net for d in gg if d.branch==branch)/60
        need=result['metrics'][branch]['required_hours']
        capacity.append(dict(branch=branch,optimistic_weekly_hours_after_credits_and_reserve=cap,required_hours=need,aggregate_capacity_gap_lower_bound=max(0,need-cap),
            planned_net_hours=result['metrics'][branch]['net_hours'],unused_optimistic_capacity=cap-result['metrics'][branch]['net_hours']))
    return out,capacity
