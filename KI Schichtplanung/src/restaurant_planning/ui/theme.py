"""Presentation helpers used by the UI, independent of planning calculations."""
import math
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st


def apply_theme():
    css = Path(__file__).with_name('styles.css').read_text(encoding='utf8')
    st.markdown(f'<style>{css}</style>', unsafe_allow_html=True)


def page_intro(title, description):
    st.title(title)
    st.caption(description)


def number(value, decimals=0, suffix=''):
    if value is None or not math.isfinite(float(value)):
        return '—'
    return f'{float(value):,.{decimals}f}'.translate(str.maketrans({',': '.', '.': ','})) + suffix


def notice(message):
    st.info(message)


def chart(data, *, kind='line', x_label='Datum', y_label='Bestellungen', height=300, percent=False):
    frame = data.to_frame() if isinstance(data, pd.Series) else data.copy()
    if frame.empty:
        st.info('Für diese Auswahl liegen keine Diagrammdaten vor.')
        return
    temporal = isinstance(frame.index, pd.DatetimeIndex)
    plot = frame.rename_axis('__index__').reset_index().melt(id_vars='__index__', var_name='Reihe', value_name='Wert')
    graphic = alt.Chart(plot)
    graphic = graphic.mark_bar() if kind == 'bar' else graphic.mark_line()
    graphic = graphic.encode(
        x=alt.X('__index__:T' if temporal else '__index__:N', title=x_label),
        y=alt.Y('Wert:Q', title=y_label, axis=alt.Axis(format='.0%' if percent else '~g')),
        color=alt.Color('Reihe:N', title=None),
        tooltip=['__index__', 'Reihe', 'Wert'],
    ).properties(height=height)
    st.altair_chart(graphic, width='stretch')
