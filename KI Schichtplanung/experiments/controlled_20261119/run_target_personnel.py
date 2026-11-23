"""Conditional voluntary-consent sensitivity after the unchanged-consent series.

Only adult, non-call synthetic willingness changes are permitted here. Legal
rules, birth dates, leave, school and employee IDs are never changed. A new
willingness is an explicit unconfirmed assumption, not a statutory exemption.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime,timezone
from time import perf_counter
import argparse,hashlib,json,math,sys,traceback,unittest
import scenario as sc
import engine as en
import personnel_scenarios as ps
import role_strategy as rs
import run_personnel as rp
from compare_roles import read
from run import csv_write,digest

NIGHT=['M0027','M0024','M0081','M0078','M0063','M0068','M0059','M0061','M0141','M0145']
WEEKEND=['M0001','M0015','M0096','M0097','M0152']


def consent(people,changes):
    p=ps.clean(people)
    for field,ids in [('bereitschaft_nachtschicht',NIGHT),('wochenendverfuegbar_grundsaetzlich',WEEKEND)]:
        for i in ids:
            a=p[i]['attributes'];assert a[field]=='Nein' and a['geburtsdatum'][:10]<='2008-11-16' and a['arbeit_auf_abruf']=='Nein'
            a[field]='Ja'
            changes.append(dict(employee_id=i,sheet='Mitarbeitende',action='attribute',field=field,old='Nein',new='Ja',
                reason='Explicit hypothetical voluntary adult consent, unconfirmed; no legal protection changed'))
    return p


def validate_consents(original,people,changes):
    reference=ps.clean(original)
    allowed={(i,'bereitschaft_nachtschicht') for i in NIGHT}|{(i,'wochenendverfuegbar_grundsaetzlich') for i in WEEKEND}
    for i,p in people.items():
        for k,v in p['attributes'].items():
            old=original[i]['attributes'][k]
            if old==v or k=='flex_obergrenze_stunden':continue
            assert (i,k) in allowed and old=='Nein' and v=='Ja',(i,k)
            assert p['attributes']['geburtsdatum'][:10]<='2008-11-16' and p['attributes']['arbeit_auf_abruf']=='Nein'
            assert any(c['employee_id']==i and c.get('field')==k and c['old']==old and c['new']==v for c in changes)
            reference[i]['attributes'][k]=v
    # The original invariant checker verifies every remaining attribute/category.
    return reference


def offers(people,changes,plan,rows):
    p=ps.clean(people);cov=en.coverage(rows,plan);gap={(r['branch'],r['slot']):float(r['shortage']) for r in cov}
    en.prepare_people(p);credits=read(ps.SOURCE/'leave_credits.json');gg=ps.guards(p,True)
    for i in NIGHT:
        x=p[i];branch=x['attributes']['stammfiliale_id'];family={'F01':(1290,1800),'F02':(1050,1560),'F04':(990,1500)}[branch]
        chosen=[]
        for _ in range(2):
            options=[]
            for day in range(7):
                if day in chosen or (day>=5 and x['attributes']['wochenendverfuegbar_grundsaetzlich']!='Ja'):continue
                s=day*1440+family[0];t=min(10080,day*1440+family[1]);br=((s+180,s+210),) if t-s>360 else ()
                role=next((q for q in ['KASSE','KUECHE'] if q in en.qualified(x)),None) or en.qualified(x)[0]
                d=en.Duty(i,branch,role,s,t,br);temp=dict(x,_windows=[(-1440,11520)])
                if not en.static_ok(d,temp) or not en.compatible_person([d]+[g for g in gg+en.anchors() if g.employee==i],x,credits[i]):continue
                score=sum(min(1,gap.get((branch,q),0))*(2 if q%96>=92 or q%96<24 else 1) for q in d.slots)/4
                options.append((score,day,d))
            if not options:break
            score,day,d=max(options,key=lambda z:(z[0],-z[1]))
            if score<=0:break
            ps.window(p,i,day,family[0],d.end-day*1440,changes,'Targeted new voluntary night-consent offer, <=8.5h gross; normal daily/rest limits unchanged')
            chosen.append(day)
            for q in d.slots:gap[branch,q]=max(0,gap.get((branch,q),0)-.75)
    for i in WEEKEND:
        x=p[i];branch=x['attributes']['stammfiliale_id']
        options=[]
        for day in [5,6]:
            for start,end in [(420,930),(870,1380)]:
                s=day*1440+start;t=day*1440+end;d=en.Duty(i,branch,en.qualified(x)[0],s,t,((s+180,s+210),))
                temp=dict(x,_windows=[(-1440,11520)])
                if not en.static_ok(d,temp) or not en.compatible_person([d]+[g for g in gg+en.anchors() if g.employee==i],x,credits[i]):continue
                options.append((sum(min(1,gap.get((branch,q),0)) for q in d.slots)/4,day,start,end,d))
        if options:
            score,day,start,end,d=max(options,key=lambda z:(z[0],-z[1]))
            if score>0:
                ps.window(p,i,day,start,end,changes,'Targeted new voluntary weekend-consent offer; one additional weekend shift family')
                for q in d.slots:gap[branch,q]=max(0,gap.get((branch,q),0)-.75)
    return ps.clean(p)


def caps(people,changes,result,repairs,credits,gg,maximum=24):
    p=ps.clean(people);plan=[rs.from_row(r) for r in result['plan']];rows=result['_rows'];en.prepare_people(p)
    gap={(x['branch'],x['slot']):x['shortage'] for x in en.coverage(rows,plan)};suggestions=[]
    for i,x in p.items():
        a=x['attributes'];old=float(a['flex_obergrenze_stunden']);used=sum(d.net for d in plan+gg if d.employee==i)+credits[i]
        if old<16 or old>=44 or a['arbeit_auf_abruf']=='Ja' or a['geburtsdatum'][:10]>'2008-11-16' or used<sc.cap(x)-90:continue
        opportunity=sum(gap.get((a['stammfiliale_id'],q),0)>0 for q in {q for s,t in x['_windows'] for q in range(max(0,s)//15,min(10080,t)//15)} )/4
        if opportunity>=6:suggestions.append((opportunity,i,min(44,old+4),old,used/60))
    # A measured sickness-only ceiling can also be the binding constraint.
    for opportunity,i,value,old,used in sorted(suggestions,key=lambda t:(-t[0],t[1]))[:maximum]:
        p[i]['attributes']['flex_obergrenze_stunden']=value
        changes.append(dict(employee_id=i,sheet='Mitarbeitende',action='attribute',field='flex_obergrenze_stunden',old=old,new=value,
            reason='Measured near-saturation plus >=6h unmet-window opportunity; temporary voluntary ceiling, at most 44h; no statutory limit changed',used_in_preceding_plan_hours=used,gap_window_potential_hours=opportunity))
    return ps.clean(p)


def trim_caps(people,changes,tested,credits,gg):
    p=ps.clean(people);out=deepcopy(changes);adjust=[]
    for c in out:
        if c['action']!='attribute' or c.get('field')!='flex_obergrenze_stunden':continue
        i=c['employee_id'];max_minutes=0
        for r in tested:
            ds={d.key:d for d in [rs.from_row(x) for x in r['plan']]+gg}
            max_minutes=max(max_minutes,sum(d.net for d in ds.values() if d.employee==i)+credits[i])
        value=max(float(c['old']),math.ceil(max_minutes/30)/2)
        # Multiple increments for the same employee form a chain; retain earlier
        # entries and trim only the final increment, never invent reverse deltas.
        if any(v is not c and v.get('field')==c['field'] and v['employee_id']==i and v['old']==c['new'] for v in out):continue
        value=min(float(c['new']),value)
        if value<c['new']:
            adjust.append(dict(employee_id=i,old=c['new'],new=value,reason='Ceiling reduced to maximum nominal tested work + remaining held reserve + leave credit, rounded up to 0.5h'))
            p[i]['attributes'][c['field']]=value;c['new']=value
    return p,out,adjust


def compact_attributes(changes):
    out=[];index={}
    for c in changes:
        if c['action']!='attribute':out.append(deepcopy(c));continue
        key=(c['employee_id'],c['field'])
        if key in index:
            out[index[key]]['new']=c['new']
            out[index[key]]['reason']+='; '+c['reason']
        else:index[key]=len(out);out.append(deepcopy(c))
    return [c for c in out if c['action']!='attribute' or c['old']!=c['new']]


def measured_reserve(people,changes,result,repairs,rows,credits,gg):
    """Hold a real additional adult reserve for measured M0001 residuals."""
    repaired=repairs['cp_hybrid_M0001_bounded']
    if repaired['independent_repair']['additional_staff_gap_hours']==0:return people,gg,None
    before={(x['branch'],x['slot']):x for x in en.coverage(rows,[rs.from_row(r) for r in result['plan']])}
    gaps=[x['slot'] for x in en.coverage(rows,[rs.from_row(r) for r in repaired['plan']],repaired['absent']) if x['branch']=='F01' and x['shortage']>before[x['branch'],x['slot']]['shortage']]
    if not gaps or any(q//96!=2 for q in gaps):return people,gg,None
    p=ps.clean(people);i='M0033';s=max(3600,(min(gaps)*15)//30*30);t=max(s+180,(max(gaps)+1)*15)
    if t-s>510:return people,gg,None
    br=((s+180,s+210),) if t-s>360 else ()
    role=next(q for q in en.qualified(p[i]) if q in ['SERVICE','GETRAENKE','KASSE','KUECHE'])
    duty=en.Duty(i,'F01',role,s,t,br)
    ps.window(p,i,2,s-2880,t-2880,changes,'Explicit additional held reserve for independently measured M0001 Wednesday gap; reserve not counted as base coverage')
    newguards=gg+[duty];tested=[result]+list(repairs.values());needed=0
    for r in tested:
        duties={d.key:d for d in [rs.from_row(x) for x in r['plan']]+newguards}
        needed=max(needed,sum(d.net for d in duties.values() if d.employee==i)+credits[i])
    old=float(p[i]['attributes']['flex_obergrenze_stunden']);value=max(old,math.ceil(needed/30)/2)
    assert value<=44
    if value>old:
        p[i]['attributes']['flex_obergrenze_stunden']=value
        changes.append(dict(employee_id=i,sheet='Mitarbeitende',action='attribute',field='flex_obergrenze_stunden',old=old,new=value,
            reason='Exact nominal budget required to hold measured additional Wednesday reserve alongside all previously tested work'))
    en.prepare_people(p)
    if not all(ps.plan_ok([rs.from_row(x) for x in r['plan']],p,credits,newguards) for r in tested):
        raise AssertionError('Measured reserve conflicts with tested regular work; do not silently weaken reserve constraints')
    return ps.clean(p),newguards,duty.row()


def main():
    ap=argparse.ArgumentParser();ap.add_argument('source');ap.add_argument('--seconds',type=float,default=60);ap.add_argument('--role-seconds',type=float,default=5);ap.add_argument('--repair-seconds',type=float,default=15)
    args=ap.parse_args();source=sc.HERE/args.source;assert read(source/'verification.json')['all_passed'] and not read(source/'integrity.json')['changed']
    folder=sc.HERE/'target_personnel_runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');folder.mkdir(parents=True)
    print(json.dumps(dict(event='start',folder=str(folder))),flush=True)
    protected=sc.protected();catalog={p.relative_to(sc.HERE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.is_relative_to(folder)}
    sc.write_json(folder/'protected_before.json',protected);sc.write_json(folder/'preexisting_experiment_hashes.json',catalog)
    started=perf_counter();variants={};results={};removed=[]
    try:
        import test_target_personnel
        with (folder/'tests.txt').open('x',encoding='utf8') as f:
            tests=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_target_personnel))
        assert tests.wasSuccessful()
        base=read(ps.SOURCE/'personnel.json');credits=read(ps.SOURCE/'leave_credits.json');original,forecast=sc.load();rows=en.demand_rows(forecast,6)
        p=read(source/'S5_pruned/personnel.json');c=read(source/'S5_pruned/changes_from_experiment_baseline.json');before=read(source/'S5_pruned/cp_hybrid.json')
        sc.write_json(folder/'manifest.json',dict(source=str(source),arguments=vars(args),night_consent_candidates=NIGHT,weekend_consent_candidates=WEEKEND,
            code_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')},
            rules_unchanged=True,night_and_weekend_consent_is_synthetic_and_unconfirmed=True))
        def execute(name,person,changes,guard_override=None):
            reference=validate_consents(base,person,changes)
            snap,gg,r,rep,cap=rp.run_variant(folder,name,person,changes,True,reference,credits,forecast,args,results,guard_override=guard_override)
            variants[name]=dict(people=snap,guards=gg,result=r,repairs=rep,capacity=cap,changes=deepcopy(changes),extended=True)
            rp.excel_mapping(folder/name,snap,original)
            return variants[name]
        p=consent(p,c);p=offers(p,c,[rs.from_row(r) for r in before['plan']],rows)
        v=execute('T6_target_consents',p,c)
        p=ps.clean(v['people']);c=deepcopy(v['changes']);rr=deepcopy(v['result']);rr['_rows']=rows
        p=caps(p,c,rr,v['repairs'],credits,v['guards'])
        v=execute('T7_measured_caps',p,c)
        tested=[v['result']]+list(v['repairs'].values());p,c,removed=rp.prune(base,v['people'],v['changes'],tested,credits,v['guards'])
        p,c,adjust=trim_caps(p,c,tested,credits,v['guards'])
        p,newguards,reserve=measured_reserve(p,c,v['result'],v['repairs'],rows,credits,v['guards'])
        c=compact_attributes(c)
        sc.write_json(folder/'removed_optional_changes.json',removed);sc.write_json(folder/'trimmed_cap_increments.json',adjust)
        sc.write_json(folder/'measured_additional_reserve.json',reserve)
        en.prepare_people(p)
        assert all(ps.plan_ok([rs.from_row(x) for x in r['plan']],p,credits,newguards) for r in tested)
        v=execute('T8_reduced_confirmed',p,c,guard_override=newguards)
        person=ps.clean(v['people']);en.prepare_people(person);cc=en.candidates(person,v['guards'],en.anchors(),credits)
        local={};rp.repair_all(folder/'T8_reduced_confirmed','greedy_hybrid',results['T8_reduced_confirmed_greedy_hybrid'],person,credits,v['guards'],cc,rows,args.repair_seconds,local)
        for key,r in local.items():results['T8_reduced_confirmed_'+key]=r
        for key,r in local.items():
            rr=read(folder/'T8_reduced_confirmed'/(key+'.json'));floor=results['T8_reduced_confirmed_greedy_hybrid'] if key.endswith('_additions') else local[key.rsplit('_',1)[0]+'_additions']
            rp.check(rr,v['people'],credits,rows,base=results['T8_reduced_confirmed_greedy_hybrid'],floor=floor);assert rr['independent_repair']==r['independent_repair']
        csv_write(folder/'summary.csv',[dict(name=n,branch=b,**m,status=r['search']['status'],seconds=r['search']['seconds']) for n,r in results.items() for b,m in r['metrics'].items()])
        text=rp.report(folder,variants,results,removed)
        text+='\nZusatz: Anders als die erste Serie wurden hier genau protokollierte freiwillige Nacht-/Wochenendzusagen Erwachsener synthetisch angenommen; keine Schutzregeländerung. Obergrenzen maximal 44h, weiterhin tägliche 8h und wöchentliche 48h im Modell.\n'
        with (folder/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf8') as f:f.write(text)
        sc.write_json(folder/'verification.json',dict(plans=len(results),scenarios=len(variants),tests=tests.testsRun,previous_tests=read(source/'verification.json')['tests'],all_passed=True,independent_audits=True,legally_released=False,global_weekly_optimality_proven=False))
        print(text,flush=True)
    except Exception:sc.write_json(folder/'failure.json',dict(traceback=traceback.format_exc()));raise
    finally:
        after=sc.protected();changed=[k for k in set(protected)|set(after) if protected.get(k)!=after.get(k)]
        altered=[n for n,h in catalog.items() if not (sc.HERE/n).is_file() or hashlib.sha256((sc.HERE/n).read_bytes()).hexdigest()!=h]
        sc.write_json(folder/'integrity.json',dict(protected_files=len(protected),changed=changed,preexisting_experiment_files_changed=altered,seconds=perf_counter()-started,no_git_commands=True));assert not changed and not altered


if __name__=='__main__':sys.stdout.reconfigure(encoding='utf8');main()
