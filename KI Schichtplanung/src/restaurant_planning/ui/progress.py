"""Run existing computations in a worker and render progress on the UI thread."""
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, Queue

import streamlit as st


def job_exists(state, job_key):
    return repr(job_key) in state.get('_ui_jobs', {})


def busy(state=None):
    state = st.session_state if state is None else state
    return bool(state.get('_ui_jobs') or state.get('_ui_submission'))


def submit(kind):
    """Button callback: freeze navigation before the computation script starts."""
    if busy():
        return
    st.session_state['_ui_submission'] = kind
    st.session_state['_ui_calculation_origin'] = {
        key: st.session_state[key] for key in ['navigation','scenario_selector','data_view','edit_view','planning_area']
        if key in st.session_state}


def restore_navigation(state):
    if busy(state):
        for key, value in state.get('_ui_calculation_origin', {}).items():
            state[key] = value


def requested(kind):
    return st.session_state.get('_ui_submission') == kind


def clear_submission(state):
    state.pop('_ui_submission', None)
    state.pop('_ui_calculation_origin', None)


def pending_notice(state):
    # Live status belongs to the removable placeholder in run_with_progress.
    # A separate st.info would remain visible beside the finished result.
    return busy(state)


def run_with_progress(function, *args, label='Berechnung', job_key, **kwargs):
    jobs = st.session_state.setdefault('_ui_jobs', {})
    key = repr(job_key)
    if jobs and key not in jobs:
        raise RuntimeError('Eine andere Berechnung läuft bereits. Bitte deren Ergebnis abwarten.')
    if key not in jobs:
        updates = Queue()
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(function, *args, progress=updates.put, **kwargs)
        jobs[key] = (future, updates, executor)
    st.session_state.pop('_ui_submission', None)
    future, updates, executor = jobs[key]
    bar = st.progress(0., text=label)
    live = st.empty()
    if not future.done():
        live.info('Berechnung läuft. Bitte diesen Tab geöffnet lassen und nicht neu laden. '
                  'Navigation und weitere Starts sind währenddessen gesperrt.')
    position = 0.
    try:
        while not future.done():
            try:
                event = updates.get(timeout=.1)
                if event.get('progress') is not None:
                    position = max(position, min(1., max(0., float(event['progress']))))
                bar.progress(position, text=event.get('label', label))
            except Empty:
                pass
        result = future.result()
        return result
    except Exception as error:
        st.session_state['_ui_calculation_error'] = str(error)
        raise
    finally:
        bar.empty()
        live.empty()
        if future.done():
            jobs.pop(key, None)
            executor.shutdown(wait=False)
            clear_submission(st.session_state)
