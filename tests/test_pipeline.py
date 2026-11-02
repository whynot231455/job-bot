"""End-to-end pipeline with a scripted fake model (real parser, guard, renderer, PDF engine)."""
import pytest
from pypdf import PdfReader

from jobbot.pipeline import tailor
from tests.conftest import FakeLLM

JD = """AI Engineer, Dubai. Build LLM agents with LangGraph and RAG on AWS. Python, FastAPI, Docker.
Nice to have: Kubernetes, Terraform, Snowflake. 0-2 years of experience."""


def run(tmp_path, cfg, bank, **kw):
    llm = FakeLLM(bank, **kw)
    res = tailor(JD, "AI Engineer", "Acme", cfg, llm=llm, out_dir=tmp_path, log=lambda *_: None)
    return res, llm


def test_hallucination_is_caught_and_rewritten(tmp_path, cfg, bank):
    res, llm = run(tmp_path, cfg, bank, bad_first=True)
    assert llm.writer_calls == 2                       # attempt 1 rejected, attempt 2 accepted
    text = PdfReader(str(res["pdf"])).pages[0].extract_text()
    assert "Kubernetes" not in text and "25%" not in text and "team of 8" not in text
    report = res["report"].read_text(encoding="utf-8")
    assert "attempt 1: " in report and "Verbatim fallbacks used" in report


def test_persistent_hallucination_falls_back_to_verbatim(tmp_path, cfg, bank):
    res, llm = run(tmp_path, cfg, bank, always_bad=True)
    assert llm.writer_calls == cfg["resume"]["max_attempts"]
    text = " ".join(p.extract_text() for p in PdfReader(str(res["pdf"])).pages)
    assert "Kubernetes" not in text and "25%" not in text
    report = res["report"].read_text(encoding="utf-8")
    assert "replaced with verbatim" in report


def test_outputs_and_page_cap(tmp_path, cfg, bank):
    res, _ = run(tmp_path, cfg, bank)
    assert res["pdf"].exists() and res["docx"].exists() and res["report"].exists()
    assert 1 <= len(PdfReader(str(res["pdf"])).pages) <= cfg["resume"]["max_pages"]
    assert res["pages"] == len(PdfReader(str(res["pdf"])).pages)
    assert all(res["checks"].values()), res["checks"]


def test_gap_keywords_reported_not_inserted(tmp_path, cfg, bank):
    res, _ = run(tmp_path, cfg, bank)
    assert "Kubernetes" in res["gaps"] and "Terraform" in res["gaps"] and "Snowflake" in res["gaps"]
    assert "LangGraph" not in res["gaps"]               # supported by the master, so not a gap
    text = " ".join(p.extract_text() for p in PdfReader(str(res["pdf"])).pages)
    assert "Terraform" not in text and "Snowflake" not in text


def test_immutable_fields_come_from_data(tmp_path, cfg, bank):
    res, _ = run(tmp_path, cfg, bank)
    text = " ".join(p.extract_text() for p in PdfReader(str(res["pdf"])).pages)
    for must in ("Noel Joseph Varghese", "noeljosephvarghese@gmail.com", "Vellore Institute of Technology",
                 "8.24", "Sol Analytics", "Tripssecure Group"):
        assert must.lower() in text.lower()


def test_long_content_still_within_two_pages(tmp_path, cfg, bank):
    """Give the writer every role, every project and every cert; the fit loop must trim to <= 2 pages."""
    import copy
    from jobbot.models import Bullet, ProjectDraft, ResumeDraft, RoleDraft

    class Greedy(FakeLLM):
        def _draft(self, bad):
            d = super()._draft(False)
            d.roles = [RoleDraft(role_id=r.id, bullets=[Bullet(text=b.text, source_ids=[b.id]) for b in r.bullets])
                       for r in bank.roles]
            d.projects = [ProjectDraft(project_id=p.id, bullets=[Bullet(text=b.text, source_ids=[b.id]) for b in p.bullets])
                          for p in bank.projects]
            d.cert_ids = [c.id for c in bank.certs]
            return d

    c2 = copy.deepcopy(cfg)
    c2["resume"]["max_bullets_per_role"] = 99                      # let the greedy draft through the structure check
    res = tailor(JD, "AI Engineer", "Acme", c2, llm=Greedy(bank), out_dir=tmp_path, log=lambda *_: None)
    assert res["pages"] <= cfg["resume"]["max_pages"]


def test_jake_template_fidelity(tmp_path, cfg, bank):
    """The .docx must follow Jake's template: letter, 0.5in margins, section order, small-caps name,
    no tables/images, real hyperlinks, 10pt bullets, project 'Name | tech' line."""
    from docx import Document
    from docx.shared import Inches, Pt
    res, _ = run(tmp_path, cfg, bank)
    d = Document(str(res["docx"]))
    sec = d.sections[0]
    assert (sec.page_width, sec.page_height) == (Inches(8.5), Inches(11))
    assert all(m == Inches(0.5) for m in (sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin))
    assert not d.tables
    first = d.paragraphs[0]
    assert first.text == "Noel Joseph Varghese" and first.runs[0].font.small_caps and first.runs[0].bold
    assert first.runs[0].font.size == Pt(25)
    heads = [p.text for p in d.paragraphs if p.runs and p.runs[0].font.small_caps and p.runs[0].font.size == Pt(12)]
    assert heads == ["Education", "Experience", "Projects", "Technical Skills", "Certifications"]
    assert "w:hyperlink" in d.element.xml and "mailto:noeljosephvarghese@gmail.com" in str(
        [r.target_ref for r in d.part.rels.values() if r.is_external])
    bullets = [p for p in d.paragraphs if p.style.name == "List Bullet"]
    assert bullets and all(r.font.size == Pt(10) for p in bullets for r in p.runs)
    proj = next(p for p in d.paragraphs if p.text.startswith("PRISM"))
    assert " | " in proj.text and "AWS CDK" in proj.text
    assert "Summary" not in heads                       # Jake's template has no summary section
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Languages" not in heads and "Spoken" not in text
