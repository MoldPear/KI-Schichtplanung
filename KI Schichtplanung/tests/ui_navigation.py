"""Reach every retained view through the five public navigation groups."""
DATA = ['Mitarbeitende', 'Historische Schichtpläne', 'Bestellzahlen', 'Datenqualität']
EDIT = ['Manuelle Anpassung', 'Ausfall-Neuplanung']
VIEWS = ['Dashboard', *DATA, 'Nachfrageprognose', 'Schichtplanung', *EDIT, 'Evaluation']


def visit(app, view):
    root = 'Schichtplanung' if view=='Automatische Schichtplanung' else view
    if view=='Evaluation':
        root='Daten & Personal'
        app.session_state['data_view']='Datenqualität'
    if view in DATA:
        root = 'Daten & Personal'
        app.session_state['data_view'] = view
    elif view in EDIT:
        root = 'Plan anpassen & Ausfälle'
        app.session_state['edit_view'] = view
    next(w for w in app.radio if w.label=='Ansicht').set_value(root).run(timeout=120)
    if view in DATA:
        widget = next(w for w in app.selectbox if w.label=='Datenansicht')
        if widget.value != view:
            widget.select(view).run(timeout=120)
    elif view in EDIT:
        widget = next(w for w in app.radio if w.label=='Bearbeitung')
        if widget.value != view:
            widget.set_value(view).run(timeout=120)
    if view=='Evaluation':
        button=next((w for w in app.button if w.label=='Evaluation und wissenschaftliche Nachweise öffnen'),None)
        if button: button.click().run(timeout=120)
    return app
