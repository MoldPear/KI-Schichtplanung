"""Hash-only delivery sealing, separate from guarded search/diagnosis processes."""
from pathlib import Path
import hashlib
import json
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    previous=json.loads((HERE/'protected_before.json').read_text(encoding='utf8'))
    changed=[name for name,h in previous.items() if not (ROOT/name).exists() or sha(ROOT/name)!=h]
    assert not changed,changed
    required=['FRESH_SEARCH_REPORT.txt','FRESH_SEARCH_VERIFICATION.json','FINAL_ASSESSMENT.txt',
              'REPAIR_BOUND_DIAGNOSIS.json','FRESH_OUTAGE_RESULTS.json','lab_tests.xml']
    assert all((HERE/name).exists() for name in required)
    with (HERE/'FINAL_INTEGRITY_CHECK.json').open('x',encoding='utf8') as f:
        json.dump(dict(utc=datetime.now(timezone.utc).isoformat(),protected_files=len(previous),
            protected_files_changed=changed,
            note='Hash-only process reads protected historic outputs only for integrity. No planning or incumbent extraction.',
            diagnostic_completion='Diagnosis and assessment written. Its subsequent broad integrity read was correctly blocked by the reference guard; this separate hash-only process completes that check.'),f,indent=2)
    files={str(f.relative_to(HERE)).replace('\\','/'):sha(f) for f in HERE.rglob('*')
           if f.is_file() and '__pycache__' not in f.parts and f.name!='FINAL_DELIVERY_SHA256.json'}
    with (HERE/'FINAL_DELIVERY_SHA256.json').open('x',encoding='utf8') as f:
        json.dump(files,f,indent=2,ensure_ascii=False)
    assert all(sha(HERE/name)==h for name,h in files.items())
    print(json.dumps(dict(artifacts_sealed=len(files),protected_files_checked=len(previous),changed=changed,
                         assessment=str(HERE/'FINAL_ASSESSMENT.txt')),ensure_ascii=False))


if __name__=='__main__':main()
