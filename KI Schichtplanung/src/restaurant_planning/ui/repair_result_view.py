"""Compact result and separate technical exports for the existing repair service."""
import json
import pandas as pd
import streamlit as st
from restaurant_planning.optimization.replan_service import payload,annotated_plan
from .replan_proposal import as_proposal,render
from .proposal_storage import save_proposal,saved_proposals
from .presentation import show_error
from .tables import display_table
from .theme import number


def technical(state,warm,result):
    st.subheader('Technische Nachweise und Exporte')
    display_table(pd.DataFrame([dict(Verfahren=r['method'],**r['metrics']) for r in (warm,result)]))
    display_table(pd.DataFrame(result['coverage']))
    display_table(pd.DataFrame(annotated_plan(state,result)))
    st.json({k:result[k] for k in ('solver_status','stage_diagnostics','audit','release_blockers') if k in result})
    st.download_button('Planvorschlag als JSON herunterladen',json.dumps(payload(state,as_proposal(result)),ensure_ascii=False,indent=2),
                       'planvorschlag.json','application/json')
    st.download_button('Besetzungsnachweis als CSV herunterladen',pd.DataFrame(result['coverage']).to_csv(index=False).encode('utf-8-sig'),
                       'besetzungsnachweis.csv','text/csv')
    from restaurant_planning.optimization.replan_service import write_scenario
    from restaurant_planning.paths import ROOT
    from datetime import datetime,timezone
    if st.button('Vollständigen Prüfbericht lokal speichern'):
        try:
            target=ROOT/'reports/phase4'/datetime.now(timezone.utc).strftime('ui_%Y%m%dT%H%M%S%fZ')
            write_scenario(state,[as_proposal(warm),as_proposal(result)],target)
            st.success('Prüfbericht lokal gespeichert.')
        except (ValueError,OSError) as error: show_error(error)
    saved=saved_proposals(state['problem'].get('scenario_id','legacy'))
    if saved:
        labels={r['id']:f"Planwoche {r['week']} · gespeichert {r['created'][:10]} · unbestätigter Vorschlag" for r in saved}
        chosen=st.selectbox('Gespeicherten Vorschlag einsehen',list(labels),format_func=labels.get)
        item=next(r for r in saved if r['id']==chosen)
        st.caption('Nur Nachweisansicht. Dieser Vorschlag wird nicht als aktueller Ausgangsplan verwendet.')
        st.download_button('Gespeicherten Vorschlag als JSON herunterladen',json.dumps(item['payload'],ensure_ascii=False,indent=2),'gespeicherter_planvorschlag.json','application/json')


def render_result(state,warm,result):
    source_result=result
    key='p4_result_technical'
    context=st.session_state.get('p4_result_view_context')
    if not context or context[0] is not state or context[1] is not result:
        st.session_state[key]=False
        st.session_state['p4_result_view_context']=(state,result)
    if st.session_state.get(key,False):
        if st.button('Zurück zum Planvorschlag'):
            st.session_state[key]=False; st.rerun()
        technical(state,warm,result)
        return
    result=as_proposal(result)
    render(state,result,st.session_state.get('_restaurant_labels',{}))
    from .replan_proposal import outcome
    if not outcome(state,result)['valid']:
        return
    m=result['metrics']
    st.caption('Nominale Plankosten des Vorschlags: '+number(m['wage_cost_eur'],2,' €')+
               ' · Änderung: '+number(m.get('cost_delta_eur'),2,' €')+'. Keine betriebliche Freigabe oder nachgewiesene Einsparung.')
    if st.button('Planvorschlag speichern',type='primary',width='stretch'):
        try:
            identifier=save_proposal(state,result)
            st.session_state.setdefault('_saved_repair_versions',{})[id(source_result)]={'result':source_result,'id':identifier}
            st.success('Planvorschlag lokal gespeichert · organisatorisch unbestätigt. Es wurde keine Datei heruntergeladen.')
        except (ValueError,OSError) as error: show_error(error)
    stored=st.session_state.get('_saved_repair_versions',{}).get(id(source_result))
    st.caption(('Speicherstand: lokal gespeichert.' if stored else 'Speicherstand: noch nicht lokal gespeichert.')+
               ' Der Ausgangsplan bleibt erhalten; keine betriebliche Freigabe.')
    if st.button('Technische Nachweise und Exporte öffnen'):
        st.session_state[key]=True; st.rerun()
