"""Verify fresh exported schedules and summarize the final C10 validation."""
from pathlib import Path
from datetime import datetime
import hashlib
import json
import pickle
import sys
import statistics
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import lab
from restaurant_planning.optimization.reporting32 import read_assignments


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    with (lab.HERE/'fresh_inputs.pkl').open('rb') as stream:
        problem = pickle.load(stream)
    manifest = lab.invariants(problem)
    assert manifest == read(lab.HERE/'fresh_inputs_manifest.json')
    assert not problem['context'].locked and not problem['context'].previous_keys
    assert not {'validated_incumbent','_partial_baseline'}.intersection(problem)
    candidates = {a.key:a for a in problem['assignments']}
    results = []
    for method in ('igs60','native'):
        for seed in (53,71,89):
            path = lab.HERE/'runs'/f'final_{method}_s{seed}'/'result.json'
            result = read(path)
            assert result['invariants']==manifest and result['reference_plan_read'] is False
            assert result['script_sha256']==digest(lab.HERE/'lab.py')
            selected = read_assignments(result)
            assert all(candidates.get(a.key)==a for a in selected)
            errors = lab.errors(problem,selected,check_contract=True)
            assert not errors, errors
            rows = lab.coverage(problem,selected)
            metrics = result['metrics']
            gaps = {r:sum(max(0,s.roles.get(r,0)-row.get('role_'+r,0)) for s,row in zip(problem['slots'],rows,strict=True))/4 for r in ('KASSE','KUECHE')}
            missing = sum(r['shortage'] for r in rows)/4
            minimum = sum(r['minimum_shortage'] for r in rows)/4
            percent = 100*(1-missing/(sum(r['required'] for r in rows)/4))
            assert abs(percent-100*metrics['coverage_ratio'])<1e-8
            assert (missing,minimum,gaps['KASSE'],gaps['KUECHE']) == (metrics['uncovered_staff_hours'],metrics['unmet_minimum_staff_quarters']/4,metrics['cash_gap_hours'],metrics['kitchen_gap_hours'])
            results.append(dict(method=method,seed=seed,coverage_percent=percent,missing_hours=missing,
                                minimum_gap_hours=minimum,role_gap_hours=gaps,errors=errors,
                                seconds=result['elapsed_seconds'],sha256=digest(path),
                                cp_gain_hours=(result['cp_start_metrics']['uncovered_staff_hours']-missing
                                    if result['cp_start_metrics'] else None)))
    repair_xml=lab.HERE/'corrected_repair_tests.xml'
    files=list((lab.ROOT/'src/restaurant_planning').rglob('*.py'))+[lab.HERE/'test_repair_end_to_end.py']
    start=datetime.fromisoformat(ET.parse(repair_xml).find('.//testsuite').get('timestamp')).timestamp()
    assert max(f.stat().st_mtime for f in files)<start
    repairs={}
    for path in (lab.HERE/'corrected_repair_exports').rglob('*.json'):
        data=read(path)
        assert not data['audit']['errors']
        repairs[path.stem]={k:data['metrics'][k] for k in ('additional_gap_hours','additional_KASSE_gap_hours','additional_KUECHE_gap_hours','additional_minimum_gap_hours')}
    assert set(repairs)=={'M0001','M0136','multiple'}
    tests=ET.parse(HERE/'main_tests.xml').find('.//testsuite').attrib
    protected=read(lab.HERE/'protected_before.json')
    diff=[name for name,expected in protected.items() if name.startswith(('models/','data/')) and digest(lab.ROOT/name)!=expected]
    assert not diff,diff
    report=dict(week='2026-11-16',results=results,mean_coverage={key:statistics.mean(r['coverage_percent'] for r in results if r['method']==key) for key in ('igs60','native')},week2=read(HERE/'week2.json'),repairs=repairs,repair_basis='previously tested portfolio_igs60_s11',repair_test_file=repair_xml.name,source_hashes={str(f.relative_to(lab.ROOT)):digest(f) for f in files},main_tests=tests,protected_input_differences=diff,input_manifest=manifest)
    lab.write(HERE/'validation.json',report)
    lines = [
        '# Abschlussvalidierung C10',
        '',
        'Die Standardaktivierung bleibt zurückgestellt. Für die zweite Woche fehlt ein bestätigter Wochenkontext. In der geprüften Woche bleiben Mindest- und Rollenlücken.',
        '',
        '| Woche 16.–22.11.2026 | Seed | Deckung | Offen (h) | Kasse (h) | Küche (h) | Mindestbesetzung (h) |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for r in results:
        method = 'Neuaufbau und CP-Rollenoptimierung' if r['method']=='igs60' else 'Neuaufbau, CP-Wochenmodell und CP-Rollenoptimierung'
        lines.append(f"| {method} | {r['seed']} | {r['coverage_percent']:.3f} % | {r['missing_hours']} | {r['role_gap_hours']['KASSE']} | {r['role_gap_hours']['KUECHE']} | {r['minimum_gap_hours']} |")
    lines += ['', 'Jeder Lauf erzeugte drei neue Startlösungen aus denselben 143.768 unselektierten Kandidaten. Die drei äußeren Seeds verwenden getrennte Zufallsfolgen. Das Zeitbudget für den iterativen Neuaufbau betrug 60 Sekunden, das optionale CP-Wochenbudget weitere 40 Sekunden über vier Restaurants. Alle sechs Endpläne wurden erneut eingelesen und unabhängig geprüft. Personalbasis 173 Mitarbeitende, gebuchte Reserve 57 Stunden. Keine erkannten Personalregelverstöße im vorhandenen Wochenkontext.',
              '', 'Für den 23.–29.11.2026 hat der reguläre Import des Wochenkontexts die Berechnung abgewiesen. Bestätigte Reserve und Urlaubsgutschriften gelten ausschließlich für die Woche ab 16.11. Es gibt daher keine gemessene Abdeckung oder Lückenwerte für Woche zwei. Angaben zu Diensten in den angrenzenden Wochen sind für eine vollständige Randprüfung ebenfalls erforderlich.',
              '', 'Die bereits geprüften Krankheitsfälle beziehen sich auf den früheren frischen Plan portfolio_igs60_s11. Die Reparaturversion wurde seit diesen Tests nicht geändert.',
              '', '| Krankheitsfall | Zusätzliches Personaldefizit (h) | Kasse (h) | Küche (h) | Mindestbesetzung (h) |','|---|---:|---:|---:|---:|']
    for case,m in repairs.items():
        lines.append(f"| {case} | {m['additional_gap_hours']} | {m['additional_KASSE_gap_hours']} | {m['additional_KUECHE_gap_hours']} | {m['additional_minimum_gap_hours']} |")
    lines += ['', f"Hauptprojektsuite: {tests['tests']} Testfälle, {tests['failures']} fehlgeschlagen, {tests['errors']} Fehler, {tests['skipped']} übersprungen.", '', 'Die SHA-256-Prüfung der erfassten Bestandsdateien unter data/ und models/ ergab keine Änderungen. Weitere Rohmetriken, Quell-Hashes und Verweise auf die Prüfartefakte stehen in validation.json.']
    with (HERE/'Abschlussbericht.md').open('x',encoding='utf8') as output:
        output.write('\n'.join(lines)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('source_hashes','input_manifest')},indent=2))


if __name__=='__main__':
    main()
