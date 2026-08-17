"""Pluggable token estimation heuristics.

Each heuristic turns a UTF-8 string into an integer token estimate. The
estimators are deterministic and dependency free, so a build step or a
pre-commit hook can budget prompt context without downloading a tokenizer.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Callable

_WORD_RE = re.compile(r"[A-Za-z0-9_]+")
_VOWEL_RE = re.compile(r"[aeiouy]+")
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")


@dataclass(frozen=True)
class TokenEstimate:
    """Token estimate for one file."""

    path: str
    characters: int
    words: int
    tokens: int
    heuristic: str

    @property
    def density(self) -> float:
        """Tokens per character; minified files tend to score high."""
        if self.characters == 0:
            return 0.0
        return self.tokens / self.characters


@dataclass(frozen=True)
class Heuristic:
    """Named estimator that the CLI can select by name."""

    name: str
    description: str
    fn: Callable[[str], int]

    def __call__(self, text: str) -> int:
        return self.fn(text)


def count_words(text: str) -> int:
    """Count runs of letters, digits, and underscores."""
    return len(_WORD_RE.findall(text))


def count_syllables(word: str) -> int:
    """Approximate syllables with vowel groups, always at least one."""
    return max(1, len(_VOWEL_RE.findall(word.lower())))


def estimate_chars(text: str) -> int:
    """About four characters per token, the classic English ratio."""
    return math.ceil(len(text) / 4)


def estimate_words(text: str) -> int:
    """Word count with a small penalty for long tokens."""
    words = _WORD_RE.findall(text)
    extra = sum(1 for word in words if len(word) > 8)
    return math.ceil(len(words) * 1.3) + extra


def estimate_syllables(text: str) -> int:
    """Syllable counting tracks subword splits a little better."""
    return sum(count_syllables(word) for word in _WORD_RE.findall(text))


def estimate_heuristic_v1(text: str) -> int:
    """Blend the cheap estimators and add CJK characters one for one."""
    cjk = len(_CJK_RE.findall(text))
    blended = (estimate_chars(text) + estimate_words(text) + estimate_syllables(text)) / 3
    return math.ceil(blended) + cjk


REGISTRY: dict[str, Heuristic] = {
    "chars": Heuristic("chars", "four characters per token", estimate_chars),
    "words": Heuristic("words", "word count with a long-token penalty", estimate_words),
    "syllables": Heuristic("syllables", "syllable count per word", estimate_syllables),
    "heuristic-v1": Heuristic(
        "heuristic-v1",
        "average of chars, words, and syllables plus CJK characters",
        estimate_heuristic_v1,
    ),
}


def get_heuristic(name: str) -> Heuristic:
    """Look up a heuristic, raising KeyError for unknown names."""
    try:
        return REGISTRY[name]
    except KeyError as exc:
        raise KeyError(f"unknown heuristic: {name}") from exc


def available() -> list[str]:
    """Sorted names accepted by --model."""
    return sorted(REGISTRY)
