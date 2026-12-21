import time

import pytest

from tracker.config import KeywordConfig
from tracker.matching.keywords import KeywordMatcher


@pytest.mark.parametrize(
    ("cfg", "text", "matched", "included", "excluded", "score"),
    [
        (KeywordConfig(include_any=["java"]), "Java developer", True, ["java"], [], 1.0),
        (KeywordConfig(include_any=["java"]), "javascript developer", False, [], [], 0.0),
        (KeywordConfig(include_any=["python"]), "PYTHON backend", True, ["python"], [], 1.0),
        (KeywordConfig(include_any=["c++"]), "Senior C++ engineer", True, ["c++"], [], 1.0),
        (KeywordConfig(include_any=["node.js"]), "node.js developer", True, ["node.js"], [], 1.0),
        (KeywordConfig(include_any=["node.js"]), "nodeXjs developer", False, [], [], 0.0),
        (
            KeywordConfig(include_any=["python"], exclude=["unpaid"]),
            "Python role, unpaid",
            False,
            [],
            ["unpaid"],
            0.0,
        ),
        (
            KeywordConfig(include_any=["python"], include_all=["remote"]),
            "Python developer",
            False,
            [],
            [],
            0.0,
        ),
        (
            KeywordConfig(include_any=["python"], include_all=["remote"]),
            "Remote Python developer",
            True,
            ["python"],
            [],
            1.0,
        ),
        (
            KeywordConfig(include_any=["python"], regex_include=[r"\bapi\b"]),
            "Python API engineer",
            True,
            ["python", r"\bapi\b"],
            [],
            2.0,
        ),
        (
            KeywordConfig(include_any=["python"], regex_exclude=[r"salary:\s*0"]),
            "Python role salary: 0",
            False,
            [],
            [r"salary:\s*0"],
            0.0,
        ),
        (
            KeywordConfig(include_any=["python"], weights={"python": 2.5}, min_score=2.0),
            "Python role",
            True,
            ["python"],
            [],
            2.5,
        ),
        (
            KeywordConfig(include_any=["python"], weights={"python": 0.5}, min_score=1.0),
            "Python role",
            False,
            ["python"],
            [],
            0.5,
        ),
        (
            KeywordConfig(include_any=["python", "backend"], min_score=2.0),
            "Python backend role",
            True,
            ["python", "backend"],
            [],
            2.0,
        ),
        (
            KeywordConfig(include_any=["python", "backend"], min_score=2.0),
            "Python role",
            False,
            ["python"],
            [],
            1.0,
        ),
        (KeywordConfig(include_any=["python"]), "", False, [], [], 0.0),
        (KeywordConfig(include_any=["ሶፍትዌር"]), "ሶፍትዌር ኢንጂነር", True, ["ሶፍትዌር"], [], 1.0),
        (KeywordConfig(include_any=["برمجة"]), "مهندس برمجة", True, ["برمجة"], [], 1.0),
        (
            KeywordConfig(include_any=[], regex_include=[r"\bremote\b"]),
            "Remote role",
            True,
            [r"\bremote\b"],
            [],
            1.0,
        ),
        (
            KeywordConfig(include_any=[], regex_include=[r"\bremote\b"], min_score=2.0),
            "Remote role",
            False,
            [r"\bremote\b"],
            [],
            1.0,
        ),
        (
            KeywordConfig(include_any=["python"], exclude=["internship"]),
            "Internship in Python",
            False,
            [],
            ["internship"],
            0.0,
        ),
    ],
)
def test_keyword_matching_cases(
    cfg: KeywordConfig,
    text: str,
    matched: bool,
    included: list[str],
    excluded: list[str],
    score: float,
) -> None:
    result = KeywordMatcher(cfg).match(text)
    assert result.matched is matched
    assert result.included == included
    assert result.excluded == excluded
    assert result.score == pytest.approx(score)


def test_normalization_applies_nfkc_and_collapses_whitespace() -> None:
    result = KeywordMatcher(KeywordConfig(include_any=["python"])).match(
        "  Python\u00a0 developer  "
    )
    assert result.matched


def test_patterns_are_compiled_once() -> None:
    matcher = KeywordMatcher(KeywordConfig(include_any=["python"]))
    pattern = matcher._include_any[0].pattern
    matcher.match("python")
    assert matcher._include_any[0].pattern is pattern


def test_very_long_text_remains_fast() -> None:
    matcher = KeywordMatcher(KeywordConfig(include_any=["python", "backend"]))
    text = ("unrelated words " * 20_000) + " python backend "
    started = time.perf_counter()
    result = matcher.match(text)
    elapsed = time.perf_counter() - started
    assert result.matched
    assert elapsed < 1.0
