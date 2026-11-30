"""UI-only settings and preflight; optimization remains in the existing services."""
from datetime import timedelta
import streamlit as st
from restaurant_planning.paths import ROOT
from .forecast import load_bundle
from .progress import busy


def horizon():
    import pandas as pd
    path=ROOT/'models/demand_production.joblib'
    bundle=load_bundle(str(path),path.stat().st_mtime_ns)
    origin=pd.Timestamp(bundle['forecast_origin']).date()
    return origin,origin+timedelta(days=bundle['max_horizon_days']-1)


def week_issue(scenario,start):
    if start.weekday(): return 'Bitte einen Montag als Wochenbeginn wählen.'
    if scenario=='c10_173' and start.isoformat()!='2026-11-23':
        return 'Für den angepassten Personalbestand liegt nur die Woche 23.–29.11.2026 mit geprüfter Personalversion, Reserve, Zeitgutschriften und Randdiensten vor. Für andere Wochen fehlen passende datierte Personaleingaben.'
    if start<horizon()[0]: return 'Diese Woche liegt vor dem Modellstichtag. Bitte eine spätere Woche wählen.'
    return None


def preflight(start,scenario,**kwargs):
    from restaurant_planning.optimization.scenarios import prepare_scenario
    from restaurant_planning.optimization.c10_audit import errors
    issue=week_issue(scenario,start)
    if issue: raise ValueError(issue)
    problem=prepare_scenario(start,scenario,_build_candidates=False,**kwargs)
    invalid=errors(problem,[],check_contract=False)
    if invalid:
        raise ValueError('Die vorhandenen Personal- oder Randdienstdaten erfüllen die Planungsregeln für diese Woche nicht. Bitte die Szenariodaten prüfen. Details: '+str(invalid[:8]))
    from .planning_diagnostics import blocking_input_issues,issue_text
    issues=blocking_input_issues(problem)
    if issues: raise ValueError(issue_text(issues))
    return problem


def settings(scenario,preferences):
    st.subheader('Einstellungen')
    if scenario=='c10_173':
        st.info('Der angepasste Personalbestand nutzt die geprüfte Woche 23.–29.11.2026 mit festen Annahmen: Random Forest, sechs Bestellungen pro Personalstunde und Mindestbesetzung zwei. Vertragsuntergrenzen bleiben Sollziele.')
    else:
        methods=['random_forest','historical_mean']
        method=st.selectbox('Bedarfsmethode',methods,index=methods.index(preferences.get('method',methods[0])),
                            format_func=lambda x:'Random Forest' if x==methods[0] else 'Durchschnittsprognose',
                            key=scenario+'_method',disabled=busy(),help='Bestimmt die Bestellprognose und damit den Personalbedarf. Die Personalregeln bleiben gleich.')
        capacity=st.selectbox('Bestellungen pro Mitarbeiterstunde',[5,6,7,8],index=[5,6,7,8].index(preferences.get('capacity',6)),
                             key=scenario+'_capacity',disabled=busy(),help='Eine kleinere Produktivität führt zu höherem Personalbedarf.')
        minimum=st.number_input('Verbindliche Mindestbesetzung (Szenario)',min_value=2,value=preferences.get('minimum',2),step=1,
                                key=scenario+'_minimum',disabled=busy(),help='Mindestens so viele Personen werden während der Öffnung benötigt. Kasse und Küche werden zusätzlich geprüft.')
        strict=st.checkbox('Vertragliche Wochen-Untergrenzen zwingend erreichen',value=preferences.get('strict',scenario=='demo199'),
                           key=scenario+'_strict',disabled=busy(),help='Aktiviert eine feste Wochenuntergrenze statt eines Sollziels. Dadurch kann ein gültiger Plan schwieriger zu finden sein; Obergrenzen gelten immer.')
        replay=st.checkbox('Testwoche mit simuliertem Planungszeitpunkt wiederholen',value=preferences.get('replay',False),
                           key=scenario+'_replay',disabled=busy(),help='Verwendet einen Zeitpunkt vor der Testwoche. Vergangene Wochen sind damit ausschließlich Simulationen.')
        preferences.update(method=method,capacity=capacity,minimum=minimum,strict=strict,replay=replay)
    st.caption('Verfügbarkeit, Qualifikation, Arbeitszeitgrenzen, Pausen und Ruhezeiten bleiben verbindlich. Vollständige Nachbarwochen sind für eine betriebliche Freigabe erforderlich.')
