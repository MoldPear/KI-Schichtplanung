"""Navigation callbacks carry an explicit plan identity into editing."""
import streamlit as st


def open_branch(branch, owner):
    st.session_state['_restaurant_focus']=branch
    st.session_state[owner+'_result_branch']=branch
    st.session_state['navigation']='Schichtplanung'
    st.session_state['planning_area']='Wochenplan erstellen'
    cached=st.session_state.get('manual_latest_plans',{}).get(owner)
    if cached:
        from .manual_state import for_plan
        draft=for_plan(st.session_state,owner,cached)
        if draft and (draft.changes or draft.released):
            st.session_state[f'plan_version_{draft.id}']='Manuelle Arbeitsversion'
    if cached and cached[2].get('reference_plan_used'):
        st.session_state[owner+'_execution']='Schnell-Demo'
        st.session_state.setdefault('scenario_preferences',{}).setdefault(owner,{})['execution']='Schnell-Demo'


def edit_gap(problem, result, branch, start):
    owner=problem['scenario_id']
    st.session_state['manual_other_'+owner]=False
    st.session_state.pop('manual_source_'+owner,None)
    st.session_state['manual_edit_mode']='Offene Besetzung schließen'
    st.session_state['_manual_gap_focus']={
        'owner':owner,'week':problem['start'].date().isoformat(),
        'branch':branch,'start':start.isoformat(),
        'problem':problem,'result':result}
    st.session_state['_restaurant_focus']=branch
    st.session_state['navigation']='Plan anpassen & Ausfälle'
    st.session_state['edit_view']='Manuelle Anpassung'


def focus_gap(key, branch, day):
    st.session_state[key]=(branch,day)
