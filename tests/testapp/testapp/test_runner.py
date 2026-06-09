"""Integration tests for the Profiler -> Reporter pipeline.

We drive the Profiler directly with an in-test ORM trigger and inspect the
resulting report. Driving through the full ``NPlusOneTestRunner`` is hard to
isolate from the surrounding test session (the runner's Reporter and the
test's Reporter would race on the same temp dir), and the runner is
exercised end-to-end by the testapp suite itself when it's run with
``NPLUSONE_ENABLED=1``.
"""

import json
import tempfile
from pathlib import Path

from django.test import TestCase

from nplusone_django.core.profiler import Profiler
from nplusone_django.ignore import Ignore
from nplusone_django.reporter import REPORT_JSON_NAME, Reporter

from . import models


class TestProfilerIntegration(TestCase):
    @classmethod
    def setUpTestData(cls):
        for _ in range(3):
            user = models.User.objects.create()
            models.Occupation.objects.create(user=user)

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        import shutil

        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.reporter = Reporter(ignore=Ignore(), output_dir=Path(self.tmp))

    def test_n_plus_one_records_one_finding_per_lazy_access(self):
        with Profiler(self.reporter, "myapp.tests.TestX.test_npo"):
            for occupation in models.Occupation.objects.all():
                occupation.user  # noqa: B018 — N+1 trigger

        self.reporter.write()
        payload = json.loads((Path(self.tmp) / REPORT_JSON_NAME).read_text())
        # 3 lazy accesses → 3 findings (no dedup in v1; §13).
        self.assertEqual(payload["total_findings"], 3)
        finding = payload["findings"][0]
        self.assertEqual(finding["model"], "testapp.Occupation")
        self.assertEqual(finding["field"], "user")
        self.assertEqual(finding["test_id"], "myapp.tests.TestX.test_npo")
        self.assertIn("occupation.user", finding["snippet"])

    def test_no_finding_when_properly_select_related(self):
        with Profiler(self.reporter, "myapp.tests.TestX.test_ok"):
            for occupation in models.Occupation.objects.select_related("user").all():
                occupation.user  # noqa: B018 — joined, no n+1

        self.reporter.write()
        payload = json.loads((Path(self.tmp) / REPORT_JSON_NAME).read_text())
        self.assertEqual(payload["total_findings"], 0)
