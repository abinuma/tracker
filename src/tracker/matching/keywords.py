"""Pure keyword and regular-expression matching."""

import re
import unicodedata
from dataclasses import dataclass

from tracker.config import KeywordConfig
from tracker.models_core import MatchResult


@dataclass(frozen=True)
class _CompiledTerm:
    """A configured term and its compiled matcher."""

    value: str
    pattern: re.Pattern[str]


def _compile_term(term: str) -> re.Pattern[str]:
    """Compile a case-insensitive Unicode whole-term pattern."""

    return re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE | re.UNICODE)


def _compile_regex(pattern: str) -> re.Pattern[str]:
    """Compile a case-insensitive Unicode regular expression."""

    return re.compile(pattern, re.IGNORECASE | re.UNICODE)


class KeywordMatcher:
    """Match normalized text against configured terms and regular expressions."""

    def __init__(self, cfg: KeywordConfig) -> None:
        """Compile all configured patterns once for repeated matching."""

        self.cfg = cfg
        self._include_any = tuple(
            _CompiledTerm(term, _compile_term(term)) for term in cfg.include_any
        )
        self._include_all = tuple(
            _CompiledTerm(term, _compile_term(term)) for term in cfg.include_all
        )
        self._exclude = tuple(_CompiledTerm(term, _compile_term(term)) for term in cfg.exclude)
        self._regex_include = tuple(
            _CompiledTerm(pattern, _compile_regex(pattern)) for pattern in cfg.regex_include
        )
        self._regex_exclude = tuple(
            _CompiledTerm(pattern, _compile_regex(pattern)) for pattern in cfg.regex_exclude
        )

    def match(self, text: str) -> MatchResult:
        """Match text and return hits, score, and exclusion reasons."""

        normalized = " ".join(unicodedata.normalize("NFKC", text).split())
        excluded = self._matching_values(normalized, (*self._exclude, *self._regex_exclude))
        if excluded:
            return MatchResult(matched=False, score=0.0, included=[], excluded=excluded)

        include_all_hits = self._matching_values(normalized, self._include_all)
        if self._include_all and len(include_all_hits) != len(self._include_all):
            return MatchResult(matched=False, score=0.0, included=include_all_hits, excluded=[])

        included = self._matching_values(normalized, (*self._include_any, *self._regex_include))
        score = sum(self.cfg.weights.get(value, 1.0) for value in included)
        has_include_any_hit = bool(self._matching_values(normalized, self._include_any))
        matched = score >= self.cfg.min_score and (not self._include_any or has_include_any_hit)
        return MatchResult(matched=matched, score=score, included=included, excluded=[])

    @staticmethod
    def _matching_values(text: str, terms: tuple[_CompiledTerm, ...]) -> list[str]:
        """Return configured values whose compiled patterns match text."""

        return [term.value for term in terms if term.pattern.search(text)]
