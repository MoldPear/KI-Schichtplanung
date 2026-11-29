"""Optional timing instrumentation; phase bodies always execute unchanged."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

_active = ContextVar('planning_phase_tracker', default=None)


class PhaseTracker:
    def __init__(self, callback=None):
        self.callback = callback
        self.started = perf_counter()
        self.phases = []
        self.depth = 0

    @contextmanager
    def activate(self):
        token = _active.set(self)
        try:
            yield self
        finally:
            _active.reset(token)

    def summary(self):
        return {'total_seconds': perf_counter() - self.started,
                'phases': [dict(row) for row in self.phases]}


@contextmanager
def phase(label, progress=None):
    tracker = _active.get()
    if tracker is None:
        yield
        return
    start = perf_counter()
    row = {'phase': label, 'depth': tracker.depth, 'seconds': 0., 'status': 'running'}
    tracker.phases.append(row)
    tracker.depth += 1
    if tracker.callback:
        tracker.callback({'label': label, 'progress': progress})
    try:
        yield
    except BaseException:
        row['status'] = 'failed'
        raise
    else:
        row['status'] = 'complete'
    finally:
        tracker.depth -= 1
        row['seconds'] = perf_counter() - start
