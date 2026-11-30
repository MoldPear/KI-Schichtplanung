"""Regression tests for deferred and revision-bound illness candidate loading."""
from copy import deepcopy


def test_repair_candidate_space_is_deferred_until_a_repair_is_requested(monkeypatch):
    from restaurant_planning.ui import reference_planning
    from restaurant_planning.ui.replanning import repair_problem_with_candidates

    _,problem,result,_=reference_planning.load_reference('original173',build_candidates=False)
    assert not problem['candidate_space_complete']
    assert len(problem['assignments'])==len(result['assignments'])
    checked=deepcopy(problem)
    checked['assignments']=['audited candidate marker']
    monkeypatch.setattr(reference_planning,'load_reference_candidates',lambda scenario:(None,checked,None,None))

    prepared=repair_problem_with_candidates(problem,result,'original173')
    assert prepared['assignments']==['audited candidate marker']
    assert len(problem['assignments'])==len(result['assignments'])


def test_reference_candidate_cache_invalidates_on_plan_or_input_revision(monkeypatch):
    from restaurant_planning.ui import reference_planning as module
    module._cached_verified_reference.clear()
    calls=[]
    monkeypatch.setattr(module,'load_reference',lambda scenario_id,**kwargs:
                        (calls.append((scenario_id,kwargs)) or {'verified':len(calls)}))
    try:
        first=module._cached_verified_reference('original173',True,'plan-a','manifest-a','inputs-a','scenario-a')
        again=module._cached_verified_reference('original173',True,'plan-a','manifest-a','inputs-a','scenario-a')
        changed_plan=module._cached_verified_reference('original173',True,'plan-b','manifest-a','inputs-a','scenario-a')
        changed_manifest=module._cached_verified_reference('original173',True,'plan-a','manifest-b','inputs-a','scenario-a')
        changed_inputs=module._cached_verified_reference('original173',True,'plan-a','manifest-a','inputs-b','scenario-a')
        changed_scenario=module._cached_verified_reference('original173',True,'plan-a','manifest-a','inputs-a','scenario-b')
        assert first==again and len(calls)==5
        assert changed_plan!=first and changed_manifest!=first and changed_inputs!=first and changed_scenario!=first
        assert all(kwargs=={'build_candidates':True} for _,kwargs in calls)
    finally:
        module._cached_verified_reference.clear()


def test_demo_candidate_cache_invalidates_on_archive_or_input_revision(monkeypatch):
    from restaurant_planning.ui import saved_demo as module
    module._cached_verified_saved_demo.clear()
    calls=[]
    monkeypatch.setattr(module,'load_saved_demo',lambda **kwargs:
                        (calls.append(kwargs) or {'verified':len(calls)}))
    try:
        first=module._cached_verified_saved_demo('demo.pkl','archive-a','manifest-a','inputs-a','scenario-a',True)
        again=module._cached_verified_saved_demo('demo.pkl','archive-a','manifest-a','inputs-a','scenario-a',True)
        changed_archive=module._cached_verified_saved_demo('demo.pkl','archive-b','manifest-a','inputs-a','scenario-a',True)
        changed_manifest=module._cached_verified_saved_demo('demo.pkl','archive-a','manifest-b','inputs-a','scenario-a',True)
        changed_inputs=module._cached_verified_saved_demo('demo.pkl','archive-a','manifest-a','inputs-b','scenario-a',True)
        changed_scenario=module._cached_verified_saved_demo('demo.pkl','archive-a','manifest-a','inputs-a','scenario-b',True)
        assert first==again and len(calls)==5
        assert changed_archive!=first and changed_manifest!=first and changed_inputs!=first and changed_scenario!=first
        assert all(kwargs=={'build_candidates':True} for kwargs in calls)
    finally:
        module._cached_verified_saved_demo.clear()


def test_loaded_illness_version_key_tracks_archived_plan_bytes(tmp_path,monkeypatch):
    from restaurant_planning.ui import replanning
    from restaurant_planning.ui import saved_demo

    refs=tmp_path/'data'/'demo'/'reference_plans'
    refs.mkdir(parents=True)
    plan=refs/'original173.json.gz'
    manifest=refs/'manifest.json'
    plan.write_bytes(b'plan one'); manifest.write_bytes(b'manifest one')
    monkeypatch.setattr(replanning,'ROOT',tmp_path)
    reference={'reference_plan_used':True}
    before=replanning.archived_plan_revision(reference,'original173')
    plan.write_bytes(b'plan two')
    after_plan=replanning.archived_plan_revision(reference,'original173')
    manifest.write_bytes(b'manifest two')
    after_manifest=replanning.archived_plan_revision(reference,'original173')
    assert before!=after_plan and after_plan!=after_manifest

    demo=tmp_path/'demo199.pkl'; demo.write_bytes(b'demo one')
    monkeypatch.setattr(saved_demo,'SAVED_DEMO',demo)
    before=replanning.archived_plan_revision({'saved_demo_used':True},'demo199')
    demo.write_bytes(b'demo two')
    assert before!=replanning.archived_plan_revision({'saved_demo_used':True},'demo199')
