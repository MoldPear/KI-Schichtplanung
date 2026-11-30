"""Reopen this project's local Demo199 run after fresh input and roster audits.

The fixed local pickle is an application-generated diagnostic, never an upload
format. No reference file, source dataset, optimizer or stored result is changed.
"""
import hashlib
import pickle
from math import isclose
import streamlit as st

from restaurant_planning.paths import ROOT, planning_database
from restaurant_planning.optimization.scenarios import prepare_scenario, scenario_revision, week_metrics
from restaurant_planning.optimization.c10_audit import errors, verify_rows
from restaurant_planning.optimization.replan_audit import audit_replan
from restaurant_planning.optimization.partial import finish
from .reference_metadata import scenario_metadata

PRESENTATION_PLAN=ROOT/'data/processed/saved_plans/demo199_2026-11-23.pkl'
PRESENTATION_MANIFEST=PRESENTATION_PLAN.with_name('manifest.json')
DIAGNOSTIC_PLAN=ROOT/'.pytest_cache/demo199_fresh_diagnostic.pkl'
SAVED_DEMO=PRESENTATION_PLAN if PRESENTATION_PLAN.is_file() else DIAGNOSTIC_PLAN


def load_saved_demo(*,build_candidates=False):
    if not SAVED_DEMO.is_file():
        raise ValueError('Der geprüfte Wochenplan des erweiterten Personalbestands fehlt. Es wird kein Ersatzplan geladen.')
    raw=SAVED_DEMO.read_bytes()
    if SAVED_DEMO==PRESENTATION_PLAN:
        try:
            manifest=__import__('json').loads(PRESENTATION_MANIFEST.read_text(encoding='utf-8'))
        except (OSError,ValueError) as error:
            raise ValueError('Das Prüfsummenmanifest des Demo199-Plans fehlt oder ist nicht lesbar.') from error
        if manifest.get('file')!=PRESENTATION_PLAN.name or manifest.get('sha256')!=hashlib.sha256(raw).hexdigest():
            raise ValueError('Die Prüfsumme des gespeicherten Demo199-Plans stimmt nicht mit dem Manifest überein.')
    try:
        saved,result=pickle.loads(raw)
        if saved['scenario_id']!='demo199' or result['scenario_id']!='demo199':
            raise ValueError('Der gespeicherte Plan gehört nicht zu erweiterten Personalbestand.')
        fresh=prepare_scenario(saved['start'],'demo199',strict=True,now=saved['now'],
                               _build_candidates=build_candidates)
        fresh['candidate_space_complete']=bool(build_candidates)
        if scenario_metadata(saved)!=scenario_metadata(fresh) or saved['forecast_method']!=fresh['forecast_method']:
            raise ValueError('Der gespeicherte Plan passt nicht zu Personalbestand, Woche, Nachfrage, Regeln oder Wochenkontext.')
        if len(fresh['employees'])!=199 or sum(i.startswith('SYN_') for i in fresh['employees'])!=26:
            raise ValueError('Der erweiterten Personalbestand-Personalbestand stimmt nicht überein.')
        assignments=result['assignments']
        if errors(fresh,assignments,check_contract=True) or verify_rows(fresh,assignments,result['coverage']):
            raise ValueError('Der gespeicherte erweiterten Personalbestand-Plan besteht die unabhängige Regel- und Besetzungsprüfung nicht.')
        # The existing weekly search can refine duty times beyond the initial
        # templates. Keep those independently audited original duties in the
        # repair universe, just as the regular reference loader does.
        known={a.key for a in fresh['assignments']}
        fresh['assignments'].extend(a for a in assignments if a.key not in known)
        checked=finish(fresh,assignments,result['method'],result['metrics']['seconds'])
        week_metrics(fresh,checked)
        if set(result.get('metrics',{}))!=set(checked.get('metrics',{})):
            raise ValueError('Der gespeicherte erweiterten Personalbestand-Lauf enthält unvollständige oder zusätzliche Kennzahlen.')
        if any(not isclose(float(checked['metrics'][key]),float(value),abs_tol=1e-7)
               for key,value in result['metrics'].items() if isinstance(value,(float,int))):
            raise ValueError('Die gespeicherten erweiterten Personalbestand-Kennzahlen stimmen nicht mit der unabhängigen Neuberechnung überein.')
        if result.get('coverage')!=checked.get('coverage') or result.get('employee_hours')!=checked.get('employee_hours'):
            raise ValueError('Der gespeicherte erweiterten Personalbestand-Nachweis stimmt nicht mit den tatsächlichen Diensten überein.')
        for key in ('coverage_ratio','required_staff_hours','covered_staff_hours','uncovered_staff_hours',
                    'staff_hours','wage_cost_eur','personnel_rule_violations'):
            if not isclose(checked['metrics'][key],result['metrics'][key],abs_tol=1e-7):
                raise ValueError('Die gespeicherten erweiterten Personalbestand-Kennzahlen stimmen nicht mit den tatsächlichen Diensten überein.')
        if not checked['complete'] or not result['complete']:
            raise ValueError('Der gespeicherte erweiterten Personalbestand-Lauf ist kein vollständig gedeckter Wochenplan.')
    except (KeyError,TypeError,AttributeError,pickle.UnpicklingError,EOFError,RuntimeError) as error:
        raise ValueError('Der lokale erweiterten Personalbestand-Lauf ist unvollständig oder nicht lesbar.') from error
    fresh['original_provenance']=dict(fresh['original_provenance'],saved_run_sha256=hashlib.sha256(raw).hexdigest())
    reopened=dict(result,metrics=checked['metrics'],saved_demo_used=True,saved_run_used=True,reference_plan_used=False,legally_released=False)
    from .planning import input_revision
    signature=('demo199',str(fresh['start'].date()),'random_forest',6,2,True,True,
               scenario_revision('demo199'),input_revision(planning_database()))
    return signature,fresh,reopened,None


@st.cache_data(show_spinner=False, max_entries=3)
def _cached_verified_saved_demo(path, artifact_sha, manifest_sha, input_revision, scenario_revision, build_candidates):
    """Reuse a verified run only while its archive and every planning input are unchanged."""
    return load_saved_demo(build_candidates=build_candidates)


def load_verified_saved_demo(*,build_candidates=False):
    if not SAVED_DEMO.is_file():
        raise ValueError('Der geprüfte Wochenplan des erweiterten Personalbestands fehlt.')
    from .planning import input_revision
    from restaurant_planning.optimization.scenarios import scenario_revision as current_scenario_revision
    manifest_sha=(hashlib.sha256(PRESENTATION_MANIFEST.read_bytes()).hexdigest()
                  if SAVED_DEMO==PRESENTATION_PLAN and PRESENTATION_MANIFEST.is_file() else '')
    return _cached_verified_saved_demo(
        str(SAVED_DEMO.resolve()),hashlib.sha256(SAVED_DEMO.read_bytes()).hexdigest(),manifest_sha,
        input_revision(),current_scenario_revision('demo199'),build_candidates)


def load_saved_demo_candidates():
    return load_verified_saved_demo(build_candidates=True)


def activate(state,cached):
    """Explicitly select the validated run and its exact planning settings."""
    from .state import remember_plan
    week=cached[1]['start'].date()
    prefs=state.setdefault('scenario_preferences',{}).setdefault('demo199',{})
    values=dict(week=week,method='random_forest',capacity=6,minimum=2,strict=True,replay=True,
                execution='Schnell-Demo')
    prefs.update(values)
    state['planning_area']='Wochenplan erstellen'
    # The scenario/week already defines these settings in the regular controls.
    # Do not mutate Streamlit widget state after rendering its button/radio.
    for key in ('demo199_week','demo199_method','demo199_capacity','demo199_minimum','demo199_strict','demo199_replay'):
        state.pop(key,None)
    remember_plan(state,'demo199',cached)
