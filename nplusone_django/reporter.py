"""Aggregate N+1 findings during a test run and emit JSON + Markdown reports.

Design (§4.2, §6.4, §8):

- ``record(message, test_id)`` is called on every detected lazy-load. It walks
  the stack for the user frame, checks ignore rules, and immediately appends a
  JSON line to a per-PID file under a temp directory shared across all worker
  processes. Per-PID files avoid contention under Django's ``--parallel`` mode
  (each worker is a separate process).
- ``write()`` runs once on the main process at ``teardown_test_environment``.
  It scans the temp dir, merges all per-PID files, emits the final
  ``nplusone-report.json`` and ``nplusone-report.md`` to ``output_dir``, then
  removes the temp dir.
"""

import datetime as dt
import glob
import json
import os
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from nplusone_django.core import stack
from nplusone_django.ignore import Ignore


SCHEMA_VERSION = 1
REPORT_JSON_NAME = "nplusone-report.json"
REPORT_MD_NAME = "nplusone-report.md"
TEMP_DIR_NAME = ".nplusone-tmp"
WORKER_FILE_GLOB = "worker-*.jsonl"


@dataclass(frozen=True)
class Finding:
    test_id: str
    model: str
    field: str
    file: str
    line: int
    function: str
    snippet: str


@dataclass
class Reporter:
    ignore: Ignore = field(default_factory=Ignore)
    output_dir: Path = field(default_factory=Path)
    path_base: str = ""
    exclude_frames: list = field(default_factory=list)
    _worker_path_cache: Path = None
    _has_recorded: bool = False

    @classmethod
    def from_settings(cls):
        from django.conf import settings

        ignore = Ignore.load(getattr(settings, "NPLUSONE_IGNORE_FILE", None))
        return cls(
            ignore=ignore,
            output_dir=Path(getattr(settings, "NPLUSONE_OUTPUT_DIR", ".")),
            path_base=str(getattr(settings, "NPLUSONE_PATH_BASE", "") or ""),
            exclude_frames=list(getattr(settings, "NPLUSONE_EXCLUDE_FRAMES", []) or []),
        )

    @property
    def temp_dir(self):
        return self.output_dir / TEMP_DIR_NAME

    def _worker_path(self):
        if self._worker_path_cache is None:
            self.temp_dir.mkdir(parents=True, exist_ok=True)
            self._worker_path_cache = self.temp_dir / f"worker-{os.getpid()}.jsonl"
        return self._worker_path_cache

    def record(self, message, test_id):
        """Called from Profiler.notify per lazy-load detection."""
        frame = stack.get_user_frame(exclude_frames=self.exclude_frames)
        if frame is None:
            return

        finding = Finding(
            test_id=test_id,
            model=_format_model(message.model),
            field=message.field,
            file=_normalize_path(frame.file, self.path_base),
            line=frame.line,
            function=frame.function,
            snippet=frame.snippet,
        )

        if self.ignore.matches(finding):
            return

        # Append immediately so a worker crash still leaves findings on disk.
        with self._worker_path().open("a") as fh:
            fh.write(json.dumps(asdict(finding)) + "\n")
        self._has_recorded = True

    def write(self):
        """Main-process teardown: merge per-PID files and emit final reports."""
        findings = list(self._read_all_findings())

        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._write_json(findings)
        self._write_markdown(findings)
        self._cleanup_temp()

    def _read_all_findings(self):
        if not self.temp_dir.exists():
            return
        for path in sorted(glob.glob(str(self.temp_dir / WORKER_FILE_GLOB))):
            with open(path) as fh:
                for raw in fh:
                    raw = raw.strip()
                    if not raw:
                        continue
                    yield Finding(**json.loads(raw))

    def _write_json(self, findings):
        payload = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "total_findings": len(findings),
            "findings": [asdict(f) for f in findings],
        }
        (self.output_dir / REPORT_JSON_NAME).write_text(
            json.dumps(payload, indent=2) + "\n"
        )

    def _write_markdown(self, findings):
        lines = [
            "# N+1 Query Report",
            "",
            f"**Total findings:** {len(findings)} (after ignore rules applied)",
            f"**Generated:** {dt.datetime.now(dt.UTC).strftime('%Y-%m-%d %H:%M UTC')}",
            "",
        ]
        if not findings:
            lines.append("No N+1 patterns detected.")
            lines.append("")
        else:
            lines.append("## Findings")
            lines.append("")
            grouped = _group_by_location(findings)
            for (model_field, file_line), group in grouped.items():
                model, fld = model_field
                file, line = file_line
                lines.append(f"### `{model}.{fld}` at `{file}:{line}`")
                lines.append("")
                lines.append(f"Triggered by {len(group)} test(s):")
                for f in sorted(group, key=lambda x: x.test_id):
                    lines.append(f"- `{f.test_id}`")
                lines.append("")
                lines.append("```python")
                lines.append(group[0].snippet or "(snippet unavailable)")
                lines.append("```")
                lines.append("")
                lines.append("---")
                lines.append("")
        (self.output_dir / REPORT_MD_NAME).write_text("\n".join(lines))

    def _cleanup_temp(self):
        if not self.temp_dir.exists():
            return
        for path in glob.glob(str(self.temp_dir / WORKER_FILE_GLOB)):
            try:
                os.remove(path)
            except OSError:
                pass
        try:
            self.temp_dir.rmdir()
        except OSError:
            # Non-empty (unexpected partial state) — leave for inspection.
            pass


def _format_model(model_class):
    """Render a Django Model class as ``app_label.ModelName``."""
    meta = getattr(model_class, "_meta", None)
    if meta is not None and getattr(meta, "label", None):
        return meta.label
    return model_class.__name__


def _normalize_path(path, base):
    if not base:
        return path
    try:
        return str(Path(path).resolve().relative_to(Path(base).resolve()))
    except ValueError:
        return path


def _group_by_location(findings):
    """Group findings by (model+field, file+line). Preserves insertion order."""
    grouped = defaultdict(list)
    for f in findings:
        grouped[((f.model, f.field), (f.file, f.line))].append(f)
    return grouped
