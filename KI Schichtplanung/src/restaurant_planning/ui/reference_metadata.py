"""Portable fingerprints of the actual scenario inputs (no machine paths)."""
from dataclasses import asdict
import hashlib
import json


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    default=str, separators=(',', ':')).encode('utf8')).hexdigest()


def scenario_metadata(problem):
    return dict(scenario_id=problem['scenario_id'], week=problem['start'].isoformat(),
                end=problem['end'].isoformat(), now=problem['now'].isoformat(),
                personnel_count=len(problem['employees']),
                personnel_sha256=fingerprint({k: asdict(e) for k,e in problem['employees'].items()}),
                demand_sha256=fingerprint([asdict(s) for s in problem['slots']]),
                policy_sha256=fingerprint(problem['policy']),
                context_sha256=fingerprint(dict(context=asdict(problem['context']),
                    adjacent={k:[asdict(a) for a in v] for k,v in problem.get('adjacent_by_person',{}).items()})),
                data_fingerprint=problem['data_fingerprint'])
