"""Deterministic fact guard: nothing reaches the resume unless the master file supports it.

Checks per bullet (see `check_bullet`):
  scope      cited source ids exist and belong to the same role / project
  numbers    every metric / count in the text exists in the cited sources
  seniority  "led/owned/architected/..." only if a cited source says so
  titles     "senior/principal/director/..." only if a cited source says so
  entities   capitalised tool/product names must appear somewhere in the master
  lexicon    known tech terms must appear somewhere in the master
  style      no AI-sounding filler
Skills are matched against the master skill vocabulary; structure is checked too.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .models import (Bullet, FactBank, ProjectDraft, ResumeDraft, RoleDraft,
                     Violation)
from .text import norm, tokens

MAX_BULLET_CHARS = 260
MIN_BULLET_CHARS = 25

_NUM_RE = re.compile(r"(?<![\w.])(\$?)(\d[\d,]*(?:\.\d+)?)(\s?(?:%|x\b|k\b|m\b|\+))?", re.I)
_NUM_WORDS = ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
              "twelve", "dozen", "dozens", "hundred", "hundreds", "thousand", "thousands",
              "million", "billion", "double", "doubled", "triple", "tripled", "twice", "half")

# word families; any member in the output needs some member in the cited sources
_VERB_FAMILIES = [
    {"led", "lead", "leads", "leading", "leader", "leadership"},
    {"owned", "own", "owns", "owning", "ownership"},
    {"architected", "architect", "architects", "architecting"},
    {"spearheaded", "spearhead", "spearheading"},
    {"managed", "manage", "manages", "managing", "management", "manager"},
    {"directed", "direct", "directing"},
    {"headed", "head", "heading"},
    {"oversaw", "oversee", "overseeing"},
    {"supervised", "supervise", "supervising"},
    {"mentored", "mentor", "mentoring"},
    {"pioneered", "pioneer"},
    {"founded", "founder", "cofounded"},
    {"championed", "champion"},
]
_TITLE_WORDS = {"senior", "principal", "staff", "director", "vp", "chief", "head", "executive"}

_STYLE_BANNED = [
    "results-driven", "result-driven", "passionate", "synerg", "leverag", "utiliz", "delve",
    "cutting-edge", "cutting edge", "proven track record", "go-getter", "team player",
    "self-starter", "think outside", "seamless", "world-class", "best-in-class", "game-changer",
    "dynamic professional", "rockstar", "ninja", "guru", "tapestry", "i am excited",
    "i'm excited", "thrilled",
]

_ALIASES = {"postgres": "postgresql", "js": "javascript", "ts": "typescript", "reactjs": "react",
            "nodejs": "node.js", "node": "node.js", "gen ai": "generative ai", "genai": "generative ai",
            "llm": "llms", "k8s": "kubernetes", "ml ops": "mlops"}


@lru_cache(maxsize=1)
def _lexicon() -> tuple[str, ...]:
    p = Path(__file__).parent / "data" / "tech_lexicon.txt"
    return tuple(t.strip() for t in p.read_text(encoding="utf-8").splitlines() if t.strip())


def _term_re(term: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9+#])" + re.escape(term) + r"(?![a-z0-9+#])")


class Guard:
    def __init__(self, bank: FactBank, cfg: dict | None = None):
        self.bank = bank
        self.cfg = (cfg or {}).get("resume", {})
        self.index = bank.fact_index()
        self.master_lower = bank.full_text.lower()
        self.master_tokens = tokens(bank.full_text)
        self.skill_norms = {norm(s) for s in bank.skills}
        self.skill_norms |= {norm(s.split("(")[0]) for s in bank.skills}
        self.role_titles_text = " ".join(f"{r.title} {r.company}" for r in bank.roles).lower()
        self.certs = {c.id for c in bank.certs}
        self.role_ids = {r.id for r in bank.roles}
        self.project_ids = {p.id for p in bank.projects}

    # ------------------------------------------------------------------ text
    def _sources_text(self, ids: list[str]) -> str:
        return " ".join(self.index.get(i, "") for i in ids)

    @staticmethod
    def _numbers(text: str) -> list[tuple[str, bool, str]]:
        """-> [(core, strict, previous_word)] ; strict = has %, $, x, k, m, + marker."""
        out = []
        for m in _NUM_RE.finditer(text):
            core = m.group(2).replace(",", "").rstrip(".")
            strict = bool(m.group(1) or m.group(3))
            prev = re.findall(r"([A-Za-z.+#]+)\s*$", text[:m.start()])
            out.append((core, strict, prev[0].lower() if prev else ""))
        return out

    def check_text(self, text: str, source_ids: list[str], where: str, *, scope_prefix: str | None = None,
                   check_length: bool = True) -> list[Violation]:
        v: list[Violation] = []

        def add(rule: str, detail: str) -> None:
            v.append(Violation(where=where, rule=rule, detail=detail))

        bad = [i for i in source_ids if i not in self.index]
        if bad:
            add("unknown_source", f"source ids not in master: {bad}")
        if scope_prefix:
            out_of_scope = [i for i in source_ids if i in self.index and not i.startswith(scope_prefix + ".")]
            if out_of_scope:
                add("wrong_scope", f"{out_of_scope} do not belong to {scope_prefix}")
        src = self._sources_text([i for i in source_ids if i in self.index])
        src_lower = src.lower()
        low = text.lower()

        if check_length:
            if len(text) > MAX_BULLET_CHARS:
                add("too_long", f"{len(text)} chars (max {MAX_BULLET_CHARS})")
            if len(text) < MIN_BULLET_CHARS:
                add("too_short", f"{len(text)} chars")

        # numbers
        src_nums = {c for c, _, _ in self._numbers(src)}
        src_strict = {c for c, s, _ in self._numbers(src) if s}
        for core, strict, prev in self._numbers(text):
            if strict:
                ok = core in src_strict
            else:
                ok = core in src_nums or (prev and f"{prev} {core}" in self.master_lower)
            if not ok:
                add("number_not_in_sources", f"'{core}' is not stated in the cited sources")
        for w in _NUM_WORDS:
            if re.search(rf"\b{w}\b", low) and not re.search(rf"\b{w}\b", src_lower):
                add("number_not_in_sources", f"'{w}' is not stated in the cited sources")

        # seniority / scope inflation
        words = set(re.findall(r"[a-z]+", low))
        src_words = set(re.findall(r"[a-z]+", src_lower))
        for fam in _VERB_FAMILIES:
            if words & fam and not (src_words & fam):
                add("seniority_inflation", f"'{sorted(words & fam)[0]}' is not supported by the cited sources")
        for t in _TITLE_WORDS:
            if t in words and t not in src_words and t not in self.role_titles_text:
                add("title_inflation", f"'{t}' is not supported by the cited sources")

        # capitalised entities (tools, products, employers) must exist in master
        for tok, at_start in self._capitalised(text):
            if at_start:
                continue
            t = tok.lower().strip(".")
            pieces = [p for p in re.split(r"[-/.]", t) if p]
            if t in self.master_tokens or all(p in self.master_tokens for p in pieces):
                continue
            add("unknown_entity", f"'{tok}' does not appear in the master file")

        # known tech terms
        for term in _lexicon():
            if _term_re(term).search(low) and not _term_re(term).search(self.master_lower):
                add("unknown_tech", f"'{term}' does not appear in the master file")

        for phrase in _STYLE_BANNED:
            if phrase in low:
                add("style", f"avoid '{phrase}'")
        return _dedupe(v)

    @staticmethod
    def _capitalised(text: str) -> list[tuple[str, bool]]:
        out = []
        for m in re.finditer(r"\b[A-Z][A-Za-z0-9+#]*(?:[./-][A-Za-z0-9+#]+)*", text):
            before = text[:m.start()].rstrip()
            at_start = (not before) or before[-1] in ".!?:;•-–—("
            out.append((m.group(0), at_start))
        return out

    # -------------------------------------------------------------- structure
    def check_skill(self, item: str) -> bool:
        n = norm(item)
        n = _ALIASES.get(n, n)
        return n in self.skill_norms or norm(_ALIASES.get(n, n)) in self.skill_norms

    def check_draft(self, d: ResumeDraft) -> list[Violation]:
        v: list[Violation] = []
        cfg = self.cfg
        if d.summary is not None:
            v += self.check_text(d.summary.text, d.summary.source_ids, "summary", check_length=False)
            if len(d.summary.text) > 600:
                v.append(Violation(where="summary", rule="too_long", detail="summary over 600 chars"))

        seen_roles = set()
        for rd in d.roles:
            if rd.role_id not in self.role_ids:
                v.append(Violation(where="structure", rule="unknown_role", detail=rd.role_id))
                continue
            if rd.role_id in seen_roles:
                v.append(Violation(where="structure", rule="duplicate_role", detail=rd.role_id))
            seen_roles.add(rd.role_id)
            if len(rd.bullets) > cfg.get("max_bullets_per_role", 4):
                v.append(Violation(where=f"role:{rd.role_id}", rule="too_many_bullets",
                                   detail=f"max {cfg.get('max_bullets_per_role', 4)}"))
            for i, b in enumerate(rd.bullets):
                v += self.check_text(b.text, b.source_ids, f"role:{rd.role_id}:{i}", scope_prefix=rd.role_id)
        seen_p = set()
        for pd in d.projects:
            if pd.project_id not in self.project_ids:
                v.append(Violation(where="structure", rule="unknown_project", detail=pd.project_id))
                continue
            if pd.project_id in seen_p:
                v.append(Violation(where="structure", rule="duplicate_project", detail=pd.project_id))
            seen_p.add(pd.project_id)
            for t in pd.tech:
                if not self.check_skill(t):
                    v.append(Violation(where=f"project:{pd.project_id}", rule="unknown_skill",
                                       detail=f"tech '{t}' is not in the master skills list"))
            for i, b in enumerate(pd.bullets):
                v += self.check_text(b.text, b.source_ids, f"project:{pd.project_id}:{i}",
                                     scope_prefix=pd.project_id)
        for sg in d.skills:
            for item in sg.items:
                if not self.check_skill(item):
                    v.append(Violation(where="skills", rule="unknown_skill",
                                       detail=f"'{item}' is not in the master skills list"))
        for cid in d.cert_ids:
            if cid not in self.certs:
                v.append(Violation(where="structure", rule="unknown_cert", detail=cid))
        return v


def _dedupe(vs: list[Violation]) -> list[Violation]:
    seen, out = set(), []
    for x in vs:
        k = (x.where, x.rule, x.detail)
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


# --------------------------------------------------------------------- repair
def repair_with_verbatim(d: ResumeDraft, violations: list[Violation], bank: FactBank,
                         guard: Guard) -> tuple[ResumeDraft, list[str]]:
    """Replace every violating item with verbatim master content (or drop it).

    Guarantees the returned draft is never less faithful than the master.
    """
    notes: list[str] = []
    bad_where = {x.where for x in violations}
    d = d.model_copy(deep=True)

    if "summary" in bad_where and d.summary is not None:
        d.summary = Bullet(text=" ".join(f.text for f in bank.summary[:2]),
                           source_ids=[f.id for f in bank.summary[:2]])
        notes.append("summary: replaced with verbatim master sentences")

    def fix_bullets(bullets: list[Bullet], prefix: str, where_prefix: str) -> list[Bullet]:
        out, used = [], set()
        for i, b in enumerate(bullets):
            if f"{where_prefix}:{i}" not in bad_where:
                out.append(b)
                used.update(b.source_ids)
                continue
            repl = next((s for s in b.source_ids if s in guard.index and s.startswith(prefix + ".")
                         and s not in used), None)
            if repl:
                out.append(Bullet(text=guard.index[repl], source_ids=[repl]))
                used.add(repl)
                notes.append(f"{where_prefix}:{i}: replaced with verbatim {repl}")
            else:
                notes.append(f"{where_prefix}:{i}: dropped (no verbatim fallback)")
        return out

    roles = []
    for rd in d.roles:
        if rd.role_id not in guard.role_ids:
            notes.append(f"dropped unknown role {rd.role_id}")
            continue
        roles.append(RoleDraft(role_id=rd.role_id,
                               bullets=fix_bullets(rd.bullets, rd.role_id, f"role:{rd.role_id}")))
    d.roles = [r for r in roles if r.bullets]
    projects = []
    for pd in d.projects:
        if pd.project_id not in guard.project_ids:
            continue
        projects.append(ProjectDraft(project_id=pd.project_id,
                                     tech=[t for t in pd.tech if guard.check_skill(t)],
                                     bullets=fix_bullets(pd.bullets, pd.project_id, f"project:{pd.project_id}")))
    d.projects = [p for p in projects if p.bullets]
    for sg in d.skills:
        keep = [i for i in sg.items if guard.check_skill(i)]
        if len(keep) != len(sg.items):
            notes.append(f"skills: removed {[i for i in sg.items if i not in keep]}")
        sg.items = keep
    d.skills = [s for s in d.skills if s.items]
    d.cert_ids = [c for c in d.cert_ids if c in guard.certs]
    return d, notes
