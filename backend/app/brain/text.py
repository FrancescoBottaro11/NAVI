"""English text boiled down: lowercase, no accents, words reduced to a stem, tolerance to typing errors."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_APOSTROPHES = re.compile(r"[’`´]")
_OTHER = re.compile(r"[^\w\s'%$€/.,:#°+-]")
_PUNCTUATION = re.compile(r"(?<!\d)[.,:](?!\d)|(?<=\d)[.,:](?!\d)|(?<!\d)[.,:](?=\d)")
_SPACES = re.compile(r"\s+")

# Words that say nothing on their own: removed when comparing subjects
STOP = frozenset(
    "a an the of on in at to for from by with and or but if then that this these those is are was were be been am do does did have has had "
    "i me my we us our you your he she it its they them their what which who how when where why can could would should will shall may might "
    "please thanks thank hello hi navi some any all not no yes more less very much also still already now here there get got let".split()
)


def strip_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=4096)
def normalize(text: str) -> str:
    """Lowercase, one kind of apostrophe, possessive "'s" removed, punctuation removed (numbers stay whole: "171.4", "3/4", "75%")."""
    t = strip_accents(_APOSTROPHES.sub("'", (text or "").lower())).replace("₂", "2")
    t = re.sub(r"\b(what|how|where|who|there|it|that)'s\b", r"\1 is", t)
    t = re.sub(r"'s\b", "", t)
    t = re.sub(r"\bwon't\b", "will not", t)
    t = re.sub(r"\bcan't\b", "cannot", t)
    t = re.sub(r"n't\b", " not", t)
    t = _OTHER.sub(" ", t)
    t = _PUNCTUATION.sub(" ", t)
    return _SPACES.sub(" ", t).strip()


def words(text: str) -> list[str]:
    return [w.strip(".,:'-/") for w in normalize(text).split() if w.strip(".,:'-/")]


@lru_cache(maxsize=8192)
def stem(word: str) -> str:
    """A rough stem: "injectors"/"injector" → "injector", "cleaning"/"cleaned"/"clean" → "clean"."""
    w = word
    if len(w) <= 3 or w[0].isdigit():
        return w
    for end, new in (("ies", "y"), ("sses", "ss"), ("ches", "ch"), ("shes", "sh"), ("xes", "x")):
        if w.endswith(end) and len(w) - len(end) >= 2:
            w = w[: -len(end)] + new
            break
    else:
        if w.endswith("s") and not w.endswith(("ss", "us", "is")):
            w = w[:-1]
    for end in ("ation", "ing", "ed", "ly"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            w = w[: -len(end)]
            if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "lsz":
                w = w[:-1]
            break
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


def stems(text: str) -> list[str]:
    return [stem(w) for w in words(text) if w not in STOP]


def distance(a: str, b: str, limit: int = 2) -> int:
    """Damerau-Levenshtein: how many letters change, swaps included. Stops as soon as it exceeds `limit`."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    two_back: list[int] = []
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        now = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            now[j] = min(previous[j] + 1, now[j - 1] + 1, previous[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                now[j] = min(now[j], two_back[j - 2] + 1)
        if min(now) > limit:
            return limit + 1
        two_back, previous = previous, now
    return previous[-1]


def similar(word: str, target: str) -> bool:
    """The same word slightly misspelled: one wrong letter up to 7 letters, two beyond. Short words must be equal."""
    if word == target:
        return True
    n = len(target)
    if n < 5 or word[:1] != target[:1] and n < 7:
        return False
    tolerance = 1 if n <= 7 else 2
    return distance(word, target, tolerance) <= tolerance


def contains(normalized: str, *phrases: str) -> bool:
    """One of the phrases (already normalised) appears as whole words."""
    t = f" {normalized} "
    return any(f" {p} " in t for p in phrases)
