"""Display existing duties without changing assignments or planning metrics."""
import pandas as pd
from restaurant_planning.optimization.service import plan_rows
from .tables import show_table


def assignment_rows(problem, assignments):
    return pd.DataFrame(plan_rows(problem, {'assignments': assignments}))


def show_roster(frame):
    show_table(frame, height=600)


def changes_table(state, result):
    original = {a.key: a for a in state['original']}
    current = {a.key: a for a in result['assignments']}
    groups = [('Krankheitsbetroffen', [original[k] for k in state['affected_keys']]),
              ('Entfernt', [a for k, a in original.items() if k not in current]),
              ('Neu zugewiesen', [a for k, a in current.items() if k not in original])]
    frames = []
    for label, assignments in groups:
        frame = assignment_rows(state['problem'], assignments)
        if not frame.empty:
            frame.insert(0, 'Änderung', label)
            frames.append(frame)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
