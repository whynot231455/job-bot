"""High-level entry points: tailor a resume for one JD and write all outputs."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from .graph import build_graph
from .llm import LLM, OpenAICompatLLM
from .models import FactBank, ResumeDraft
from .parse_master import load_factbank
from .prompts import PromptSet, load_prompts
from .render import build_view, docx_ats_checks, heading_order_ok, pdf_text
from .text import slugify

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "config.yaml"
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    cfg["_root"] = str(p.parent)
    return cfg


def resolve(cfg: dict, key: str) -> Path:
    p = Path(cfg["paths"][key])
    return p if p.is_absolute() else Path(cfg["_root"]) / p


def tailor(jd_text: str, title: str, company: str, cfg: dict, llm: LLM | None = None,
           phone: str | None = None, out_dir: Path | None = None, log=print) -> dict:
    bank = load_factbank(resolve(cfg, "master"))
    prompts = load_prompts(resolve(cfg, "prompts_file"))
    llm = llm or OpenAICompatLLM(cfg)
    out = out_dir or (resolve(cfg, "out_dir") / date.today().isoformat() /
                      (slugify(f"{company}-{title}", 50) or "job"))
    out.mkdir(parents=True, exist_ok=True)
    pdf = out / "resume.pdf"
    (out / "jd.txt").write_text(jd_text, encoding="utf-8")

    graph = build_graph(llm, prompts, bank, cfg, log=log)
    state = graph.invoke({"jd_text": jd_text, "jd_title": title, "jd_company": company,
                          "pdf_path": str(pdf), "phone": phone})
    final: ResumeDraft = state["final"]
    view = build_view(final, bank, cfg, phone)       # resume.docx + resume.pdf were written by the fit step (Word)
    checks = {**ats_checks(pdf_text(pdf), view), **docx_ats_checks(out / "resume.docx")}
    from .report import write_report
    write_report(out / "report.md", state, bank, cfg, prompts, checks, title, company)
    return {"dir": out, "pdf": pdf, "docx": out / "resume.docx", "report": out / "report.md",
            "pages": state["pages"], "before": state["analysis"].match_score_100,
            "after": state["after"].match_score_100, "gaps": state["gaps"], "checks": checks}


def ats_checks(extracted: str, view) -> dict[str, bool]:
    """Verify the PDF text layer is intact and in Jake's section order."""
    heads = ["Education", "Experience"] + (["Projects"] if view.projects else []) + ["Technical Skills"]
    flat = re.sub(r"\s+", "", extracted)
    return {
        "all_headings_in_order": heading_order_ok(extracted, heads),
        "name_extracted": view.name.split()[0].lower() in extracted.lower(),
        "email_extracted": any("@" in t and t in extracted for t, _ in view.contact),
        "all_bullets_extracted": all(re.sub(r"\s+", "", b)[:40] in flat
                                     for e in view.experience for b in e.bullets),
    }
