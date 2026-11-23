"""Independent checker of exported rows, without engine rule/coverage helpers."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from scenario import START, DAYS, OPEN
from rules import POLICY, BLOCKERS


def stamp(value):
    return int((datetime.fromisoformat(value)-START).total_seconds()/60)


def windows(p, category, first, last):
    result=[]
    for day in range(-1,8):
        for row in p['details'].get(category,[]):
            if row['wochentag']!=DAYS[day%7]:continue
            def clock(v):
                h,m=map(int,v.split(':'));return h*60+m
            a=day*1440+clock(row[first]);b=day*1440+clock(row[last])
            if row.get('bis_folgetag')=='Ja':b+=1440
            if row.get('experiment_valid_from'):a=max(0,a)
            if b>a:result.append((a,b))
    merged=[]
    for a,b in sorted(result):
        if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
        else:merged.append((a,b))
    return merged


def audit(plan, people, credits, reserve=(), absent=None, now=-6480, new_keys=()):
    errors=[];by=defaultdict(list);counts=Counter();seen=set();new_keys=set(new_keys)
    def fail(code,i,key=''):
        errors.append(dict(code=code,employee=i,key=key))
    for row in list(plan)+list(reserve):
        i=row['employee_id'];key=row['key'];p=people[i];a=p['attributes']
        s,t=stamp(row['start']),stamp(row['end']);br=[(stamp(x),stamp(y)) for x,y in row['breaks']]
        if key in seen:fail('duplicate',i,key)
        seen.add(key)
        if not 0<=s<t<=10080:fail('horizon',i,key)
        previous=s;work=[]
        for x,y in br:
            if not previous<x<y<t or y-x<15:fail('break_order_duration',i,key)
            work.append((previous,x));previous=y
        work.append((previous,t));net=sum(y-x for x,y in work)
        if any(v%15 for v in [s,t]+[v for pair in br for v in pair]):fail('grid',i,key)
        if not POLICY['minimum_duty']<=net<=POLICY['daily']:fail('duty_minutes',i,key)
        if net>POLICY['break_threshold'] and sum(y-x for x,y in br)<POLICY['break_minutes']:fail('missing_break',i,key)
        if any(y-x>POLICY['continuous'] for x,y in work):fail('continuous_work',i,key)
        if abs(net/60-row['net_hours'])>1e-8:fail('export_net',i,key)
        if a['status']!='Aktiv' or a['geburtsdatum'][:10]>'2008-11-16':fail('inactive_or_youth',i,key)
        if row['branch_id']!=a['stammfiliale_id']:fail('mobility',i,key)
        if not any(q['qualifikation_code']==row['role'] and q['status']=='Aktiv' and float(q['niveau'])>=2
                   for q in p['details'].get('Qualifikationen',[])):fail('qualification',i,key)
        if row['start'][:10]<a['vertrag_seit'][:10] or (a.get('vertrag_befristet_bis') and
            datetime.fromisoformat(row['end'])>datetime.fromisoformat(a['vertrag_befristet_bis'][:10])+timedelta(days=1)):fail('contract_validity',i,key)
        ww=windows(p,'Verfügbarkeit','verfuegbar_ab','verfuegbar_bis')
        if not any(x<=s and t<=y for x,y in ww):fail('availability',i,key)
        for z in p['details'].get('Abwesenheiten',[]):
            x=stamp(z['von'][:10]);y=stamp(z['bis'][:10])+1440
            if z['status']=='Genehmigt' and s<y and x<t:fail('approved_absence',i,key)
        days=set(range(s//1440,(t-1)//1440+1))
        if a['wochenendverfuegbar_grundsaetzlich']!='Ja' and any(d%7>=5 for d in days):fail('weekend',i,key)
        school={z['wochentag'] for z in p['details'].get('Schulzeiten',[])}
        if any(DAYS[d%7] in school for d in days):fail('school',i,key)
        opening,closing=OPEN[row['branch_id']]
        for m in range(s,t,15):
            minute=m%1440
            if a['bereitschaft_nachtschicht']!='Ja' and (minute<360 or minute>=1380):fail('night',i,key);break
            if opening!=closing and not (opening<=minute<closing if opening<closing else minute>=opening or minute<closing):fail('closed',i,key);break
        if a['arbeit_auf_abruf']=='Ja':
            calls=p['details'].get('Abrufvereinbarungen',[])
            if len(calls)!=1:fail('missing_call_contract',i,key)
            else:
                c=calls[0];notice_now=now if key in new_keys else -6480
                if s-notice_now<int(c['gesetzliche_ankundigungsfrist_tage'])*1440:fail('call_notice',i,key)
                if row['start'][:10]<c['gueltig_ab'][:10]:fail('call_validity',i,key)
                if net<float(c['vereinbarte_mindest_einsatzdauer_stunden'])*60:fail('call_duration',i,key)
                if not any(x<=s and t<=y for x,y in windows(p,'Abruf-Referenzfenster','referenzzeit_von','referenzzeit_bis')):fail('call_window',i,key)
        if key in new_keys and s<now:fail('past_new_assignment',i,key)
        if key in new_keys and any(s<y and x<t for x,y in (absent or {}).get(i,[])):fail('new_assignment_illness',i,key)
        by[i].append((s,t,net,work,key))
        if row not in reserve:
            for x,y in work:
                for m in range(x,y,15):
                    if any(x<=m<y for x,y in (absent or {}).get(i,[])):continue
                    counts[row['branch_id'],m//15,'staff']+=1
                    counts[row['branch_id'],m//15,row['role']]+=1
    contract_shortfalls=[];slack={}
    for i,p in people.items():
        a=p['attributes'];ds=sorted(by[i]);daily=Counter();days=set()
        used=sum(d[2] for d in ds)+credits[i]
        ceiling=min(POLICY['weekly'],round(float(a['flex_obergrenze_stunden'])*60))
        if a['arbeit_auf_abruf']=='Ja':
            calls=p['details'].get('Abrufvereinbarungen',[])
            ceiling=min(ceiling,round(float(calls[0]['max_abrufstunden_woche'])*60)) if len(calls)==1 else 0
        if used>ceiling:fail('weekly_cap_with_leave_reserve',i)
        slack[i]=max(0,ceiling-used)/60
        target=round(float(a['flex_untergrenze_stunden'])*60)
        if used<target:contract_shortfalls.append(dict(employee=i,hours=(target-used)/60))
        for left,right in zip(ds,ds[1:]):
            if right[0]-left[1]<POLICY['rest']:fail('rest_or_overlap',i)
            if right[0]-left[0]<p.get('_start_gap',0):fail('start_gap',i)
        for s,t,net,work,key in ds:
            days.update(range(s//1440,(t-1)//1440+1))
            for x,y in work:
                for m in range(x,y,15):daily[m//1440]+=15
        if len(days)>POLICY['max_days']:fail('workdays',i)
        if any(v>POLICY['daily'] for v in daily.values()):fail('calendar_daily',i)
        if 6 in days:
            busy=[(s,t) for s,t,_,_,_ in ds]
            busy += [(stamp(z['von'][:10]),stamp(z['bis'][:10])+1440)
                     for z in p['details'].get('Abwesenheiten',[]) if z['status']=='Genehmigt']
            valid=False
            for day in range(6):
                for start in range(max(0,day*1440-660),day*1440+1,15):
                    end=start+POLICY['replacement']
                    if end<=10080 and all(not(start<y and x<end) for x,y in busy):valid=True
            if not valid:fail('weekday_replacement_rest',i)
    return dict(violations=errors,violation_count=len(errors),
                legally_released=False,release_blockers=BLOCKERS,
                contract_shortfalls=contract_shortfalls,
                unused_cap_hours=sum(slack.values()),unused_cap_by_employee=slack),counts


def verify_metrics(rows, counts, reported):
    for branch in ['F01','F02','F03','F04','All']:
        rr=[(b,q,n) for b,q,n in rows if branch=='All' or b==branch]
        need=sum(n for b,q,n in rr)/4
        gap=sum(max(0,n-counts[b,q,'staff']) for b,q,n in rr)/4
        assert abs(reported[branch]['required_hours']-need)<1e-8
        assert abs(reported[branch]['uncovered_hours']-gap)<1e-8
        for role,field in [('KASSE','cash_gap_hours'),('KUECHE','kitchen_gap_hours')]:
            assert abs(reported[branch][field]-sum(max(0,1-counts[b,q,role]) for b,q,n in rr)/4)<1e-8
