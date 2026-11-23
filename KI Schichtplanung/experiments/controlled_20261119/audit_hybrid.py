"""Independent geometry and quarter-hour preservation check of exported plans."""
from collections import Counter
from audit import audit
from audit_roles import check


def geometry(result):
    return Counter((r['employee_id'],r['branch_id'],r['start'],r['end'],
                    tuple(tuple(v) for v in r['breaks']),r['net_hours']) for r in result['plan'])


def check_pair(before,after,people,credits,rows):
    check(before,people,credits,rows);check(after,people,credits,rows)
    assert geometry(before)==geometry(after),'A person/duty/time/break/hour changed'
    assert before['remaining_reserve']==after['remaining_reserve'],'Reserve changed'
    assert before.get('absent',{})==after.get('absent',{})
    _,bc=audit(before['plan'],people,credits,before['remaining_reserve'])
    _,ac=audit(after['plan'],people,credits,after['remaining_reserve'])
    for b,q,n in rows:
        assert bc[b,q,'staff']==ac[b,q,'staff'],'Quantity coverage changed'
        for role in ['KASSE','KUECHE']:
            assert min(1,ac[b,q,role])>=min(1,bc[b,q,role]),f'New {role} gap at {b}/{q}'
    for branch in before['metrics']:
        for field in ['required_hours','covered_hours','uncovered_hours','net_hours','minimum_gap_hours','wage_cost_eur','employees','duties']:
            assert abs(before['metrics'][branch][field]-after['metrics'][branch][field])<1e-6,(branch,field)
    after['hybrid_audit']=dict(exact_geometry_preserved=True,exact_staff_counts_preserved=True,
        no_new_cash_or_kitchen_gap=True,reserve_preserved=True,nominal_cost_preserved=True,
        personnel_violations=0,legally_released=False)
    return after
