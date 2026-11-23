"""Independent checks of serialized strategy results, reusing the prior audit.

No engine/model helpers are used to reconstruct coverage, costs or protection.
"""
from collections import Counter
from audit import audit, stamp, verify_metrics


def check(result,people,credits,rows,*,base=None,floor=None):
    plan=result['plan'];oldkeys={r['key'] for r in (base or {}).get('plan',[])}
    keys={r['key'] for r in plan};absent=result.get('absent',{})
    checked,counts=audit(plan,people,credits,result['remaining_reserve'],absent,3480,keys-oldkeys if base else ())
    assert not checked['violations'],checked['violations']
    verify_metrics(rows,counts,result['metrics'])
    for branch,m in result['metrics'].items():
        dd=[r for r in plan if branch=='All' or r['branch_id']==branch]
        total=cost=0
        for r in dd:
            start=stamp(r['start']);work=[]
            for a,b in r['breaks']:work.append((start,stamp(a)));start=stamp(b)
            work.append((start,stamp(r['end'])))
            for a,b in absent.get(r['employee_id'],[]):
                work=[piece for s,t in work for piece in [(s,min(t,a)),(max(s,b),t)] if piece[1]>piece[0]]
            assert work==[(stamp(a),stamp(b)) for a,b in r['effective_work_intervals']]
            net=sum(b-a for a,b in work)/60;total+=net
            cost+=net*float(people[r['employee_id']]['attributes']['bruttostundenlohn_eur'])
        assert abs(total-m['net_hours'])<1e-8 and abs(cost-m['wage_cost_eur'])<1e-6
        assert len({r['employee_id'] for r in dd})==m['employees']
    protection=result.get('protection',{})
    assert set(protection.get('protected_keys',[]))<=keys
    if base:
        frozen={r['key'] for r in base['plan'] if stamp(r['start'])<=3480 or
                people[r['employee_id']]['attributes']['arbeit_auf_abruf']=='Ja' or
                any(stamp(r['start'])<b and a<stamp(r['end']) for a,b in absent.get(r['employee_id'],[]))}
        assert frozen<=keys,'Begun/call/illness duty changed'
        removed=oldkeys-keys
        assert removed<=set(protection.get('movable_keys',[]))
        assert len(removed)<=protection.get('max_changed_original',0)
        oldrows={r['key']:r for r in base['plan']}
        for key in removed:
            r=oldrows[key]
            assert stamp(r['start'])>3480
            assert not any(stamp(r['start'])<b and a<stamp(r['end']) for a,b in absent.get(r['employee_id'],[]))
        for r in plan:
            if r['key'] in oldkeys:continue
            for key in removed:
                old=oldrows[key]
                if r['employee_id']!=old['employee_id']:continue
                if not (stamp(r['start'])<stamp(old['end']) and stamp(old['start'])<stamp(r['end'])):continue
                assert r['start'][:10]==old['start'][:10]
                assert abs(stamp(r['start'])-stamp(old['start']))<=120
                assert abs(stamp(r['end'])-stamp(old['end']))<=120
                assert abs(r['net_hours']-old['net_hours'])<=2
                if len(r['breaks'])==len(old['breaks']):
                    for (a,b),(c,d) in zip(r['breaks'],old['breaks']):
                        assert abs(stamp(a)-stamp(c))<=120 and abs(stamp(b)-stamp(d))<=120
        # Recompute outage results from independent counts, not solver metrics.
        _,bc=audit(base['plan'],people,credits,base['remaining_reserve'])
        staff_extra=role_extra=minimum_extra=0
        for b,q,n in rows:
            staff_extra+=max(0,max(0,n-counts[b,q,'staff'])-max(0,n-bc[b,q,'staff']))/4
            minimum_extra+=max(0,max(0,2-counts[b,q,'staff'])-max(0,2-bc[b,q,'staff']))/4
            role_extra+=sum(max(0,max(0,1-counts[b,q,r])-max(0,1-bc[b,q,r])) for r in ['KASSE','KUECHE'])/4
        result['independent_repair']=dict(additional_staff_gap_hours=staff_extra,
            additional_role_gap_hours=role_extra,additional_minimum_gap_hours=minimum_extra,
            changed_original_duties=len(removed),added_assignments=len(keys-oldkeys))
    if floor:
        _,fc=audit(floor['plan'],people,credits,floor['remaining_reserve'],absent)
        for b,q,n in rows:
            assert max(0,n-counts[b,q,'staff'])<=max(0,n-fc[b,q,'staff'])
            assert max(0,2-counts[b,q,'staff'])<=max(0,2-fc[b,q,'staff'])
            for role in ['KASSE','KUECHE']:assert max(0,1-counts[b,q,role])<=max(0,1-fc[b,q,role])
    result['independent_audit']=dict(personnel_violations=0,metrics_reconstructed=True,
        protected_assignments_preserved=True,coverage_floor_preserved=True if floor else None,
        legally_released=False,release_blockers=checked['release_blockers'])
    return result
