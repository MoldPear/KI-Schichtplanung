"""Final five-area UX regression tests. Fixtures and audits only; no search."""
from copy import deepcopy
from datetime import timedelta

import pytest
from streamlit.testing.v1 import AppTest

from test_replanning import repair_problem
from test_manual_planning import workspace, field
from test_optimization import shift, START
from restaurant_planning.optimization.domain import Assignment, Slot
from restaurant_planning.optimization.replanning import prepare_replan, _output
from restaurant_planning.ui.replan_proposal import outcome, changes
from restaurant_planning.ui import proposal_storage
from restaurant_planning.ui.plan_sources import matching_plan
from restaurant_planning.ui.state import preserve_page_inputs
from restaurant_planning.ui.reference_planning import load_reference


def incident(fixture, people=('E0',)):
    p, old=fixture
    begin,end=old[0].shift.start,old[0].shift.end
    return prepare_replan(p,old,{e:[(begin,end)] for e in people},begin-timedelta(hours=1))


@pytest.mark.parametrize('mode,status,hours,new_count',[
    ('none','Teilweise gedeckt',4,0),
    ('partial','Teilweise gedeckt',2,1),
    ('full','Vollständig gedeckt',0,1),
])
def test_recovery_counts_actual_net_coverage(repair_problem,mode,status,hours,new_count):
    state=incident(repair_problem)
    chosen=[repair_problem[1][1]]
    if mode!='none':
        chosen.append(Assignment('E2',shift(length=2 if mode=='partial' else 4),'KASSE'))
    summary=outcome(state,{'assignments':chosen})
    assert summary['status']==status
    assert summary['lost_staff']==4 and summary['remaining_staff']==hours
    assert summary['new_people']==new_count and summary['changed_people']==0
    assert sum(w['hours'] for w in summary['windows'])==hours


def test_preexisting_gaps_do_not_turn_recovered_incident_into_failure(repair_problem):
    p,old=repair_problem
    state=incident((p,old[:1]))
    summary=outcome(state,{'assignments':[Assignment('E2',old[0].shift,'KASSE')]})
    assert summary['status']=='Teilweise gedeckt'
    assert not summary['fully_covered']
    assert summary['remaining_staff']==summary['remaining_roles']==0


def test_two_sick_people_and_one_changed_existing_person_remain_partial(repair_problem):
    p,old=repair_problem
    existing=Assignment('E2',shift(hour=10,length=2),'KASSE')
    p['assignments'].append(existing)
    old=[*old,existing]
    state=incident((p,old),('E0','E1'))
    changed=Assignment('E2',shift(),'KUECHE')
    summary=outcome(state,{'assignments':[changed]})
    assert summary['new_people']==0 and summary['changed_people']==1
    assert summary['changed_duties']==1
    assert summary['status']=='Teilweise gedeckt' and summary['remaining_staff']==4
    assert summary['windows'] and any(w['role_gaps']['KASSE'] for w in summary['windows'])


def test_counts_each_changed_existing_duty_not_the_symmetric_key_delta(repair_problem):
    p,old=repair_problem
    first=Assignment('E2',shift(hour=8,length=2),'KASSE')
    second=Assignment('E2',shift(START+timedelta(days=1),hour=8,length=2),'KUECHE')
    p['assignments'].extend([first,second])
    original=[*old,first,second]
    state=incident((p,original))
    revised=[Assignment('E2',shift(hour=8,length=1),'KASSE'),
             Assignment('E2',shift(START+timedelta(days=1),hour=8,length=1),'KUECHE')]
    summary=outcome(state,{'assignments':[old[1],*revised]})
    assert summary['changed_people']==1 and summary['changed_duties']==2


def test_invalid_repair_is_not_reported_as_partial_success(repair_problem):
    state=incident(repair_problem)
    result={'assignments':repair_problem[1], 'status':'PARTIAL_NOT_RELEASABLE',
            'audit':{'errors':['coverage mismatch']}}
    summary=outcome(state,result)
    assert summary['status']=='Keine gültige Neuplanung gefunden' and not summary['valid']


def test_visible_scenario_names_and_descriptions_are_clear():
    from restaurant_planning.ui.scenario_overview import SCENARIO_LABELS,SCENARIO_DESCRIPTIONS
    assert SCENARIO_LABELS=={
        'original173':'Originalbestand – 173 Mitarbeitende',
        'c10_173':'Angepasster Personalbestand – 173 Mitarbeitende',
        'demo199':'Erweiterter Personalbestand – 199 Mitarbeitende',
    }
    assert all(SCENARIO_DESCRIPTIONS[key] for key in SCENARIO_LABELS)


@pytest.mark.parametrize('fully_replaced',[False,True])
def test_audited_multiple_absence_reports_partial_or_full_without_search(repair_problem,fully_replaced):
    state=incident(repair_problem,('E0','E1'))
    additions=[Assignment('E2',shift(),'KASSE')]
    if fully_replaced: additions.append(Assignment('E3',shift(),'KUECHE'))
    result=_output(state,[*repair_problem[1],*additions],'cp_sat_repair',0)
    assert not result['audit']['errors']
    summary=outcome(state,result)
    assert summary['status']==('Vollständig gedeckt' if fully_replaced else 'Teilweise gedeckt')
    assert summary['new_people']==len(additions) and summary['changed_people']==0
    assert summary['remaining_staff']==(0 if fully_replaced else 4)


def test_fabian_philipp_daria_regression_uses_actual_duties():
    _,p,result,_=load_reference('original173')
    ids={e.attributes['vorname']+' '+e.attributes['nachname']:i for i,e in p['employees'].items()}
    sick=[ids[n] for n in ('Fabian Cordes','Philipp Novak')]
    daria=ids['Daria Ludwig']
    # Isolated display regression, not a claimed optimizer outcome.
    affected=[next(a for a in result['assignments'] if a.employee==i) for i in sick]
    previous=next(a for a in result['assignments'] if a.employee==daria)
    replacement=Assignment(daria,previous.shift,'KUECHE' if previous.role=='KASSE' else 'KASSE')
    state=dict(problem=p,original=result['assignments'],boundary=[],
        absences={a.employee:[(a.shift.start,a.shift.end)] for a in affected},affected_keys={a.key for a in affected})
    proposed={'assignments':[a for a in result['assignments'] if a not in [*affected,previous]]+[replacement]}
    summary=outcome(state,proposed)
    assert summary['new_people']==0 and summary['changed_people']==1
    assert summary['remaining_staff']>0 and summary['status']!='Vollständig gedeckt'
    assert next(r for r in changes(state,proposed) if r['person']==daria)['before']==[previous]


def test_selected_person_without_affected_service_is_listed_explicitly(repair_problem):
    p,old=repair_problem
    begin,end=old[0].shift.start,old[0].shift.end
    state=prepare_replan(p,old,{'E0':[(begin,end)],'E2':[(begin,end)]},begin-timedelta(hours=1))
    assert state['absences'].keys()=={'E0','E2'}
    assert state['affected_keys'] and all(a.employee=='E0' for a in old if a.key in state['affected_keys'])
    result=_output(state,old,'cp_sat_repair',0)
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.replan_proposal import render
render(*st.session_state['fixture'])
''')
    app.session_state['fixture']=(state,result,{'F03':'Restaurant Mitte'})
    app.run()
    shown='\n'.join(x.value for x in [*app.markdown,*app.caption,*app.info,*app.subheader])
    assert '**Test E2**' in shown
    assert 'Kein geplanter Dienst im Ausfallzeitraum betroffen' in shown
    assert not app.exception


def test_audited_local_proposal_is_separate_unconfirmed_and_exportable(repair_problem,tmp_path):
    state=incident(repair_problem)
    result=_output(state,repair_problem[1],'cp_sat_repair',0)
    before=deepcopy((state,result))
    path=tmp_path/'proposals.sqlite'
    identifier=proposal_storage.save_proposal(state,result,path)
    saved=proposal_storage.saved_proposals('legacy',path)
    assert len(saved)==1 and saved[0]['id']==identifier
    assert not proposal_storage.saved_proposals('c10_173',path)
    data=saved[0]['payload']
    assert data['document_type']=='unconfirmed_plan_proposal'
    assert not data['organizationally_confirmed'] and not data['legally_released']
    assert (state,result)==before
    invalid=dict(result,assignments=[*result['assignments'],result['assignments'][0]])
    with pytest.raises(ValueError): proposal_storage.save_proposal(state,invalid,path)
    assert len(proposal_storage.saved_proposals('legacy',path))==1


def test_normal_repair_has_no_technical_exports_and_save_keeps_proposal_status(repair_problem,tmp_path,monkeypatch):
    state=incident(repair_problem)
    result=_output(state,repair_problem[1],'cp_sat_repair',0)
    monkeypatch.setattr(proposal_storage,'STORE',tmp_path/'proposals.sqlite')
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.repair_result_view import render_result
render_result(*st.session_state['fixture'])
''')
    app.session_state['fixture']=(state,result,result)
    app.run()
    assert not app.exception and not app.json and not app.dataframe
    assert not app.get('download_button') and not app.get('arrow_vega_lite_chart')
    field(app,'button','Planvorschlag speichern').click().run()
    assert not app.exception and any('lokal gespeichert' in s.value for s in app.success)
    assert not proposal_storage.saved_proposals('legacy')[0]['payload']['organizationally_confirmed']
    field(app,'button','Technische Nachweise und Exporte öffnen').click().run()
    assert not app.exception and app.dataframe and len(app.get('download_button'))==3
    field(app,'button','Zurück zum Planvorschlag').click().run()
    assert not app.exception and not app.dataframe and not app.get('download_button')


def test_previous_repairs_never_become_automatic_base(repair_problem):
    p,old=repair_problem
    result=_output(incident(repair_problem),old,'cp_sat_repair',0)
    state={'active_scenario':'original173','manual_latest_plans':{'original173':('sig',p,result,None)}}
    assert matching_plan(state,'original173') is None
    result['method']='manual_snapshot'
    assert matching_plan(state,'original173') is None


def test_return_to_workflow_requires_explicit_alternative_selection():
    state={'active_scenario':'original173','_active_view':'Ausfall-Neuplanung','p4_other_original173':True,'p4_source':'old'}
    preserve_page_inputs(state,'Manuelle Anpassung')
    preserve_page_inputs(state,'Ausfall-Neuplanung')
    assert not state['p4_other_original173'] and 'p4_source' not in state


def test_empty_candidates_and_stale_focus_leave_advanced_edit_accessible(workspace):
    w=workspace
    for e in w.problem['employees'].values(): e.details['Verfügbarkeit']=[]
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.manual import render_manual
render_manual('Alle',{'F03':'Restaurant Mitte'})
''')
    app.session_state['active_scenario']=w.owner
    app.session_state['manual_latest_plans']={w.owner:('signature',w.problem,w.original,None)}
    app.session_state['_manual_gap_focus']={'owner':'c10_173','week':'2020-01-01','problem':{},'branch':'F01','start':'2020-01-01'}
    app.run()
    assert not app.exception and any('Keine geeignete Person verfügbar' in i.value for i in app.info)
    assert not any(s.label=='Person für neuen Dienst' for s in app.selectbox)
    field(app,'button','Erweiterte Dienstbearbeitung öffnen').click().run()
    assert not app.exception and field(app,'radio','Änderung')
    # Explicitly named plan versions may be saved before any manual duty edit.
    assert not field(app,'button','Planvorschlag speichern').disabled


def test_no_gap_branch_and_day_stay_selected_and_plan_change_resets_edit(workspace):
    from restaurant_planning.optimization.partial import finish
    w=workspace
    slot=w.problem['slots'][0]
    tuesday=slot.start+timedelta(days=1)
    w.problem['slots'].extend([
        Slot('F01',slot.start,slot.end,0,0,{}),
        Slot('F03',tuesday,tuesday+timedelta(minutes=15),0,0,{})])
    w.original=finish(w.problem,w.original['assignments'],'fixture',0)
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.manual import render_manual
render_manual('Alle',{'F01':'Restaurant Nord','F03':'Restaurant Mitte'})
''')
    app.session_state['active_scenario']=w.owner
    app.session_state['manual_latest_plans']={w.owner:('signature',w.problem,w.original,None)}
    app.run()
    field(app,'selectbox','Restaurant der offenen Besetzungen').select('F01').run()
    assert not app.exception
    assert field(app,'selectbox','Restaurant der offenen Besetzungen').value=='F01'
    assert not any(s.label=='Offenen Personalbedarf auswählen' for s in app.selectbox)
    field(app,'selectbox','Restaurant der offenen Besetzungen').select('F03').run()
    field(app,'selectbox','Tag der offenen Besetzungen').select(tuesday.date()).run()
    assert not app.exception
    assert field(app,'selectbox','Tag der offenen Besetzungen').value==tuesday.date()
    assert not any(s.label=='Offenen Personalbedarf auswählen' for s in app.selectbox)
    # An unrelated new plan must not inherit a draft's advanced-edit state.
    app.session_state['manual_edit_mode']='Weitere Bearbeitungsmöglichkeiten'
    # New result with the same prepared problem: result identity must also reset
    # an explicitly selected older version, not just a new problem object.
    app.session_state['manual_other_'+w.owner]=True
    p=w.problem
    result=finish(p,[*w.original['assignments'],next(a for a in p['assignments'] if a.employee=='E1' and a.role=='KUECHE')],'fixture',0)
    app.session_state['manual_latest_plans']={w.owner:('different-plan',p,result,None)}
    app.run()
    assert not app.exception
    assert not app.session_state['manual_other_'+w.owner]
    assert field(app,'radio','Bearbeitungsweg').value=='Offene Besetzung schließen'
    assert not any(s.label=='Offenen Personalbedarf auswählen' for s in app.selectbox)


def test_primary_manual_save_keeps_named_baseline_and_applied_change(workspace,tmp_path,monkeypatch):
    from restaurant_planning.ui import manual_state
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'manual.sqlite')
    w=workspace
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.manual import render_manual
render_manual('Alle',{'F03':'Restaurant Mitte'})
''')
    app.session_state['active_scenario']=w.owner
    app.session_state['manual_latest_plans']={w.owner:('signature',w.problem,w.original,None)}
    app.run()
    assert not field(app,'button','Planvorschlag speichern').disabled
    field(app,'checkbox','Angezeigte Auswirkungen bestätigen').check().run()
    field(app,'button','Änderung übernehmen').click().run()
    assert not app.exception and not field(app,'button','Planvorschlag speichern').disabled
    field(app,'button','Planvorschlag speichern').click().run()
    assert not app.exception and any('lokal gespeichert' in s.value for s in app.success)
    saved=manual_state.saved_plan_catalog(w.owner)
    assert len(saved)==1
    loaded=manual_state.open_workspace({},w.owner,saved[0]['id'])
    assert loaded.changes==1 and loaded.result['complete']
    assert not loaded.export_result()['organizationally_confirmed']
    assert any(b.proto.label=='Excel-Datei der Arbeitsversion herunterladen' for b in app.get('download_button'))
