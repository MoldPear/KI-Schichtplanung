"""Bestehende Pläne lesen und neue, getrennte Phase-4-Läufe dokumentieren."""
from restaurant_planning.paths import planning_database
from datetime import datetime,timedelta,timezone
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo
import argparse
import hashlib
import json
import platform
import os
import sys

import ortools
import pandas as pd
import threadpoolctl

from restaurant_planning.pipeline import ROOT
from .domain import load_policy
from .reporting32 import read_assignments
from .service import prepare,plan_rows
from .replanning import prepare_replan,greedy_replan,solve_replan
from .replan_audit import coverage,effective_work,utc_minute


def protected_inputs(exclude=None):
    paths=[p for name in ['data/raw','models','config','reports'] for p in (ROOT/name).rglob('*')
           if p.is_file() and 'node_modules' not in p.parts and '__pycache__' not in p.parts
           and (exclude is None or not p.is_relative_to(exclude))]
    paths.append(planning_database())
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}


def load_existing(path=None,original_now=None):
    """Recreate the original RF problem, never re-train or re-solve its roster."""
    path=Path(path or ROOT/'reports/phase3_2/cp_sat/result.json').resolve()
    saved=json.loads(path.read_text(encoding='utf-8'))
    current=load_policy()
    # Historical source citations contain an encoding defect. Compare all
    # operational values, not their display-only citation strings.
    if {k:v for k,v in saved['policy'].items() if k!='sources'}!={k:v for k,v in current.items() if k!='sources'}:
        raise ValueError('Gespeicherter Plan verwendet ein anderes Regel-/Szenarioprofil')
    original_now=original_now or datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin'))
    branches=sorted({r['branch_id'] for r in saved['coverage']})
    problem=prepare(saved['period_start'],branches,saved['forecast_method'],current,now=original_now)
    if problem['data_fingerprint']!=saved['data_fingerprint']:
        raise ValueError('Originalplan und aktuelle Daten-/Modellbasis stimmen nicht überein')
    original=read_assignments(saved)
    rows=coverage(problem,original)
    if [(r['branch_id'],r['start'],r['required']) for r in rows]!=[(r['branch_id'],r['start'],r['required']) for r in saved['coverage']]:
        raise ValueError('Bedarfszeitfenster des Originalplans stimmen nicht überein')
    original_gap=sum(r['shortage']*r['slot_hours'] for r in rows)
    if abs(original_gap-saved['metrics']['uncovered_staff_hours'])>1e-7:
        raise ValueError('Gespeicherte Ursprungslücken sind nicht nachvollziehbar')
    problem['original_provenance']=dict(path=str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        original_announcement_time_assumption=original_now.isoformat(),
        note='Historischer Plan speichert keinen Meldezeitpunkt; dokumentierter Phase-3.2-Planungszeitpunkt wird rekonstruiert')
    return problem,original


def default_scenarios(problem,original):
    """Two deterministic, explicitly synthetic incidents on the same saved plan."""
    day=problem['start']+timedelta(days=2)
    now=day+timedelta(hours=10); begin=day+timedelta(hours=12); end=begin+timedelta(days=1)
    # Existing F04 staff actually working in the interval, stable employee-ID order.
    ids=sorted({a.employee for a in original if a.shift.branch=='F04'
                and any(b<end and begin<e for b,e in a.shift.work)})
    if len(ids)<3: raise ValueError('Für beide Standardszenarien fehlen drei betroffene F04-Personen')
    scenarios=[]
    for label,selected in [('single_absence',ids[:1]),('multiple_absences',ids[:3])]:
        absent={identifier:[(begin,end)] for identifier in selected}
        # Demonstrate an explicit future promise separately from auto-protected past.
        promises=sorted(a.key for a in original if a.shift.branch=='F04' and a.shift.start>now and a.employee not in selected)
        scenarios.append(dict(label=label,absences=absent,now=now,
                              protected_keys=promises[:1],boundary=[],boundary_complete=False))
    return scenarios


def annotated_plan(state,result):
    rows=plan_rows(state['problem'],result)
    lookup={a.key:a for a in result['assignments']}
    for row in rows:
        a=lookup[row['shift_key']]; work=effective_work(a,state['absences'])
        row.update(protected=a.key in state['fixed_by_key'],already_started=a.shift.start<=state['now'],
                   explicitly_promised=a.key in state['protected_keys'],
                   illness_affected=a.key in state['affected_keys'],
                   effective_work_intervals=[(b.isoformat(),e.isoformat()) for b,e in work],
                   illness_intervals=[(b.isoformat(),e.isoformat()) for b,e in state['absences'].get(a.employee,[])],
                   effective_hours=sum(utc_minute(e)-utc_minute(b) for b,e in work)/60,
                   changed_from_original=a.key not in state['original_by_key'])
    return rows


def payload(state,result):
    return {**{k:v for k,v in result.items() if k!='assignments'},
            'plan':annotated_plan(state,result),
            'period_start':state['problem']['start'].isoformat(),
            'period_end':state['problem']['end'].isoformat(),
            'incident_now':state['now'].isoformat(),
            'absences':{k:[(b.isoformat(),e.isoformat()) for b,e in v] for k,v in state['absences'].items()},
            'protected_keys':sorted(state['protected_keys']),
            'boundary_plan':plan_rows(state['problem'],dict(assignments=state['boundary'])),
            'policy':state['problem']['policy'],
            'data_fingerprint':state['problem'].get('data_fingerprint'),
            'forecast_method':state['problem'].get('forecast_method'),
              'scenario_id':state['problem'].get('scenario_id','legacy'),
              'personnel_basis':state['problem'].get('personnel_basis'),
            'provenance':state['problem'].get('original_provenance',{'source':'in_memory_plan'})}


def _write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def write_scenario(state,results,directory):
    """Only a NEW directory below reports/phase4 is accepted, including symlink resolution."""
    directory=Path(directory).resolve()
    if not directory.is_relative_to((ROOT/'reports/phase4').resolve()) or directory==(ROOT/'reports/phase4').resolve():
        raise ValueError('Neue Ergebnisse müssen in einem eigenen Unterordner von reports/phase4 liegen')
    methods=[r['method'] for r in results]
    if len(methods)!=len(set(methods)) or set(methods)-{'greedy_repair','cp_sat_repair'}:
        raise ValueError('Unbekannte oder doppelte Neuplanungsmethode')
    directory.mkdir(parents=True,exist_ok=False)
    for result in results:
        # Validate the data that is actually being exported, not only solver output.
        from .replan_audit import audit_replan
        if audit_replan(state,result)['errors']: raise ValueError('Ungeprüftes Ergebnis darf nicht exportiert werden')
        target=directory/result['method']; target.mkdir()
        data=payload(state,result); _write(target/'result.json',data)
        stored=json.loads((target/'result.json').read_text(encoding='utf-8'))
        stored['assignments']=read_assignments(stored)
        if audit_replan(state,stored)['errors']:
            raise RuntimeError('Tatsächlich gespeicherter Phase-4-Export besteht die Nachprüfung nicht')
        pd.DataFrame(data['coverage']).to_csv(target/'coverage.csv',index=False,encoding='utf-8-sig')
        pd.DataFrame(data['plan']).to_csv(target/'plan.csv',index=False,encoding='utf-8-sig')
        original={a.key:a for a in state['original']}; updated={a.key:a for a in result['assignments']}
        changes=[dict(assignment_key=k,change='removed') for k in sorted(set(original)-set(updated))]
        changes += [dict(assignment_key=k,change='added') for k in sorted(set(updated)-set(original))]
        changes += [dict(assignment_key=k,change='illness_interval_only') for k in sorted(state['affected_keys'])]
        _write(target/'changes.json',changes)
    _write(directory/'original_plan.json',dict(plan=plan_rows(state['problem'],dict(assignments=state['original'])),
        coverage=coverage(state['problem'],state['original']+state['boundary']),
        provenance=state['problem'].get('original_provenance',{})))
    pd.DataFrame([dict(method=r['method'],status=r['status'],**r['metrics']) for r in results]).to_csv(
        directory/'comparison.csv',index=False,encoding='utf-8-sig')


def run(output=None,*,strategy='stable_v2'):
    output=Path(output or ROOT/'reports/phase4'/datetime.now(timezone.utc).strftime('run_%Y%m%dT%H%M%SZ')).resolve()
    if not output.is_relative_to((ROOT/'reports/phase4').resolve()) or output==(ROOT/'reports/phase4').resolve():
        raise ValueError('Ausgabe muss ein neuer Unterordner von reports/phase4 sein')
    if output.exists(): raise FileExistsError(f'Vorhandener Bericht bleibt erhalten: {output}')
    before=protected_inputs(exclude=output); started=perf_counter()
    problem,original=load_existing()
    output.mkdir(parents=True)
    _write(output/'inputs_before.json',before)
    _write(output/'environment.json',dict(python=platform.python_version(),ortools=ortools.__version__,
        policy_seed=problem['policy']['seed'],workers=1,search_strategy=strategy,provenance=problem['original_provenance'],
        command=sys.argv,python_hash_seed=os.environ.get('PYTHONHASHSEED'),native_threads=threadpoolctl.threadpool_info(),
        source_sha256={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in (ROOT/'src').rglob('*.py')}))
    summary=[]
    for scenario in default_scenarios(problem,original):
        label=scenario.pop('label'); setup=perf_counter()
        state=prepare_replan(problem,original,**scenario); setup_seconds=perf_counter()-setup
        warm=greedy_replan(state); repaired=solve_replan(state,warm,strategy=strategy)
        for result in [warm,repaired]: result['metrics']['preparation_seconds']=setup_seconds
        write_scenario(state,[warm,repaired],output/label)
        for result in [warm,repaired]:
            row=dict(scenario=label,employees=sorted(state['absences']),method=result['method'],
                     status=result['status'],solver_status=result['solver_status'],**result['metrics'])
            summary.append(row); print(json.dumps(row),flush=True)
    after=protected_inputs(exclude=output); integrity=before==after
    _write(output/'integrity.json',dict(unchanged=integrity,changed=[p for p in before if after.get(p)!=before[p]],
                                      elapsed_seconds=perf_counter()-started))
    if not integrity: raise RuntimeError('Geschützte Eingabe oder historisches Ergebnis verändert')
    _write(output/'summary.json',summary)
    pd.DataFrame(summary).to_csv(output/'comparison.csv',index=False,encoding='utf-8-sig')
    lines=['# Phase 4: kurzfristige Krankheitsausfälle','',
           'Synthetische Simulation auf dem unverändert gespeicherten Phase-3.2-Plan. Keine Betriebsfreigabe.', '',
           '| Szenario | Methode | Ursprungslücke h | Lücke direkt nach Ausfall h | verbleibend h | zusätzliche Lücke h | ersetzt h | geänderte Zuweisungen | Kosten EUR | Such-/Prüfzeit s |',
           '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in summary:
        lines.append('| '+' | '.join(str(v) for v in [r['scenario'],r['method'],r['original_uncovered_hours'],
            r['outage_uncovered_hours'],r['uncovered_staff_hours'],r['additional_gap_hours'],r['restored_hours'],
            r['changed_assignments'],r['wage_cost_eur'],round(r['seconds'],3)])+' |')
    lines += ['', 'Ursprüngliche Lücken bleiben in jeder Viertelstunde separat sichtbar. Neue Lücken dürfen gegenüber dem unmittelbaren Ausfallzustand an keiner Stelle größer werden.',
              '', 'Krankheitsbetroffene Alt-Dienste bleiben dokumentiert; nur ihre gesunden Arbeitsanteile zählen zur Besetzung. Ihre vollen Zeiten reservieren konservativ das Arbeitszeit- und Ruhebudget.',
              '', 'Kosten sind nominale Lohnkosten aller geplanten Dienstzeiten einschließlich Krankheitsanteilen; keine Berechnung tatsächlicher Lohnfortzahlung oder Zuschläge.',
              '', 'Die vollständigen Vor-/Folgewochen sind nicht vorhanden. Übergebene Randdienste werden über Kalenderwochen hinweg geprüft; fehlender Kontext bleibt eine Freigabes​perre.'.replace('\u200b',''),
              '', 'Ankündigungszeitpunkt des Originalplans: dokumentierte Rekonstruktionsannahme 11.11.2026, 12:00 Europe/Berlin. Ersatzdienste werden am simulierten Meldezeitpunkt neu geprüft.',
              '', 'CP-SAT nutzt die vorhandenen Vorlagen im Ausfallzeitraum und veränderbare Alt-Zuweisungen. Kein Beweis globaler Reparierbarkeit mit beliebigen anderen Schichtmustern.',
              '', 'Nachfragewachstum und Produktivität bleiben synthetische Annahmen. Rohdaten, Modelle, Regelprofile und historische Berichte sind per SHA-256 unverändert.',
              '', 'Details und Bedienung: [docs/phase4.md](../../../docs/phase4.md).']
    (output/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('REPORT_DIRECTORY='+str(output),flush=True)
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--strategy',choices=['legacy_v1','stable_v2'],default='stable_v2')
    args=parser.parse_args(); run(args.output,strategy=args.strategy)


if __name__=='__main__': main()
