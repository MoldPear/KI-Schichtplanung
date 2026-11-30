"""Explicit offline packaging of already computed local E2E diagnostics; no solver."""
import gzip
import json
import pickle
from datetime import datetime
from restaurant_planning.paths import ROOT
from restaurant_planning.optimization.scenarios import prepare_scenario
from restaurant_planning.optimization.c10_audit import errors, verify_rows
from restaurant_planning.optimization.service import plan_rows
from restaurant_planning.ui.reference_metadata import scenario_metadata
import hashlib


def main():
    directory=ROOT/'data/demo/reference_plans'
    directory.mkdir(parents=True,exist_ok=True)
    manifest=dict(schema_version=1, sha256={}, scenarios={})
    for scenario in ('original173','c10_173'):
        source=ROOT/'.pytest_cache'/f'{scenario}_fresh_diagnostic.pkl'
        # Trusted local file produced by our real E2E test, never loaded by the app.
        with source.open('rb') as stream: old,result=pickle.load(stream)
        current=prepare_scenario(old['start'],scenario,now=old['now'],_build_candidates=False)
        assert scenario_metadata(current)==scenario_metadata(old), 'Scenario inputs differ'
        assert not errors(current,result['assignments'],check_contract=True)
        assert not verify_rows(current,result['assignments'],result['coverage'])
        assert result['assignments'] and not result['complete']
        saved=dict(scenario_id=scenario,period_start=current['start'].isoformat(),
                   policy=current['policy'],data_fingerprint=current['data_fingerprint'],
                   metadata=scenario_metadata(current), metrics=result['metrics'],
                   plan=plan_rows(current,result), coverage=result['coverage'],
                   audit=dict(personnel_errors=[],coverage_mismatches=[],complete=False,
                              status='PARTIAL_NOT_RELEASABLE',source='real_streamlit_e2e',
                              source_sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
        path=directory/f'{scenario}.json.gz'
        path.write_bytes(gzip.compress(json.dumps(saved,ensure_ascii=False,separators=(',',':')).encode('utf8'),mtime=0))
        manifest['sha256'][path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
        manifest['scenarios'][scenario]=dict(metadata=saved['metadata'],audit=saved['audit'],metrics=saved['metrics'])
        print(scenario,result['metrics']['coverage_ratio'],path.stat().st_size,flush=True)
    (directory/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__': main()
