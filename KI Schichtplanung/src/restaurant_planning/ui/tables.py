"""Shared Streamlit table renderer; preserve DataFrames and Styler formatting."""
import streamlit as st


def show_table(data, **kwargs):
    options = {'hide_index': True, 'width': 'stretch'}
    options.update(kwargs)
    return st.dataframe(data, **options)
