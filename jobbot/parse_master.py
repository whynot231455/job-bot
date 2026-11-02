"""Parse the master resume markdown into a FactBank with stable IDs."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .models import (Cert, Education, Fact, FactBank, Project, Role,
                     SkillGroup)
from .text import slugify, split_top_level

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_LINK_LABELS = ("vercel", "github", "figma", "website")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("**", "").replace("*", "")).strip()


def _table_rows(lines: list[str]) -> list[list[str]]:
    rows = []
    for ln in lines:
        ln = ln.strip()
        if not ln.startswith("|"):
            continue
        cells = [_clean(c) for c in ln.strip("|").split("|")]
        if all(re.fullmatch(r"-+", c) for c in cells if c):
            continue
        rows.append(cells)
    return rows[1:] if rows else []     # drop header row


def _sections(text: str) -> dict[int, list[str]]:
    secs: dict[int, list[str]] = {}
    cur: int | None = None
    for ln in text.splitlines():
        m = re.match(r"##\s+(\d+)\.", ln)
        if m:
            cur = int(m.group(1))
            secs[cur] = []
        elif cur is not None:
            secs[cur].append(ln)
    return secs


def _skill_items(raw: str) -> list[str]:
    """'Dataiku DSS (AI Agents, ML)' -> ['Dataiku DSS', 'AI Agents', 'ML']."""
    items: list[str] = []
    parts: list[str] = []
    for chunk in split_top_level(_clean(raw), ";"):
        parts += split_top_level(chunk)
    for part in parts:
        part = re.sub(r"^[^,;()]{1,40}:\s+", "", part)
        part = re.sub(r"^testing with\s+", "", part, flags=re.I)
        m = re.match(r"^(.*?)\s*\((.*)\)\s*$", part)
        if m:
            base, inner = m.group(1).strip(), m.group(2)
            if base:
                items.append(base)
            for x in split_top_level(inner):
                if x.lower() not in {"expert"}:
                    items.append(x)
        else:
            items.append(part)
    return [i.strip(" .") for i in items if i.strip(" .")]


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for i in items:
        k = i.lower()
        if k not in seen:
            seen.add(k)
            out.append(i)
    return out


def load_factbank(path: str | Path) -> FactBank:
    text = Path(path).read_text(encoding="utf-8")
    secs = _sections(text)

    contact = {}
    for row in _table_rows(secs.get(1, [])):
        if len(row) >= 2:
            contact[row[0]] = row[1]

    summary_lines = [ln for ln in secs.get(2, []) if ln.strip() and not ln.strip().startswith("*Combine")]
    summary_text = _clean(" ".join(summary_lines))
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", summary_text)
    summary = [Fact(id=f"summary.s{i}", text=s) for i, s in enumerate(sentences, 1) if s]

    skill_groups: list[SkillGroup] = []
    all_skills: list[str] = []
    for row in _table_rows(secs.get(3, [])):
        if len(row) >= 2:
            items = _dedupe(_skill_items(row[1]))
            skill_groups.append(SkillGroup(label=row[0], items=items))
            all_skills += items

    roles = _parse_roles(secs.get(4, []))
    projects = _parse_projects(secs.get(5, []))

    for ln in secs.get(6, []):
        s = ln.strip()
        if not s.startswith("- "):
            continue
        body = s[2:]
        if " — " in body:
            left, right = body.split(" — ", 1)
            all_skills += _skill_items(left) + _skill_items(right)
        else:
            body = re.sub(r"^\*\*[^*]+:\*\*\s*", "", body)
            all_skills += _skill_items(body)
    all_skills = _dedupe(all_skills)

    education = []
    for i, row in enumerate(_table_rows(secs.get(9, [])), 1):
        if len(row) >= 5:
            education.append(Education(id=f"edu.{i}", institution=row[0], degree=row[1],
                                       field=row[2], duration=row[3], cgpa=row[4]))
    certs = []
    for row in _table_rows(secs.get(10, [])):
        if len(row) >= 3:
            certs.append(Cert(id=f"cert.{slugify(row[0] + '-' + row[2])}", name=row[0], issuer=row[1], date=row[2]))
    languages = [{"language": r[0], "level": r[1]} for r in _table_rows(secs.get(8, [])) if len(r) >= 2]

    return FactBank(contact=contact, summary=summary, roles=roles, projects=projects,
                    skill_groups=skill_groups, skills=all_skills, education=education,
                    certs=certs, languages=languages, full_text=text)


def _parse_roles(lines: list[str]) -> list[Role]:
    roles: list[Role] = []
    cur: Role | None = None
    expect_dates = False
    for ln in lines:
        s = ln.strip()
        m = re.match(r"###\s+[\d.]+\s+(.+?)\s+—\s+(.+)$", s)
        if m:
            title, company = _clean(m.group(1)), _clean(m.group(2))
            cur = Role(id=f"exp.{slugify(company + '-' + title)}", title=title, company=company, dates="")
            roles.append(cur)
            expect_dates = True
            continue
        if cur is None or not s:
            continue
        if expect_dates and s.startswith("**"):
            parts = [p.strip() for p in _clean(s).split("|")]
            cur.dates = parts[0]
            cur.location = parts[1] if len(parts) > 1 else ""
            expect_dates = False
        elif s.startswith("- "):
            n = len(cur.bullets) + 1
            cur.bullets.append(Fact(id=f"{cur.id}.b{n}", text=_clean(s[2:])))
    return roles


def _parse_projects(lines: list[str]) -> list[Project]:
    projects: list[Project] = []
    cur: Project | None = None
    for ln in lines:
        s = ln.strip()
        m = re.match(r"###\s+(.+)$", s)
        if m:
            name = _clean(m.group(1))
            cur = Project(id=f"proj.{slugify(name.split(' — ')[0])}", name=name)
            projects.append(cur)
            continue
        if cur is None or not s.startswith("- "):
            continue
        body = s[2:]
        lm = re.match(r"\*\*([A-Za-z]+):\*\*\s*(\S.*)$", body)
        if lm and lm.group(1).lower() in _LINK_LABELS:
            cur.links.append(_clean(lm.group(2)))
        else:
            n = len(cur.bullets) + 1
            cur.bullets.append(Fact(id=f"{cur.id}.b{n}", text=_clean(body)))
    return projects


def _parse_month(tok: str, default_end: date) -> tuple[int, int] | None:
    tok = tok.strip().lower()
    if tok.startswith("present"):
        return default_end.year, default_end.month
    m = re.match(r"([a-z]{3})[a-z]*\s+(\d{4})", tok)
    if not m or m.group(1) not in _MONTHS:
        return None
    return int(m.group(2)), _MONTHS[m.group(1)]


def years_experience(bank: FactBank, today: date | None = None) -> float:
    """Union of role date ranges, in years (overlaps are not double counted)."""
    today = today or date.today()
    months: set[int] = set()
    for r in bank.roles:
        parts = re.split(r"\s*[–-]\s*", r.dates)
        if len(parts) != 2:
            continue
        a, b = _parse_month(parts[0], today), _parse_month(parts[1], today)
        if not a or not b:
            continue
        start, end = a[0] * 12 + a[1], b[0] * 12 + b[1]
        months.update(range(start, end + 1))
    return round(len(months) / 12, 1)


def role_sort_key(r: Role, today: date | None = None) -> tuple[int, int]:
    """(end, start) as month indexes so roles sort chronologically; 'Present' = today."""
    today = today or date.today()
    parts = re.split(r"\s*[–-]\s*", r.dates)
    a = _parse_month(parts[0], today) if parts else None
    b = _parse_month(parts[-1], today) if len(parts) > 1 else a
    ai = a[0] * 12 + a[1] if a else 0
    bi = b[0] * 12 + b[1] if b else ai
    return bi, ai
