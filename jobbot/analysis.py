"""Keyword support checks, relevance ranking and the LLM fact-check judge."""
from __future__ import annotations

import json
import math
import re

from .llm import LLM
from .models import (Analysis, Bullet, FactBank, JudgeResult, ResumeDraft,
                     Violation)
from .text import norm, tokens

STOPWORDS = set("""a an and are as at be by for from has have in is it its of on or that the this to was were will with
you your we our they their them us who what when where which while within without into over under more most less
than then also can could should would may might must not but if else per via using use used work working role
experience years year team teams strong ability skills skill knowledge good great excellent plus including
related relevant etc new build building develop developing development support responsible responsibilities
requirements required preferred nice job candidate looking join company business across other such like""".split())


def jd_keyword_tokens(jd_text: str) -> set[str]:
    return {t for t in tokens(jd_text) if len(t) >= 3 and t not in STOPWORDS and not t.isdigit()}


def relevance(text: str, jd_tokens: set[str]) -> float:
    toks = {t for t in tokens(text) if len(t) >= 3 and t not in STOPWORDS}
    if not toks:
        return 0.0
    return len(toks & jd_tokens) / math.sqrt(len(toks))


def keyword_supported(keyword: str, bank: FactBank) -> bool:
    """A keyword is supported only if all its meaningful words exist in the master file."""
    master = tokens(bank.full_text)
    if norm(keyword) and norm(keyword) in norm(bank.full_text):
        return True
    words = [w for w in tokens(keyword) if w not in STOPWORDS and len(w) > 1]
    return bool(words) and all(w in master for w in words)


def split_keywords(analysis: Analysis, bank: FactBank) -> tuple[list[str], list[str]]:
    """-> (supported keywords to weave, honest gaps). Decided by code, not by the LLM."""
    weave = [k for k in analysis.keywords_to_weave if keyword_supported(k, bank)]
    supported = [m.keyword for m in analysis.missing_keywords if keyword_supported(m.keyword, bank)]
    gaps = [m.keyword for m in analysis.missing_keywords if not keyword_supported(m.keyword, bank)]
    seen, merged = set(), []
    for k in weave + supported:
        if k.lower() not in seen:
            seen.add(k.lower())
            merged.append(k)
    return merged, gaps


JUDGE_SYSTEM = """You are a strict resume fact-checker. For each ITEM you get TEXT and the SOURCE facts it cites.
Decide using ONLY the sources:
- SUPPORTED: every claim in TEXT (action, scope, tool, outcome, number, seniority) is in the sources; paraphrase is fine.
- EMBELLISHED: the gist is supported, but TEXT adds scope, impact, ownership, certainty or strength the sources do not state.
- UNSUPPORTED: TEXT contains a claim that is absent from the sources.
Be strict about verbs: 'Contributed/Supported/Helped' is weaker than 'Led/Owned/Built'. Return one verdict per item id."""


def judge_draft(llm: LLM, draft: ResumeDraft, index: dict[str, str]) -> list[Violation]:
    items = []

    def add(where: str, b: Bullet) -> None:
        items.append({"id": where, "text": b.text,
                      "sources": [index[i] for i in b.source_ids if i in index]})

    add("summary", draft.summary)
    for rd in draft.roles:
        for i, b in enumerate(rd.bullets):
            add(f"role:{rd.role_id}:{i}", b)
    for pd in draft.projects:
        for i, b in enumerate(pd.bullets):
            add(f"project:{pd.project_id}:{i}", b)
    res = llm.complete_json("judge", JUDGE_SYSTEM, json.dumps(items, ensure_ascii=False), JudgeResult)
    got = {v.id: v for v in res.verdicts}
    out: list[Violation] = []
    for it in items:
        v = got.get(it["id"])
        if v is None:
            out.append(Violation(where=it["id"], rule="judge_missing", detail="judge returned no verdict"))
        elif v.verdict.upper() != "SUPPORTED":
            out.append(Violation(where=it["id"], rule=f"judge_{v.verdict.lower()}", detail=v.reason or v.verdict))
    return out


def judge_texts(llm: LLM, items: dict[str, tuple[str, list[str]]], index: dict[str, str]) -> list[Violation]:
    """Judge arbitrary (id -> (text, source_ids)) items."""
    payload = [{"id": k, "text": t, "sources": [index[i] for i in s if i in index]}
               for k, (t, s) in items.items()]
    if not payload:
        return []
    res = llm.complete_json("judge", JUDGE_SYSTEM, json.dumps(payload, ensure_ascii=False), JudgeResult)
    got = {v.id: v for v in res.verdicts}
    out = []
    for p in payload:
        v = got.get(p["id"])
        if v is None or v.verdict.upper() != "SUPPORTED":
            out.append(Violation(where=p["id"], rule="judge_" + (v.verdict.lower() if v else "missing"),
                                 detail=(v.reason if v else "no verdict")))
    return out


def strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)
