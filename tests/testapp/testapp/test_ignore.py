"""Tests for nplusone_django.ignore."""

import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from nplusone_django.ignore import Ignore, IgnoreLoadError, Rule
from nplusone_django.reporter import Finding


def _finding(**overrides):
    base = dict(
        test_id="myapp.tests.TestX.test_y",
        model="carriers.Carrier",
        field="user",
        file="myapp/views.py",
        line=42,
        function="list_carriers",
        snippet="  41 | def list_carriers(request):\n> 42 |     ...",
    )
    base.update(overrides)
    return Finding(**base)


def _write_yaml(text):
    f = tempfile.NamedTemporaryFile(
        mode="w", suffix=".yml", delete=False, encoding="utf-8"
    )
    f.write(text)
    f.flush()
    f.close()
    return Path(f.name)


class TestIgnoreLoad(SimpleTestCase):
    def test_none_path_returns_empty(self):
        ig = Ignore.load(None)
        self.assertEqual(ig.rules, [])

    def test_missing_file_returns_empty(self):
        ig = Ignore.load("/nonexistent/ignore.yml")
        self.assertEqual(ig.rules, [])

    def test_empty_yaml_returns_empty_when_missing_rules_key(self):
        path = _write_yaml("# just a comment\n")
        with self.assertRaisesRegex(IgnoreLoadError, "missing required `rules:`"):
            Ignore.load(path)

    def test_empty_rules_list(self):
        path = _write_yaml("rules: []\n")
        ig = Ignore.load(path)
        self.assertEqual(ig.rules, [])

    def test_valid_single_rule(self):
        path = _write_yaml(
            """
rules:
  - model: "carriers.Carrier"
    reason: "TITAN-1234"
"""
        )
        ig = Ignore.load(path)
        self.assertEqual(len(ig.rules), 1)
        self.assertEqual(ig.rules[0].model, "carriers.Carrier")
        self.assertEqual(ig.rules[0].reason, "TITAN-1234")

    def test_missing_reason_raises(self):
        path = _write_yaml(
            """
rules:
  - model: "Foo"
"""
        )
        with self.assertRaisesRegex(IgnoreLoadError, "non-empty `reason:`"):
            Ignore.load(path)

    def test_empty_reason_raises(self):
        path = _write_yaml(
            """
rules:
  - model: "Foo"
    reason: "   "
"""
        )
        with self.assertRaisesRegex(IgnoreLoadError, "non-empty `reason:`"):
            Ignore.load(path)

    def test_empty_rule_raises(self):
        path = _write_yaml(
            """
rules:
  - reason: "just text, no matchers"
"""
        )
        with self.assertRaisesRegex(IgnoreLoadError, "at least one matcher"):
            Ignore.load(path)

    def test_unknown_key_raises(self):
        path = _write_yaml(
            """
rules:
  - model: "Foo"
    reason: "x"
    bogus: "y"
"""
        )
        with self.assertRaisesRegex(IgnoreLoadError, "unknown keys"):
            Ignore.load(path)

    def test_rules_must_be_list(self):
        path = _write_yaml("rules: not-a-list\n")
        with self.assertRaisesRegex(IgnoreLoadError, "`rules` must be a list"):
            Ignore.load(path)


class TestRuleMatching(SimpleTestCase):
    def test_model_exact_match(self):
        rule = Rule(model="carriers.Carrier", reason="x")
        self.assertTrue(rule.matches(_finding(model="carriers.Carrier")))
        self.assertFalse(rule.matches(_finding(model="carriers.Other")))

    def test_model_fnmatch_wildcard(self):
        rule = Rule(model="carriers.*", reason="x")
        self.assertTrue(rule.matches(_finding(model="carriers.Carrier")))
        self.assertTrue(rule.matches(_finding(model="carriers.Driver")))
        self.assertFalse(rule.matches(_finding(model="shipments.Shipment")))

    def test_file_fnmatch(self):
        rule = Rule(file="myapp/legacy/*.py", reason="x")
        self.assertTrue(rule.matches(_finding(file="myapp/legacy/foo.py")))
        self.assertFalse(rule.matches(_finding(file="myapp/views.py")))

    def test_function_exact_only(self):
        # Per §6.5: function uses exact equality, NOT fnmatch.
        rule = Rule(function="list_*", reason="x")
        self.assertFalse(
            rule.matches(_finding(function="list_carriers")),
            "function should be exact match, not fnmatch",
        )
        rule2 = Rule(function="list_carriers", reason="x")
        self.assertTrue(rule2.matches(_finding(function="list_carriers")))

    def test_test_id_pattern_fnmatch(self):
        rule = Rule(test_id_pattern="myapp.imports.tests.*", reason="x")
        self.assertTrue(
            rule.matches(_finding(test_id="myapp.imports.tests.TestX.test_y"))
        )
        self.assertFalse(rule.matches(_finding(test_id="myapp.other.tests.TestX")))

    def test_all_fields_must_match(self):
        rule = Rule(model="carriers.*", field="user", reason="x")
        self.assertTrue(rule.matches(_finding(model="carriers.Carrier", field="user")))
        self.assertFalse(
            rule.matches(_finding(model="carriers.Carrier", field="vehicle"))
        )


class TestIgnoreMatches(SimpleTestCase):
    def test_no_rules_never_matches(self):
        ig = Ignore()
        self.assertFalse(ig.matches(_finding()))

    def test_any_rule_match_suppresses(self):
        ig = Ignore(
            rules=[
                Rule(model="shipments.*", reason="x"),
                Rule(model="carriers.*", reason="y"),
            ]
        )
        self.assertTrue(ig.matches(_finding(model="carriers.Carrier")))
        self.assertTrue(ig.matches(_finding(model="shipments.Shipment")))
        self.assertFalse(ig.matches(_finding(model="other.Model")))
