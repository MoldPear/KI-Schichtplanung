"""Gap-first editing, exact eligibility and compact evaluation; no solver runs."""
from copy import deepcopy
from datetime import timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from test_replanning import repair_problem
from test_manual_planning import workspace, addition, field
from restaurant_planning.ui.manual_options import open_needs, suitable_assignments
from restaurant_planning.ui import manual_state
from restaurant_planning.paths import ROOT


def test_gap_filter_role_selection_apply_refresh_save_export(workspace, tmp_path):
    w=workspace
    before=deepcopy((w.problem,w.original))
    needs=open_needs(w)
    assert len(needs)==1 and len(needs[0]['indices'])==16
    assert [n['slot'].start for n in needs]==sorted(n['slot'].start for n in needs)
    assert not open_needs(w,'F01')
    assert open_needs(w,'F03',w.problem['start'].date())==needs
    options,_=suitable_assignments(w,needs[0])
    assert {a.employee for a in options}=={'E1','E2','E3'}
    assert {a.role for a in options}=={'KUECHE'}
    for a in options:
        w.preview(new=a)
    with pytest.raises(ValueError): w.apply(new=options[0])
    w.apply(new=options[0],confirmed=True)
    assert not open_needs(w)
    # Working changes affect subsequent options, even for direct editing.
    options2,_=suitable_assignments(w)
    assert options[0].employee not in {a.employee for a in options2}
    path=tmp_path/'draft.sqlite'
    manual_state.save_workspace(w,path)
    loaded=manual_state.open_workspace({},w.owner,w.id,path)
    from restaurant_planning.optimization.service import export_excel
    book=load_workbook(BytesIO(export_excel(loaded.problem,loaded.export_result())))
    assert 'Hinweise' in book.sheetnames and loaded.history==w.history
    assert (w.problem,w.original)==before


@pytest.mark.parametrize('rule',['availability','qualification','absence','hours','rest','restaurant','inactive','pause'])
def test_ineligible_people_are_never_offered(workspace,rule):
    w=workspace; p=w.problem; e=p['employees']['E1']; a=addition(w)
    if rule=='availability': e.details['Verfügbarkeit']=[]
    elif rule=='qualification': e.details['Qualifikationen']=[]
    elif rule=='absence': p['context'].unavailable['E1']=[(a.shift.start,a.shift.end)]
    elif rule=='hours': e.attributes['flex_obergrenze_stunden']=1
    elif rule=='rest':
        from test_optimization import shift
        from restaurant_planning.optimization.domain import Assignment
        prior=Assignment('E1',shift(a.shift.start-timedelta(days=1),hour=23,length=3),'KUECHE')
        p['context'].locked=[prior]
    elif rule=='restaurant': e.attributes['stammfiliale_id']='F01'
    elif rule=='inactive': e.attributes['status']='Inaktiv'
    elif rule=='pause': p['policy']['adult_break_threshold_minutes']=60
    options,reasons=suitable_assignments(w,open_needs(w)[0])
    assert 'E1' not in {a.employee for a in options}
    assert reasons


def test_c10_reserve_leave_and_replacement_use_full_rules(workspace):
    from restaurant_planning.optimization.c10_rules import profile
    w=workspace; p=w.problem
    p['policy']=profile(p['policy'])
    p['context'].leave_credits['E1']=48*60
    options,_=suitable_assignments(w,open_needs(w)[0])
    assert 'E1' not in {a.employee for a in options}
    for a in options: w.preview(new=a)
    old=w.result['assignments'][0]
    replacements,_=suitable_assignments(w,old=old)
    for a in replacements: w.preview(old.key,a)
    p['context'].locked=[old]
    assert suitable_assignments(w,old=old)[0]==[]


def test_empty_candidates_keep_save_export_and_show_explanation(workspace,monkeypatch,tmp_path):
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'drafts.sqlite')
    w=workspace
    for i in ('E1','E2','E3'): w.problem['employees'][i].attributes['status']='Inaktiv'
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.manual import render_manual
render_manual('Alle',{'F03':'Restaurant West'})
''',default_timeout=60)
    app.session_state['manual_latest_plans']={'original173':('signature',w.problem,w.original,None)}
    app.run()
    assert not app.exception and not app.error
    assert any(i.value=='Keine geeignete Person verfügbar' for i in app.info)
    assert not any(s.label=='Person für neuen Dienst' for s in app.selectbox)
    assert field(app,'button','Arbeitsversion speichern')
    assert app.get('download_button')


def test_evaluation_has_two_charts_and_real_values(monkeypatch):
    from restaurant_planning.ui import evaluation_summary as evaluation
    captured=[]
    monkeypatch.setattr(evaluation.st,'altair_chart',lambda chart,**kw:captured.append(chart.to_dict()))
    app=AppTest.from_string('from restaurant_planning.ui.evaluation_summary import render\nrender()',default_timeout=60).run()
    assert not app.exception and not app.error
    assert len(captured)==2
    records,_=evaluation.reference_rows()
    table=next(d.value for d in app.dataframe if 'Offene Personalstunden' in d.value)
    assert table.Szenario.tolist()==['Originalbestand \u2013 173 Mitarbeitende','Angepasster Personalbestand \u2013 173 Mitarbeitende']
    for r in records[:2]:
        assert r['Abdeckung']>0 and r['Personalregelfehler']==0
    assert any('01.–31.10.2026' in c.value for c in app.caption)
    assert not any('Zusätzliche Nachfrageanalysen' in c.label for c in app.checkbox)


def test_forecast_has_no_historical_toggle():
    app=AppTest.from_string('from restaurant_planning.ui.forecast_current import render\nrender("Alle")',default_timeout=60).run()
    assert not app.exception
    assert not app.checkbox


def test_partial_duty_updates_merged_window_and_final_audit_stays_mandatory(workspace):
    from test_optimization import shift
    from restaurant_planning.optimization.domain import Assignment
    w=workspace
    short=Assignment('E1',shift(length=2),'KUECHE')
    w.problem['assignments'].append(short)
    assert short in suitable_assignments(w,open_needs(w)[0])[0]
    w.problem['employees']['E1'].attributes['status']='Inaktiv'
    with pytest.raises(ValueError,match='Personalregeln'):
        w.apply(new=short,confirmed=True)
    w.problem['employees']['E1'].attributes['status']='Aktiv'
    w.apply(new=short,confirmed=True)
    remaining=open_needs(w)
    assert len(remaining)==1 and len(remaining[0]['indices'])==8
    assert remaining[0]['slot'].start.hour==10


def test_direct_ui_replaces_and_removes_duties(workspace,monkeypatch,tmp_path):
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'drafts.sqlite')
    w=workspace
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.manual import render_manual
render_manual('Alle',{'F03':'Restaurant West'})
''',default_timeout=60)
    app.session_state['manual_latest_plans']={'original173':('signature',w.problem,w.original,None)}
    app.run()
    field(app,'radio','Bearbeitungsweg').set_value('Weitere Bearbeitungsmöglichkeiten').run()
    field(app,'radio','Änderung').set_value('Dienst ersetzen').run()
    field(app,'selectbox','Person für neuen Dienst').select('E2').run()
    field(app,'checkbox','Angezeigte Auswirkungen bestätigen').check().run()
    field(app,'button','Änderung übernehmen').click().run()
    assert not app.exception and not app.error
    draft=next(iter(app.session_state['manual_workspaces']['original173'].values()))
    assert draft.changes==1 and draft.result['assignments'][0].employee=='E2'
    field(app,'radio','Änderung').set_value('Dienst entfernen').run()
    field(app,'checkbox','Angezeigte Auswirkungen bestätigen').check().run()
    field(app,'button','Änderung übernehmen').click().run()
    assert not app.exception and not app.error
    assert draft.changes==2 and not draft.result['assignments']
    assert open_needs(draft)[0]['missing']==2


@pytest.mark.parametrize('c10',[False,True])
def test_filter_matches_full_preview_exactly(workspace,c10):
    w=workspace
    if c10:
        from restaurant_planning.optimization.c10_rules import profile
        w.problem['policy']=profile(w.problem['policy'])
        w.problem['context'].leave_credits['E1']=48*60
    expected=[]
    need=open_needs(w)[0]
    for a in w.problem['assignments']:
        if a.role!='KUECHE' or not a.shift.covers(need['slot']): continue
        try: w.preview(new=a)
        except ValueError: continue
        expected.append(a)
    assert set(suitable_assignments(w,need)[0])==set(expected)


def test_technical_errors_are_collapsed_and_german_guidance_remains():
    app=AppTest.from_string('''
from restaurant_planning.ui.presentation import show_error
show_error(OSError('C:/internal/private.sqlite'))
show_error(ValueError('weekly_limit_with_reserve_leave'))
show_error(ValueError('Bitte einen Montag auswählen.'))
''').run()
    assert not app.exception
    assert len(app.error)==3
    assert all('private.sqlite' not in e.value and 'weekly_limit' not in e.value for e in app.error)
    assert 'Montag auswählen' in app.error[2].value
    assert len(app.code)==2 and all(not e.proto.expanded for e in app.expander)
