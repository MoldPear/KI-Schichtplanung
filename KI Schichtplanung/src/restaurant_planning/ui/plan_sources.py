"""Scenario/week-aware defaults for plan editing, without deleting stored plans."""
from .manual_state import latest_plan


def matching_plan(state,owner):
    cached=latest_plan(state,owner)
    if not cached or not cached[2].get('metrics'): return None
    if cached[2].get('method') in ('cp_sat_repair','greedy_repair') or 'outage_uncovered_hours' in cached[2].get('metrics',{}):
        return None  # An earlier outage proposal is never a new automatic base plan.
    if cached[1].get('scenario_id',owner)!=owner: return None
    week=state.get('scenario_preferences',{}).get(owner,{}).get('week')
    if week is not None and str(week)[:10]!=cached[1]['start'].date().isoformat(): return None
    return cached


def source_description(cached):
    _,problem,result,_=cached
    origin='Schnell-Demo · gespeicherter automatischer Referenzplan' if result.get('reference_plan_used') else 'Automatischer Plan aus der Schichtplanung'
    return f"{origin} · Woche ab {problem['start']:%d.%m.%Y}"
