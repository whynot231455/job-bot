"""Resume rendering in Jake Gutierrez's template, as a Word document.

Jake's LaTeX template (github.com/sb2nov/resume, MIT) is reproduced in .docx:
letter paper, 0.5in margins, name in 25pt small caps, one-line contact row with " | ",
small-caps section headings with a rule underneath, two-line subheadings (bold + italic,
dates and locations right-aligned), 10pt bullets, projects as "Name | tech stack",
and a bold-label Technical Skills block.  Section order: Education, Experience, Projects,
Technical Skills (plus Certifications in the same style).
Word itself counts pages and exports the PDF, so what you see is what the ATS gets.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401  (kept for clarity of page setup)
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from .models import FactBank, ResumeDraft
from .parse_master import role_sort_key

TEXT_WIDTH_IN = 7.5            # letter 8.5in minus 0.5in margins
LIST_INDENT_IN = 0.15          # Jake: itemize[leftmargin=0.15in, label={}]


@dataclass
class EntryView:
    l1_left: str
    l1_right: str = ""
    l2_left: str = ""
    l2_right: str = ""
    bullets: list[str] = field(default_factory=list)
    tech: list[str] = field(default_factory=list)      # projects only


@dataclass
class ResumeView:
    name: str
    contact: list[tuple[str, str | None]]     # (text, url or None)
    summary: str | None
    education: list[EntryView]
    experience: list[EntryView]
    projects: list[EntryView]
    skills: list[tuple[str, str]]
    certs: list[tuple[str, str]]              # (issuer, "Name (Mon YYYY); ...")
    font: str = "Times New Roman"
    font_pt: float = 11.0


def _url(s: str) -> str:
    return s if s.startswith("http") else "https://" + s


def build_view(draft: ResumeDraft, bank: FactBank, cfg: dict, phone: str | None = None,
               font_pt: float | None = None) -> ResumeView:
    rc = cfg["resume"]
    c = bank.contact
    phone_key = "Phone (India) & WhatsApp" if (phone or rc.get("default_phone", "uae")) == "india" else "Phone (UAE)"
    fields: dict[str, tuple[str, str | None]] = {
        "location": (rc.get("location") or c.get("Location", ""), None),
        "phone": (c.get(phone_key, ""), None),
        "email": (c.get("Email", ""), "mailto:" + c.get("Email", "")),
        "linkedin": (c.get("LinkedIn", ""), _url(c.get("LinkedIn", ""))),
        "github": (c.get("GitHub", ""), _url(c.get("GitHub", ""))),
        "portfolio": (c.get("Portfolio", ""), _url(c.get("Portfolio", ""))),
    }
    contact = [fields[f] for f in rc.get("contact_fields", []) if fields.get(f, ("",))[0]]

    edu = []
    for e in bank.education:
        name, _, loc = e.institution.rpartition(",")
        name, loc = (name.strip(), loc.strip()) if name else (e.institution, "")
        degree = f"{e.degree} in {e.field}" + (f", CGPA: {e.cgpa}" if e.cgpa else "")
        edu.append(EntryView(name, loc, degree, e.duration))

    roles = {r.id: r for r in bank.roles}
    exp = []
    for rd in sorted(draft.roles, key=lambda x: role_sort_key(roles[x.role_id]), reverse=True):
        r = roles[rd.role_id]
        exp.append(EntryView(r.title, r.dates, r.company, r.location, [b.text for b in rd.bullets]))

    projs = {p.id: p for p in bank.projects}
    prj = [EntryView(projs[pd.project_id].name.split(" — ")[0], "", bullets=[b.text for b in pd.bullets],
                     tech=pd.tech) for pd in draft.projects]

    certs_by_id = {x.id: x for x in bank.certs}
    grouped: dict[str, list[str]] = {}
    for cid in draft.cert_ids:
        x = certs_by_id.get(cid)
        if x:
            grouped.setdefault(x.issuer, []).append(f"{x.name} ({x.date})")
    certs = [(issuer, "; ".join(items)) for issuer, items in grouped.items()]

    skills = [(s.label, ", ".join(s.items)) for s in draft.skills]
    if rc.get("include_languages"):
        skills.append(("Spoken Languages", ", ".join(f"{l['language']} ({l['level']})" for l in bank.languages)))

    return ResumeView(
        name=c.get("Full Name", ""), contact=contact,
        summary=draft.summary.text if (draft.summary and rc.get("include_summary")) else None,
        education=edu, experience=exp, projects=prj, skills=skills, certs=certs,
        font=rc.get("font", "Times New Roman"), font_pt=font_pt or rc.get("font_pt", 11.0))


def view_to_text(view: ResumeView) -> str:
    """Plain text of the resume, used for the post-tailoring analysis."""
    L = [view.name, " | ".join(t for t, _ in view.contact)]
    if view.summary:
        L += ["Summary", view.summary]
    L.append("Education")
    L += [f"{e.l1_left}, {e.l1_right}; {e.l2_left} ({e.l2_right})" for e in view.education]
    L.append("Experience")
    for e in view.experience:
        L += [f"{e.l1_left}, {e.l2_left} ({e.l1_right})"] + [f"- {b}" for b in e.bullets]
    if view.projects:
        L.append("Projects")
        for e in view.projects:
            L += [f"{e.l1_left} | {', '.join(e.tech)}"] + [f"- {b}" for b in e.bullets]
    L.append("Technical Skills")
    L += [f"{k}: {v}" for k, v in view.skills]
    if view.certs:
        L.append("Certifications")
        L += [f"{k}: {v}" for k, v in view.certs]
    return "\n".join(L)


# --------------------------------------------------------------------------- DOCX
def _fonts(rPr, name: str) -> None:
    rf = rPr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rPr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), name)


def build_docx(view: ResumeView, path: str | Path) -> None:
    base, small, large, huge = view.font_pt, view.font_pt - 1, view.font_pt + 1, 25.0
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.left_margin = sec.right_margin = Inches(0.5)
    sec.top_margin = sec.bottom_margin = Inches(0.5)
    sec.header_distance = sec.footer_distance = Inches(0.3)

    st = doc.styles["Normal"]
    st.font.name, st.font.size = view.font, Pt(base)
    _fonts(st.element.get_or_add_rPr(), view.font)
    pf = st.paragraph_format
    pf.space_before = pf.space_after = Pt(0)
    pf.line_spacing = 1.0
    pf.widow_control = True
    bullet_style = doc.styles["List Bullet"]
    bullet_style.font.name, bullet_style.font.size = view.font, Pt(small)
    _fonts(bullet_style.element.get_or_add_rPr(), view.font)

    def run(p, text, size=None, bold=False, italic=False, small_caps=False, underline=False):
        r = p.add_run(text)
        r.bold, r.italic, r.font.small_caps, r.font.underline = bold, italic, small_caps, underline
        r.font.size = Pt(size or base)
        _fonts(r._r.get_or_add_rPr(), view.font)
        return r

    def link(p, text, url, size):
        rid = p.part.relate_to(url, RT.HYPERLINK, is_external=True)
        h = OxmlElement("w:hyperlink")
        h.set(qn("r:id"), rid)
        r = OxmlElement("w:r")
        rPr = OxmlElement("w:rPr")
        _fonts(rPr, view.font)
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), str(int(size * 2)))
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        rPr.extend([sz, u])
        r.append(rPr)
        t = OxmlElement("w:t")
        t.text = text
        r.append(t)
        h.append(r)
        p._p.append(h)

    def para(before=0, after=0, left=0.0, align=None, keep_next=False):
        p = doc.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
        p.paragraph_format.left_indent = Inches(left)
        p.paragraph_format.keep_with_next = keep_next
        if align is not None:
            p.alignment = align
        return p

    def heading(text):
        p = para(before=7, after=3, keep_next=True)
        run(p, text, size=large, small_caps=True)
        pPr = p._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr")
        b = OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "4"), ("w:space", "1"), ("w:color", "000000")):
            b.set(qn(k), v)
        bdr.append(b)
        pPr.append(bdr)

    def two_col(left_runs, right_runs, before=0, keep_next=True):
        p = para(before=before, left=LIST_INDENT_IN, keep_next=keep_next)
        p.paragraph_format.tab_stops.add_tab_stop(Inches(TEXT_WIDTH_IN - 0.08), WD_TAB_ALIGNMENT.RIGHT)
        for t, kw in left_runs:
            run(p, t, **kw)
        if right_runs:
            run(p, "\t")
            for t, kw in right_runs:
                run(p, t, **kw)

    def subheading(e: EntryView, first: bool):
        two_col([(e.l1_left, dict(bold=True))], [(e.l1_right, {})] if e.l1_right else [], before=0 if first else 4)
        two_col([(e.l2_left, dict(italic=True, size=small))], [(e.l2_right, dict(italic=True, size=small))] if e.l2_right else [],
                keep_next=bool(e.bullets))

    def bullets(items):
        for i, b in enumerate(items):
            p = doc.add_paragraph(style="List Bullet")
            pf = p.paragraph_format
            pf.left_indent, pf.first_line_indent = Inches(0.42), Inches(-0.2)
            pf.space_before, pf.space_after = Pt(0), Pt(1)
            pf.keep_with_next = i < len(items) - 1 and False
            run(p, b, size=small)

    # ---- heading block
    p = para(align=WD_ALIGN_PARAGRAPH.CENTER)
    run(p, view.name, size=huge, bold=True, small_caps=True)
    p = para(before=1, after=0, align=WD_ALIGN_PARAGRAPH.CENTER)
    for i, (text, url) in enumerate(view.contact):
        if i:
            run(p, " | ", size=small)
        if url:
            link(p, text, url, small)
        else:
            run(p, text, size=small)

    if view.summary:
        heading("Summary")
        p = para(left=LIST_INDENT_IN)
        run(p, view.summary, size=small)

    heading("Education")
    for i, e in enumerate(view.education):
        subheading(e, i == 0)

    heading("Experience")
    for i, e in enumerate(view.experience):
        subheading(e, i == 0)
        bullets(e.bullets)

    if view.projects:
        heading("Projects")
        for i, e in enumerate(view.projects):
            p = para(before=0 if i == 0 else 3, left=LIST_INDENT_IN, keep_next=True)
            run(p, e.l1_left, size=small, bold=True)
            if e.tech:
                run(p, " | ", size=small)
                run(p, ", ".join(e.tech), size=small, italic=True)
            bullets(e.bullets)

    heading("Technical Skills")
    for label, items in view.skills:
        p = para(left=LIST_INDENT_IN)
        run(p, label, size=small, bold=True)
        run(p, ": " + items, size=small)

    if view.certs:
        heading("Certifications")
        for issuer, items in view.certs:
            p = para(left=LIST_INDENT_IN)
            run(p, issuer, size=small, bold=True)
            run(p, ": " + items, size=small)

    doc.core_properties.author = view.name
    doc.core_properties.title = f"{view.name} - Resume"
    doc.save(str(path))


def docx_ats_checks(path: str | Path) -> dict[str, bool]:
    """Structural checks on the .docx itself: Jake's template is plain paragraphs, no tables or images."""
    d = Document(str(path))
    xml = d.element.xml
    return {"docx_no_tables": not d.tables, "docx_no_images": "<w:drawing" not in xml and "<w:pict" not in xml,
            "docx_no_text_boxes": "w:txbxContent" not in xml}


# --------------------------------------------------------------------------- Word engine
class WordRenderer:
    """Builds the .docx, then lets Microsoft Word count pages and export the PDF."""

    def _start(self):
        import win32com.client
        self._word = win32com.client.DispatchEx("Word.Application")
        self._word.Visible = False
        self._word.DisplayAlerts = 0

    def _stop(self):
        word, self._word = getattr(self, "_word", None), None
        if word is not None:
            try:
                word.Quit(False)
            except Exception:       # noqa: BLE001 - Word may already be gone
                pass

    def __enter__(self):
        try:
            import pythoncom
            import win32com.client  # noqa: F401
        except ImportError as e:
            raise RuntimeError("pywin32 is required (pip install pywin32)") from e
        pythoncom.CoInitialize()
        try:
            self._start()
        except Exception as e:      # noqa: BLE001
            raise RuntimeError(f"Microsoft Word could not be started: {e}") from e
        return self

    def __exit__(self, *a):
        import gc

        import pythoncom
        self._stop()
        gc.collect()
        pythoncom.CoUninitialize()

    def render(self, view: ResumeView, docx_path: str | Path, pdf_path: str | Path) -> tuple[int, float]:
        """Write docx + pdf; return (page_count, page2_fill_ratio)."""
        from pypdf import PdfReader
        docx_path, pdf_path = Path(docx_path).resolve(), Path(pdf_path).resolve()
        build_docx(view, docx_path)
        for attempt in (1, 2):
            try:
                doc = self._word.Documents.Open(str(docx_path), ReadOnly=True, AddToRecentFiles=False)
                try:
                    doc.ExportAsFixedFormat(OutputFileName=str(pdf_path), ExportFormat=17)   # 17 = PDF
                finally:
                    doc.Close(False)
                break
            except Exception:       # noqa: BLE001 - Word crashed or was closed: restart once and retry
                if attempt == 2:
                    raise
                self._stop()
                self._start()
        r = PdfReader(str(pdf_path))
        n = len(r.pages)
        fill = 0.0
        if n >= 2:
            t1 = len((r.pages[0].extract_text() or "").strip())
            t2 = len((r.pages[1].extract_text() or "").strip())
            fill = t2 / t1 if t1 else 0.0
        return n, fill


def pdf_text(path: str | Path) -> str:
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)


def heading_order_ok(extracted: str, headings: list[str]) -> bool:
    pos = []
    for h in headings:
        m = re.search(rf"^\s*{re.escape(h)}\s*$", extracted, re.I | re.M)
        if not m:
            return False
        pos.append(m.start())
    return pos == sorted(pos)
