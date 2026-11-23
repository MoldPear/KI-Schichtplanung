"""Finish stronger independent verification after completed comparison exports.

No planning experiments are rerun and no existing plans/reports are overwritten.
The post-run checksum variable-shadowing exception is explicitly retained here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import unittest
import scenario as sc
import engine as en
from audit_roles import check
from compare_roles import read,SOURCE


def main():
    ap=argparse.ArgumentParser();ap.add_argument('folder',type=Path);args=ap.parse_args();folder=args.folder.resolve()
    assert folder.is_relative_to((sc.HERE/'role_runs').resolve())
    manifest=read(folder/'manifest.json');people=read(folder/'personnel.json');credits=read(folder/'leave_credits.json')
    _,forecast=sc.load();results={}
    for f in folder.glob('*.json'):
        r=read(f)
        if isinstance(r,dict) and 'plan' in r:results[r['name']]=r
    assert len(results)==44
    for name,r in results.items():
        k=6 if name in ['diagnostic_seven','historical_roles_cp'] else int(name.split('_k')[1][0])
        base=floor=None
        if any(x in name for x in ['_M0001_','_M0136_','_multiple_']):
            parent='_'.join(name.split('_')[:2]);base=results[parent]
            floor=base if name.endswith('_additions') else results[name.rsplit('_',1)[0]+'_additions']
        prior=r.get('independent_repair');check(r,people,credits,en.demand_rows(forecast,k),base=base,floor=floor)
        assert prior==r.get('independent_repair')
    import test_roles
    with (folder/'tests_after_review.txt').open('x',encoding='utf-8') as f:
        tests=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_roles))
    assert tests.wasSuccessful()
    before=read(folder/'protected_before.json');after=sc.protected()
    changed=[k for k in set(before)|set(after) if before.get(k)!=after.get(k)]
    assert not changed
    engine_hash=hashlib.sha256((sc.HERE/'engine.py').read_bytes()).hexdigest()
    assert engine_hash==manifest['legacy_engine_sha256']
    personnel_hash=hashlib.sha256((folder/'personnel.json').read_bytes()).hexdigest()
    assert personnel_hash==manifest['personnel_sha256']==hashlib.sha256((SOURCE/'targeted_caps_personnel.json').read_bytes()).hexdigest()
    index_hash=hashlib.sha256((sc.ROOT.parent/'.git/index').read_bytes()).hexdigest()
    reference=read(SOURCE/'manifest.json')['git_index_hash'];assert index_hash==reference
    evidence=dict(plans=44,tests=tests.testsRun,all_passed=True,personnel_unchanged=True,
        protected_files=len(before),changed=changed,legacy_engine_unchanged=True,
        git_index_matches_historical_reference=True,git_index_reference=str(SOURCE/'manifest.json'),
        stronger_started_duty_check='All original duties beginning at or before illness report are unchanged',
        completion_note='All 44 exports/report were completed; original final checksum block failed due to local variable shadowing. This continuation independently repeats final checks; no planning runs repeated.',
        post_review_sources={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')})
    sc.write_json(folder/'final_verification.json',evidence)
    print(json.dumps(evidence,ensure_ascii=False,indent=2))
    print((folder/'ABSCHLUSSBERICHT.txt').read_text(encoding='utf-8'))


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');main()
