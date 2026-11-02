"""Pydantic schemas shared across the pipeline."""
from __future__ import annotations

from pydantic import BaseModel, Field


class Fact(BaseModel):
    id: str
    text: str


class Role(BaseModel):
    id: str
    title: str
    company: str
    dates: str
    location: str = ""
    bullets: list[Fact] = Field(default_factory=list)


class Project(BaseModel):
    id: str
    name: str
    bullets: list[Fact] = Field(default_factory=list)
    links: list[str] = Field(default_factory=list)


class Education(BaseModel):
    id: str
    institution: str
    degree: str
    field: str
    duration: str
    cgpa: str = ""


class Cert(BaseModel):
    id: str
    name: str
    issuer: str
    date: str


class SkillGroup(BaseModel):
    label: str
    items: list[str]


class FactBank(BaseModel):
    contact: dict[str, str]
    summary: list[Fact]
    roles: list[Role]
    projects: list[Project]
    skill_groups: list[SkillGroup]
    skills: list[str]            # flat, de-duplicated vocabulary
    education: list[Education]
    certs: list[Cert]
    languages: list[dict[str, str]]
    full_text: str               # whole master, used for vocabulary checks

    def fact_index(self) -> dict[str, str]:
        idx: dict[str, str] = {}
        for f in self.summary:
            idx[f.id] = f.text
        for r in self.roles:
            for b in r.bullets:
                idx[b.id] = b.text
        for p in self.projects:
            for b in p.bullets:
                idx[b.id] = b.text
        return idx


# ---- LLM output schemas -------------------------------------------------

class Bullet(BaseModel):
    text: str
    source_ids: list[str] = Field(min_length=1)


class RoleDraft(BaseModel):
    role_id: str
    bullets: list[Bullet]


class ProjectDraft(BaseModel):
    project_id: str
    tech: list[str] = Field(default_factory=list)   # shown after the project name; must be master skills
    bullets: list[Bullet]


class SkillsDraft(BaseModel):
    label: str
    items: list[str]


class ResumeDraft(BaseModel):
    headline_key: str = ""                  # unused by Jake's template; kept for compatibility
    summary: Bullet | None = None           # only when resume.include_summary is true
    roles: list[RoleDraft]
    projects: list[ProjectDraft] = Field(default_factory=list)
    skills: list[SkillsDraft]
    cert_ids: list[str] = Field(default_factory=list)


class MissingKeyword(BaseModel):
    keyword: str
    evidence_ids: list[str] = Field(default_factory=list)


class Analysis(BaseModel):
    match_score_100: int
    missing_keywords: list[MissingKeyword]
    red_flags: list[str]
    keywords_to_weave: list[str] = Field(default_factory=list)


class SkimReplacement(BaseModel):
    target: str          # "summary" or "role:<role_id>:<index>" or "project:<project_id>:<index>"
    text: str
    source_ids: list[str] = Field(min_length=1)


class SkimResult(BaseModel):
    skipped_sections: list[dict[str, str]] = Field(default_factory=list)
    replacements: list[SkimReplacement] = Field(default_factory=list)


class JudgeVerdict(BaseModel):
    id: str
    verdict: str         # SUPPORTED | EMBELLISHED | UNSUPPORTED
    reason: str = ""


class JudgeResult(BaseModel):
    verdicts: list[JudgeVerdict]


class Violation(BaseModel):
    where: str           # e.g. "role:exp.x:2", "summary", "skills"
    rule: str
    detail: str


# ---- jobs / scoring -------------------------------------------------------

class JobPosting(BaseModel):
    id: str
    source: str
    title: str
    company: str
    location: str = ""
    url: str = ""
    description: str = ""
    posted: str = ""
    is_remote: bool | None = None


class JobRequirements(BaseModel):
    title: str = ""
    company: str = ""
    country_code: str = ""            # ISO-2 of the job location, "" if unknown
    work_mode: str = "onsite"         # onsite | hybrid | remote
    remote_region_restriction: str = ""   # e.g. "US only"; "" if none
    seniority: str = "unspecified"    # entry | junior | mid | senior | lead | unspecified
    min_years: float | None = None
    must_have: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    languages_required: list[str] = Field(default_factory=list)
    role_family: str = "other"        # ai_engineer | ui_ux | product_engineer | data_analyst | other


class ReqMatch(BaseModel):
    requirement: str
    verdict: str                      # yes | partial | no
    evidence_ids: list[str] = Field(default_factory=list)


class MatchResult(BaseModel):
    must: list[ReqMatch]
    nice: list[ReqMatch]


class ScoreResult(BaseModel):
    score: float
    band: str                         # strong | stretch | skip
    components: dict[str, float]
    gates: list[str]
    must: list[ReqMatch]
    nice: list[ReqMatch]
    requirements: JobRequirements
