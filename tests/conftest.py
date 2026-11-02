import pytest

from jobbot.models import (Analysis, Bullet, JudgeResult, JudgeVerdict, MissingKeyword, ProjectDraft, ResumeDraft,
                           RoleDraft, SkillsDraft, SkimResult)
from jobbot.parse_master import load_factbank
from jobbot.pipeline import load_config, resolve


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def bank(cfg):
    return load_factbank(resolve(cfg, "master"))


class FakeLLM:
    """Scripted stand-in for the real model. `bad_first` injects a hallucination on attempt 1;
    `always_bad` never stops hallucinating (forces the verbatim fallback)."""

    def __init__(self, bank, bad_first=False, always_bad=False):
        self.bank, self.bad_first, self.always_bad = bank, bad_first, always_bad
        self.writer_calls = 0

    def _draft(self, bad: bool) -> ResumeDraft:
        b = self.bank
        roles = []
        for r in b.roles[:3]:
            bl = [Bullet(text=x.text, source_ids=[x.id]) for x in r.bullets if len(x.text) <= 250][:3]
            roles.append(RoleDraft(role_id=r.id, bullets=bl))
        if bad:
            first = roles[0].bullets[0].source_ids[0]
            roles[0].bullets[0] = Bullet(
                text="Led a team of 8 engineers migrating workloads to Kubernetes, cutting cloud costs by 25%.",
                source_ids=[first])
        p = b.projects[0]
        projects = [ProjectDraft(project_id=p.id, tech=["React", "TypeScript", "AWS CDK", "Lambda"], bullets=[Bullet(text=x.text, source_ids=[x.id]) for x in p.bullets if len(x.text) <= 250][:2])]
        return ResumeDraft(
            headline_key="ai_engineer",
            summary=Bullet(text="AI and engineering graduate building a multi-tenant marketing-mix modelling platform on AWS, with Dataiku training in AI agents, machine learning and MLOps.", source_ids=[b.summary[2].id, b.summary[0].id]),
            roles=roles, projects=projects,
            skills=[SkillsDraft(label="AI & ML", items=["LangGraph", "RAG", "Python", "Dataiku DSS"]),
                    SkillsDraft(label="Cloud", items=["AWS", "AWS CDK", "Lambda"])],
            cert_ids=[c.id for c in b.certs[:5]])

    def complete_json(self, role, system, user, schema, temperature=None):
        if schema is Analysis:
            return Analysis(match_score_100=62 if "RESUME (as the fact bank)" in user else 81,
                            missing_keywords=[MissingKeyword(keyword="LangGraph"), MissingKeyword(keyword="Kubernetes"),
                                              MissingKeyword(keyword="Terraform"), MissingKeyword(keyword="RAG"),
                                              MissingKeyword(keyword="Snowflake")],
                            red_flags=["no metrics", "mixed design/engineering story", "short tenure"],
                            keywords_to_weave=["LangGraph", "RAG", "Kubernetes"])
        if schema is ResumeDraft:
            self.writer_calls += 1
            return self._draft(self.always_bad or (self.bad_first and self.writer_calls == 1))
        if schema is JudgeResult:
            import json
            items = json.loads(user)
            return JudgeResult(verdicts=[JudgeVerdict(id=i["id"], verdict="SUPPORTED") for i in items])
        if schema is SkimResult:
            return SkimResult(skipped_sections=[{"section": "skills", "reason": "dense"}], replacements=[])
        raise AssertionError(f"unexpected schema {schema}")
