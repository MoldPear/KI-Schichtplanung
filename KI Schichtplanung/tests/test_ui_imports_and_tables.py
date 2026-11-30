"""Catch missing lazy UI dependencies and preserve displayed table contents."""
import ast
import importlib
import importlib.util

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from restaurant_planning.pipeline import ROOT


def test_all_ui_modules_and_local_imported_symbols_exist():
    for path in sorted((ROOT/'src/restaurant_planning/ui').glob('*.py')):
        name = 'restaurant_planning.ui.' + path.stem
        module = importlib.import_module(name)
        for node in ast.walk(ast.parse(path.read_text(encoding='utf8'))):
            if not isinstance(node, ast.ImportFrom):
                continue
            target = importlib.util.resolve_name('.'*node.level+(node.module or ''),
                                                 module.__package__) if node.level else node.module
            if not target or not target.startswith('restaurant_planning'):
                continue
            imported = importlib.import_module(target)
            for alias in node.names:
                if alias.name != '*':
                    assert hasattr(imported, alias.name), (path.name, target, alias.name)


@pytest.mark.parametrize('styled', [False, True])
def test_table_values_index_and_styler_survive_rendering(styled):
    source = '''
import pandas as pd
from restaurant_planning.ui.tables import show_table
frame = pd.DataFrame({'Personen': [173, 173, 199], 'Deckung': [0.7991, 0.9056, 1.]},
                     index=pd.Index(['Original173','C10','Demo199'], name='Szenario'))
table = frame.style.format({'Deckung': '{:.2%}'}).set_properties(**{'background-color':'#fce2de'}) if STYLED else frame
show_table(table, hide_index=False, height=300)
'''.replace('STYLED', repr(styled))
    app = AppTest.from_string(source).run()
    assert not app.exception
    frame = app.dataframe[0].value
    assert frame.index.tolist() == ['Original173', 'C10', 'Demo199']
    assert frame['Personen'].tolist() == [173, 173, 199]
    assert frame['Deckung'].tolist() == [.7991, .9056, 1.]
    if styled:
        assert 'background-color' in str(app.dataframe[0].proto)


def test_table_options_and_input_are_not_discarded(monkeypatch):
    from restaurant_planning.ui import tables
    frame = pd.DataFrame({'Wert': pd.Series([1, None], dtype='Int64')})
    before = frame.copy(deep=True)
    captured = {}
    def render(data, **kwargs):
        captured.update(data=data, options=kwargs)
        return 'rendered'
    monkeypatch.setattr(tables.st, 'dataframe', render)
    assert tables.show_table(frame, hide_index=False, height=420, width=600) == 'rendered'
    assert captured['data'] is frame
    assert captured['options'] == {'hide_index': False, 'height': 420, 'width': 600}
    pd.testing.assert_frame_equal(frame, before)


def test_missing_optional_reference_files_show_an_explanation(monkeypatch, tmp_path):
    from restaurant_planning.ui import reference_planning
    monkeypatch.setattr(reference_planning, 'ROOT', tmp_path)
    app = AppTest.from_string('from restaurant_planning.ui.reference_planning import render_reference_planning\nrender_reference_planning("original173")').run()
    assert not app.exception and not app.error
    assert 'Referenzplan' in app.info[0].value and 'neuen Wochenplan' in app.info[0].value


def test_progress_call_without_optional_label_runs_and_cleans_up():
    source = '''
import streamlit as st
from restaurant_planning.ui.progress import run_with_progress, job_exists
def compute(value, *, progress):
    progress({'label': 'Testphase', 'progress': .5})
    return value * 2
st.write(run_with_progress(compute, 21, job_key=('test',)))
assert not job_exists(st.session_state, ('test',))
'''
    app = AppTest.from_string(source).run()
    assert not app.exception
    assert app.markdown[0].value == '`42`'
