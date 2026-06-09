"""Per-test profiling context for the custom Django test runner.

A Profiler is constructed by the runner's TestResult wrapper at ``startTest``
and torn down at ``stopTest``. It wires only the lazy-load listener for v1
(see §2.2 / D9 — unused-eager-load detection is deferred). The listener's
``notify(message)`` is routed through this Profiler to the Reporter, which
attaches the current ``test_id`` and writes the finding.
"""

from nplusone_django.core import listeners


class Profiler:
    def __init__(self, reporter, test_id):
        self.reporter = reporter
        self.test_id = test_id

    def __enter__(self):
        # v1: lazy-load detection only. EagerListener is kept available in
        # listeners.listeners but intentionally not activated here.
        self._listener = listeners.listeners["lazy_load"](self)
        self._listener.setup()
        return self

    def __exit__(self, *exc):
        self._listener.teardown()
        self._listener = None

    def notify(self, message):
        self.reporter.record(message, self.test_id)
