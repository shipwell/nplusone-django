"""Tests for nplusone_django.core.stack."""

from django.test import SimpleTestCase

from nplusone_django.core import stack


def _emit():
    """Call get_user_frame from a helper that lives in this module — its frame
    should be returned because the test file is not in DEFAULT_EXCLUDE_FRAMES."""
    return stack.get_user_frame()


class TestGetUserFrame(SimpleTestCase):
    def test_returns_user_frame(self):
        frame = stack.get_user_frame()
        # The frame returned is the test method itself.
        self.assertIsNotNone(frame)
        self.assertEqual(frame.function, "test_returns_user_frame")
        self.assertTrue(frame.file.endswith("test_stack.py"))
        self.assertGreater(frame.line, 0)

    def test_snippet_contains_target_line(self):
        frame = stack.get_user_frame()
        # Snippet has the target line marked with `> ` and the line number.
        self.assertIn(f"> {frame.line:>3} |", frame.snippet)
        self.assertIn("frame = stack.get_user_frame()", frame.snippet)

    def test_setup_function_filter_suppresses(self):
        # Faking a setUp invocation: call from a function named `setUp` so the
        # Layer 1 filter sees that name on the stack and suppresses.
        def setUp():
            return stack.get_user_frame()

        self.assertIsNone(setUp())

    def test_exclude_frames_skips_matching_files(self):
        # Without exclude — returns the test file.
        without = stack.get_user_frame()
        self.assertTrue(without.file.endswith("test_stack.py"))

        # With this file in exclude_frames — must NOT return this file. The
        # next outward frame is project-runner code (manage.py / Django test
        # internals); the specific identity isn't important, just that
        # exclusion happened.
        with_exclude = stack.get_user_frame(exclude_frames=["*/test_stack.py"])
        if with_exclude is not None:
            self.assertFalse(with_exclude.file.endswith("test_stack.py"))

    def test_default_excludes_skip_nplusone_django_internals(self):
        # Frames inside the nplusone_django package itself are excluded by
        # default. get_user_frame is called from within stack.py, but the
        # returned FrameInfo never points at the nplusone_django package.
        frame = stack.get_user_frame()
        self.assertNotIn("/nplusone_django/", frame.file)


class TestSnippetFormatting(SimpleTestCase):
    def test_snippet_format_matches_spec(self):
        frame = stack.get_user_frame()
        for line in frame.snippet.splitlines():
            # Each line: "<marker> <3-digit lineno> | <source>"
            self.assertRegex(line, r"^[> ] +\d+ \| ")

    def test_snippet_marks_target_line_with_gt(self):
        frame = stack.get_user_frame()
        gt_lines = [line for line in frame.snippet.splitlines() if line.startswith(">")]
        self.assertEqual(len(gt_lines), 1)


class TestBuildSnippet(SimpleTestCase):
    def test_missing_file_returns_empty(self):
        # _build_snippet uses linecache; a non-existent file yields empty lines.
        self.assertEqual(stack._build_snippet("/nonexistent/file.py", 10), "")
