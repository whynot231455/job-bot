import pytest

from jobbot.models import JobRequirements, MatchResult, ReqMatch
from jobbot.parse_master import years_experience
from jobbot.pipeline import resolve
from jobbot.prompts import load_prompts
from jobbot.scoring import compute_score, title_prefilter


def test_factbank_counts(bank):
    assert len(bank.roles) == 5
    assert len(bank.projects) == 7
    assert len(bank.certs) == 14
    assert len(bank.education) == 1 and bank.education[0].cgpa.startswith("8.24")
    assert bank.contact["Email"] == "noeljosephvarghese@gmail.com"
    assert all(r.dates and r.bullets for r in bank.roles)
    assert len({f for f in bank.fact_index()}) == sum(len(r.bullets) for r in bank.roles) + \
        sum(len(p.bullets) for p in bank.projects) + len(bank.summary)


def test_experience_years_sane(bank):
    assert 1.5 <= years_experience(bank) <= 2.5


def test_prompts_loaded_from_file(cfg):
    ps = load_prompts(resolve(cfg, "prompts_file"))
    assert "senior executive" in ps.get(1)
    assert "XYZ" in ps.get(2)
    assert "human would write" in ps.get(3)
    assert "ATS filter" in ps.get(4)


def test_prompt_file_edit_changes_hash(tmp_path):
    f = tmp_path / "p.txt"
    f.write_text("one\n\ntwo\n\nthree\n\nfour\n\n-------\n")
    h1 = load_prompts(f).hashes
    f.write_text("one!\n\ntwo\n\nthree\n\nfour\n\n-------\n")
    h2 = load_prompts(f).hashes
    assert h1[1] != h2[1] and h1[2] == h2[2]


def test_prompt_file_wrong_count_fails(tmp_path):
    f = tmp_path / "p.txt"
    f.write_text("one\n\ntwo\n")
    with pytest.raises(ValueError):
        load_prompts(f)


def _m(req, yes=True):
    v = "yes" if yes else "no"
    return MatchResult(must=[ReqMatch(requirement=r, verdict=v, evidence_ids=["x"]) for r in req.must_have],
                       nice=[ReqMatch(requirement=r, verdict=v, evidence_ids=["x"]) for r in req.nice_to_have])


def test_strong_fit_scores_high(cfg):
    req = JobRequirements(country_code="AE", seniority="junior", min_years=1, role_family="ai_engineer",
                          must_have=["Python", "LangGraph", "RAG"], nice_to_have=["AWS"])
    r = compute_score(req, _m(req), 2.0, cfg)
    assert r.score >= 9 and r.band == "strong" and not r.gates


def test_senior_role_capped_below_threshold(cfg):
    req = JobRequirements(country_code="AE", seniority="senior", min_years=8, role_family="ai_engineer",
                          must_have=["Python", "LangGraph"], nice_to_have=[])
    r = compute_score(req, _m(req), 2.0, cfg)
    assert r.score <= 4.0 and r.band == "skip" and r.gates


def test_wrong_country_gated(cfg):
    req = JobRequirements(country_code="US", work_mode="onsite", seniority="junior", role_family="ai_engineer",
                          must_have=["Python"])
    r = compute_score(req, _m(req), 2.0, cfg)
    assert r.score <= 4.0 and any("outside" in g for g in r.gates)


def test_required_arabic_gated(cfg):
    req = JobRequirements(country_code="AE", seniority="junior", role_family="ui_ux", must_have=["Figma"],
                          languages_required=["Arabic"])
    r = compute_score(req, _m(req), 2.0, cfg)
    assert any("Arabic" in g for g in r.gates)


def test_no_evidence_means_no(cfg):
    req = JobRequirements(country_code="AE", seniority="junior", role_family="ai_engineer", must_have=["Python"])
    r = compute_score(req, _m(req, yes=False), 2.0, cfg)
    assert r.components["must"] == 0.0 and r.score < 7


def test_prefilter(cfg):
    assert title_prefilter("AI Engineer", "", cfg)
    assert not title_prefilter("Senior AI Engineer", "", cfg)
    assert not title_prefilter("Head of Sales", "", cfg)
    assert title_prefilter("UI/UX Designer", "", cfg)
