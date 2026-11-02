"""Trim a draft until the rendered PDF fits the page budget.

Removal tiers, cheapest first (lowest JD relevance goes first inside a tier):
  0  certifications beyond 4         3  whole projects
  1  project bullets beyond 1/project 4  certifications beyond 2
  2  role bullets beyond the minimum  5  role bullets down to 1
                                      6  whole roles (keeps at least 2)
Rule: if the next cut would be tier >= 3 and we already have an acceptable 2-page
layout (page 2 at least `second_page_min_fill` full), keep the 2 pages instead.
"""
from __future__ import annotations

from pathlib import Path

from .analysis import relevance
from .models import FactBank, ResumeDraft
from .render import WordRenderer, build_view


def _pick(d: ResumeDraft, cfg_r: dict, jd_tokens: set[str]):
    """Return (tier, kind, args) for the next removal, or None."""
    min_b = cfg_r.get("min_bullets_per_role", 2)
    cands: list[tuple[int, float, tuple]] = []
    if len(d.cert_ids) > 4:
        cands.append((0, 0.0, ("cert", len(d.cert_ids) - 1)))
    for pi, p in enumerate(d.projects):
        if len(p.bullets) > 1:
            bi = min(range(1, len(p.bullets)), key=lambda i: relevance(p.bullets[i].text, jd_tokens))
            cands.append((1, relevance(p.bullets[bi].text, jd_tokens), ("pbullet", pi, bi)))
    for ri, r in enumerate(d.roles):
        if len(r.bullets) > min_b:
            bi = min(range(len(r.bullets)), key=lambda i: relevance(r.bullets[i].text, jd_tokens))
            cands.append((2, relevance(r.bullets[bi].text, jd_tokens), ("rbullet", ri, bi)))
    for pi, p in enumerate(d.projects):
        cands.append((3, sum(relevance(b.text, jd_tokens) for b in p.bullets), ("project", pi)))
    if len(d.cert_ids) > 2:
        cands.append((4, 0.0, ("cert", len(d.cert_ids) - 1)))
    for ri, r in enumerate(d.roles):
        if len(r.bullets) > 1:
            bi = min(range(len(r.bullets)), key=lambda i: relevance(r.bullets[i].text, jd_tokens))
            cands.append((5, relevance(r.bullets[bi].text, jd_tokens), ("rbullet", ri, bi)))
    if len(d.roles) > 2:
        ri = min(range(len(d.roles)), key=lambda i: sum(relevance(b.text, jd_tokens) for b in d.roles[i].bullets))
        cands.append((6, 0.0, ("role", ri)))
    if not cands:
        return None
    tier, _, args = min(cands, key=lambda c: (c[0], c[1]))
    return tier, args


def _apply(d: ResumeDraft, args: tuple) -> str:
    kind = args[0]
    if kind == "cert":
        cid = d.cert_ids.pop(args[1])
        return f"dropped certification {cid}"
    if kind == "pbullet":
        b = d.projects[args[1]].bullets.pop(args[2])
        return f"dropped project bullet: {b.text[:60]}..."
    if kind == "rbullet":
        b = d.roles[args[1]].bullets.pop(args[2])
        return f"dropped role bullet: {b.text[:60]}..."
    if kind == "project":
        p = d.projects.pop(args[1])
        return f"dropped project {p.project_id}"
    r = d.roles.pop(args[1])
    return f"dropped role {r.role_id}"


def fit_to_pages(draft: ResumeDraft, bank: FactBank, cfg: dict, jd_text: str, pdf_path: Path,
                 phone: str | None = None) -> tuple[ResumeDraft, int, list[str]]:
    from .analysis import jd_keyword_tokens
    rc = cfg["resume"]
    target, cap, min_fill = rc.get("target_pages", 1), rc.get("max_pages", 2), rc.get("second_page_min_fill", 0.3)
    jd_tokens = jd_keyword_tokens(jd_text)
    docx_path = pdf_path.with_suffix('.docx')
    d = draft.model_copy(deep=True)
    notes: list[str] = []
    with WordRenderer() as pr:
        for _ in range(60):
            pages, fill = pr.render(build_view(d, bank, cfg, phone), docx_path, pdf_path)
            if pages <= target:
                break
            nxt = _pick(d, rc, jd_tokens)
            if nxt is None:
                break
            tier, args = nxt
            if pages <= cap and fill >= min_fill and tier >= 3:
                notes.append(f"kept 2 pages (page 2 is {fill:.0%} full); further cuts would remove whole sections")
                break
            notes.append(f"{pages} page(s) -> {_apply(d, args)}")
        else:
            notes.append("fit loop hit its iteration limit")
        pages, fill = pr.render(build_view(d, bank, cfg, phone), docx_path, pdf_path)
        # last resort: font shrink down to the floor, then more cuts if still over the hard cap
        font = rc.get("font_pt", 11.0)
        while pages > cap and font > rc.get("min_font_pt", 10.0):
            font = max(rc.get("min_font_pt", 10.0), font - 0.25)
            pages, fill = pr.render(build_view(d, bank, cfg, phone, font_pt=font), docx_path, pdf_path)
            notes.append(f"font reduced to {font}pt")
        while pages > cap:
            nxt = _pick(d, rc, jd_tokens)
            if nxt is None:
                break
            notes.append(f"over hard cap -> {_apply(d, nxt[1])}")
            pages, fill = pr.render(build_view(d, bank, cfg, phone, font_pt=font), docx_path, pdf_path)
    return d, pages, notes
