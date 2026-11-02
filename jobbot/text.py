"""Small text helpers shared by parser, guard and scoring."""
from __future__ import annotations

import re

_slug_re = re.compile(r"[^a-z0-9]+")


def slugify(s: str, max_len: int = 60) -> str:
    return _slug_re.sub("-", s.lower()).strip("-")[:max_len].strip("-")


def norm(s: str) -> str:
    """Lowercase, keep letters/digits and the + # symbols used in tech names."""
    return re.sub(r"[^a-z0-9+#]+", " ", s.lower()).strip()


def split_top_level(s: str, sep: str = ",") -> list[str]:
    """Split on `sep` ignoring separators inside parentheses."""
    out, depth, cur = [], 0, []
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur).strip())
    return [x for x in out if x]


_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#.]*[A-Za-z0-9+#]|[A-Za-z0-9]")


def tokens(s: str) -> set[str]:
    """Lowercased word tokens, also split on hyphen/slash/dot pieces."""
    out: set[str] = set()
    for w in _WORD.findall(s):
        w = w.lower().strip(".")
        if not w:
            continue
        out.add(w)
        for piece in re.split(r"[-/.]", w):
            if piece:
                out.add(piece)
    return out
