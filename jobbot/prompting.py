"""Shared prompt scaffolding: hard rules + fact-bank rendering."""
from __future__ import annotations

from .models import FactBank
from .parse_master import role_sort_key

RULES = """HARD RULES (code verifies these; violating items are discarded):
1. Use ONLY facts from the CANDIDATE FACT BANK. Never invent employers, titles, dates, tools, metrics, numbers, team sizes, outcomes or responsibilities.
2. Every bullet cites source_ids (fact ids). A role bullet may cite only facts of that same role; a project bullet only facts of that same project.
3. Numbers: use only numbers that appear in the cited facts. If the facts hold no number, describe the outcome in words with NO number. Never add or round up a metric.
4. Do not upgrade scope or seniority: do not write led, owned, architected, managed, mentored, senior etc. unless a cited fact says it.
5. Weave a job-description keyword in only where the fact bank genuinely supports it. Unsupported keywords are gaps: never insert them.
6. Skills: only items from ALLOWED SKILLS, spelled the same way.
7. Write plainly and specifically, like a person. No filler such as results-driven, passionate, leveraged, spearheaded, seamless.
8. ATS-safe plain text: no tables, emoji, icons or special symbols."""


def render_factbank(bank: FactBank) -> str:
    out = ["CANDIDATE FACT BANK", "", "SUMMARY SOURCE SENTENCES:"]
    out += [f"  {f.id}: {f.text}" for f in bank.summary]
    out += ["", "ROLES (newest first):"]
    for r in sorted(bank.roles, key=role_sort_key, reverse=True):
        out.append(f"[{r.id}] {r.title} - {r.company} ({r.dates}{', ' + r.location if r.location else ''})")
        out += [f"  {b.id}: {b.text}" for b in r.bullets]
    out += ["", "PROJECTS:"]
    for p in bank.projects:
        out.append(f"[{p.id}] {p.name}")
        out += [f"  {b.id}: {b.text}" for b in p.bullets]
    out += ["", "ALLOWED SKILLS: " + " | ".join(bank.skills), "", "CERTIFICATIONS:"]
    out += [f"  {c.id}: {c.name} ({c.issuer}, {c.date})" for c in bank.certs]
    out += ["", "EDUCATION: " + "; ".join(f"{e.degree} {e.field}, {e.institution} ({e.duration})"
                                        for e in bank.education)]
    return "\n".join(out)
