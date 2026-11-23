"""Verify the recorded investigation against its original input hashes and JUnit."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import xml.etree.ElementTree as ET

from restaurant_planning.pipeline import ROOT


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    report=ROOT/'reports/phase4/investigation_20261116'
    target=report/'final_verification.json'
    if target.exists():
        raise FileExistsError('Existing verification must not be overwritten')
    before=read(report/'inputs_before.json')
    changed=[name for name,digest in before.items()
             if not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
    assert not changed,changed
    xml=ROOT/'data/processed/phase4_investigation_20261116_tests.xml'
    tree=ET.parse(xml); cases=tree.findall('.//testcase')
    assert len(cases)==35
    assert not tree.findall('.//failure')+tree.findall('.//error')+tree.findall('.//skipped')
    runs={
        'manual_simple':report/'manual_M0001/greedy_repair/result.json',
        'manual_standard_cp':report/'manual_M0001/cp_sat_repair/result.json',
        'alternative_simple':report/'alternative_M0136/greedy_repair/result.json',
        'alternative_standard_cp':report/'alternative_M0136/cp_sat_repair/result.json',
        'manual_longer_same_search':ROOT/'reports/phase4/search_probe_20261116/longer_same_search/cp_sat_repair/result.json',
        'manual_diagnostic_extended':ROOT/'reports/phase4/search_probe_20261116/presolve_same_model/cp_sat_repair/result.json',
        'manual_diagnostic_original_budget':ROOT/'reports/phase4/search_original_budget_verified_20261116/presolve_original_budget/cp_sat_repair/result.json',
    }
    results={name:read(path) for name,path in runs.items()}
    for r in results.values():
        assert not r['audit']['errors'] and not r['legally_released']
        m=r['metrics']
        assert m['original_uncovered_hours']==1263.5
        assert m['uncovered_staff_hours']==1263.5+m['additional_gap_hours']-m['original_gap_improvement_hours']
        assert r['policy']==results['manual_simple']['policy']
        assert r['data_fingerprint']==results['manual_simple']['data_fingerprint']
    for name in ['manual_simple','manual_standard_cp','manual_longer_same_search']:
        assert results[name]['metrics']['additional_gap_hours']==4.5
    for name in ['manual_diagnostic_extended','manual_diagnostic_original_budget']:
        assert results[name]['metrics']['additional_gap_hours']==3.5
        first=results[name]['stage_diagnostics'][0]
        assert first['status']=='OPTIMAL' and first['objective']==first['best_bound']==42
    assert all(s['status']=='OPTIMAL' for s in results['manual_diagnostic_extended']['stage_diagnostics'])
    a=results['alternative_simple']['metrics']; b=results['alternative_standard_cp']['metrics']
    assert (a['additional_gap_hours'],b['additional_gap_hours'])==(1.5,1.0)
    payload=dict(checked_at=datetime.now(timezone.utc).isoformat(),
        original_inputs_unchanged=not changed,checked_original_files=len(before),changed_original_files=changed,
        protected_file_groups=dict(Counter(name.split('/')[0] for name in before)),
        tests=dict(passed=len(cases),failed=0,errors=0,skipped=0,
                   seconds=sum(float(s.attrib['time']) for s in tree.findall('.//testsuite')),
                   junit=xml.relative_to(ROOT).as_posix(),sha256=hashlib.sha256(xml.read_bytes()).hexdigest()),
        artifact_checks_passed=True,
        compared_runs={name:dict(path=path.relative_to(ROOT).as_posix(),
                               sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                               metrics=results[name]['metrics']) for name,path in runs.items()},
        new_artifact_sha256={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [ROOT/'scripts/investigate_phase4.py', ROOT/'scripts/probe_phase4_search.py',
                      Path(__file__), ROOT/'tests/test_phase4_investigation.py',ROOT/'docs/phase4_investigation.md']},
        note='Original pre-investigation files are hash-identical. Early strict integrity checks also flagged newly created sibling reports/tests; those original logs remain preserved. No original input was changed.')
    target.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in payload.items() if k not in ('compared_runs','new_artifact_sha256')},ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
