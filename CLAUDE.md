# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Two parts in one repo (not a git repo; `.venv/` is local):
- `jobbot/` — Python CLI (`jobbot`, typer) that tailors a 1–2 page ATS resume to a job description from a master resume file, without stating any fact not in the master, and scrapes/ranks jobs /10. It prepares applications; it never submits them.
- `extension/` — standalone Chrome extension (plain ES modules, no build step) that scores a job page /100 using the Jev model (or a chat-model fallback). Its defaults mirror `config.yaml`. See `extension/README.md`.

## Commands

Windows / PowerShell. Activate the venv first: `.venv\Scripts\activate` (install with `pip install -e .[dev]`).

```powershell
.venv\Scripts\python -m pytest tests -q                       # all Python tests
.venv\Scripts\python -m pytest tests/test_guard.py -q          # one file
.venv\Scripts\python -m pytest tests -q -k test_name           # one test
jobbot doctor        # checks config, API key, models, Word install
jobbot models        # list models the LLM endpoint serves (fill config.yaml llm.models)
jobbot tailor jd.txt --title "AI Engineer" --company "Acme" [--phone india]
jobbot answer "question" --jd jd.txt
jobbot fetch; jobbot rank --limit 40 --tailor; jobbot report; jobbot status <id> applied
cd extension; node --test test/*.test.js                       # extension tests (no network)
```

No tests call a real model. `scripts/daily.ps1` runs fetch + rank + tailor.

## Architecture

- **Config**: `config.yaml` (loaded by `pipeline.load_config`; relative paths resolve against its folder). It points at files *outside* the repo: the master resume (`noel-master-resume-data.md`) and a prompts file (`Desktop\prompts for resume.txt`, four blank-line-separated prompts: analyze, rewrite, answers, skim — loaded fresh every run by `prompts.py`). LLM is any OpenAI-compatible `/chat/completions` endpoint (`llm.py`), with three model roles: `fast`, `writer`, `judge` (use a different model for judge than writer). Key comes from env var `OPENCODE_API_KEY`.
- **Fact-protection pipeline** (the core invariant): `parse_master.py` converts the master into a `FactBank` with stable fact ids. `graph.py` is a LangGraph: analyze → rewrite → guard (loop, max 3 attempts) → skim → fit → post-analyze. The writer must return `{text, source_ids}` per bullet; `guard.py` deterministically rejects unsupported numbers, seniority verbs, unknown tools/titles, cross-role citations and filler; `analysis.py`'s judge labels SUPPORTED/EMBELLISHED/UNSUPPORTED. Failing items fall back to the verbatim master bullet or are dropped (`repair_with_verbatim`). Names, contacts, employers, titles, dates and degrees are printed from data, never model-written, and contact details are never sent to the model. JD keywords without evidence are reported as gaps, never inserted. Don't weaken these guarantees when changing prompts or the writer.
- **Rendering**: `render.py` builds a Jake-template resume as `.docx`; `fit.py` loops on page count/font size; Word (via pywin32) counts pages and exports the PDF, so Word must be installed. `test_jake_template_fidelity` fails if the layout drifts.
- **Entry point**: `pipeline.tailor()` wires config, factbank, prompts, graph and writes `out/<date>/<company-title>/` (`resume.docx`, `resume.pdf`, `jd.txt`, `report.md`). `cli.py` is the typer app.
- **Jobs**: `jobs.py` (JobSpy scraping, searches in `config.yaml` `jobs.searches`), `store.py` (SQLite `jobbot.db`, deduped), `scoring.py` (LLM extracts/matches requirements; code computes weighted /10 score with hard gates capping at 4; ≥7 strong, 5–6.9 stretch), `report.py` (`out/ranking.html`).
- **Extension** (`extension/lib/`): `scoring.js` converts Jev's typed probabilities to points (hard gates cap at 40; 70+ strong); `jev.js`/`chatAdapter.js` are the model clients; `pageExtract.js` pulls the JD from job sites; `lexicon.js` is the ~300-term skills list. Raw answers are stored per job so re-weighting needs no new API calls.
- Keep scoring weights/thresholds in sync between `config.yaml` and `extension/lib/defaults.js`.
