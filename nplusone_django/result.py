"""Dynamic ``TestResult`` subclass factory.

Django's sequential and ``--parallel`` modes use different result-class bases:

- Sequential: ``unittest.TextTestResult`` (or whatever ``DiscoverRunner.get_resultclass``
  returns).
- Parallel: ``django.test.runner.RemoteTestResult``, fixed by ``RemoteTestRunner``.

``build_result_class(base)`` returns a subclass of ``base`` that opens a
Profiler per test. The subclass creates its own ``Reporter`` from settings on
``__init__`` — this is what lets the parallel path work, since each worker
process instantiates the result class fresh and each gets its own Reporter
writing to a per-PID temp file.
"""

from nplusone_django.core.profiler import Profiler
from nplusone_django.reporter import Reporter


def build_result_class(base):
    """Return a TestResult subclass that profiles each test via the Reporter."""

    class NPlusOneTestResult(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            # Each result instance owns its own Reporter (Reporter.record
            # appends to a per-PID temp file, so concurrent instances in
            # different processes do not collide).
            self._np_reporter = Reporter.from_settings()

        def startTest(self, test):
            super().startTest(test)
            self._np_profiler = Profiler(self._np_reporter, test.id())
            self._np_profiler.__enter__()

        def stopTest(self, test):
            profiler = self.__dict__.pop("_np_profiler", None)
            if profiler is not None:
                profiler.__exit__(None, None, None)
            super().stopTest(test)

    return NPlusOneTestResult
