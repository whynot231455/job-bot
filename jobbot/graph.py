"""LangGraph pipeline: analyze -> rewrite -> guard (loop) -> skim -> fit -> post-analyze."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from .analysis import judge_draft, judge_texts, split_keywords
from .fit import fit_to_pages
from .guard import Guard, repair_with_verbatim
from .llm import LLM
from .models import (Analysis, FactBank, ResumeDraft, SkimResult, Violation)
from .prompting import RULES, render_factbank
from .prompts import PromptSet
from .render import build_view, view_to_text


class State(TypedDict, total=False):
    jd_text: str
    jd_title: str
    jd_company: str
    pdf_path: str
    phone: str | None
    analysis: Analysis
    weave: list[str]
    gaps: list[str]
    draft: ResumeDraft
    violations: list[Violation]
    attempts: int
    log: list[str]
    fallback_notes: list[str]
    skim: SkimResult
    skim_applied: list[str]
    skim_rejected: list[str]
    fit_notes: list[str]
    pages: int
    final: ResumeDraft
    after: Analysis


ANALYZE_TASK = """Task: follow the instruction above. Return JSON with:
- match_score_100: integer
- missing_keywords: exactly 5 job-description keywords/phrases missing from the resume. If the fact bank genuinely supports one, list the evidence fact ids; otherwise leave evidence_ids empty (it is a real gap).
- red_flags: exactly 3 things a hiring manager would notice within 10 seconds
- keywords_to_weave: up to 12 JD keywords that the fact bank SUPPORTS and that should appear in the tailored resume."""


def build_graph(llm: LLM, prompts: PromptSet, bank: FactBank, cfg: dict, log=print):
    rc = cfg["resume"]
    guard = Guard(bank, cfg)
    facts = render_factbank(bank)
    max_attempts = rc.get("max_attempts", 3)
    use_judge = cfg["llm"].get("judge_enabled", True)

    def jd_block(s: State) -> str:
        head = f"JOB: {s.get('jd_title', '')} at {s.get('jd_company', '')}".strip()
        return f"{head}\n\nJOB DESCRIPTION:\n{s['jd_text']}"

    def analyze(s: State) -> dict[str, Any]:
        log("[analyze] scoring master resume against the JD (prompt 1)")
        system = f"{prompts.get(1)}\n\n{ANALYZE_TASK}\n\n{RULES}"
        a = llm.complete_json("fast", system, f"{jd_block(s)}\n\nRESUME (as the fact bank):\n{facts}", Analysis)
        weave, gaps = split_keywords(a, bank)
        return {"analysis": a, "weave": weave, "gaps": gaps, "attempts": 0, "log": []}

    def rewrite_task(s: State) -> str:
        summary_rule = ("- summary: 2-3 sentences, max 450 characters, built from summary source sentences and facts; cite source_ids."
                        if rc.get("include_summary") else
                        "- summary: omit it (set to null). The template has no summary section, so put keywords into bullets and skills.")
        return f"""Task: build the tailored resume as JSON (ResumeDraft). Template: Jake's resume (Education, Experience, Projects, Technical Skills).
{summary_rule}
- roles: include the roles most relevant to the job (usually 3-5); per role {rc.get('min_bullets_per_role', 2)}-{rc.get('max_bullets_per_role', 4)} bullets, each ONE line under 220 characters, strongest/most relevant first.
- bullet style (Google XYZ): "Accomplished X, as measured by Y, by doing Z" ONLY where the cited fact contains a number for Y. Otherwise write "did X by doing Z" with no number at all. Start with a past-tense verb that the cited fact supports.
- projects: up to {rc.get('max_projects', 3)} most relevant, {rc.get('max_bullets_per_project', 3)} bullets max each; tech = the 3-6 tools used, only from ALLOWED SKILLS (shown after the project name).
- skills: 3-5 labelled groups such as Languages, Frameworks, Developer Tools, AI/ML, Cloud (Jake's style); only ALLOWED SKILLS; job-relevant items first.
- cert_ids: up to {rc.get('max_certs', 6)} most relevant certification ids.
- Keywords the facts support and you should weave in naturally: {s.get('weave') or 'none'}.
- Honest gaps (do NOT mention or imply): {s.get('gaps') or 'none'}.
- Fix these red flags where the facts allow: {s['analysis'].red_flags}."""

    def rewrite(s: State) -> dict[str, Any]:
        attempt = s.get("attempts", 0) + 1
        log(f"[rewrite] attempt {attempt}/{max_attempts} (prompt 2)")
        system = f"{prompts.get(2)}\n\n{rewrite_task(s)}\n\n{RULES}"
        user = f"{jd_block(s)}\n\n{facts}"
        if s.get("violations"):
            user += ("\n\nYOUR PREVIOUS DRAFT:\n" + s["draft"].model_dump_json() +
                     "\n\nFIX EVERY ONE OF THESE PROBLEMS (rewrite just those items; keep the rest):\n" +
                     "\n".join(f"- {v.where}: {v.rule}: {v.detail}" for v in s["violations"]))
        draft = llm.complete_json("writer", system, user, ResumeDraft)
        return {"draft": draft, "attempts": attempt}

    def check(s: State) -> dict[str, Any]:
        d = s["draft"]
        v = guard.check_draft(d)
        if not v and use_judge:
            log("[guard] deterministic checks passed; running LLM fact-check judge")
            v = judge_draft(llm, d, guard.index)
        log(f"[guard] {len(v)} violation(s)")
        for x in v[:8]:
            log(f"    {x.where}: {x.rule}: {x.detail}")
        return {"violations": v, "log": s.get("log", []) + [f"attempt {s['attempts']}: {len(v)} violation(s)"]}

    def route(s: State) -> str:
        if not s["violations"]:
            return "skim"
        return "rewrite" if s["attempts"] < max_attempts else "repair"

    def repair(s: State) -> dict[str, Any]:
        log("[repair] attempts exhausted: swapping violating items for verbatim master text")
        d, notes = repair_with_verbatim(s["draft"], s["violations"], bank, guard)
        residual = guard.check_draft(d)
        # verbatim text can exceed length limits; only hard fact rules matter now
        residual = [x for x in residual if x.rule not in ("too_long", "too_short")]
        if residual:
            d, more = repair_with_verbatim(d, residual, bank, guard)
            notes += more
        return {"draft": d, "fallback_notes": notes, "violations": []}

    def skim(s: State) -> dict[str, Any]:
        log("[skim] ATS / 200-resume skim test (prompt 4)")
        view = build_view(s["draft"], bank, cfg, s.get("phone"))
        system = (f"{prompts.get(4)}\n\nTask: return JSON. skipped_sections: list of {{section, reason}}. "
                  f"replacements: rewritten items for only the weakest parts. target is 'summary', "
                  f"'role:<role_id>:<bullet index starting at 0>' or 'project:<project_id>:<index>'. "
                  f"Each replacement needs source_ids and must obey the rules. Max 4 replacements; "
                  f"return none if the resume is already strong.\n\n{RULES}")
        res = llm.complete_json("writer", system,
                                f"{jd_block(s)}\n\nRESUME AS IT STANDS:\n{view_to_text(view)}\n\n{facts}", SkimResult)
        d = s["draft"].model_copy(deep=True)
        applied, rejected = [], []
        candidates: dict[str, tuple[str, list[str]]] = {}
        for rep in res.replacements[:4]:
            where, scope = _target(rep.target, d)
            if where is None:
                rejected.append(f"{rep.target}: unknown target")
                continue
            v = guard.check_text(rep.text, rep.source_ids, where, scope_prefix=scope,
                                 check_length=(where != "summary"))
            if v:
                rejected.append(f"{rep.target}: {v[0].rule} - {v[0].detail}")
                continue
            candidates[rep.target] = (rep.text, rep.source_ids)
        if use_judge and candidates:
            bad = {x.where for x in judge_texts(llm, {k: v for k, v in candidates.items()}, guard.index)}
            for k in list(candidates):
                if k in bad:
                    rejected.append(f"{k}: judge rejected")
                    candidates.pop(k)
        for target, (text, ids) in candidates.items():
            _set(d, target, text, ids)
            applied.append(target)
        log(f"[skim] applied {len(applied)}, rejected {len(rejected)}")
        return {"draft": d, "skim": res, "skim_applied": applied, "skim_rejected": rejected}

    def fit(s: State) -> dict[str, Any]:
        log("[fit] rendering PDF and enforcing the page budget")
        d, pages, notes = fit_to_pages(s["draft"], bank, cfg, s["jd_text"], Path(s["pdf_path"]), s.get("phone"))
        log(f"[fit] {pages} page(s); {len(notes)} trim step(s)")
        return {"final": d, "pages": pages, "fit_notes": notes}

    def post(s: State) -> dict[str, Any]:
        log("[post-analyze] re-scoring the tailored resume (prompt 1)")
        text = view_to_text(build_view(s["final"], bank, cfg, s.get("phone")))
        system = f"{prompts.get(1)}\n\n{ANALYZE_TASK}\n\n{RULES}"
        a = llm.complete_json("fast", system, f"{jd_block(s)}\n\nRESUME:\n{text}\n\n{facts}", Analysis)
        return {"after": a}

    g = StateGraph(State)
    for name, fn in [("analyze", analyze), ("rewrite", rewrite), ("check", check), ("repair", repair),
                     ("skim", skim), ("fit", fit), ("post", post)]:
        g.add_node(name, fn)
    g.set_entry_point("analyze")
    g.add_edge("analyze", "rewrite")
    g.add_edge("rewrite", "check")
    g.add_conditional_edges("check", route, {"rewrite": "rewrite", "repair": "repair", "skim": "skim"})
    g.add_edge("repair", "skim")
    g.add_edge("skim", "fit")
    g.add_edge("fit", "post")
    g.add_edge("post", END)
    return g.compile()


def _target(target: str, d: ResumeDraft) -> tuple[str | None, str | None]:
    if target == "summary":
        return ("summary", None) if d.summary is not None else (None, None)
    parts = target.split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        return None, None
    kind, ident, idx = parts[0], parts[1], int(parts[2])
    pool = d.roles if kind == "role" else d.projects if kind == "project" else None
    if pool is None:
        return None, None
    for item in pool:
        if (item.role_id if kind == "role" else item.project_id) == ident and idx < len(item.bullets):
            return target, ident
    return None, None


def _set(d: ResumeDraft, target: str, text: str, ids: list[str]) -> None:
    from .models import Bullet
    b = Bullet(text=text, source_ids=ids)
    if target == "summary":
        d.summary = b
        return
    kind, ident, idx = target.split(":")
    pool = d.roles if kind == "role" else d.projects
    for item in pool:
        if (item.role_id if kind == "role" else item.project_id) == ident:
            item.bullets[int(idx)] = b
