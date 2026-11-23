"""Reproduzierbarer Lauf ohne Import oder Modelltraining."""
from datetime import datetime
from zoneinfo import ZoneInfo
from time import perf_counter
import hashlib
import json
import pandas as pd
from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization.service import prepare,save_result
from restaurant_planning.optimization.solver import solve,baseline

def main():
    output=ROOT/'reports/phase3_2'
    output.mkdir(parents=True,exist_ok=True)
    protected=[p for p in (ROOT/'data/raw').rglob('*') if p.is_file()]
    protected+=list((ROOT/'models').glob('*.joblib'))+[ROOT/'data/processed/planning.sqlite']
    manifest={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    # ASCII escapes keep paths portable for existing readers using the Windows
    # default encoding as well as readers explicitly opening UTF-8 JSON.
    (output/'immutable_inputs.json').write_text(json.dumps(manifest,ensure_ascii=True,indent=2),encoding='utf-8')
    begin=perf_counter()
    problem=prepare('2026-11-16',['F01','F02','F03','F04'],now=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin')))
    problem['progress']=True
    preparation=perf_counter()-begin
    print(f"Vorbereitung {preparation:.1f}s; {len(problem['assignments'])} Kandidaten",flush=True)
    rows=[]
    for planner in (baseline,solve):
        result=planner(problem)
        save_result(problem,result,output/result['method'])
        row=dict(method=result['method'],status=result['status'],preparation_seconds=preparation,**result['metrics'])
        rows.append(row); print(json.dumps(row,ensure_ascii=False),flush=True)
    pd.DataFrame(rows).to_csv(output/'benchmark.csv',index=False)
    from restaurant_planning.optimization.reporting32 import document
    document(problem,output)

if __name__=='__main__': main()
