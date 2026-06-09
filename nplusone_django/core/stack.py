"""Walk the call stack and capture the user frame that triggered a finding.

See §6.2 / §6.2.1 of the planning notes for the two-layer filter design:

- Layer 1 (always on): if any frame in the call stack is a known test-setup
  method (setUp / setUpTestData / etc.), the finding originated from fixture
  code, not user code under test — suppress it entirely by returning None.
- Layer 2 (configurable): when picking the user frame, skip frames whose
  filename matches any pattern in ``DEFAULT_EXCLUDE_FRAMES`` or the
  caller-supplied ``exclude_frames``. Both lists apply.
"""

import fnmatch
import inspect
import linecache
from dataclasses import dataclass


SETUP_FUNCTION_NAMES = frozenset(
    {
        "setUp",
        "setUpTestData",
        "setUpClass",
        "tearDown",
        "tearDownClass",
        "_pre_setup",
        "_post_teardown",
    }
)


DEFAULT_EXCLUDE_FRAMES = (
    "*/nplusone_django/*",
    "*/django/*",
    "*/site-packages/*",
    "*/unittest/*",
    "<frozen *",
)


@dataclass(frozen=True)
class FrameInfo:
    file: str
    line: int
    function: str
    snippet: str


def get_user_frame(exclude_frames=None):
    """Return the first user frame walking outward from the call site.

    Returns None when the finding originated inside a setup method (Layer 1)
    or when every frame on the stack matches an exclude pattern (Layer 2).
    """
    frames = inspect.stack()
    try:
        if any(f.function in SETUP_FUNCTION_NAMES for f in frames):
            return None

        patterns = list(DEFAULT_EXCLUDE_FRAMES)
        if exclude_frames:
            patterns.extend(exclude_frames)

        for frame in frames:
            if not frame.filename:
                continue
            if any(fnmatch.fnmatch(frame.filename, p) for p in patterns):
                continue
            return FrameInfo(
                file=frame.filename,
                line=frame.lineno,
                function=frame.function,
                snippet=_build_snippet(frame.filename, frame.lineno),
            )
        return None
    finally:
        # Break reference cycles that inspect.stack() can introduce by holding
        # frame references in tracebacks.
        del frames


def _build_snippet(filename, lineno, context=1):
    """Return up to ``2*context + 1`` lines around ``lineno`` from ``filename``.

    Format::

          139 | def list_carriers(request):
        > 140 |     return [c.user for c in Carrier.objects.all()]
          141 |
    """
    pieces = []
    for offset in range(-context, context + 1):
        src = linecache.getline(filename, lineno + offset)
        if not src:
            continue
        marker = ">" if offset == 0 else " "
        pieces.append(f"{marker} {lineno + offset:>3} | {src.rstrip()}")
    return "\n".join(pieces)
