"""Custom Django ``TEST_RUNNER`` that detects N+1 patterns per test.

Wire-up (consumer settings)::

    TEST_RUNNER = "nplusone_django.runner.NPlusOneTestRunner"
    NPLUSONE_IGNORE_FILE = "devtools/nplusone-ignore.yml"  # optional
    NPLUSONE_OUTPUT_DIR = "."                              # default: cwd

Supports Django's ``--parallel`` mode by overriding both ``parallel_test_suite``
and the worker's ``RemoteTestRunner``. Each worker process instantiates its
own Reporter (via the result class), which appends findings to a per-PID
file in a shared temp dir. The main process's ``teardown_test_environment``
merges all per-PID files into the final ``nplusone-report.{json,md}`` and
deletes the temp dir.
"""

import unittest

from django.test.runner import (
    DiscoverRunner,
    ParallelTestSuite,
    RemoteTestResult,
    RemoteTestRunner,
)

from nplusone_django import django_patch  # noqa: F401 — install ORM patches
from nplusone_django.reporter import Reporter
from nplusone_django.result import build_result_class


# Dynamic result classes — created at import time so workers re-evaluate the
# module and end up with their own equivalent class objects.
_NPlusOneTextResult = build_result_class(unittest.TextTestResult)
_NPlusOneRemoteResult = build_result_class(RemoteTestResult)


class _NPlusOneRemoteTestRunner(RemoteTestRunner):
    """RemoteTestRunner subclass used inside parallel workers. Pickle-safe
    because it's defined at module top level."""

    resultclass = _NPlusOneRemoteResult


class _NPlusOneParallelTestSuite(ParallelTestSuite):
    runner_class = _NPlusOneRemoteTestRunner


class NPlusOneTestRunner(DiscoverRunner):
    parallel_test_suite = _NPlusOneParallelTestSuite

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.reporter = Reporter.from_settings()

    def get_resultclass(self):
        # Sequential mode: Django uses our return value as the TestRunner's
        # resultclass.
        return _NPlusOneTextResult

    def teardown_test_environment(self, **kwargs):
        super().teardown_test_environment(**kwargs)
        self.reporter.write()
