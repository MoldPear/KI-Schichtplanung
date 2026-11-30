"""Windows bootstrap for Start.bat; standard library only until dependencies exist."""
from __future__ import annotations

import argparse
import ast
from contextlib import closing
import hashlib
import importlib
from importlib import metadata
import json
import logging
import os
from pathlib import Path
import re
import socket
import sqlite3
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ENVIRONMENT = ROOT / '.venv'
LOCK = ROOT / 'requirements-lock.txt'


class StartError(Exception):
    """An actionable startup failure, shown without a developer traceback."""


def compatible_python():
    return sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8


def required_files():
    files = ['app.py', 'requirements-lock.txt', '.streamlit/config.toml',
             'config/planning.json', 'config/demo199.json', 'data/demo/manifest.json',
             'data/demo/planning.sqlite', 'data/demo/c10.sqlite',
             'data/demo/reference_plans/manifest.json',
             'data/demo/reference_plans/original173.json.gz',
             'data/demo/reference_plans/c10_173.json.gz',
             'data/processed/saved_plans/manifest.json',
             'data/processed/saved_plans/demo199_2026-11-23.pkl',
             'models/demand_production.joblib', 'models/demand_evaluation.joblib',
             'experiments/controlled_20261119/reusable_weeks/context_23.json',
             'src/restaurant_planning/ui/manual.py', 'src/restaurant_planning/ui/manual_state.py',
             'reports/phase3_2/cp_sat/result.json']
    groups = {
        'reports/phase2': ['metadata.json', 'metrics.csv', 'evaluation_predictions.csv',
                           'feature_importance.csv', 'staffing_vs_historical_plan.csv'],
        'reports/phase2/analysis': ['demand_analysis.png', 'monthly.csv', 'peaks.csv',
                                   'quality.json', 'restaurants.csv', 'weekday_hour.csv', 'weekend.csv'],
        'reports/phase5/evaluation_20261118': [
            'manifest.json', 'forecast_comparison.csv', 'planning_summary.csv', 'illness_summary.csv',
            'illness_runs.csv', 'planning_runs.csv', 'planning_runtime.csv', 'report.md',
            'forecast_errors.png', 'planning_coverage.png', 'illness_restoration.png', 'runtime.png'],
    }
    files.extend(f'{directory}/{name}' for directory, names in groups.items() for name in names)
    return files


def check_files():
    missing = [name for name in required_files() if not (ROOT / name).is_file()]
    if missing:
        raise StartError('Erforderliche Projektdateien fehlen:\n  ' + '\n  '.join(missing) +
                         '\nBitte den vollstaendigen Abgabeordner verwenden. Kein Neutraining erforderlich.')
    manifest = json.loads((ROOT / 'data/demo/manifest.json').read_text(encoding='utf8'))
    for name in ['models/demand_production.joblib', 'models/demand_evaluation.joblib',
                 'data/demo/planning.sqlite', 'data/demo/c10.sqlite']:
        with (ROOT / name).open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if manifest['sha256'].get(name) != digest:
            raise StartError(f'Pruefsumme stimmt nicht: {name}\n'
                             'Bitte die unveraenderte Datei aus der Abgabe wiederherstellen.')
    for manifest_name,directory in [
            ('data/demo/reference_plans/manifest.json','data/demo/reference_plans'),
            ('data/processed/saved_plans/manifest.json','data/processed/saved_plans')]:
        manifest_path=ROOT/manifest_name
        data=json.loads(manifest_path.read_text(encoding='utf-8'))
        expected=data['sha256'] if isinstance(data.get('sha256'),dict) else {data.get('file'):data.get('sha256')}
        for name,digest in expected.items():
            artifact=ROOT/directory/name
            actual=hashlib.sha256(artifact.read_bytes()).hexdigest()
            if actual!=digest:
                raise StartError(f'Pruefsumme stimmt nicht: {artifact.relative_to(ROOT)}')


def environment_python():
    target = ENVIRONMENT / 'Scripts/python.exe'
    if Path(sys.prefix).resolve() == ENVIRONMENT.resolve() and sys.prefix != sys.base_prefix:
        return target
    if ENVIRONMENT.exists():
        probe = subprocess.run([str(target), '-c',
                                "import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) "
                                "and struct.calcsize('P') == 8 and sys.prefix != sys.base_prefix else 1)"],
                               capture_output=True) if target.is_file() else None
        if probe is None or probe.returncode:
            raise StartError('Die vorhandene .venv ist beschaedigt oder inkompatibel.\n'
                             'Bitte .venv umbenennen und Start.bat erneut ausfuehren. '
                             'Vorhandene Dateien werden nicht automatisch geloescht.')
    else:
        print('[1/4] Erstelle lokale Python-Umgebung .venv ...', flush=True)
        result = subprocess.run([sys.executable, '-m', 'venv', str(ENVIRONMENT)])
        if result.returncode:
            raise StartError('Die virtuelle Umgebung konnte nicht erstellt werden. '
                             'Schreibrechte im Projektordner und Python-Installation pruefen.')
    return target


def locked_requirements():
    result = []
    for line in LOCK.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        match = re.fullmatch(r'([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+!-]+)', line)
        if not match:
            raise StartError(f'Nicht unterstuetzter Eintrag in requirements-lock.txt: {line}')
        result.append(match.groups())
    if not result:
        raise StartError('requirements-lock.txt enthaelt keine Paketversionen.')
    return result


def ensure_dependencies():
    mismatches = []
    for name, expected in locked_requirements():
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            installed = None
        if installed != expected:
            mismatches.append(name)
    if mismatches:
        print(f'[2/4] Installiere fehlende/abweichende Paketversionen ({len(mismatches)}). '
              'Beim ersten Start ist Internetzugang erforderlich.', flush=True)
        result = subprocess.run([sys.executable, '-m', 'pip', 'install',
                                 '--disable-pip-version-check', '-r', str(LOCK)])
        if result.returncode:
            raise StartError('Paketinstallation fehlgeschlagen. Internetverbindung, Proxy und '
                             'die pip-Meldung pruefen; danach Start.bat erneut starten.')
        # A successful pip process alone does not prove the lock is satisfied.
        for name, expected in locked_requirements():
            if metadata.version(name) != expected:
                raise StartError(f'Falsche Paketversion nach Installation: {name} (erwartet {expected}).')
    else:
        print('[2/4] Vorhandene Umgebung passt zur Lockdatei; keine Paketinstallation.', flush=True)
    result = subprocess.run([sys.executable, '-m', 'pip', 'check'], capture_output=True, text=True)
    if result.returncode:
        raise StartError('Die Python-Umgebung enthaelt Paketkonflikte:\n' + result.stdout + result.stderr)


def check_application():
    sys.path.insert(0, str(ROOT / 'src'))
    import streamlit  # noqa: F401 -- verifies its native/transitive imports too
    # Bare imports of decorated Streamlit functions need no runtime context here.
    for name in logging.Logger.manager.loggerDict:
        if name.startswith('streamlit.'):
            logging.getLogger(name).setLevel(logging.ERROR)
    for path in sorted((ROOT / 'src/restaurant_planning/ui').glob('*.py')):
        module = importlib.import_module('restaurant_planning.ui.' + path.stem)
        for node in ast.walk(ast.parse(path.read_text(encoding='utf8'))):
            if not isinstance(node, ast.ImportFrom):
                continue
            name = (importlib.util.resolve_name('.' * node.level + (node.module or ''), module.__package__)
                    if node.level else node.module)
            if name and name.startswith('restaurant_planning'):
                imported = importlib.import_module(name)
                for alias in node.names:
                    if alias.name != '*' and not hasattr(imported, alias.name):
                        raise StartError(f'Unvollstaendiger Quellcode: {name}.{alias.name} fehlt.')
    import joblib
    from restaurant_planning.forecasting.data import load_data, fingerprint
    from restaurant_planning.paths import planning_database
    from restaurant_planning.optimization.scenarios import scenario_people
    database = planning_database()
    data, schedule = load_data(database)
    digest = fingerprint(data, schedule)
    for name in ['demand_production.joblib', 'demand_evaluation.joblib']:
        bundle = joblib.load(ROOT / 'models' / name)
        if bundle['data_fingerprint'] != digest:
            raise StartError(f'{name} passt nicht zur Nachfragebasis in {database}. '
                             'Bitte den zusammengehoerigen Daten-/Modellstand verwenden.')
    with closing(sqlite3.connect(f'{database.resolve().as_uri()}?mode=ro', uri=True)) as db:
        original_count = db.execute('SELECT COUNT(*) FROM employees').fetchone()[0]
    counts = [original_count, len(scenario_people('c10_173')), len(scenario_people('demo199'))]
    if counts != [173, 173, 199]:
        raise StartError(f'Unerwartete Personalszenarien: {counts}; erwartet: 173, 173, 199.')
    print('[3/4] Modelle, Demo-Dateien und UI-Importe geprueft. '
          'Szenarien: Original173=173, C10=173, Demo199=199.', flush=True)


def available_port(requested=None):
    for port in [requested] if requested is not None else range(8501, 8512):
        with socket.socket() as sock:
            try:
                sock.bind(('127.0.0.1', port))
            except OSError:
                continue
            return port
    raise StartError('Kein freier Streamlit-Port gefunden. Ein bereits geoeffnetes '
                     'Projektfenster beenden oder Start.bat --port 8512 verwenden.')


def main(argv=None):
    parser = argparse.ArgumentParser(description='KI Schichtplanung starten')
    parser.add_argument('--check', action='store_true', help='Nur Startvoraussetzungen pruefen')
    parser.add_argument('--no-browser', action='store_true', help='Browser nicht automatisch oeffnen')
    parser.add_argument('--port', type=int, help='Bestimmten lokalen Port verwenden')
    args = parser.parse_args(argv)
    if args.port is not None and not 1 <= args.port <= 65535:
        raise StartError('Der Port muss zwischen 1 und 65535 liegen.')
    os.chdir(ROOT)
    if not compatible_python():
        raise StartError('Bitte Python 3.12 mit 64 Bit verwenden. '
                         f'Gefunden: {sys.version.split()[0]}, {struct.calcsize("P") * 8} Bit.')
    print('KI Schichtplanung - Startpruefung', flush=True)
    check_files()
    target = environment_python()
    if Path(sys.executable).resolve() != target.resolve():
        return subprocess.call([str(target), str(Path(__file__).resolve()), *(sys.argv[1:] if argv is None else argv)])
    print('[1/4] Lokale Python-Umgebung .venv wird verwendet.', flush=True)
    ensure_dependencies()
    check_application()
    if args.check:
        print('[4/4] Startpruefung erfolgreich. Es wurde kein Server gestartet.', flush=True)
        return 0
    port = available_port(args.port)
    print(f'[4/4] Starte http://127.0.0.1:{port} - Beenden mit Strg+C in diesem Fenster.', flush=True)
    return subprocess.call([sys.executable, '-m', 'streamlit', 'run', str(ROOT / 'app.py'),
                            '--server.address', '127.0.0.1', '--server.port', str(port),
                            '--server.headless', 'true' if args.no_browser else 'false',
                            '--browser.gatherUsageStats', 'false'])


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print('\nAnwendung beendet.')
        raise SystemExit(0)
    except (StartError, OSError, ValueError, ImportError, KeyError, sqlite3.Error,
            metadata.PackageNotFoundError) as error:
        print(f'\nFEHLER: {error}', file=sys.stderr, flush=True)
        raise SystemExit(1)
