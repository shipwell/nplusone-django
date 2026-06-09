"""Suppression rules for findings.

A finding is suppressed when *any* rule matches it. A rule matches a finding
when *every* matcher field on the rule matches the corresponding finding
field. Every rule must declare a ``reason`` — that's the audit guardrail.

See §7 of the planning notes for the YAML schema and intended lifecycle.
"""

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path

import yaml


# Matcher fields, in the order they're applied. ``function`` uses exact-equal;
# the rest are fnmatch globs (per §6.5).
_MATCHER_FIELDS = ("model", "field", "file", "function", "test_id_pattern")
_ALLOWED_RULE_KEYS = frozenset((*_MATCHER_FIELDS, "reason"))


class IgnoreLoadError(ValueError):
    """Raised when an ignore file fails schema validation."""


@dataclass(frozen=True)
class Rule:
    reason: str
    model: str = ""
    field: str = ""
    file: str = ""
    function: str = ""
    test_id_pattern: str = ""

    def matches(self, finding):
        if self.model and not fnmatch.fnmatch(finding.model, self.model):
            return False
        if self.field and not fnmatch.fnmatch(finding.field, self.field):
            return False
        if self.file and not fnmatch.fnmatch(finding.file, self.file):
            return False
        if self.function and self.function != finding.function:
            return False
        if self.test_id_pattern and not fnmatch.fnmatch(
            finding.test_id, self.test_id_pattern
        ):
            return False
        return True


@dataclass
class Ignore:
    rules: list = field(default_factory=list)

    @classmethod
    def load(cls, path):
        """Parse the YAML ignore file at ``path``. Returns an empty Ignore if
        ``path`` is None or the file is absent."""
        if path is None:
            return cls()
        p = Path(path)
        if not p.exists():
            return cls()

        with p.open() as fh:
            data = yaml.safe_load(fh) or {}

        if not isinstance(data, dict):
            raise IgnoreLoadError(
                f"{path}: top-level YAML must be a mapping with a `rules:` key"
            )
        raw_rules = data.get("rules")
        if raw_rules is None:
            raise IgnoreLoadError(f"{path}: missing required `rules:` key")
        if not isinstance(raw_rules, list):
            raise IgnoreLoadError(f"{path}: `rules` must be a list")

        rules = []
        for i, raw in enumerate(raw_rules):
            rules.append(_parse_rule(raw, path, i))
        return cls(rules=rules)

    def matches(self, finding):
        """True if any rule matches the finding (suppress it)."""
        return any(rule.matches(finding) for rule in self.rules)


def _parse_rule(raw, path, index):
    if not isinstance(raw, dict):
        raise IgnoreLoadError(f"{path}: rule #{index} must be a mapping")

    unknown = set(raw) - _ALLOWED_RULE_KEYS
    if unknown:
        raise IgnoreLoadError(
            f"{path}: rule #{index} has unknown keys: {sorted(unknown)}. "
            f"Allowed: {sorted(_ALLOWED_RULE_KEYS)}"
        )

    reason = raw.get("reason", "")
    if not isinstance(reason, str) or not reason.strip():
        raise IgnoreLoadError(
            f"{path}: rule #{index} must declare a non-empty `reason:` "
            "(why is this suppression justified?)"
        )

    matchers = {f: raw.get(f, "") for f in _MATCHER_FIELDS}
    for k, v in matchers.items():
        if not isinstance(v, str):
            raise IgnoreLoadError(
                f"{path}: rule #{index} field `{k}` must be a string, got {type(v).__name__}"
            )
    if not any(matchers.values()):
        raise IgnoreLoadError(
            f"{path}: rule #{index} must set at least one matcher field "
            f"({', '.join(_MATCHER_FIELDS)})"
        )

    return Rule(reason=reason.strip(), **matchers)
