"""Real packaged partial plans, UI exports and actual illness repair; no weekly solver."""
from datetime import timedelta
from io import BytesIO
import json
import gzip
import hashlib
import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest
from restaurant_planning.paths import ROOT
from restaurant_planning.ui.reference_planning import load_reference
from restaurant_planning.optimization.c10_audit import errors, verify_rows
from ui_navigation import visit


def field(app,kind,label):
    return next(w for w in getattr(app,kind) if w.label==label)


@pytest.mark.parametrize('scenario',['original173','c10_173'])
def test_real_reference_ui_filter_export_and_isolation(scenario):
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    field(app,'selectbox','Planungsszenario').select(scenario)
    visit(app,'Schichtplanung')
    field(app,'radio','Ausführung').set_value('Schnell-Demo').run()
    field(app,'button','Schnell-Demo laden').click().run()
    assert not app.exception and not app.error
    cached=app.session_state['planning_result']; _,p,r,_=cached
    assert not r['complete'] and r['reference_plan_used']
    assert len(p['employees'])==173 and not errors(p,r['assignments'],check_contract=True)
    assert not verify_rows(p,r['assignments'],r['coverage'])
    assert any('Teilplan – nicht betrieblich freigegeben' in e.value for e in app.warning)
    exported=app.session_state['_plan_presentation'][2]['excel']
    assert 'Besetzung' in load_workbook(BytesIO(exported)).sheetnames
    expected=hashlib.sha256((ROOT/'data/demo/reference_plans'/f'{scenario}.json.gz').read_bytes()).hexdigest()
    assert ('reference_sha256',expected) in list(load_workbook(BytesIO(exported))['Hinweise'].values)
    # Reproduce an old live session whose loader supplied only the legacy key.
    del p['original_provenance']['reference_sha256']
    app.run()
    assert not app.exception and not app.error
    assert app.session_state['planning_result'][1]['original_provenance']['reference_sha256']==expected
    exported=app.session_state['_plan_presentation'][2]['excel']
    for branch in ['F01','F02','F03','F04']:
        field(app,'selectbox','Ergebnisse anzeigen für').select(branch).run()
        assert not app.exception and not app.error
        assert app.session_state['_plan_presentation'][2]['excel']==exported
    other='c10_173' if scenario=='original173' else 'original173'
    field(app,'selectbox','Planungsszenario').select(other).run()
    assert 'planning_result' not in app.session_state
    field(app,'selectbox','Planungsszenario').select(scenario).run()
    visit(app,'Ausfall-Neuplanung')
    assert not any(w.label=='Ausgangsplan' for w in app.selectbox)
    assert any('Aktueller Wochenplan' in w.value and 'Schnell-Demo' in w.value for w in app.caption)
    assert not app.exception and not app.error
    _,loaded_problem,loaded_assignments=app.session_state['phase4_loaded']
    assert loaded_problem['scenario_id']==scenario
    assert loaded_problem['start']==p['start']
    assert loaded_assignments==r['assignments']


@pytest.mark.parametrize('scenario',['original173','c10_173'])
def test_export_requires_reference_provenance_but_not_for_regular_plans(scenario):
    from restaurant_planning.optimization.service import export_excel
    _,p,r,_=load_reference(scenario)
    del p['original_provenance']['reference_sha256']
    with pytest.raises(ValueError,match='Herkunftsprüfsumme'):
        export_excel(p,r)
    regular=dict(r,reference_plan_used=False)
    assert export_excel(p,regular).startswith(b'PK')


def test_reject_modified_reference_bytes(tmp_path,monkeypatch):
    from restaurant_planning.ui import reference_planning
    directory=tmp_path/'data/demo/reference_plans'; directory.mkdir(parents=True)
    original=ROOT/'data/demo/reference_plans'
    (directory/'manifest.json').write_bytes((original/'manifest.json').read_bytes())
    path=directory/'original173.json.gz'
    path.write_bytes((original/path.name).read_bytes()+b'tampered')
    monkeypatch.setattr(reference_planning,'ROOT',tmp_path)
    with pytest.raises(ValueError,match='Prüfsumme'):
        load_reference('original173')


@pytest.mark.parametrize('scenario',['original173','c10_173'])
def test_actual_illness_repair_from_reference(scenario):
    from restaurant_planning.ui.replanning import compute_repair
    from restaurant_planning.optimization.replan_audit import audit_replan
    _,p,r,_=load_reference(scenario,build_candidates=True)
    duty=next(a for a in r['assignments'] if a.shift.start>=p['start']+timedelta(days=2))
    state,warm,repair=compute_repair(p,r['assignments'],
        {duty.employee:[(duty.shift.start,duty.shift.end)]},duty.shift.start-timedelta(hours=2),[],[],False)
    assert state['affected_keys']
    assert repair['method']=='cp_sat_repair' and repair['stage_diagnostics']
    assert not audit_replan(state,repair)['errors']
    assert not verify_rows(p,repair['assignments'],repair['coverage'],state['absences'])


def test_reject_changed_context_even_with_updated_file_checksum(tmp_path,monkeypatch):
    from restaurant_planning.ui import reference_planning
    directory=tmp_path/'data/demo/reference_plans'; directory.mkdir(parents=True)
    original=ROOT/'data/demo/reference_plans'
    saved=json.loads(gzip.decompress((original/'original173.json.gz').read_bytes()))
    saved['metadata']['context_sha256']='wrong'
    path=directory/'original173.json.gz'
    path.write_bytes(gzip.compress(json.dumps(saved).encode()))
    manifest=json.loads((original/'manifest.json').read_text())
    manifest['sha256'][path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    (directory/'manifest.json').write_text(json.dumps(manifest))
    monkeypatch.setattr(reference_planning,'ROOT',tmp_path)
    with pytest.raises(ValueError,match='Wochenkontext'):
        load_reference('original173')


@pytest.mark.parametrize('scenario',['original173','c10_173'])
def test_load_using_only_versioned_demo_databases(scenario,monkeypatch):
    from restaurant_planning.optimization import scenarios, service
    from restaurant_planning.ui import reference_planning
    demo=ROOT/'data/demo/planning.sqlite'
    c10=ROOT/'data/demo/c10.sqlite'
    monkeypatch.setattr(scenarios,'planning_database',lambda:demo)
    monkeypatch.setattr(scenarios,'DATABASE',c10)
    monkeypatch.setattr(service,'planning_database',lambda:demo)
    monkeypatch.setattr(reference_planning,'planning_database',lambda:demo)
    monkeypatch.setattr(reference_planning,'DATABASE',c10)
    _,p,r,_=load_reference(scenario)
    assert len(p['employees'])==173 and r['reference_plan_used']
    assert not r['complete']
