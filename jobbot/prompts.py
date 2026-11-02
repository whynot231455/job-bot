"""Load the four refinement prompts from the user's prompts file.

The file holds blank-line separated prompts, in this order:
  1 analyze   (exec persona: score, missing keywords, red flags)
  2 rewrite   (XYZ experience rewrite + tailored ATS resume)
  3 answers   (human-sounding answer to a question)
  4 skim      (ATS + 200-resume skim test)
Editing the file changes the next run. Each prompt's hash is recorded in the report.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

NAMES = {1: "analyze", 2: "rewrite", 3: "answers", 4: "skim"}


class PromptSet:
    def __init__(self, texts: dict[int, str]):
        self.texts = texts
        self.hashes = {k: hashlib.sha256(v.encode()).hexdigest()[:10] for k, v in texts.items()}

    def get(self, n: int) -> str:
        return self.texts[n]


def load_prompts(path: str | Path) -> PromptSet:
    raw = Path(path).read_text(encoding="utf-8-sig")
    blocks = []
    for chunk in re.split(r"\n\s*\n", raw):
        lines = [ln for ln in chunk.strip().splitlines() if ln.strip() and not re.fullmatch(r"-{3,}", ln.strip())]
        if lines:
            blocks.append(" ".join(ln.strip() for ln in lines))
    if len(blocks) != len(NAMES):
        raise ValueError(f"{path}: expected {len(NAMES)} blank-line separated prompts "
                         f"({', '.join(NAMES.values())}), found {len(blocks)}")
    return PromptSet({i + 1: b for i, b in enumerate(blocks)})
