"""Run existing computations in a worker and render progress on the UI thread."""
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, Queue

import streamlit as st


def job_exists(state, job_key):
    return repr(job_key) in state.get('_ui_jobs', {})


def pending_notice(state):
    if state.get('_ui_jobs'):
        st.info('Eine Berechnung läuft. Das Ergebnis wird nach Abschluss angezeigt.')


def run_with_progress(function, *args, label='Berechnung', job_key, **kwargs):
    jobs = st.session_state.setdefault('_ui_jobs', {})
    key = repr(job_key)
    if key not in jobs:
        updates = Queue()
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(function, *args, progress=updates.put, **kwargs)
        jobs[key] = (future, updates, executor)
    future, updates, executor = jobs[key]
    bar = st.progress(0., text=label)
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
        bar.progress(1., text=label + ' · abgeschlossen')
        return result
    finally:
        if future.done():
            jobs.pop(key, None)
            executor.shutdown(wait=False)
