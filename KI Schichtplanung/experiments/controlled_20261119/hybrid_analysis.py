"""Describe remaining exported gaps and conditional personnel proposals."""
from collections import defaultdict
import engine as en
import role_strategy as rs


def gap_blocks(result,rows):
    duties=[rs.from_row(r) for r in result['plan']];cov=en.coverage(rows,duties)
    out=[]
    for kind in ['KASSE','KUECHE','minimum','quantity']:
        last=None
        for r in cov:
            gap=max(0,1-r[kind]) if kind in ['KASSE','KUECHE'] else r['minimum_gap' if kind=='minimum' else 'shortage']
            if not gap:last=None;continue
            t=r['slot']*15;day=t//1440
            if last and last['branch']==r['branch'] and last['day']==day and last['end_minute']==t:
                last['end_minute']+=15;last['gap_hours']+=gap/4;last['peak_missing']=max(last['peak_missing'],gap)
            else:
                last=dict(kind=kind,branch=r['branch'],day=day,start_minute=t,end_minute=t+15,gap_hours=gap/4,peak_missing=gap)
                out.append(last)
    for r in out:
        r['start']=en.local(r['start_minute']).isoformat();r['end']=en.local(r['end_minute']).isoformat()
    return out


def recommendations(hybrids,rows_by_k,people):
    proposals=[]
    for i,role in [('M0025','KUECHE'),('M0153','KASSE'),('M0080','KASSE')]:
        q=next((r for r in people[i]['details']['Qualifikationen'] if r['qualifikation_code']==role),None)
        assert q is None or float(q['niveau'])<2
        opportunities={}
        for k,result in hybrids.items():
            cov={(r['branch'],r['slot']):r for r in en.coverage(rows_by_k[k],[rs.from_row(r) for r in result['plan']])}
            gains=[]
            for row in result['plan']:
                if row['employee_id']!=i:continue
                d=rs.from_row(row);gain=harm=0
                for slot in d.slots:
                    r=cov[d.branch,slot];gain+=int(r[role]==0)/4
                    if d.role in ['KASSE','KUECHE']:harm+=int(r[d.role]==1)/4
                if gain and not harm:gains.append(dict(start=row['start'],end=row['end'],old_role=d.role,potential_role_hours=gain))
            opportunities[str(k)]=gains
        proposals.append(dict(employee_id=i,field=f'Qualifikationen.{role}.niveau',current=q['niveau'] if q else None,
            proposed=2,condition='Only after training and proof of independent competence; protect other operational roles too',
            evidence=opportunities,limitation='Single-duty arithmetic opportunity, not a newly solved staffing/training scenario'))
    for i,field,old,new,why in [
        ('M0099','Verfügbarkeit.So.verfuegbar_ab','10:00','07:00','Qualified kitchen alternative to held Sunday reserve M0108; preserve later coverage and rest'),
        ('M0066','Verfügbarkeit.So.verfuegbar_bis','23:00','24:00','Qualified night-willing kitchen staff for F02 Sunday 23-24; test redistribution within existing weekly cap'),
        ('M0012','Reserve.Do.verfuegbar_bis','10:00','12:00','Test only if M0001 still leaves Thursday 10-12 uncovered; reserve rises by 2h unless separately redesigned')]:
        proposals.append(dict(employee_id=i,field=field,current=old,proposed=new,condition='Voluntary availability/reserve confirmation required',
            evidence=why,limitation='Not implemented; complete weekly and all three illness scenarios must be revalidated'))
    return proposals
