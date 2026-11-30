"""Presentation readiness: reuse audited data, never start optimization."""
from copy import deepcopy
from datetime import timedelta
import pickle
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

from test_manual_planning import workspace,addition,field
from test_replanning import repair_problem
from restaurant_planning.paths import ROOT
from restaurant_planning.ui import saved_demo,manual_state
from restaurant_planning.ui.plan_versions import meaningful,workspace_description,stored_description
from restaurant_planning.ui.replan_proposal import outcome,changes
from restaurant_planning.optimization.replanning import prepare_replan,_output


@pytest.fixture(scope='module')
def demo():
    if not saved_demo.SAVED_DEMO.is_file(): pytest.skip('Local successful Demo199 run is not packaged')
    return saved_demo.load_saved_demo()


def test_real_saved_demo_is_independently_checked_without_weekly_search(demo):
    _,p,r,_=demo
    assert len(p['employees'])==199 and sum(i.startswith('SYN_') for i in p['employees'])==26
    assert p['start'].date().isoformat()=='2026-11-23'
    assert r['complete'] and r['metrics']['coverage_ratio']==1
    assert r['metrics']['required_staff_hours']==4214 and not r['metrics']['uncovered_staff_hours']
    assert not r['metrics']['personnel_rule_violations']
    assert r['saved_run_used'] and not r['reference_plan_used']
    assert r['saved_demo_used'] and not r['reference_plan_used'] and not r['legally_released']
    if saved_demo.PRESENTATION_PLAN.is_file():
        assert saved_demo.SAVED_DEMO==saved_demo.PRESENTATION_PLAN
        if saved_demo.DIAGNOSTIC_PLAN.is_file():
            assert saved_demo.PRESENTATION_PLAN.read_bytes()==saved_demo.DIAGNOSTIC_PLAN.read_bytes()


@pytest.mark.parametrize('change',['personnel','demand','rules','context','week','scenario','coverage','metrics'])
def test_saved_demo_rejects_mismatching_or_corrupt_inputs(tmp_path,monkeypatch,demo,change):
    p,r=pickle.loads(saved_demo.SAVED_DEMO.read_bytes())
    if change=='personnel': p['employees'][next(iter(p['employees']))].attributes['vertragsstunden_woche']=1
    elif change=='demand': p['slots']=p['slots'][:-1]
    elif change=='rules': p['policy']['minimum_staff']=3
    elif change=='context': p['context'].leave_credits={}
    elif change=='week': p['end']+=timedelta(days=7)
    elif change=='scenario': p['scenario_id']='original173'
    elif change=='coverage': r['coverage'][0]['assigned']+=1
    else: r['metrics']['wage_cost_eur']+=1
    target=tmp_path/'local-demo.pkl'; target.write_bytes(pickle.dumps((p,r)))
    monkeypatch.setattr(saved_demo,'SAVED_DEMO',target)
    with pytest.raises(ValueError): saved_demo.load_saved_demo()


def test_missing_saved_demo_never_loads_a_foreign_reference(tmp_path,monkeypatch):
    monkeypatch.setattr(saved_demo,'SAVED_DEMO',tmp_path/'missing.pkl')
    with pytest.raises(ValueError,match='fehlt'): saved_demo.load_saved_demo()


def test_stages_use_actual_coverage_and_never_assume_full_repair(repair_problem):
    p,old=repair_problem
    start,end=old[0].shift.start,old[0].shift.end
    state=prepare_replan(p,old,{'E0':[(start,end)]},start-timedelta(hours=1))
    result=_output(state,old,'cp_sat_repair',0)
    stages=outcome(state,result)['stages']
    assert [r['coverage_ratio'] for r in stages]==[1,.5,.5]
    assert [r['open_hours'] for r in stages]==[0,4,4]


def test_philipp_novak_incident_restores_half_hour_from_kitchen_overcoverage(demo):
    from zoneinfo import ZoneInfo
    from restaurant_planning.optimization.replanning import greedy_replan
    from restaurant_planning.optimization.replan_audit import coverage
    _,p,roster,_=demo
    original=roster['assignments']
    ids={e.attributes['vorname']+' '+e.attributes['nachname']:i for i,e in p['employees'].items()}
    philipp=ids['Philipp Novak']
    local=ZoneInfo('Europe/Berlin')
    start=p['start'].replace(hour=15,minute=30,tzinfo=local)
    end=p['start'].replace(hour=23,tzinfo=local)
    duty=next(a for a in original if a.employee==philipp and a.shift.start.date()==p['start'].date())
    assert duty.shift.branch=='F01' and duty.role=='KUECHE'
    assert (duty.shift.start.hour,duty.shift.start.minute,duty.shift.end.hour)==(15,30,23)
    assert duty.shift.breaks==((p['start'].replace(hour=18,minute=30),p['start'].replace(hour=19)),)
    state=prepare_replan(p,original,{philipp:[(start,end)]},p['start'].replace(hour=13,tzinfo=local))
    warm=greedy_replan(state)
    assert warm['metrics']['coverage_ratio']==pytest.approx(1-.5/4214)
    assert warm['metrics']['uncovered_staff_hours']==pytest.approx(.5)
    for assignments,absences,need in [(original,{},0),(original,state['absences'],.5)]:
        rows=coverage(p,assignments+state['boundary'],absences)
        intervals=[]
        for slot,row in zip(p['slots'],rows,strict=True):
            if slot.branch=='F01' and start.replace(tzinfo=None)<=slot.start<end.replace(tzinfo=None):
                qualified={a.employee for a in assignments if a.shift.branch=='F01' and a.role=='KUECHE'
                    and a.shift.start<=slot.start and a.shift.end>=slot.end
                    and not any(lo<slot.end and slot.start<hi for lo,hi in absences.get(a.employee,[]))}
                intervals.append((len(qualified),row['role_KUECHE'],slot.roles['KUECHE']))
        assert len(intervals)==30 and all(n>=target and actual>=target for n,actual,target in intervals)
        ratio=1-sum(row['shortage']*row['slot_hours'] for row in rows)/4214
        assert ratio==pytest.approx(1-need/4214)


def test_demo199_multiple_absence_marks_only_people_with_overlapping_duties(demo):
    from zoneinfo import ZoneInfo
    from restaurant_planning.optimization.replanning import prepare_replan
    _,problem,result,_=saved_demo.load_saved_demo(build_candidates=True)
    ids={e.attributes['vorname']+' '+e.attributes['nachname']:i for i,e in problem['employees'].items()}
    selected=[ids[name] for name in ('Philipp Novak','Fabian Cordes','Leyla Kochmann')]
    local=ZoneInfo('Europe/Berlin')
    begin=problem['start'].replace(day=24,hour=6,tzinfo=local)
    end=problem['start'].replace(day=24,hour=9,tzinfo=local)
    state=prepare_replan(problem,result['assignments'],{i:[(begin,end)] for i in selected},
                         problem['start'].replace(day=24,hour=4,tzinfo=local))
    affected={a.employee for a in state['original'] if a.key in state['affected_keys']}
    assert affected=={ids['Fabian Cordes'],ids['Leyla Kochmann']}
    assert ids['Philipp Novak'] not in affected


def test_pristine_auto_draft_is_not_an_alternative_version(workspace,tmp_path,monkeypatch):
    w=workspace
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'manual.sqlite')
    assert not meaningful(w)
    app=AppTest.from_string("from restaurant_planning.ui.manual import render_manual\nrender_manual('Alle',{'F03':'Restaurant Mitte'})")
    app.session_state['active_scenario']=w.owner
    app.session_state['manual_latest_plans']={w.owner:('sig',w.problem,w.original,None)}
    app.run()
    field(app,'button','Andere Planversion öffnen').click().run()
    assert not app.exception
    options=field(app,'selectbox','Plan zur manuellen Anpassung').options
    assert len(options)==1 and 'Aktueller Wochenplan' in options[0]
    assert not any('Arbeitsentwurf' in option or 'Entwurf' in option for option in options)


def test_saved_draft_and_unsaved_changes_have_distinct_statuses(workspace,tmp_path):
    w=workspace; target=tmp_path/'versions.sqlite'
    w.apply(new=addition(w),confirmed=True)
    assert 'nicht gespeichert' in workspace_description(w)
    manual_state.save_workspace(w,target)
    _,saved=manual_state.selectable_workspaces({},w.owner,target)
    assert saved[w.id]['changes']==1 and saved[w.id]['saved_at']
    assert 'lokal gespeichert' in workspace_description(w,saved[w.id])
    assert 'lokal gespeichert' in stored_description(w.owner,saved[w.id])
    loaded=manual_state.open_workspace({},w.owner,w.id,target)
    assert 'lokal gespeichert' in workspace_description(loaded,saved[w.id])
    loaded.apply(addition(loaded).key,confirmed=True)
    assert 'nicht gespeichert' in workspace_description(loaded,saved[w.id])
    assert saved[w.id]['changes']==1 and loaded.changes==2
    manual_state.save_workspace(loaded,target)
    _,new_saved=manual_state.selectable_workspaces({},w.owner,target)
    reopened=manual_state.open_workspace({},w.owner,w.id,target)
    assert 'lokal gespeichert' in workspace_description(reopened,new_saved[w.id])


def test_existing_snapshot_schema_is_kept_and_upgraded_on_save(workspace,tmp_path):
    w=workspace; path=tmp_path/'old.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE manual_workspaces (id TEXT PRIMARY KEY,owner TEXT,week TEXT,label TEXT,status TEXT,snapshot BLOB)')
        db.execute('INSERT INTO manual_workspaces VALUES (?,?,?,?,?,?)',
                   (w.id,w.owner,w.problem['start'].isoformat(),w.label,w.status,pickle.dumps(w)))
    _,saved=manual_state.selectable_workspaces({},w.owner,path)
    assert w.id in saved and saved[w.id]['revision'] is None
    loaded=manual_state.open_workspace({},w.owner,w.id,path)
    manual_state.save_workspace(loaded,path)
    _,saved=manual_state.selectable_workspaces({},w.owner,path)
    assert saved[w.id]['revision'] and saved[w.id]['changes']==0


def test_weekly_save_preserves_exact_display_and_other_unsaved_edits(workspace,tmp_path,monkeypatch):
    from restaurant_planning.ui.plan_versions import save_visible_plan
    w=workspace
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'manual.sqlite')
    cached=('sig',w.problem,w.original,None)
    state={'active_scenario':w.owner,'manual_workspaces':{w.owner:{w.id:w}}}
    w.apply(new=addition(w),confirmed=True)
    assert save_visible_plan(state,cached,w.original) is None
    assert w.changes==1 and manual_state.for_plan(state,w.owner,cached) is w
    assert save_visible_plan(state,cached,w.original) is None
    assert save_visible_plan(state,cached,w.export_result()) is w
    _,saved=manual_state.selectable_workspaces({},w.owner)
    assert len(saved)==1 and saved[w.id]['changes']==1
    assert not manual_state.open_workspace({},w.owner,w.id).export_result()['organizationally_confirmed']


def test_legacy_zero_change_versions_are_hidden_but_preserved(workspace,tmp_path):
    w=workspace; path=tmp_path/'legacy.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE manual_workspaces (id TEXT PRIMARY KEY,owner TEXT,week TEXT,label TEXT,status TEXT,snapshot BLOB)')
        db.execute('INSERT INTO manual_workspaces VALUES (?,?,?,?,?,?)',
                   (w.id,w.owner,w.problem['start'].isoformat(),w.label,w.status,pickle.dumps(w)))
    drafts,saved=manual_state.selectable_workspaces({},w.owner,path)
    from restaurant_planning.ui.plan_versions import workspace_version_ids
    assert w.id in saved
    assert not workspace_version_ids(drafts,saved,('sig',w.problem,w.original,None))
    loaded=manual_state.open_workspace({},w.owner,w.id,path)
    assert loaded.export_result()['assignments']==w.original['assignments']
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT COUNT(*) FROM manual_workspaces WHERE id=?',(w.id,)).fetchone()[0]==1


def test_technical_result_sections_are_absent_from_normal_interface_but_data_remains(workspace):
    w=workspace
    w.problem.update(scenario_id='original173',personnel_basis={'extrapolation':False})
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.planning import render_result
render_result(st.session_state['fixture'])
''')
    app.session_state['fixture']=('sig',w.problem,w.original,None)
    app.run()
    assert not app.exception
    main=next(tab for tab in app.tabs if tab.label=='Abdeckung & Engpässe')
    assert [tab.label for tab in app.tabs]==['Abdeckung & Engpässe','Wochenplan','Von der Prognose zum Schichtplan']
    assert len(main.dataframe)>=1
    hidden_labels={'Technische Nachweise und Prüfberichte','Vollständiger Viertelstunden-Nachweis und Prüfbericht',
                   'Expertenbereich: unabhängige Regelprüfung und Suchprotokoll','Gemessene Berechnungsphasen'}
    assert not ({e.label for e in app.expander}&hidden_labels)
    assert all(label not in str(app) for label in hidden_labels)
    assert w.original['coverage'] and 'conflicts' in w.original
    assert any('Auch bei besetzter Kasse' in c.value for c in main.caption)
    assert not any(s.label=='Engpass im Detail' for s in app.selectbox)
    assert field(app,'button','Planvorschlag speichern')


def test_planning_result_saves_named_baseline_without_manual_changes(workspace,tmp_path,monkeypatch):
    w=workspace
    w.problem.update(scenario_id='original173',personnel_basis={'extrapolation':False})
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'manual.sqlite')
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.planning import render_result
render_result(st.session_state['fixture'])
''')
    app.session_state['active_scenario']='original173'
    app.session_state['fixture']=('signature',w.problem,w.original,None)
    app.run()
    assert not app.exception
    name=next(widget for widget in app.text_input if widget.label=='Name des Schichtplans')
    name.set_value('Mein gespeicherter Wochenplan').run()
    next(widget for widget in app.button if widget.label=='Planvorschlag speichern').click().run()
    assert not app.exception and any('lokal gespeichert' in item.value for item in app.success)
    plans=manual_state.saved_plan_catalog('original173')
    assert len(plans)==1 and plans[0]['label']=='Mein gespeicherter Wochenplan'
    assert plans[0]['changes']==0
def test_saved_demo_button_selects_exact_week_and_real_repair_source(demo,monkeypatch,tmp_path):
    from io import BytesIO
    from openpyxl import load_workbook
    from ui_navigation import visit
    from restaurant_planning.ui import replanning
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'manual.sqlite')
    # Build the existing regular candidate space once; no optimizer is invoked.
    complete=saved_demo.load_saved_demo(build_candidates=True)
    assert len(complete[1]['assignments'])>len(complete[2]['assignments'])
    original_loader=saved_demo.load_saved_demo
    monkeypatch.setattr(saved_demo,'load_saved_demo',lambda **kw: complete if kw.get('build_candidates') else original_loader())
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    field(app,'selectbox','Planungsszenario').select('demo199').run()
    visit(app,'Schichtplanung')
    field(app,'radio','Ausführung').set_value('Schnell-Demo').run()
    field(app,'button','Schnell-Demo laden').click().run()
    assert not app.exception and not app.error
    assert app.session_state['scenario_preferences']['demo199']['week']==demo[1]['start'].date()
    assert app.session_state['planning_result'][2]['saved_demo_used']
    assert field(app,'metric','Personalabdeckung').value=='100,00 %'
    exported=app.session_state['_plan_presentation'][2]['excel']
    assert 'Besetzung' in load_workbook(BytesIO(exported)).sheetnames
    visit(app,'Ausfall-Neuplanung')
    assert not app.exception and not app.error
    loaded=app.session_state['phase4_loaded']
    assert loaded[1]['scenario_id']=='demo199' and len(loaded[1]['employees'])==199
    assert loaded[2]==demo[2]['assignments']
    # Actual incident preparation and audit with an unchanged plan, deliberately
    # stopping short of search. This is not presented as an optimizer solution.
    calls=[]
    def audit_only(p,old,absences,now,protected,boundary,complete_context,strategy,**kwargs):
        state=prepare_replan(p,old,absences,now,protected,boundary,complete_context)
        calls.append(state)
        result=_output(state,old,'cp_sat_repair',0)
        return state,result,result
    monkeypatch.setattr(replanning,'compute_repair',audit_only)
    p=loaded[1]
    duty=next(a for a in loaded[2] if a.employee=='M0098' and a.shift.start>=p['start']+timedelta(days=1))
    field(app,'selectbox','Ausgefallene Person').select(duty.employee).run()
    for label,value in [('Meldedatum',(duty.shift.start-timedelta(hours=2)).date()),('Ausfall ab Datum',duty.shift.start.date()),('Ausfall bis Datum',duty.shift.end.date())]:
        field(app,'date_input',label).set_value(value)
    for label,value in [('Meldezeit',(duty.shift.start-timedelta(hours=2)).time()),('Ausfall ab Uhrzeit',duty.shift.start.time()),('Ausfall bis Uhrzeit',duty.shift.end.time())]:
        field(app,'time_input',label).set_value(value)
    app.run()
    field(app,'button','Ausfall-Neuplanung starten').click().run()
    assert not app.exception and not app.error and len(calls)==1
    assert duty.key in calls[0]['affected_keys']
    result=app.session_state['phase4_result'][3]
    stages=outcome(calls[0],result)['stages']
    assert stages[0]['coverage_ratio']==1
    assert stages[1]['coverage_ratio']<1 and stages[1]==dict(stages[2],label=stages[1]['label'])
    assert not app.json and not app.get('download_button')
    assert len(app.metric)>=3
    visit(app,'Dashboard')
    field(app,'selectbox','Planungsszenario').select('original173').run()
    field(app,'selectbox','Planungsszenario').select('demo199').run()
    assert app.session_state['manual_latest_plans']['demo199'][2]['saved_demo_used']


def test_saved_named_demo199_plan_is_exact_illness_base(demo,monkeypatch,tmp_path):
    from restaurant_planning.ui.replanning import render_replanning
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'manual.sqlite')
    workspace=manual_state.Workspace('demo199',demo)
    manual_state.save_named_plan(workspace,'Demo199 Präsentationsplan')
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.replanning import render_replanning
render_replanning('Alle')
''')
    app.session_state['active_scenario']='demo199'
    app.session_state['scenario_preferences']={'demo199':{'week':demo[1]['start'].date()}}
    app.run()
    assert not app.exception and not app.error
    selected=app.session_state['saved_plan_selection_demo199']
    assert selected==manual_state.saved_plan_catalog('demo199')[0]['id']
    assert app.session_state['phase4_loaded'][2]==demo[2]['assignments']
