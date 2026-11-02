"""Prompt 3: human-sounding answers (cover note / screening questions), fact-guarded."""
from __future__ import annotations

from pydantic import BaseModel, Field

from .analysis import judge_texts
from .guard import Guard
from .llm import LLM
from .models import FactBank, Violation
from .prompting import RULES, render_factbank
from .prompts import PromptSet


class Answer(BaseModel):
    text: str
    source_ids: list[str] = Field(min_length=1)


def write_answer(llm: LLM, prompts: PromptSet, bank: FactBank, cfg: dict, question: str, jd_text: str,
                 max_attempts: int = 3, max_words: int = 160, log=print) -> tuple[str, list[str]]:
    guard = Guard(bank, cfg)
    facts = render_factbank(bank)
    system = (f"{prompts.get(3)}\n\nTask: answer in at most {max_words} words, first person, natural and specific. "
              f"Return JSON {{text, source_ids}}. Cite the fact ids you used. No headings or bullet lists.\n\n{RULES}")
    notes: list[str] = []
    feedback = ""
    for attempt in range(1, max_attempts + 1):
        a = llm.complete_json("writer", system, f"JOB DESCRIPTION:\n{jd_text}\n\nQUESTION:\n{question}\n\n{facts}{feedback}",
                              Answer)
        v: list[Violation] = guard.check_text(a.text, a.source_ids, "answer", check_length=False)
        if len(a.text.split()) > max_words + 30:
            v.append(Violation(where="answer", rule="too_long", detail=f"{len(a.text.split())} words"))
        if not v and cfg["llm"].get("judge_enabled", True):
            v = judge_texts(llm, {"answer": (a.text, a.source_ids)}, guard.index)
        if not v:
            return a.text, notes
        notes.append(f"attempt {attempt}: " + "; ".join(f"{x.rule}: {x.detail}" for x in v))
        log(f"[answer] attempt {attempt} rejected: {notes[-1][:160]}")
        feedback = "\n\nYOUR PREVIOUS ANSWER WAS REJECTED. Fix:\n" + "\n".join(f"- {x.rule}: {x.detail}" for x in v)
    raise RuntimeError("Could not produce a fact-safe answer after retries:\n" + "\n".join(notes))
