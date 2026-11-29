"""Read optional saved presentation plans; never train or run a new search."""
from copy import deepcopy
from datetime import datetime, timedelta
import gzip
import hashlib
import json
from time import perf_counter
from zoneinfo import ZoneInfo

import streamlit as st
from restaurant_planning.paths import ROOT, planning_database
from restaurant_planning.optimization.scenarios import SCENARIOS, DATABASE, prepare_scenario, scenario_revision, week_metrics
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.c10_audit import errors
from restaurant_planning.optimization.partial import finish
from .state import remember_result


def load_reference(scenario_id):
    if scenario_id not in SCENARIOS:
        raise ValueError('Unbekanntes Planungsszenario')
    started = perf_counter()
    directory = ROOT/'data/demo/reference_plans'
    path = directory/f'{scenario_id}.json.gz'
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf8'))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if manifest['sha256'][path.name] != digest:
        raise ValueError('Prüfsumme des Referenzplans stimmt nicht')
    with gzip.open(path, 'rt', encoding='utf8') as stream:
        saved = json.load(stream)
    saved = saved.get('result', saved)
    if saved.get('scenario_id') != scenario_id:
        raise ValueError('Referenzplan gehört zu einem anderen Szenario')
    start = datetime.fromisoformat(saved['period_start'])
    now = datetime.combine(start.date()-timedelta(days=5), datetime.min.time(),
                           tzinfo=ZoneInfo('Europe/Berlin'))+timedelta(hours=12)
    problem = prepare_scenario(start, scenario_id, strict=scenario_id == 'demo199', now=now)
    if saved['data_fingerprint'] != problem['data_fingerprint'] or saved['policy'] != problem['policy']:
        raise ValueError('Referenzplan passt nicht zur aktuellen Daten- und Regelbasis')
    assignments = read_assignments(saved)
    violations = errors(problem, assignments, check_contract=True)
    if violations:
        raise ValueError('Referenzplan verletzt Personalregeln: ' + '; '.join(violations[:5]))
    known = {a.key for a in problem['assignments']}
    problem['assignments'].extend(a for a in assignments if a.key not in known)
    result = finish(problem, assignments, 'saved_reference', 0.)
    week_metrics(problem, result)
    result.update(scenario_id=scenario_id, reference_plan_used=True,
                  reference_metadata={'computed_seconds': saved['metrics'].get('seconds')},
                  load_performance={'total_seconds': perf_counter()-started})
    problem['original_provenance'] = {'source': 'verified_presentation_reference', 'sha256': digest}
    from .planning import input_revision
    revision = input_revision(DATABASE if scenario_id == 'c10_173' else planning_database())
    signature = (scenario_id, str(start.date()), 'random_forest', 6., 2,
                 scenario_id == 'demo199', True, scenario_revision(scenario_id), revision)
    return signature, problem, result, deepcopy(result)


def render_reference_planning(scenario_id):
    path = ROOT/'data/demo/reference_plans'/f'{scenario_id}.json.gz'
    if not path.is_file() or not path.with_name('manifest.json').is_file():
        st.info('Die optionalen Referenzplan-Dateien der Schnell-Demo fehlen in diesem '
                'Repository-Stand. Wählen Sie „Neuen Plan berechnen“ für die normale Planung.')
        return None
    if st.button('Referenzplan laden'):
        try:
            cached = load_reference(scenario_id)
            remember_result(st.session_state, scenario_id, 'planning_result', cached)
        except (OSError, ValueError, KeyError, TypeError) as error:
            st.error(f'Referenzplan konnte nicht geladen werden: {error}')
            return None
    cached = st.session_state.get('planning_result')
    return cached if cached and cached[1].get('scenario_id') == scenario_id and cached[2].get('reference_plan_used') else None
