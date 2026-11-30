"""Technical feasibility never implies consent or an availability override."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import json

import pytest
from streamlit.testing.v1 import AppTest

from test_manual_planning import workspace,addition,field
from test_replanning import repair_problem
from test_optimization import shift
from restaurant_planning.optimization.domain import Assignment,Shift
from restaurant_planning.optimization.replan_audit import comparison
from restaurant_planning.ui import availability_requests as requests,manual_state
from restaurant_planning.ui.manual_options import suitable_assignments,open_needs
from restaurant_planning.ui.replan_proposal import changes,as_proposal,coverage_effect,interval,render,duty_rows
from restaurant_planning.ui.reference_planning import load_reference


@pytest.fixture
def unavailable(workspace):
    w=workspace
    for person in ('E1','E2','E3'): w.problem['employees'][person].details['Verfügbarkeit']=[]
    return w


def test_a_b_c_and_diagnostic_copy_leave_every_original_unchanged(unavailable):
    w=unavailable
    w.problem['employees']['E2'].details['Qualifikationen']=[]
    w.problem['employees']['E3'].attributes['flex_obergrenze_stunden']=1
    before=deepcopy((w.problem,w.original,w.result))
    report=requests.diagnose(w,open_needs(w)[0])
    assert {o['assignment'].employee for o in report['requestable']}=={'E1'}
    assert {'E2','E3'}.issubset({o['person'] for o in report['blocked']})
    assert not report['usable']
    assert not suitable_assignments(w,open_needs(w)[0])[0]
    assert (w.problem,w.original,w.result)==before
    with pytest.raises(ValueError): w.preview(new=report['requestable'][0]['assignment'])


def test_request_confirmation_and_denial_are_records_not_assignments(unavailable,tmp_path):
    w=unavailable; a=addition(w)
    before=deepcopy((w.problem,w.original,w.result,w.history))
    identifier=requests.create_request(w,a,reason='Freiwilliger Zusatzeinsatz erbeten',requested_by='Filialleitung')
    assert requests.records(w)[0]['status']=='requested'
    assert not w.changes and not w.released
    requests.record_decision(w,identifier,'confirmed',responsible='Verantwortliche Leitung',note='Rückmeldung dokumentiert',
        employee_confirmed=True,manager_confirmed=True,employee_evidence='Gesprächsnotiz mit betroffener Person',
        confirmed_at=datetime(2026,11,15,12))
    assert requests.records(w)[0]['status']=='confirmed'
    assert not requests.records(w)[0]['usable']
    assert not w.export_result()['organizationally_confirmed']
    assert not suitable_assignments(w,open_needs(w)[0])[0]
    with pytest.raises(ValueError): w.apply(new=a,confirmed=True)
    target=tmp_path/'requests.sqlite'
    manual_state.save_workspace(w,target)
    reloaded=manual_state.open_workspace({},w.owner,w.id,target)
    assert requests.records(reloaded)==requests.records(w)
    data=requests.export_records(reloaded)
    assert not data['operational_changes_supported'] and not data['organizationally_confirmed_plan']
    assert json.loads(json.dumps(data))['requests'][0]['status']=='confirmed'
    requests.record_decision(w,identifier,'rejected',responsible='Leitung',note='Zustimmung zurückgenommen')
    assert requests.records(w)[0]['status']=='rejected'
    assert [h['action'] for h in requests.records(w)[0]['history']]==['requested','confirmed','rejected']
    with pytest.raises(ValueError,match='abgelehnt'):
        requests.record_decision(w,identifier,'confirmed',responsible='Leitung',note='Nochmals',employee_confirmed=True,
            manager_confirmed=True,employee_evidence='Notiz',confirmed_at=datetime(2026,11,15))
    assert (w.problem,w.original,w.result,w.history)==before


@pytest.mark.parametrize('missing',['employee','manager','evidence','date','responsible','note','future','not_boolean'])
def test_incomplete_confirmation_is_rejected_without_a_state_change(unavailable,missing):
    w=unavailable
    identifier=requests.create_request(w,addition(w),reason='Zusatzdienst',requested_by='Leitung')
    before=deepcopy(requests.records(w))
    values=dict(responsible='Leitung',note='Geprüft',employee_confirmed=True,manager_confirmed=True,
                employee_evidence='Vorliegende Gesprächsnotiz',confirmed_at=datetime(2026,11,15))
    if missing=='employee': values['employee_confirmed']=False
    elif missing=='manager': values['manager_confirmed']=False
    elif missing=='evidence': values['employee_evidence']=''
    elif missing=='date': values['confirmed_at']=None
    elif missing=='responsible': values['responsible']=''
    elif missing=='note': values['note']=''
    elif missing=='future': values['confirmed_at']=datetime.now(timezone.utc)+timedelta(days=2)
    else: values['employee_confirmed']='Ja'
    with pytest.raises(ValueError): requests.record_decision(w,identifier,'confirmed',**values)
    assert requests.records(w)==before
    assert not suitable_assignments(w,open_needs(w)[0])[0]


def test_approved_leave_and_credit_limits_cannot_be_requested_away(unavailable):
    from restaurant_planning.optimization.c10_rules import profile
    w=unavailable; a=addition(w)
    w.problem['employees']['E1'].details['Abwesenheiten']=[dict(von=a.shift.start.date().isoformat(),bis=a.shift.end.date().isoformat(),status='Genehmigt',art='Urlaub')]
    before=deepcopy(w.problem)
    assert requests.assess(w,a)['category']=='C'
    with pytest.raises(ValueError): requests.create_request(w,a,reason='Urlaub aufheben',requested_by='Leitung')
    assert w.problem==before
    del w.problem['employees']['E1'].details['Abwesenheiten']
    w.problem['policy']=profile(w.problem['policy'])
    w.problem['context'].leave_credits['E1']=40*60
    assert requests.assess(w,a)['category']=='C'
    assert w.problem['context'].leave_credits['E1']==40*60


def test_direct_candidate_still_requires_real_organizational_approval(workspace):
    w=workspace; a=addition(w)
    assert requests.assess(w,a)['category']=='A'
    w.apply(new=a,confirmed=True)
    w.release()
    assert w.released and not w.export_result()['organizationally_confirmed']
    assert 'Zustimmung nicht dokumentiert' in w.status
    assert 'Bestätigung' not in w.history[0]['reason']


def test_philipp_novak_lisa_winkler_before_after_uses_actual_reference_data():
    _,p,r,_=load_reference('original173')
    philipp=next(a for a in r['assignments'] if a.employee=='M0001' and a.shift.start.date()==p['start'].date())
    lisa=next(a for a in r['assignments'] if a.employee=='M0010' and a.shift.start.date()==p['start'].date())
    assert (philipp.shift.start.hour,philipp.shift.start.minute,philipp.shift.end.hour)==(15,30,23)
    assert (lisa.shift.start.hour,lisa.shift.end.hour,lisa.role)==(17,23,'KASSE')
    # Isolated display example from the user's proposal, not a fabricated solver result.
    new=Assignment(lisa.employee,Shift('presentation_fixture','F01',lisa.shift.start-timedelta(hours=1),lisa.shift.end,lisa.shift.breaks),'KUECHE')
    state=dict(problem=p,original=r['assignments'],boundary=[],absences={philipp.employee:[(philipp.shift.start,philipp.shift.end)]},affected_keys={philipp.key})
    proposed=as_proposal(dict(assignments=[a for a in r['assignments'] if a not in (philipp,lisa)]+[new]))
    records=changes(state,proposed)
    row=next(v for v in records if v['person']==lisa.employee)
    assert row['kind']=='Dienst geändert – bereits eingeplant' and row['net_delta']==1
    assert any('Rollenwechsel: Kasse → Küche' in v for v in row['highlights'])
    assert not any(v['kind']=='Neu eingeplante Person' for v in records)
    assert not coverage_effect(state,proposed)['complete']
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.replan_proposal import render
render(*st.session_state['fixture'])
''')
    app.session_state['fixture']=(state,proposed,{'F01':'Restaurant Nord'})
    app.run()
    assert not app.exception
    text='\n'.join(v.value for v in [*app.markdown,*app.caption,*app.warning,*app.subheader])
    assert 'Philipp Novak' in text and 'Lisa Winkler' in text
    assert '17:00' in text and '16:00' in text and '23:00' in text
    assert '+1,00 Stunden' in text and 'Rollenwechsel: Kasse → Küche' in text
    assert 'nicht dokumentiert' in text and 'Teilweise gedeckt' in text
    assert 'start_utc' not in text and 'presentation_fixture' not in text and 'M0010' not in text


def test_role_swap_without_more_staff_is_not_reported_as_resolved(repair_problem):
    p,old=repair_problem
    # Both original roles were covered; switching the cashier to kitchen opens a till gap.
    changed=next(a for a in p['assignments'] if a.employee=='E0' and a.role=='KUECHE')
    state=dict(problem=p,original=old,boundary=[],absences={},affected_keys=set())
    result=as_proposal(dict(assignments=[changed,old[1]],complete=True))
    effect=coverage_effect(state,result)
    assert not effect['complete'] and effect['new_gaps']
    assert effect['metrics']['uncovered_staff_hours']==0
    assert effect['metrics']['remaining_role_gap_hours']>0


def test_normal_duty_view_is_local_and_has_no_internal_keys():
    from restaurant_planning.ui.replan_proposal import local
    begin=datetime(2026,11,23,14,30,tzinfo=timezone.utc)
    assert interval(begin,begin+timedelta(hours=2))=='23.11.2026 · 15:30–17:30'
    assert local(begin).hour==15 and local(begin).tzinfo is None


def test_request_ui_records_only_in_separate_workspace(unavailable,monkeypatch,tmp_path):
    w=unavailable
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'requests_ui.sqlite')
    before=deepcopy((w.problem,w.result,w.original))
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.availability_request_view import render
from restaurant_planning.ui.manual_options import open_needs
w=st.session_state['workspace']
render(w,open_needs(w)[0],[])
''')
    app.session_state['workspace']=w
    app.run()
    field(app,'button','Mögliche Verfügbarkeitsanfragen prüfen').click().run()
    field(app,'text_input','Anfrage dokumentiert durch').set_value('Leitung')
    field(app,'text_input','Grund der gewünschten Verfügbarkeitsänderung').set_value('Freiwilliger Zusatzdienst')
    field(app,'button','Verfügbarkeitsänderung anfragen').click().run()
    assert not app.exception and not app.error
    assert requests.records(w)[0]['status']=='requested'
    field(app,'button','Entscheidung dokumentieren').click().run()
    assert app.error and requests.records(w)[0]['status']=='requested'
    field(app,'radio','Nachweis erfassen').set_value('Ablehnung dokumentieren').run()
    field(app,'text_input','Verantwortliche Freigabe / Entscheidung durch').set_value('Leitung')
    field(app,'text_input','Begründung / Entscheidungsnachweis').set_value('Person hat abgesagt')
    field(app,'button','Entscheidung dokumentieren').click().run()
    assert not app.exception and not app.error
    assert requests.records(w)[0]['status']=='rejected'
    assert (w.problem,w.result,w.original)==before
    assert not w.changes


def test_confirmation_form_is_not_reused_for_another_person(unavailable,monkeypatch,tmp_path):
    w=unavailable
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'isolated_decisions.sqlite')
    first=requests.create_request(w,addition(w,'E1'),reason='Zusatzdienst 1',requested_by='Leitung')
    second=requests.create_request(w,addition(w,'E2'),reason='Zusatzdienst 2',requested_by='Leitung')
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.availability_request_view import render
from restaurant_planning.ui.manual_options import open_needs
w=st.session_state['workspace']
render(w,open_needs(w)[0],[])
''')
    app.session_state['workspace']=w
    app.run()
    field(app,'checkbox','Tatsächliche Zustimmung der betroffenen Person zu Zeitraum und Aufgabe liegt vor').check()
    field(app,'checkbox','Verantwortliche organisatorische Freigabe liegt vor').check()
    field(app,'text_input','Verantwortliche Freigabe / Entscheidung durch').set_value('Leitung')
    field(app,'text_input','Begründung / Entscheidungsnachweis').set_value('Dokumentierter Rückruf')
    field(app,'text_input','Nachweis der Mitarbeiterzustimmung').set_value('Notiz zu E1')
    field(app,'date_input','Tatsächliches Bestätigungsdatum').set_value(datetime(2026,11,15).date())
    field(app,'time_input','Tatsächliche Bestätigungszeit (Ortszeit)').set_value(datetime(2026,11,15,12).time())
    field(app,'button','Entscheidung dokumentieren').click().run()
    assert not app.exception and not app.error
    assert next(r for r in requests.records(w) if r['id']==first)['status']=='confirmed'
    field(app,'selectbox','Dokumentierte Anfrage').select(second).run()
    assert not field(app,'checkbox','Tatsächliche Zustimmung der betroffenen Person zu Zeitraum und Aufgabe liegt vor').value
    assert not field(app,'checkbox','Verantwortliche organisatorische Freigabe liegt vor').value
    assert field(app,'text_input','Nachweis der Mitarbeiterzustimmung').value==''
    assert field(app,'date_input','Tatsächliches Bestätigungsdatum').value is None
    field(app,'button','Entscheidung dokumentieren').click().run()
    assert app.error and next(r for r in requests.records(w) if r['id']==second)['status']=='requested'
    assert not suitable_assignments(w,open_needs(w)[0])[0]


def test_proposal_metadata_does_not_change_audited_technical_result(repair_problem):
    from restaurant_planning.optimization.replanning import prepare_replan,_output
    from restaurant_planning.optimization.replan_audit import audit_replan
    from restaurant_planning.optimization.replan_service import payload
    p,old=repair_problem
    absent=old[0]
    state=prepare_replan(p,old,{absent.employee:[(absent.shift.start,absent.shift.end)]},absent.shift.start-timedelta(hours=2))
    result=_output(state,old,'fixture',0)
    before=deepcopy(result)
    marked=as_proposal(result)
    assert result==before and marked['metrics']==before['metrics']
    assert not audit_replan(state,marked)['errors']
    assert marked['organizationally_confirmed'] is False and marked['legally_released'] is False
    exported=payload(state,marked)
    assert exported['organizational_status']=='unconfirmed_proposal'
    assert not exported['employee_consent_documented'] and not exported['management_approval_documented']
    unsupported=dict(marked,employee_consent_documented=True,management_approval_documented=True)
    safe=as_proposal(unsupported)
    assert not safe['employee_consent_documented'] and not safe['management_approval_documented']
