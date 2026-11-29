"""Build UI tables and the existing Excel export from an already computed plan."""
import pandas as pd
from restaurant_planning.optimization.service import week_rows, export_excel


def presentation(state, problem, result):
    # Retain object references so identity cannot be recycled for a later plan.
    cached = state.get('_plan_presentation')
    if cached is not None and cached[0] is problem and cached[1] is result:
        return cached[2]
    display = {'roster': pd.DataFrame(week_rows(problem, result)),
               'coverage': pd.DataFrame(result['coverage']),
               'conflicts': pd.DataFrame(result['conflicts']),
               'employee_hours': pd.DataFrame(result['employee_hours']),
               'excel': export_excel(problem, result)}
    state['_plan_presentation'] = (problem, result, display)
    return display
