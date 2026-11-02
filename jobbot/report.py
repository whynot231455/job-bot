"""report.md: everything a human needs to review a tailored resume before applying."""
from __future__ import annotations

from pathlib import Path

from .models import FactBank
from .prompts import NAMES, PromptSet


def write_report(path: Path, s: dict, bank: FactBank, cfg: dict, prompts: PromptSet,
                 checks: dict[str, bool], title: str, company: str) -> None:
    idx = bank.fact_index()
    a, after = s["analysis"], s["after"]
    L: list[str] = [f"# Tailoring report: {title} at {company}", ""]
    L += ["## Scores (prompt 1, resume vs this job)",
          f"- Master resume, before tailoring: **{a.match_score_100}/100**",
          f"- Tailored resume, after: **{after.match_score_100}/100**",
          f"- Pages: **{s['pages']}** (target {cfg['resume']['target_pages']}, cap {cfg['resume']['max_pages']})", ""]
    L += ["## Red flags spotted before tailoring"] + [f"- {r}" for r in a.red_flags] + [""]
    L += ["## Honest gaps (JD keywords with no evidence in your master file, NOT added)"]
    L += [f"- {g}" for g in s["gaps"]] or ["- none"]
    L += ["", "If you really have one of these skills, add it to the master file and re-run.", ""]
    L += ["## Keywords woven in (supported by your facts)"] + ([f"- {k}" for k in s["weave"]] or ["- none"]) + [""]

    L += ["## Resume content and its sources", ""]
    if s["final"].summary is not None:
        L += [f"**Summary:** {s['final'].summary.text}", f"  - sources: {', '.join(s['final'].summary.source_ids)}", ""]
    roles = {r.id: r for r in bank.roles}
    for rd in s["final"].roles:
        r = roles[rd.role_id]
        L.append(f"### {r.title}, {r.company} ({r.dates})")
        for b in rd.bullets:
            L.append(f"- {b.text}")
            for sid in b.source_ids:
                L.append(f"    - `{sid}`: {idx.get(sid, '?')}")
        L.append("")
    projs = {p.id: p for p in bank.projects}
    for pd in s["final"].projects:
        L.append(f"### Project: {projs[pd.project_id].name}  |  {', '.join(pd.tech)}")
        for b in pd.bullets:
            L.append(f"- {b.text}")
            for sid in b.source_ids:
                L.append(f"    - `{sid}`: {idx.get(sid, '?')}")
        L.append("")

    L += ["## Fact-check log", f"- Writer attempts: {s.get('attempts', 0)}"] + [f"- {x}" for x in s.get("log", [])]
    fb = s.get("fallback_notes") or []
    L += ["- Verbatim fallbacks used:"] + ([f"    - {n}" for n in fb] if fb else ["    - none"])
    L += ["", "## Skim test (prompt 4)"]
    L += [f"- flagged: {x.get('section', '?')}: {x.get('reason', '')}" for x in (s["skim"].skipped_sections if s.get("skim") else [])]
    L += [f"- applied: {t}" for t in s.get("skim_applied", [])]
    L += [f"- rejected by guard: {t}" for t in s.get("skim_rejected", [])]
    L += ["", "## Page fitting"] + ([f"- {n}" for n in s.get("fit_notes", [])] or ["- no trimming needed"])
    L += ["", "## ATS text-layer checks"] + [f"- {'PASS' if v else 'FAIL'}: {k}" for k, v in checks.items()]
    L += ["", "## Prompt versions used (hash of each prompt in your prompts file)"]
    L += [f"- {n} ({NAMES[n]}): `{h}`" for n, h in prompts.hashes.items()]
    L += ["", "## Models", f"- {cfg['llm']['models']}"]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
