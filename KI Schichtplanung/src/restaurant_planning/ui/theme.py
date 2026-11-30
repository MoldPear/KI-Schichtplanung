"""Presentation helpers used by the UI, independent of planning calculations."""
import math
from decimal import Decimal
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

COLORS = ['#008078', '#327877', '#CC7735', '#122C34', '#91BEB1', '#50676D']
GERMAN_LOCALE = {
    'number': {'decimal': ',', 'thousands': '.', 'grouping': [3], 'currency': ['', ' €'], 'percent': ' %'},
    'time': {'dateTime': '%A, %e. %B %Y, %X', 'date': '%d.%m.%Y', 'time': '%H:%M:%S',
             'periods': ['vorm.', 'nachm.'],
             'days': ['Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag'],
             'shortDays': ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa'],
             'months': ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August',
                        'September', 'Oktober', 'November', 'Dezember'],
             'shortMonths': ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']},
}


def chart_style(graphic):
    return (graphic.configure(locale=GERMAN_LOCALE, numberFormat=',.2f', timeFormat='%d.%m.%Y')
            .configure_axis(labelFontSize=12, titleFontSize=12, titlePadding=14,
                            labelColor='#122C34', titleColor='#122C34', gridColor='#DFE6E8')
            .configure_legend(orient='bottom', labelFontSize=12, labelLimit=600,
                              columns=1, title=None, symbolSize=100)
            .configure_view(stroke=None))


def apply_theme():
    css = Path(__file__).with_name('styles.css').read_text(encoding='utf8')
    st.markdown(f'<style>{css}</style>', unsafe_allow_html=True)


def page_intro(title, description):
    st.title(title)
    st.caption(description)


def number(value, decimals=0, suffix=''):
    if value is None or not math.isfinite(float(value)):
        return '—'
    displayed = value if isinstance(value, Decimal) else float(value)
    return f'{displayed:,.{decimals}f}'.translate(str.maketrans({',': '.', '.': ','})) + suffix


def notice(message):
    st.info(message)


def chart(data, *, kind='line', x_label='Datum', y_label='Bestellungen', height=300,
          percent=False, horizontal=False):
    from .presentation import label
    frame = data.to_frame() if isinstance(data, pd.Series) else data.copy()
    if frame.empty:
        st.info('Für diese Auswahl liegen keine Diagrammdaten vor.')
        return
    frame = frame.rename(columns=label)
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame.index = frame.index.map(lambda value: label(value) if isinstance(value, str) else value)
    temporal = isinstance(frame.index, pd.DatetimeIndex)
    values = pd.to_numeric(frame.stack(), errors='coerce').dropna()
    maximum = values.abs().max() if not values.empty else 0
    digits = 0 if values.mod(1).eq(0).all() or maximum>=10 else 2
    if maximum and maximum<.1:
        digits = min(6, max(2, 1-int(math.floor(math.log10(maximum)))))
    axis_format = f',.{digits}f'
    plot = frame.rename_axis('__index__').reset_index().melt(id_vars='__index__', var_name='Reihe', value_name='Wert')
    graphic = alt.Chart(plot)
    graphic = graphic.mark_bar(cornerRadiusEnd=3) if kind == 'bar' else graphic.mark_line(strokeWidth=2.5)
    category = '__index__:T' if temporal else '__index__:N'
    quantitative = alt.Y('Wert:Q', title=y_label, axis=alt.Axis(format='.0%' if percent else axis_format),
                         scale=alt.Scale(zero=True))
    graphic = graphic.encode(
        x=alt.X(category, title=x_label, sort=None,
                axis=alt.Axis(format='%d.%m.%Y' if temporal else alt.Undefined, labelAngle=0,
                              tickCount=5 if temporal else alt.Undefined, labelOverlap='greedy', labelLimit=260)),
        y=quantitative,
        color=alt.Color('Reihe:N', title=None, scale=alt.Scale(range=COLORS)),
        tooltip=[alt.Tooltip(category, title=x_label, format='%d.%m.%Y %H:%M' if temporal else alt.Undefined),
                 alt.Tooltip('Reihe:N', title='Verfahren / Datenreihe'),
                 alt.Tooltip('Wert:Q', title=y_label, format='.2%' if percent else ',.2f')],
    ).properties(height=height)
    if kind == 'bar':
        if horizontal:
            graphic = graphic.encode(x=alt.X('Wert:Q', title=y_label, axis=alt.Axis(format='.0%' if percent else axis_format)),
                                     y=alt.Y('__index__:N', title=x_label, sort=None, axis=alt.Axis(labelLimit=380)),
                                     yOffset='Reihe:N')
        else:
            graphic = graphic.encode(xOffset='Reihe:N')
    st.altair_chart(chart_style(graphic), width='stretch')
