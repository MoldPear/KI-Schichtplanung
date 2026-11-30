"""Read-only Phase-5 overview; measurements are run explicitly from the CLI."""
import json
import pandas as pd
import streamlit as st
from .tables import display_table as show_table
from restaurant_planning.pipeline import ROOT


def render_evaluation(selected='Alle'):
    from .evaluation_view import render_evaluation as render
    return render(selected)
