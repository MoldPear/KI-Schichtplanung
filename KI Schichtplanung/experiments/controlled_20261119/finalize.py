"""Resume reporting from completed exports after a preflight profile rejection.

Never reruns/replaces existing plans. Retains the original failure record, and
independently proves why the 24h sensitivity has no feasible reserve promise.
"""
from pathlib import Path
import argparse
import json
import hashlib
import scenario as sc
import engine as en
from audit import audit
from run import report, csv_write


def main():
    ap=argparse.ArgumentParser();ap.add_argument('run',type=Path);args=ap.parse_args()
    folder=args.run.resolve()
    if not folder.is_relative_to((sc.HERE/'runs').resolve()):raise ValueError('Experiment runs only')
    check=json.loads((folder/'protection_check.json').read_text())
    assert not check['changed'] and check['git_index_unchanged']
    assert not (folder/'summary.json').exists(),'Run already finalized'
    people,forecast=sc.load();credits=sc.leave_credit(people)
    people,_=sc.snapshot(people,True)
    for p in people.values():p['_start_gap']=1440
    en.prepare_people(people);fixed=en.anchors();guards=en.guards(people)
    checked,_=audit([d.row() for d in fixed],people,credits,[d.row() for d in guards])
    assert checked['violations']==[dict(code='start_gap',employee='M0137',key='')]
    rr=[r for r in en.demand_rows(forecast,6) if r[0]=='F04']
    ff=[d for d in fixed if d.branch=='F04'];gg=[d for d in guards if d.branch=='F04']
    _,proof=en.solve_branch('F04',rr,[],ff,people,credits,gg,ff,2)
    assert proof['last_search_status']=='INFEASIBLE'
    rejection=dict(variant='targeted_caps_24h',status='INFEASIBLE',violations=checked['violations'],proof=proof,
        reason='M0137 reserves Wed 15-21 and Thu 08-12: 11h rest, 17h between starts; unchanged 48h reserve cannot coexist with 24h starts')
    sc.write_json(folder/'targeted_caps_24h_rejected.json',rejection)
    results={};summary=[]
    for path in sorted(folder.glob('*.json')):
        out=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(out,dict) or 'plan' not in out:continue
        name=out['name'];method='cp_sat' if name.endswith('_cp_sat') else 'greedy'
        if 'repair' in out:
            tail=name.split('_base_')[1];base='cp_sat' if tail.startswith('cp_sat_') else 'greedy'
            prefix=name.split('_base_')[0]+'_base_'+base
            tail=name[len(prefix)+1:];case=tail[:-(len(method)+1)]
            summary.append(dict(type='repair',variant=prefix,case=case,method=method,**out['metrics']['All'],**out['repair']))
        else:
            label=name[:-(len(method)+1)];results.setdefault(label,{})[method]=out
            for b,m in out['metrics'].items():
                summary.append(dict(type='base',variant=label,method=method,branch=b,**m,
                    seconds=out['search']['seconds'],status=out['search']['status'],violations=out['audit']['violation_count']))
    assert len(results)==4 and len([r for r in summary if r['type']=='repair'])==36
    assert all(set(v)=={'greedy','cp_sat'} for v in results.values())
    sc.write_json(folder/'summary.json',summary)
    csv_write(folder/'base_summary.csv',[r for r in summary if r['type']=='base'])
    csv_write(folder/'repair_summary.csv',[r for r in summary if r['type']=='repair'])
    text=report([r for r in summary if r['type']!='base' or r['branch']=='All'],results,folder)
    text+='\n24h-Ablation: INFEASIBLE mit identischer Reserve. M0137: Mittwoch 15–21 Uhr, Donnerstag 08–12 Uhr, 11h Ruhe und 17h Startabstand. Kein Reservefenster entfernt. Der feste CP-SAT-Teilmodellbeweis ist gespeichert.\n'
    with (folder/'REPORT.txt').open('x',encoding='utf-8') as f:f.write(text)
    sc.write_json(folder/'continuation.json',dict(reason='Original preflight correctly rejected incompatible 24h reserve promises; reporting resumed from unchanged completed exports',
        plan_count=44,profile_rejection=rejection,
        source_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sc.HERE.glob('*.py')}))
    print(text)


if __name__=='__main__':main()
