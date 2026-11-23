"""Supplement a Phase-5 run with comparable, isolated restaurant runtimes."""
import argparse
import json
import os
from pathlib import Path
from time import perf_counter

for name in ['OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS']:
    os.environ[name] = '1'

from threadpoolctl import threadpool_limits
from restaurant_planning.analysis.evaluation import (
    ROOT, sha, write, check_hashes, summarize, export_planning, branch_metrics,
    planning_status, service, solve, baseline)
from restaurant_planning.optimization.reporting32 import table
from diagnose_solver import keep_awake
import pandas as pd


def run(output):
    output = output.resolve()
    if not output.is_relative_to((ROOT/'reports/phase5').resolve()):
        raise ValueError('Phase-5-Ordner erforderlich')
    manifest = json.loads((output/'manifest.json').read_text(encoding='utf-8'))
    if not manifest['complete'] or (output/'branch_planning').exists():
        raise ValueError('Abgeschlossener Lauf ohne Filial-Einzelmessung erforderlich')
    before = json.loads((output/'protected_inputs.json').read_text(encoding='utf-8'))
    check_hashes(ROOT, before)
    sources = {p.relative_to(ROOT).as_posix(): sha(p) for p in (ROOT/'src').rglob('*.py')}
    sources[Path(__file__).relative_to(ROOT).as_posix()] = sha(Path(__file__))
    write(output/'branch_timing_manifest.json', dict(complete=False, source_sha256=sources))
    rows = []
    with keep_awake(), threadpool_limits(limits=1):
        started = perf_counter()
        problem, _ = service.load_existing()
        preparation = perf_counter()-started
        if problem['policy']['confirmed_mobility']:
            raise ValueError('Isolierte Filialen erfordern das bestehende Profil ohne Mobilität')
        for repeat in range(1, manifest['repeats']+1):
            for branch in ['F01', 'F02', 'F03', 'F04']:
                sub = dict(problem,
                    slots=[s for s in problem['slots'] if s.branch == branch],
                    assignments=[a for a in problem['assignments'] if a.shift.branch == branch],
                    employees={k: e for k, e in problem['employees'].items() if e.home == branch},
                    schedule={branch: problem['schedule'][branch]})
                methods = [('greedy', baseline), ('cp_sat', solve)]
                for method, planner in methods if repeat % 2 else methods[::-1]:
                    fresh = dict(sub)
                    fresh.pop('_partial_baseline', None)
                    started = perf_counter()
                    result = planner(fresh)
                    seconds = perf_counter()-started
                    export_planning(sub, result, output/'branch_planning'/f'repeat_{repeat}'/branch/method)
                    row = next(r for r in branch_metrics(sub, result) if r['branch_id'] == branch)
                    row.update(repeat=repeat, method=method, seconds=seconds,
                        status=result['status'], solver_status=planning_status(result))
                    rows.append(row)
                    pd.DataFrame(rows).to_csv(output/'branch_planning_runs.csv', index=False)
                    print(f'isolated {branch} repeat={repeat} {method}: {seconds:.2f}s', flush=True)
    frame = pd.DataFrame(rows)
    summary = summarize(frame, ['branch_id', 'method'],
        ['seconds', 'covered_staff_hours', 'uncovered_staff_hours', 'wage_cost_eur'])
    summary.to_csv(output/'branch_planning_summary.csv', index=False)
    write(output/'branch_timing_manifest.json', dict(complete=True, source_sha256=sources,
        shared_preparation_seconds=preparation, repeats=manifest['repeats'],
        runtime_scope='Isolated branch full method call, including own cold Greedy start, model construction and internal audit; excluding common preparation and export/re-audit',
        native_threads=1, workers=1, seed=42, python_hash_seed=os.environ.get('PYTHONHASHSEED'),
        solver_seconds_per_branch=problem['policy']['solver_seconds'],
        neighborhood_seconds_per_branch=problem['policy']['neighborhood_seconds'],
        integrity=check_hashes(ROOT, before)))
    report_path = output/'report.md'
    report_text = report_path.read_text(encoding='utf-8').replace(
        'Eine isolierte Laufzeitmessung je Filiale liegt nicht vor.',
        'Ergänzende isolierte Laufzeitmessungen je Filiale stehen im zusätzlichen Abschnitt unten.')
    report_text += ('\nDie Einzelmessung je Filiale wird nach dem Hauptlauf mit '
                    '`scripts/measure_phase5_branches.py --output <Laufordner>` ergänzt. '
                    'Die originalen `metrics.seconds` in den JSON-Plänen behalten die Zeitdefinition '
                    'der bestehenden Funktionen. Für faire Laufzeitvergleiche sind die separat '
                    'gemessenen `seconds` der CSV-Tabellen maßgeblich; sie enthalten bei CP-SAT '
                    'auch den frisch berechneten Greedy-Startplan.\n')
    report_path.write_text(report_text, encoding='utf-8')
    with (output/'report.md').open('a', encoding='utf-8') as report:
        report.write('\n## Ergänzende Einzelmessung je Filiale\n\n'
            'Zusätzlich zum gemeinsamen Vier-Filialen-Aufruf wurden beide bestehenden Planer für jede Filiale separat '
            'mit denselben lokalen Mitarbeitenden, Bedarf, Regeln und Zeitbudgets jeweils dreimal ausgeführt. '
            'Die fehlende bestätigte Mobilität erlaubt diese getrennte Betrachtung. Jede Verfahrenszeit umfasst '
            'den eigenen frischen Greedy-Startplan, Modellaufbau und interne Prüfung. Export und gemeinsame '
            'Vorbereitung sind ausgeschlossen. Alle Pläne wurden nach dem Export erneut unabhängig geprüft. '
            'Diese isolierten Zeiten werden untereinander verglichen und ersetzen keine anteilige Zuordnung '
            'der Gesamtzeit. Abweichende zeitbegrenzte Suchergebnisse sind in den Einzel-CSV-Dateien sichtbar.\n\n'
            +table(summary[['branch_id', 'method', 'seconds_mean', 'seconds_std', 'seconds_min',
                            'seconds_max', 'covered_staff_hours_mean', 'wage_cost_eur_mean']])+'\n')
        full = pd.read_csv(output/'planning_runs.csv')
        means = full[full.branch_id == 'All'].groupby('method').mean(numeric_only=True)
        cp, gr = means.loc['cp_sat'], means.loc['greedy']
        report.write('\n## Zielkonflikte der Wochenplanung\n\n'
            f'CP-SAT verändert gegenüber Greedy die gedeckten Bedarfsstunden um '
            f'{cp.covered_staff_hours-gr.covered_staff_hours:+.2f} h, die offenen Mindestbesetzungsstunden um '
            f'{cp.unmet_minimum_hours-gr.unmet_minimum_hours:+.2f} h und die offenen Pflichtrollenstunden um '
            f'{cp.unmet_role_hours-gr.unmet_role_hours:+.2f} h (Mittelwerte). '
            'Ein positives Vorzeichen bei offenen Stunden bedeutet eine Verschlechterung, bei gedeckten Stunden eine Verbesserung. '
            'Das bestehende Teilplanmodell priorisiert Bedarfsdeckung vor Rollenlücken und nachrangigen Zielen; '
            'eine bessere Kopfzahl bedeutet deshalb nicht automatisch bessere Mindest- oder Rollenbesetzung. '
            f'Die durchschnittliche gemeinsame Laufzeit beträgt {cp.seconds:.2f} s für CP-SAT und {gr.seconds:.2f} s für Greedy. '
            'Der Deckungsgewinn ist gegen diese zusätzliche Laufzeit, verbleibende Betriebsdefizite und nominale Kosten abzuwägen.\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
