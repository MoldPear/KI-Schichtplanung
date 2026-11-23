"""Read-only pytest observer used by diagnose_solver.py, not a retry plugin."""
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import sys

import pytest
import threadpoolctl

OUT=Path(os.environ['RESTAURANT_DIAG_OUTPUT'])


def write(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=True,indent=2),encoding='utf-8')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()


def pytest_configure(config):
    write('pytest_environment.json',dict(python=sys.version,platform=platform.platform(),
        args=list(config.invocation_params.args),plugins=sorted(n for n,p in config.pluginmanager.list_name_plugin() if p),
        xdist_workers=getattr(config.option,'numprocesses',None),
        hash_seed=os.environ.get('PYTHONHASHSEED'),native_threads=threadpoolctl.threadpool_info()))


def pytest_collection_modifyitems(config,items):
    if os.environ.get('RESTAURANT_DIAG_REVERSE')=='1':
        items.reverse()
    write('collection.json',[i.nodeid for i in items])


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item,call):
    outcome=yield
    report=outcome.get_result()
    with (OUT/'test_events.jsonl').open('a',encoding='utf-8') as stream:
        stream.write(json.dumps(dict(nodeid=item.nodeid,phase=report.when,outcome=report.outcome,
            duration=report.duration,utc=datetime.now(timezone.utc).isoformat()))+'\n')
    reference=item.funcargs.get('reference')
    if report.when!='call' or not reference or (OUT/'reference.json').exists():
        return
    problem,result,changes,checked=reference
    branch_inputs={}
    for branch in sorted(problem['schedule']):
        assignments=[a.key for a in problem['assignments'] if a.shift.branch==branch]
        slots=[(s.start.isoformat(),s.end.isoformat(),s.demand,s.minimum,s.roles)
               for s in problem['slots'] if s.branch==branch]
        branch_inputs[branch]=dict(candidates=len(assignments),slots=len(slots),
            ordered_candidates_sha256=digest(assignments),slots_sha256=digest(slots))
    write('reference.json',dict(status=result['status'],complete=result['complete'],
        legally_released=result['legally_released'],metrics=result['metrics'],
        branch_solver_statistics=result['branch_solver_statistics'],branch_inputs=branch_inputs,
        data_fingerprint=problem['data_fingerprint'],policy_sha256=digest(problem['policy']),
        policy_seed=problem['policy']['seed'],policy_solver_seconds=problem['policy']['solver_seconds'],
        scenario_changes=Counter(c['kind'] for c in changes),audit_errors=checked['errors'],
        audit_complete=checked['complete'],
        assignments_sha256=digest(sorted(a.key for a in result['assignments']))))


def pytest_sessionfinish(session,exitstatus):
    write('pytest_finish.json',dict(exitstatus=int(exitstatus),collected=session.testscollected,
        failed=session.testsfailed,native_threads=threadpoolctl.threadpool_info()))
