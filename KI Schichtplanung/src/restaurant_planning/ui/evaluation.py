"""Read-only Phase-5 overview; measurements are run explicitly from the CLI."""
import json
import pandas as pd
import streamlit as st
from restaurant_planning.pipeline import ROOT


def available_runs(base=None):
    base = base or ROOT/'reports/phase5'
    return sorted([p.parent for p in base.glob('*/manifest.json')
                   if json.loads(p.read_text(encoding='utf-8')).get('complete')], reverse=True)


def render_evaluation(selected='Alle'):
    from .evaluation_view import render_evaluation as render
    return render(selected)
