"""Keep late computation results in the workspace that requested them."""


def remember_result(state,scenario,key,value):
    state.setdefault('scenario_workspaces',{}).setdefault(scenario,{})[key]=value
    if state.get('active_scenario',scenario)!=scenario:
        return False
    state[key]=value
    return True


def remember_plan(state, scenario, plan):
    if plan[2].get('metrics') and plan[2].get('coverage'):
        state.setdefault('manual_latest_plans', {})[scenario] = plan
    return remember_result(state, scenario, 'planning_result', plan)


def preserve_page_inputs(state,section):
    """Keep outage form widgets when Streamlit cleans up another page's keys."""
    previous=state.get('_active_view')
    owner=state.get('active_scenario')
    if owner and previous!=section:
        workspace=state.setdefault('scenario_workspaces',{}).setdefault(owner,{})
        if previous=='Ausfall-Neuplanung':
            for key in list(state):
                if key.startswith('p4_'):
                    workspace[key]=state[key]
        if section=='Ausfall-Neuplanung':
            for key,value in workspace.items():
                if key.startswith('p4_'):
                    state[key]=value
    state['_active_view']=section
