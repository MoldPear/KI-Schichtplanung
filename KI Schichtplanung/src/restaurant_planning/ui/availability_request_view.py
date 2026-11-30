"""Document enquiries and evidence without promising or scheduling a person."""
from datetime import datetime
import json
import pandas as pd
import streamlit as st

from . import availability_requests as requests
from .manual_state import save_workspace
from .replan_proposal import duty_text,interval,local
from .tables import show_table
from .presentation import show_error


def render(workspace,need,direct_people):
    key=f'availability_{workspace.id}_{workspace.changes}_{need["index"]}'
    with st.expander('Verfügbarkeitsanfragen und Bestätigungsnachweise'):
        flash=st.session_state.pop(key+'_flash',None)
        if flash: st.success(flash)
        st.warning('Diese Funktion dokumentiert Anfragen und Nachweise. Sie verändert weder Verfügbarkeit noch Urlaub, Gutschriften oder Dienstplan. Auch eine dokumentierte Bestätigung macht den Einsatz hier noch nicht einplanbar.')
        st.caption('Eine sichere Übernahme bestätigter Änderungen mit Abwesenheits- und Gutschriftenabgleich ist noch nicht implementiert. Es werden keine Nachrichten versendet.')
        st.caption('Die Vorprüfung nutzt den hinterlegten Planungsstand. Aktuelle Ankündigungsfristen und die organisatorische Zulässigkeit einer kurzfristigen Änderung müssen vor einem tatsächlichen Einsatz erneut geprüft werden.')
        if st.button('Mögliche Verfügbarkeitsanfragen prüfen',key=key+'_check'):
            with st.spinner('Vorhandene Dienstvorlagen und Personalregeln prüfen …'):
                st.session_state[key+'_diagnosis']=requests.diagnose(workspace,need,direct_people)
        diagnosis=st.session_state.get(key+'_diagnosis')
        if diagnosis:
            options=diagnosis['requestable']
            st.caption(f"Vorprüfung anhand von {diagnosis['templates_checked']} vorhandenen Dienstvorlagen. Es handelt sich um eine begrenzte Prüfung konkreter Dienste, nicht um eine Zusage oder vollständige Suche nach allen Einsatzmöglichkeiten.")
            if options:
                st.markdown('**B · Verfügbarkeitsänderung wäre zunächst abzustimmen**')
                names={i:workspace.problem['employees'][o['assignment'].employee].attributes['vorname']+' '+workspace.problem['employees'][o['assignment'].employee].attributes['nachname']+' · '+duty_text(o['assignment']) for i,o in enumerate(options)}
                index=st.selectbox('Person für Verfügbarkeitsanfrage',list(names),format_func=names.get,key=key+'_person')
                option=options[index]
                st.write('Vorhandene Einschränkung: '+option['restriction'])
                st.caption(option['reason']+' Andere implementierte Personalregeln bestehen diese diagnostische Vorprüfung; der Einsatz ist weiterhin nicht freigegeben.')
                actor=st.text_input('Anfrage dokumentiert durch',key=key+'_actor')
                reason=st.text_input('Grund der gewünschten Verfügbarkeitsänderung',key=key+'_reason')
                if st.button('Verfügbarkeitsänderung anfragen',key=key+'_request'):
                    try:
                        new_id=requests.create_request(workspace,option['assignment'],reason=reason,requested_by=actor)
                        save_workspace(workspace)
                        st.session_state[key+'_record']=new_id
                        st.success('Anfrage in der Arbeitsversion dokumentiert. Nicht versendet und nicht eingeplant.')
                    except (ValueError,OSError) as error: show_error(error)
            else: st.info('Keine reine Verfügbarkeitsanfrage unter den geprüften Dienstvorlagen möglich.')
            with st.expander('C · Für die geprüften Dienste nicht einsetzbar'):
                rows=[]
                for item in diagnosis['blocked']:
                    e=workspace.problem['employees'][item['person']]
                    rows.append({'Mitarbeitende':e.attributes['vorname']+' '+e.attributes['nachname'],'Einschränkung':item['reason']})
                show_table(pd.DataFrame(rows))
                st.caption('Genehmigte Abwesenheiten und Urlaubsgutschriften bleiben geschützt. Eine einvernehmliche Urlaubsänderung kann mit dieser Funktion nicht wirksam umgesetzt werden.')
        recorded=requests.records(workspace)
        if not recorded: return
        st.markdown('**Dokumentierte Anfragen dieser Arbeitsversion**')
        labels={r['id']:workspace.problem['employees'][r['assignment'].employee].attributes['vorname']+' '+workspace.problem['employees'][r['assignment'].employee].attributes['nachname']+' · '+interval(r['assignment'].shift.start,r['assignment'].shift.end)+' · '+requests.STATUSES[r['status']] for r in recorded}
        identifier=st.selectbox('Dokumentierte Anfrage',list(labels),format_func=labels.get,key=key+'_record')
        row=next(r for r in recorded if r['id']==identifier)
        st.write(requests.STATUSES[row['status']])
        st.write('Angefragter Dienst: '+duty_text(row['assignment']))
        st.caption('Vorhandene Einschränkung: '+row['restriction'])
        st.caption('Grund: '+row['reason']+' · Dokumentiert durch: '+row['requested_by']+' · Einsetzbar aufgrund dieser Anfrage: nein')
        decision_key=key+'_'+identifier
        if row['status']!='rejected':
            decision=st.radio('Nachweis erfassen',['Bestätigung dokumentieren','Ablehnung dokumentieren'],horizontal=True,key=decision_key+'_decision')
            responsible=st.text_input('Verantwortliche Freigabe / Entscheidung durch',key=decision_key+'_responsible')
            note=st.text_input('Begründung / Entscheidungsnachweis',key=decision_key+'_note')
            employee_confirmed=manager_confirmed=False; evidence=''; confirmed_at=None
            if decision=='Bestätigung dokumentieren':
                employee_confirmed=st.checkbox('Tatsächliche Zustimmung der betroffenen Person zu Zeitraum und Aufgabe liegt vor',key=decision_key+'_employee')
                manager_confirmed=st.checkbox('Verantwortliche organisatorische Freigabe liegt vor',key=decision_key+'_manager')
                evidence=st.text_input('Nachweis der Mitarbeiterzustimmung',key=decision_key+'_evidence',help='Zum Beispiel eine nachvollziehbare Gesprächsnotiz oder ein vorhandener schriftlicher Nachweis. Die Anwendung überprüft diesen Nachweis nicht automatisch.')
                a,b=st.columns(2)
                day=a.date_input('Tatsächliches Bestätigungsdatum',value=None,key=decision_key+'_day',format='DD.MM.YYYY')
                time=b.time_input('Tatsächliche Bestätigungszeit (Ortszeit)',value=None,key=decision_key+'_time')
                if day is not None and time is not None: confirmed_at=datetime.combine(day,time)
            if st.button('Entscheidung dokumentieren',key=decision_key+'_save_decision'):
                try:
                    requests.record_decision(workspace,identifier,'confirmed' if decision=='Bestätigung dokumentieren' else 'rejected',responsible=responsible,note=note,
                        employee_confirmed=employee_confirmed,manager_confirmed=manager_confirmed,employee_evidence=evidence,confirmed_at=confirmed_at)
                    save_workspace(workspace)
                    st.session_state[key+'_flash']='Entscheidung dokumentiert. Verfügbarkeit und Dienstplan bleiben unverändert.'
                    st.rerun()
                except (ValueError,OSError) as error: show_error(error)
        with st.expander('Nachweisverlauf'):
            history=requests.records(workspace)
            item=next(r for r in history if r['id']==identifier)
            show_table(pd.DataFrame([{'Zeitpunkt (Ortszeit)':local(datetime.fromisoformat(e['at'])).strftime('%d.%m.%Y %H:%M'),
                'Entscheidung':requests.STATUSES[e['action']],'Verantwortlich':e['by'],'Begründung':e.get('note',row['reason'])} for e in item['history']]))
        st.download_button('Anfragen und Nachweise als JSON',json.dumps(requests.export_records(workspace),ensure_ascii=False,indent=2),
                           'verfuegbarkeitsanfragen.json','application/json',key=key+'_export')
