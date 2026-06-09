"""Tests for nplusone_django.reporter."""

import json
import os
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from nplusone_django import reporter as reporter_mod
from nplusone_django.ignore import Ignore, Rule
from nplusone_django.reporter import (
    REPORT_JSON_NAME,
    REPORT_MD_NAME,
    SCHEMA_VERSION,
    Reporter,
)


class FakeModel:
    class _meta:
        label = "myapp.Foo"


class FakeMessage:
    def __init__(self, model=FakeModel, field="user"):
        self.model = model
        self.field = field


def _fake_frame():
    """Return a stack.FrameInfo-shaped object the Reporter can write."""
    from nplusone_django.core.stack import FrameInfo

    return FrameInfo(
        file="/abs/path/myapp/views.py",
        line=42,
        function="list_foos",
        snippet="  41 | def list_foos():\n> 42 |     ...",
    )


class ReporterTestCase(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(self._cleanup_tmp)
        self.reporter = Reporter(
            ignore=Ignore(),
            output_dir=Path(self.tmp),
        )

    def _cleanup_tmp(self):
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)


class TestRecord(ReporterTestCase):
    def test_record_writes_jsonl_to_worker_file(self):
        with mock.patch(
            "nplusone_django.reporter.stack.get_user_frame",
            return_value=_fake_frame(),
        ):
            self.reporter.record(FakeMessage(), "myapp.tests.TestX.test_y")

        worker_files = list(self.reporter.temp_dir.glob("worker-*.jsonl"))
        self.assertEqual(len(worker_files), 1)
        self.assertIn(f"worker-{os.getpid()}.jsonl", worker_files[0].name)

        line = worker_files[0].read_text().strip()
        payload = json.loads(line)
        self.assertEqual(payload["test_id"], "myapp.tests.TestX.test_y")
        self.assertEqual(payload["model"], "myapp.Foo")
        self.assertEqual(payload["field"], "user")
        self.assertEqual(payload["function"], "list_foos")
        self.assertEqual(payload["line"], 42)

    def test_record_returns_early_if_no_user_frame(self):
        with mock.patch(
            "nplusone_django.reporter.stack.get_user_frame", return_value=None
        ):
            self.reporter.record(FakeMessage(), "t.id")
        self.assertFalse(self.reporter.temp_dir.exists())

    def test_record_skips_when_ignore_matches(self):
        self.reporter.ignore = Ignore(rules=[Rule(model="myapp.Foo", reason="x")])
        with mock.patch(
            "nplusone_django.reporter.stack.get_user_frame",
            return_value=_fake_frame(),
        ):
            self.reporter.record(FakeMessage(), "t.id")
        self.assertFalse(self.reporter.temp_dir.exists())


class TestWrite(ReporterTestCase):
    def _seed_finding(self, **overrides):
        with mock.patch(
            "nplusone_django.reporter.stack.get_user_frame",
            return_value=_fake_frame(),
        ):
            self.reporter.record(FakeMessage(**overrides), "t.id")

    def test_write_emits_json_with_schema(self):
        self._seed_finding()
        self.reporter.write()
        payload = json.loads((Path(self.tmp) / REPORT_JSON_NAME).read_text())
        self.assertEqual(payload["schema_version"], SCHEMA_VERSION)
        self.assertIn("generated_at", payload)
        self.assertEqual(payload["total_findings"], 1)
        self.assertEqual(len(payload["findings"]), 1)

    def test_write_emits_markdown_with_test_id(self):
        self._seed_finding()
        self.reporter.write()
        md = (Path(self.tmp) / REPORT_MD_NAME).read_text()
        self.assertIn("# N+1 Query Report", md)
        self.assertIn("Total findings:** 1", md)
        self.assertIn("t.id", md)
        self.assertIn("`myapp.Foo.user`", md)

    def test_write_no_findings_states_so(self):
        self.reporter.write()
        md = (Path(self.tmp) / REPORT_MD_NAME).read_text()
        self.assertIn("No N+1 patterns detected", md)
        payload = json.loads((Path(self.tmp) / REPORT_JSON_NAME).read_text())
        self.assertEqual(payload["total_findings"], 0)

    def test_write_cleans_up_temp_dir(self):
        self._seed_finding()
        self.assertTrue(self.reporter.temp_dir.exists())
        self.reporter.write()
        self.assertFalse(self.reporter.temp_dir.exists())

    def test_write_merges_multiple_worker_files(self):
        # Simulate multiple workers by writing JSONL files directly.
        self.reporter.temp_dir.mkdir(parents=True)
        for i, pid in enumerate([11111, 22222, 33333]):
            (self.reporter.temp_dir / f"worker-{pid}.jsonl").write_text(
                json.dumps(
                    {
                        "test_id": f"app.tests.T.test_{i}",
                        "model": "myapp.Foo",
                        "field": "user",
                        "file": "myapp/views.py",
                        "line": 10 + i,
                        "function": "f",
                        "snippet": "snippet",
                    }
                )
                + "\n"
            )
        self.reporter.write()
        payload = json.loads((Path(self.tmp) / REPORT_JSON_NAME).read_text())
        self.assertEqual(payload["total_findings"], 3)


class TestPathNormalization(SimpleTestCase):
    def test_normalize_within_base(self):
        with tempfile.TemporaryDirectory() as base:
            full = os.path.join(base, "subdir", "file.py")
            os.makedirs(os.path.dirname(full))
            Path(full).touch()
            self.assertEqual(
                reporter_mod._normalize_path(full, base),
                "subdir/file.py",
            )

    def test_normalize_outside_base_passthrough(self):
        self.assertEqual(
            reporter_mod._normalize_path("/some/other/file.py", "/unrelated/base"),
            "/some/other/file.py",
        )

    def test_no_base_passes_through(self):
        self.assertEqual(
            reporter_mod._normalize_path("/abs/path.py", ""),
            "/abs/path.py",
        )


class TestFromSettings(SimpleTestCase):
    def test_pulls_defaults_when_settings_missing(self):
        with self.settings(NPLUSONE_IGNORE_FILE=None):
            r = Reporter.from_settings()
        self.assertEqual(r.ignore.rules, [])
        self.assertEqual(r.path_base, "")
        self.assertEqual(r.exclude_frames, [])

    def test_reads_settings_values(self):
        with self.settings(
            NPLUSONE_IGNORE_FILE=None,
            NPLUSONE_OUTPUT_DIR="/some/dir",
            NPLUSONE_PATH_BASE="/my/proj",
            NPLUSONE_EXCLUDE_FRAMES=["*/factories/*"],
        ):
            r = Reporter.from_settings()
        self.assertEqual(str(r.output_dir), "/some/dir")
        self.assertEqual(r.path_base, "/my/proj")
        self.assertEqual(r.exclude_frames, ["*/factories/*"])
