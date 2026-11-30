"""Read optional saved presentation plans; never train or run a new search."""
from copy import deepcopy
from datetime import datetime, timedelta
import gzip
import hashlib
import json
from time import perf_counter
from zoneinfo import ZoneInfo

import streamlit as st
from .presentation import show_error
from restaurant_planning.paths import ROOT, planning_database
from restaurant_planning.optimization.scenarios import SCENARIOS, DATABASE, prepare_scenario, scenario_revision, week_metrics
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.c10_audit import errors
from restaurant_planning.optimization.partial import finish
from .state import remember_plan
from .reference_metadata import scenario_metadata


def load_reference(scenario_id, *, build_candidates=False):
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
    problem = prepare_scenario(start, scenario_id, strict=scenario_id == 'demo199', now=now,
                               _build_candidates=build_candidates)
    if saved['data_fingerprint'] != problem['data_fingerprint'] or saved['policy'] != problem['policy']:
        raise ValueError('Referenzplan passt nicht zur aktuellen Daten- und Regelbasis')
    if saved.get('metadata') != scenario_metadata(problem):
        raise ValueError('Personalversion, Planwoche, Nachfrage oder Wochenkontext des Referenzplans sind veraltet.')
    if manifest.get('scenarios', {}).get(scenario_id, {}).get('metadata') != saved['metadata']:
        raise ValueError('Szenariomanifest und Referenzdatei stimmen nicht überein.')
    assignments = read_assignments(saved)
    violations = errors(problem, assignments, check_contract=True)
    if violations:
        raise ValueError('Referenzplan verletzt Personalregeln: ' + '; '.join(violations[:5]))
    known = {a.key for a in problem['assignments']}
    problem['assignments'].extend(a for a in assignments if a.key not in known)
    result = finish(problem, assignments, 'saved_reference', 0.)
    week_metrics(problem, result)
    from restaurant_planning.optimization.c10_audit import verify_rows
    if verify_rows(problem, assignments, saved['coverage']):
        raise ValueError('Gespeicherter Besetzungsnachweis ist widersprüchlich.')
    result.update(scenario_id=scenario_id, reference_plan_used=True,
                  reference_metadata={'computed_seconds': saved['metrics'].get('seconds')},
                  load_performance={'total_seconds': perf_counter()-started})
    problem['original_provenance'] = {'source': 'verified_presentation_reference', 'sha256': digest,
                                      'reference_sha256': digest}
    problem['candidate_space_complete']=bool(build_candidates)
    from .planning import input_revision
    revision = input_revision(DATABASE if scenario_id == 'c10_173' else planning_database())
    signature = (scenario_id, str(start.date()), 'random_forest', 6., 2,
                 scenario_id == 'demo199', True, scenario_revision(scenario_id), revision)
    return signature, problem, result, deepcopy(result)


def _reference_cache_key(scenario_id):
    directory=ROOT/'data/demo/reference_plans'
    path=directory/f'{scenario_id}.json.gz'
    manifest=directory/'manifest.json'
    if not path.is_file() or not manifest.is_file():
        raise ValueError('Geprüfter Referenzplan oder Manifest fehlt.')
    from .planning import input_revision
    database=DATABASE if scenario_id=='c10_173' else planning_database()
    from restaurant_planning.optimization.scenarios import scenario_revision as current_scenario_revision
    return (hashlib.sha256(path.read_bytes()).hexdigest(),hashlib.sha256(manifest.read_bytes()).hexdigest(),
            input_revision(database),current_scenario_revision(scenario_id))


@st.cache_data(show_spinner=False, max_entries=4)
def _cached_verified_reference(scenario_id,build_candidates,archive_sha,manifest_sha,input_revision,scenario_revision):
    """Reuse a fully audited source plan only for identical source and scenario bytes."""
    return load_reference(scenario_id,build_candidates=build_candidates)


def load_verified_reference(scenario_id,*,build_candidates=False):
    archive_sha,manifest_sha,input_rev,scenario_rev=_reference_cache_key(scenario_id)
    return _cached_verified_reference(scenario_id,build_candidates,archive_sha,manifest_sha,input_rev,scenario_rev)


def load_reference_candidates(scenario_id):
    return load_verified_reference(scenario_id,build_candidates=True)


def render_reference_planning(scenario_id,*,label='Referenzplan laden'):
    if scenario_id=='demo199':
        raise ValueError('erweiterten Personalbestand verwendet ausschließlich den separat archivierten und unabhängig geprüften Lauf.')
    path = ROOT/'data/demo/reference_plans'/f'{scenario_id}.json.gz'
    if not path.is_file() or not path.with_name('manifest.json').is_file():
        st.info('Für dieses Szenario ist kein geprüfter Referenzplan verfügbar. Sie können stattdessen einen neuen Wochenplan erstellen.')
        return None
    manifest=json.loads(path.with_name('manifest.json').read_text(encoding='utf8'))
    metadata=manifest.get('scenarios',{}).get(scenario_id,{}).get('metadata',{})
    week=metadata.get('week')
    if week: st.caption('Planwoche der Schnell-Demo: '+datetime.fromisoformat(week).strftime('%d.%m.%Y'))
    st.caption('Herkunft: geprüfter Referenzplan, Metadaten und SHA-256-Prüfsumme.')
    if st.button(label,type='primary',width='stretch'):
        try:
            cached = load_verified_reference(scenario_id)
            remember_plan(st.session_state, scenario_id, cached)
            # Loading a dated demo explicitly selects its week, not a stale form week.
            st.session_state.setdefault('scenario_preferences',{}).setdefault(scenario_id,{})['week']=cached[1]['start'].date()
            st.session_state[scenario_id+'_week']=cached[1]['start'].date()
        except (OSError, ValueError, KeyError, TypeError) as error:
            show_error(error, 'Referenzplan konnte nicht geladen werden')
            return None
    cached = st.session_state.get('planning_result')
    if cached and cached[1].get('scenario_id') == scenario_id and cached[2].get('reference_plan_used'):
        # Sessions survive code reloads: older loaders supplied only "sha256".
        # Revalidate the actual file instead of promoting an unverified legacy value.
        try:
            manifest=json.loads(path.with_name('manifest.json').read_text(encoding='utf8'))
            actual=hashlib.sha256(path.read_bytes()).hexdigest()
            if manifest['sha256'][path.name]!=actual:
                raise ValueError('Prüfsumme des Referenzplans stimmt nicht')
            if cached[1].get('original_provenance',{}).get('reference_sha256')!=actual:
                cached=load_verified_reference(scenario_id)
                remember_plan(st.session_state,scenario_id,cached)
        except (OSError,ValueError,KeyError,TypeError) as error:
            st.session_state.pop('planning_result',None)
            show_error(error, 'Referenzplan konnte nicht erneut geprüft werden')
            return None
    if cached and cached[2].get('reference_plan_used'):
        from .planning import input_revision
        revision=input_revision(DATABASE if scenario_id=='c10_173' else planning_database())
        if cached[0][-1]!=revision or cached[0][-2]!=scenario_revision(scenario_id):
            st.session_state.pop('planning_result',None)
            st.warning('Die Eingaben haben sich geändert. Bitte den Referenzplan erneut laden und prüfen lassen.')
            return None
    selected_week=st.session_state.get('scenario_preferences',{}).get(scenario_id,{}).get('week')
    if cached and selected_week is not None and str(selected_week)[:10]!=cached[1]['start'].date().isoformat():
        return None
    return cached if cached and cached[1].get('scenario_id') == scenario_id and cached[2].get('reference_plan_used') else None
