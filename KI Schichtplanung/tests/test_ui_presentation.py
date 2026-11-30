"""Presentation contracts: actual values, explicit provenance and complete navigation."""
import json
from copy import deepcopy

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from restaurant_planning.pipeline import ROOT
from restaurant_planning.ui import theme, tables
from ui_navigation import visit, VIEWS


def test_decimal_currency_keeps_exact_cent_rounding():
    from decimal import Decimal
    assert theme.number(Decimal('62737.475'),2,' €') == '62.737,48 €'
    assert theme.number(62737.48,2,' €') == '62.737,48 €'


def test_fractional_hour_axes_do_not_round_all_ticks_to_zero(monkeypatch):
    captured = []
    monkeypatch.setattr(theme.st, 'altair_chart', lambda graphic, **kwargs: captured.append(graphic.to_dict()))
    theme.chart(pd.DataFrame({'Restlücke': [.25, .5]}), kind='bar', y_label='Offene Stunden (h)')
    assert captured[0]['encoding']['y']['axis']['format'] == ',.2f'


def test_chart_axes_legends_locale_and_grouped_bars_preserve_values(monkeypatch):
    frame = pd.DataFrame({'random_forest': [12.956, 10.404], 'historical_mean': [18.319, 25.134]},
                         index=['validation', 'test'])
    before = frame.copy(deep=True)
    captured = []
    monkeypatch.setattr(theme.st, 'altair_chart', lambda graphic, **kwargs: captured.append(graphic.to_dict()))
    theme.chart(frame, kind='bar', x_label='Prüfzeitraum', y_label='Bestellabweichung')
    spec = captured[0]
    assert spec['encoding']['y']['axis']['format'] == ',.0f'
    assert 'xOffset' in spec['encoding']
    assert spec['config']['locale']['number']['decimal'] == ','
    assert spec['config']['legend']['orient'] == 'bottom'
    text = json.dumps(spec, ensure_ascii=False)
    assert 'Durchschnittsprognose' in text and 'September 2026' in text
    assert '12.956' in text and '25.134' in text
    assert '~g' not in text
    pd.testing.assert_frame_equal(frame, before)


def test_table_formats_units_and_labels_without_mutation(monkeypatch):
    frame = pd.DataFrame({'coverage_ratio': [.9056], 'wage_cost_eur': [1234.5], 'staff_hours': [27.25]})
    before = frame.copy(deep=True)
    captured = {}
    monkeypatch.setattr(tables, 'show_table', lambda data, **kwargs: captured.update(data=data, kwargs=kwargs))
    tables.display_table(frame)
    html = captured['data'].to_html()
    assert '90,56 %' in html and '1.234,50 €' in html and '27,25 h' in html
    assert captured['kwargs']['column_config']['coverage_ratio']['label'] == 'Personalabdeckung'
    pd.testing.assert_frame_equal(frame, before)
    pd.testing.assert_frame_equal(captured['data'].data, before)


def test_styled_table_keeps_highlights_and_does_not_modify_source(monkeypatch):
    frame = pd.DataFrame({'shortage': [1]})
    styled = frame.style.set_properties(**{'background-color': '#fce2de'})
    captured = []
    monkeypatch.setattr(tables, 'show_table', lambda data, **kwargs: captured.append(data))
    tables.display_table(styled)
    assert 'background-color: #fce2de' in captured[0].to_html()
    assert captured[0] is not styled and captured[0].data is not frame
    assert styled.data is frame


def test_display_preserves_personnel_ids_and_free_text(monkeypatch):
    frame = pd.DataFrame({'employee_id': ['M0001'], 'Name': ['Beispiel_Name'], 'scenario': ['M0001']})
    captured = []
    monkeypatch.setattr(tables, 'show_table', lambda data, **kwargs: captured.append(data))
    tables.display_table(frame)
    html = captured[0].to_html()
    assert '>M0001<' in html and 'Beispiel_Name' in html
    assert 'Ausfall M0001' in html


def test_roster_keeps_full_multiline_text_and_escapes_html(monkeypatch):
    from contextlib import nullcontext
    from restaurant_planning.ui import roster
    text = '08:00–16:30 KASSE [F01]; Pause 30 min\nZusätzlicher Dienst mit vollständigem Hinweis'
    frame = pd.DataFrame({'Mitarbeiter': ['<Beispiel>'], 'Mo 23.11.': [text], 'Netto-Stunden': [8.]})
    before = frame.copy(deep=True)
    captured = []
    monkeypatch.setattr(roster.st, 'caption', lambda *args: None)
    monkeypatch.setattr(roster.st, 'html', captured.append)
    monkeypatch.setattr(roster.st, 'expander', lambda *args: nullcontext())
    monkeypatch.setattr(roster, 'show_table', lambda *args, **kwargs: None)
    roster.show_roster(frame)
    assert text.replace('KASSE','Kasse').replace('\n','<br>') in captured[0] and '&lt;Beispiel&gt;' in captured[0]
    assert '8,00 h' in captured[0]
    assert 'tabindex="0"' in captured[0]
    css = (ROOT/'src/restaurant_planning/ui/styles.css').read_text()
    assert 'white-space: pre-wrap' in css and '@media (max-width: 1100px)' in css
    pd.testing.assert_frame_equal(frame,before)


def test_five_navigation_groups_and_all_retained_views():
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=90).run()
    expected = ['Dashboard','Daten & Personal','Nachfrageprognose','Schichtplanung','Plan anpassen & Ausfälle']
    assert app.sidebar.radio[0].options == expected
    for view in VIEWS:
        visit(app, view)
        assert not app.exception and not app.error, (view, [e.value for e in app.error])
        assert not any('Phase ' in title.value for title in [*app.title, *app.header, *app.subheader])


def test_forecast_mae_metrics_match_saved_restaurant_values():
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=90).run()
    visit(app, 'Nachfrageprognose')
    next(w for w in app.selectbox if w.label=='Restaurant').select('F02').run()
    saved = pd.read_csv(ROOT/'reports/phase2/metrics.csv')
    saved = saved[(saved.branch_id=='F02') & (saved.split=='test')].set_index('model')
    assert not any('mae' in w.label.lower() for w in app.metric)
    assert not any('Zusätzliche Nachfrageanalysen' in w.label for w in app.checkbox)
    visit(app,'Evaluation')
    frame=next(w.value for w in app.dataframe if 'mae' in w.value.columns)
    assert frame.set_index('model').loc['random_forest','mae']==saved.loc['random_forest','mae']
    assert frame.set_index('model').loc['historical_mean','mae']==saved.loc['historical_mean','mae']


def test_evaluation_labels_history_and_keeps_original_values():
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=90).run()
    visit(app, 'Evaluation')
    assert not app.exception and not app.error
    assert any('Archivierter Testlauf' in w.value and 'andere Eingangsdaten' in w.value for w in app.warning)
    frame = app.dataframe[0].value
    saved = pd.read_csv(ROOT/'reports/phase2/metrics.csv')
    expected = saved[(saved.split=='test') & (saved.branch_id=='All') & saved.model.isin(['random_forest','historical_mean'])].reset_index(drop=True)
    expected['Verfahren']=expected.model.map({'random_forest':'Random Forest','historical_mean':'Durchschnittsprognose'})
    pd.testing.assert_frame_equal(frame.reset_index(drop=True), expected)
    assert any('historische Testläufe' in e.label for e in app.expander)
