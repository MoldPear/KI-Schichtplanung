"""Re-create the dated solver input, check provenance and reject a mismatched week."""
from datetime import timedelta
import pickle
from scenario import (DB,START,BRANCHES,PRIOR,HERE,lab,read,read_assignments,
                      from_export,selected_version,datetime,ZoneInfo)
from weekly_input import prepare_week

def main():
    document=read(HERE/'week_context.json')
    assert lab.hashlib.sha256(PRIOR.read_bytes()).hexdigest()==document['previous_plan_sha256']
    prior=read_assignments(read(PRIOR))+[from_export(r) for r in selected_version(DB,START.date())['metadata']['held_reserve']]
    now=datetime(2026,11,18,12,tzinfo=ZoneInfo('Europe/Berlin'))
    try:
        prepare_week(DB,START+timedelta(days=7),BRANCHES,now,HERE/'week_context.json',prior)
    except ValueError as error:
        assert 'date does not match' in str(error)
    else:
        raise AssertionError('Accepted a context for the wrong week')
    p=prepare_week(DB,START,BRANCHES,now,HERE/'week_context.json',prior)
    actual=lab.invariants(p)
    expected=read(HERE/'fresh_inputs_manifest.json')
    # The plan export sorts reserve bookings by timestamp. Verify the complete
    # assignments, including pauses, without treating file order as a resource.
    with (HERE/'fresh_inputs.pkl').open('rb') as source:
        cached=pickle.load(source)
    assert sorted(p['context'].reserve,key=lambda a:a.key)==sorted(cached['context'].reserve,key=lambda a:a.key)
    assert actual.pop('reserve_hash')==lab.digest([a.key for a in p['context'].reserve])
    assert expected.pop('reserve_hash')==lab.digest([a.key for a in cached['context'].reserve])
    assert actual==expected, {k:(expected[k],v) for k,v in actual.items() if expected[k]!=v}
    protected=read(HERE.parent/'fresh_search_20261121/protected_before.json')
    checked=[name for name in protected if name.startswith(('data/','models/','config/'))]
    assert all(lab.hashlib.sha256((lab.ROOT/name).read_bytes()).hexdigest()==protected[name] for name in checked)
    lab.write(HERE/'adapter_check.json',dict(reconstructed_inputs_equal=True,reserve_compared_independently_of_order=True,
              wrong_week_rejected=True,week_start=str(START.date()),known_boundary_count=len(prior),
              unchanged_data_model_config_files=len(checked)))

if __name__=='__main__':
    main()
