"""Job-fit score /10: LLM extracts and matches, plain code does the arithmetic."""
from __future__ import annotations

import json
import re

from .llm import LLM
from .models import (FactBank, JobRequirements, MatchResult, ReqMatch,
                     ScoreResult)
from .parse_master import years_experience
from .prompting import render_factbank

EXTRACT_SYSTEM = """Extract structured requirements from this job posting. Do NOT score anything.
- country_code: ISO-2 code of where the job is based ("" if unknown). work_mode: onsite | hybrid | remote.
- remote_region_restriction: e.g. "US only", "EU timezone"; "" if none.
- seniority: entry | junior | mid | senior | lead | unspecified.
- min_years: minimum years of experience required as a number, or null.
- must_have: required skills/qualifications as short phrases (max 12). nice_to_have: preferred ones (max 8).
- languages_required: human languages that are required (e.g. Arabic) - not programming languages.
- role_family: one of ai_engineer | ui_ux | product_engineer | data_analyst | other."""

MATCH_SYSTEM = """You compare job requirements with a candidate's fact bank. For EVERY requirement return a verdict:
- yes: the fact bank clearly shows the candidate has done/used it
- partial: closely related experience exists
- no: no evidence
Cite evidence_ids (fact ids from the bank) for yes/partial. Never guess: no evidence means no."""


def extract_requirements(llm: LLM, title: str, company: str, jd: str) -> JobRequirements:
    r = llm.complete_json("fast", EXTRACT_SYSTEM, f"TITLE: {title}\nCOMPANY: {company}\n\n{jd[:9000]}", JobRequirements)
    if not r.title:
        r.title = title
    return r


def match_requirements(llm: LLM, req: JobRequirements, bank: FactBank) -> MatchResult:
    payload = {"must_have": req.must_have, "nice_to_have": req.nice_to_have}
    m = llm.complete_json("fast", MATCH_SYSTEM, f"{json.dumps(payload)}\n\n{render_factbank(bank)}", MatchResult)
    valid = set(bank.fact_index()) | {c.id for c in bank.certs}
    for lst in (m.must, m.nice):
        for x in lst:
            x.evidence_ids = [e for e in x.evidence_ids if e in valid]
            if x.verdict in ("yes", "partial") and not x.evidence_ids:
                x.verdict = "no"       # a claim without checkable evidence does not count
    return m


def _cov(items: list[ReqMatch], expected: list[str]) -> float:
    if not expected:
        return 0.5
    by = {x.requirement.lower(): x for x in items}
    total = 0.0
    for e in expected:
        x = by.get(e.lower())
        total += {"yes": 1.0, "partial": 0.5}.get(x.verdict, 0.0) if x else 0.0
    return total / len(expected)


def compute_score(req: JobRequirements, m: MatchResult, cand_years: float, cfg: dict) -> ScoreResult:
    sc = cfg["scoring"]
    w, prof = sc["weights"], sc["profile"]
    must, nice = _cov(m.must, req.must_have), _cov(m.nice, req.nice_to_have)

    gates: list[str] = []
    if req.min_years is None:
        exp = {"entry": 1.0, "junior": 1.0, "mid": 0.5, "senior": 0.1, "lead": 0.05}.get(req.seniority, 0.7)
    else:
        gap = req.min_years - cand_years
        exp = 1.0 if gap <= 0 else 0.8 if gap <= 1 else 0.5 if gap <= 2 else 0.25 if gap <= 3 else 0.0
        if gap > 3:
            gates.append(f"needs {req.min_years:g}+ years, you have about {cand_years:g}")
    if req.seniority in ("senior", "lead"):
        gates.append(f"{req.seniority}-level role")

    role = sc["role_weights"].get(req.role_family, sc["role_weights"].get("other", 0.2))

    country = req.country_code.upper()
    if req.work_mode == "remote":
        logi = 1.0 if (prof.get("remote_ok", True) and not req.remote_region_restriction) else 0.2
        if req.remote_region_restriction:
            gates.append(f"remote but restricted: {req.remote_region_restriction}")
    elif not country:
        logi = 0.6
    elif country in prof["allowed_countries"]:
        logi = 1.0
    else:
        logi = 0.0
        gates.append(f"based in {country}, outside your allowed countries")
    spoken = {l.lower() for l in prof.get("spoken_languages", [])}
    for lang in req.languages_required:
        if lang.lower() not in spoken:
            gates.append(f"requires {lang}")

    raw = 10 * (w["must"] * must + w["nice"] * nice + w["experience"] * exp + w["role"] * role + w["logistics"] * logi)
    score = min(raw, sc.get("gate_cap", 4.0)) if gates else raw
    score = round(score, 1)
    band = "strong" if score >= sc["strong_threshold"] else "stretch" if score >= sc["stretch_threshold"] else "skip"
    return ScoreResult(score=score, band=band, gates=gates, must=m.must, nice=m.nice, requirements=req,
                       components={"must": round(must, 2), "nice": round(nice, 2), "experience": round(exp, 2),
                                   "role": round(role, 2), "logistics": round(logi, 2), "raw": round(raw, 1)})


def score_job(llm: LLM, title: str, company: str, jd: str, bank: FactBank, cfg: dict) -> ScoreResult:
    req = extract_requirements(llm, title, company, jd)
    m = match_requirements(llm, req, bank)
    cand = cfg["scoring"]["profile"].get("years_experience") or years_experience(bank)
    return compute_score(req, m, cand, cfg)


def title_prefilter(title: str, description: str, cfg: dict) -> bool:
    """Cheap pre-filter to save LLM calls: drop senior titles and clearly unrelated jobs."""
    j = cfg["jobs"]
    t = title.lower()
    if any(re.search(p, t) for p in j.get("title_exclude", [])):
        return False
    inc = j.get("title_include", [])
    return not inc or any(re.search(rf"\b{re.escape(p)}", t) for p in inc)
