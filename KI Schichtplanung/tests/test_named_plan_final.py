"""Persistent named copies of real demos; never uses personal databases."""
import pytest
from restaurant_planning.ui import manual_state
from restaurant_planning.ui.reference_planning import load_reference
from restaurant_planning.ui.saved_demo import load_verified_saved_demo

@pytest.mark.parametrize('scenario',['original173','c10_173','demo199'])
def test_three_named_copies_restart_and_isolation(scenario,tmp_path):
    cached=load_verified_saved_demo() if scenario=='demo199' else load_reference(scenario)
    workspace=manual_state.Workspace(scenario,cached)
    path=tmp_path/'new_local.sqlite'
    plans=[manual_state.save_named_plan(workspace,f'{scenario} Test {i}',path) for i in range(1,4)]
    assert len({p.id for p in plans})==3
    assert manual_state.save_named_plan(workspace,f'{scenario} Test 3',path).id==plans[2].id
    assert len(manual_state.saved_plan_catalog(scenario,path))==3
    for p in plans:
        opened=manual_state.open_workspace({},scenario,p.id,path)
        assert opened.result['assignments']==cached[2]['assignments']
        assert opened.problem['start']==cached[1]['start']
        assert len(opened.problem['employees'])==(199 if scenario=='demo199' else 173)
    plans[0].label='Changed locally'
    assert manual_state.open_workspace({},scenario,plans[1].id,path).label==f'{scenario} Test 2'
    assert not manual_state.saved_plan_catalog('other',path)
    if scenario=='demo199':
        assert cached[2]['metrics']['coverage_ratio']==1


def test_demo199_presentation_save_reopen_real_illness(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from restaurant_planning.paths import ROOT
    from restaurant_planning.ui import proposal_storage
    from restaurant_planning.optimization.replan_audit import audit_replan
    from ui_navigation import visit
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'manual.sqlite')
    monkeypatch.setattr(proposal_storage,'STORE',tmp_path/'proposals.sqlite')
    def field(app,kind,label):
        return next(x for x in getattr(app,kind) if x.label==label)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=240).run()
    field(app,'selectbox','Planungsszenario').select('demo199').run()
    visit(app,'Schichtplanung')
    for i in range(1,4):
        field(app,'radio','Ausführung').set_value('Schnell-Demo').run()
        field(app,'button','Schnell-Demo laden').click().run()
        assert field(app,'metric','Personalabdeckung').value=='100,00 %'
        field(app,'text_input','Name des Schichtplans').set_value(f'Presentation {i}').run()
        field(app,'button','Planvorschlag speichern').click().run()
        assert not app.exception and not app.error
        assert any(f'Presentation {i}' in x.value for x in app.success)
    catalog=manual_state.saved_plan_catalog('demo199')
    assert len(catalog)==3 and len({r['id'] for r in catalog})==3
    chosen=next(r for r in catalog if r['label']=='Presentation 2')
    visit(app,'Ausfall-Neuplanung')
    field(app,'selectbox','Meine gespeicherten Schichtpläne').select(chosen['id']).run()
    assert len(field(app,'selectbox','Meine gespeicherten Schichtpläne').options)==4
    base=manual_state.open_workspace({},'demo199',chosen['id'])
    assert app.session_state['phase4_loaded'][2]==base.result['assignments']
    field(app,'button','Ausfall-Neuplanung starten').click().run(timeout=240)
    assert not app.exception and not app.error
    _,state,_,result=app.session_state['phase4_result']
    assert state['affected_keys'] and not audit_replan(state,result)['errors']
    field(app,'button','Planvorschlag speichern').click().run()
    assert proposal_storage.saved_proposals('demo199')
    fresh=AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()
    field(fresh,'selectbox','Planungsszenario').select('demo199').run()
    visit(fresh,'Ausfall-Neuplanung')
    field(fresh,'selectbox','Meine gespeicherten Schichtpläne').select(chosen['id']).run()
    assert not fresh.exception and not fresh.error
    assert fresh.session_state['phase4_loaded'][2]==base.result['assignments']
    assert len(manual_state.saved_plan_catalog('demo199'))==3
