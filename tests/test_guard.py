"""The guard must reject invented facts and accept faithful ones."""
import pytest

from jobbot.guard import Guard, repair_with_verbatim
from jobbot.models import Bullet, ResumeDraft, RoleDraft


@pytest.fixture(scope="module")
def guard(bank, cfg):
    return Guard(bank, cfg)


SOL = "exp.sol-analytics-product-engineer"
TRIPS = "exp.tripssecure-group-product-designer"
INTERN = "exp.sol-analytics-data-analyst-ai-engineer-intern"


def rules(guard, text, ids, scope):
    return {v.rule for v in guard.check_text(text, ids, "t", scope_prefix=scope)}


def test_every_verbatim_master_bullet_passes(guard, bank):
    for r in bank.roles:
        for b in r.bullets:
            v = guard.check_text(b.text, [b.id], "t", scope_prefix=r.id, check_length=False)
            assert not v, (b.id, v)
    for p in bank.projects:
        for b in p.bullets:
            v = guard.check_text(b.text, [b.id], "t", scope_prefix=p.id, check_length=False)
            assert not v, (b.id, v)


def test_faithful_paraphrase_passes(guard):
    t = "Built a CSV ingestion pipeline on AWS with S3, Lambda and DynamoDB to reconcile irregular client marketing data."
    assert rules(guard, t, [f"{SOL}.b3"], SOL) == set()


@pytest.mark.parametrize("text,rule", [
    ("Increased revenue by 25% through improved dashboards for the marketing team.", "number_not_in_sources"),
    ("Reduced time-to-insight for executives by 60% with a new dashboard layer.", "number_not_in_sources"),
    ("Deployed the CSV ingestion pipeline on Kubernetes across three regions.", "unknown_tech"),
    ("Built dashboards in Tableau for non-technical executives and marketing users.", "unknown_entity"),
    ("Managed a team of engineers building the CSV ingestion pipeline on AWS.", "seniority_inflation"),
    ("Led the CSV ingestion pipeline build on AWS across the whole platform.", "seniority_inflation"),
    ("Served as Senior Product Engineer building the AWS CSV ingestion pipeline.", "title_inflation"),
    ("Built a seamless CSV ingestion pipeline on AWS with S3 and Lambda for clients.", "style"),
    ("Built a CSV ingestion pipeline on AWS and onboarded dozens of enterprise clients.", "number_not_in_sources"),
])
def test_hallucinations_rejected(guard, text, rule):
    assert rule in rules(guard, text, [f"{SOL}.b3"], SOL)


def test_led_allowed_when_source_says_led(guard):
    # Tripssecure b1 says "Led end-to-end UI/UX design"
    t = "Led end-to-end UI/UX design for the official website and the digital product suite."
    assert rules(guard, t, [f"{TRIPS}.b1"], TRIPS) == set()


def test_cross_role_citation_rejected(guard):
    t = "Built a CSV ingestion pipeline on AWS with S3 and Lambda for irregular client data."
    assert "wrong_scope" in rules(guard, t, [f"{SOL}.b3"], TRIPS)


def test_unknown_source_rejected(guard):
    assert "unknown_source" in rules(guard, "Built a data pipeline for client analytics work.", ["exp.nope.b1"], None)


def test_metric_from_source_is_allowed(guard):
    # master: "Reduced time-to-insight ... by 40%"
    ids = [b.id for p in guard.bank.projects for b in p.bullets if "40%" in b.text]
    assert ids
    t = "Cut time-to-insight for non-technical executives by 40% by delivering the data visualisation layer."
    assert not {r for r in rules(guard, t, ids, ids[0].rsplit(".", 1)[0])} - {"too_long"}


def test_skills_vocabulary(guard, bank, cfg):
    d = _draft(bank, skills=["Python", "Postgres", "LangGraph", "Kubernetes", "Tableau"])
    bad = {v.detail for v in guard.check_draft(d) if v.rule == "unknown_skill"}
    assert any("Kubernetes" in x for x in bad) and any("Tableau" in x for x in bad)
    assert not any("Python" in x or "Postgres" in x or "LangGraph" in x for x in bad)


def _draft(bank, skills):
    from jobbot.models import SkillsDraft
    r = bank.roles[0]
    return ResumeDraft(headline_key="ai_engineer",
                       summary=Bullet(text=bank.summary[0].text, source_ids=[bank.summary[0].id]),
                       roles=[RoleDraft(role_id=r.id, bullets=[Bullet(text=r.bullets[0].text, source_ids=[r.bullets[0].id])])],
                       skills=[SkillsDraft(label="x", items=skills)])


def test_repair_replaces_bad_bullet_with_verbatim(guard, bank):
    r = bank.roles[1]
    bad = Bullet(text="Led a team of 8 to cut costs by 25% on Kubernetes.", source_ids=[r.bullets[0].id])
    d = ResumeDraft(headline_key="ai_engineer",
                    summary=Bullet(text=bank.summary[0].text, source_ids=[bank.summary[0].id]),
                    roles=[RoleDraft(role_id=r.id, bullets=[bad])], skills=[])
    v = guard.check_draft(d)
    assert v
    fixed, notes = repair_with_verbatim(d, v, bank, guard)
    assert fixed.roles[0].bullets[0].text == r.bullets[0].text
    assert not [x for x in guard.check_draft(fixed) if x.rule not in ("too_long", "too_short")]
