"""Keep late computation results in the workspace that requested them."""


def remember_result(state,scenario,key,value):
    state.setdefault('scenario_workspaces',{}).setdefault(scenario,{})[key]=value
    if state.get('active_scenario',scenario)!=scenario:
        return False
    state[key]=value
    return True
