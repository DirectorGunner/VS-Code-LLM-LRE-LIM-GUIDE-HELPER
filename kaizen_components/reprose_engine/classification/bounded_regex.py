"""Regular expressions with an input ceiling and an enforceable execution timeout."""
from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, exception as display_exception

from functools import lru_cache
import re
import regex


class ClassificationError(ValueError):
    """Invalid definitions or a classification that cannot establish ownership."""


@lru_cache(maxsize=2048)
def compile_pattern(expression: str, flags: int = 0):
    permitted = re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE | re.UNICODE | re.ASCII
    if type(flags) is not int or flags & ~int(permitted):
        raise display_exception(ClassificationError, 'template.validation.regex.flags')
    translated = regex.VERSION0
    for flag in ("IGNORECASE", "MULTILINE", "DOTALL", "VERBOSE", "ASCII"):
        if flags & getattr(re, flag):
            translated |= getattr(regex, flag)
    try:
        return regex.compile(expression, translated)
    except regex.error as exc:
        raise display_exception(ClassificationError, 'template.validation.regex.invalid', error=owned_capture(exc)) from exc


# A call over its first budget gets one wider retry: a machine stall cannot fail a match that
# normally takes milliseconds, while runaway backtracking still stops within the wider bound.
_BUDGETS = (0.1, 2.0)


def execute(pattern, method: str, value: str, *args, rule_id: str = "pattern", **kwargs):
    if len(value) > 2_000_000:
        raise display_exception(ClassificationError, 'template.validation.regex.input', rule_id=owned_capture(rule_id))
    failure: TimeoutError | None = None
    for budget in _BUDGETS:
        try:
            result = getattr(pattern, method)(value, *args, timeout=budget, **kwargs)
            return tuple(result) if method == "finditer" else result
        except TimeoutError as exc:
            failure = exc
    raise display_exception(ClassificationError, 'template.validation.regex.execution', rule_id=owned_capture(rule_id)) from failure


class Pattern:
    """The matching subset used by structural algorithms, with bounded execution."""

    def __init__(self, expression: str, flags: int = 0, rule_id: str = "pattern"):
        self.pattern, self.flags, self.rule_id = expression, flags, rule_id
        self._compiled = compile_pattern(expression, flags)

    @property
    def groupindex(self):
        return self._compiled.groupindex

    def match(self, value, *args, **kwargs):
        return execute(self._compiled, "match", value, *args, rule_id=self.rule_id, **kwargs)

    def fullmatch(self, value, *args, **kwargs):
        return execute(self._compiled, "fullmatch", value, *args, rule_id=self.rule_id, **kwargs)

    def search(self, value, *args, **kwargs):
        return execute(self._compiled, "search", value, *args, rule_id=self.rule_id, **kwargs)

    def finditer(self, value, *args, **kwargs):
        return iter(execute(self._compiled, "finditer", value, *args, rule_id=self.rule_id, **kwargs))

    def findall(self, value, *args, **kwargs):
        return execute(self._compiled, "findall", value, *args, rule_id=self.rule_id, **kwargs)

    def sub(self, replacement, value, *args, **kwargs):
        if len(value) > 2_000_000:
            raise display_exception(
                ClassificationError,
                'template.validation.regex.substitution_input',
                rule_id=owned_capture(self.rule_id),
            )
        failure: TimeoutError | None = None
        for budget in _BUDGETS:
            try:
                return self._compiled.sub(replacement, value, *args, timeout=budget, **kwargs)
            except TimeoutError as exc:
                failure = exc
        raise display_exception(
            ClassificationError,
            'template.validation.regex.substitution',
            rule_id=owned_capture(self.rule_id),
        ) from failure

    def split(self, value, *args, **kwargs):
        return execute(self._compiled, "split", value, *args, rule_id=self.rule_id, **kwargs)
