# job-bot

Reads your master resume file, tailors a 1-2 page ATS resume to a job description, never states a fact that is not in the master file, fetches jobs from the web and scores each one /10.

## Setup (one time)

```powershell
cd C:\Users\shibu\Downloads\projects\job-bot
.venv\Scripts\activate
setx OPENCODE_API_KEY "your-key"          # then open a new terminal
jobbot models                              # lists models your endpoint serves
# put three model ids in config.yaml -> llm.models (fast / writer / judge)
jobbot doctor                              # everything should say [ok]
```

`llm.base_url` defaults to OpenCode Zen (`https://opencode.ai/zen/v1`). Any OpenAI-compatible `/chat/completions` endpoint works (OpenRouter, a local Ollama at `http://localhost:11434/v1`, ...). Pick models that support `/chat/completions`. Prefer a different model for `judge` than for `writer`.

## Daily use

```powershell
jobbot tailor jd.txt --title "AI Engineer" --company "Acme"   # one JD -> out\<date>\acme-ai-engineer\
jobbot tailor jd.txt --phone india                             # print the India number instead
jobbot answer "Why do you want this role?" --jd jd.txt         # prompt 3: human-sounding, fact-checked
jobbot fetch                                                   # scrape jobs into jobbot.db (deduplicated)
jobbot rank --limit 40 --tailor                                # score new jobs /10, tailor every job >= 7
jobbot report                                                  # out\ranking.html
jobbot status <id> applied                                     # applied | interview | offer | rejected ...
```

Each tailored job folder holds `resume.docx` (the main file), `resume.pdf` (exported by Word from that docx), `jd.txt` and `report.md`. **Read `report.md` before applying**: it lists every bullet next to the master facts it came from, the JD keywords you have no evidence for (never added), the before/after match score, and every fallback to verbatim text.

`scripts\daily.ps1` runs fetch + rank + tailor. Schedule it with Windows Task Scheduler if you want it daily.

## Resume template (always Jake's)

Every resume is generated in **Jake Gutierrez's resume template** (the sb2nov/resume LaTeX layout), built as a Word document: US Letter, 0.5in margins, 11pt Times New Roman, name in 25pt small caps, one contact row (phone | email | LinkedIn | GitHub, real hyperlinks), small-caps section headings with a rule, two-line entries (bold title + dates, italic company + location), 10pt bullets, projects as `Name | tech stack`, and a bold-label Technical Skills block. Sections, in order: Education, Experience, Projects, Technical Skills, then Certifications in the same style. There is no summary section, as in Jake's (`resume.include_summary: true` adds one). The layout lives in `jobbot/render.py`; a test (`test_jake_template_fidelity`) fails if the output drifts from it. Microsoft Word counts the pages and exports the PDF, so Word must be installed (`jobbot doctor` checks).

## How facts are protected

1. `parse_master.py` turns the master into facts with stable ids (`exp.sol-analytics-product-engineer.b3`).
2. Name, contacts, employers, titles, dates, degree, CGPA and certificate names are printed from data, never written by the model. Contact details are never sent to the model.
3. The writer must return `{text, source_ids}` per bullet. `guard.py` rejects a bullet when: a number is not in its sources, a seniority verb (led, owned, managed, architected...) is not in its sources, a tool/product/title is not in the master, it cites another role's facts, or it uses filler like "results-driven".
4. A second model call (`judge`) labels each bullet SUPPORTED / EMBELLISHED / UNSUPPORTED against its sources.
5. Failures go back to the writer (max 3 loops). Still failing: that item becomes the verbatim master bullet, or is dropped.
6. JD keywords with no evidence in the master are reported as gaps and never inserted.

The four prompts in `Desktop\prompts for resume.txt` are loaded on every run (blank-line separated, in order: analyze, rewrite, answers, skim). Editing the file changes the next run; prompt hashes are logged in each report.

## Score /10

LLM extracts the JD's requirements and matches each one to your facts (yes / partial / no, with evidence ids; no evidence means no). Plain code then computes: must-haves 40%, nice-to-haves 15%, experience fit 20%, role family 15%, location/logistics 10%. Hard gates (wrong country, 4+ years gap, senior/lead, required language you lack) cap the score at 4. **>= 7 is "strong", 5-6.9 "stretch".** This measures fit to the JD, not hiring odds: record outcomes with `jobbot status` and re-weight `config.yaml` after 30-50 applications.

Edit `scoring.profile.allowed_countries` in `config.yaml` to match where you can legally work without sponsorship.

## Tests

```powershell
.venv\Scripts\python -m pytest tests -q
```

Guard tests feed in invented bullets (fake metrics, Kubernetes, "led a team of 8", "Senior") and require rejection. Pipeline tests use a scripted fake model but the real parser, guard, Word renderer and page-fit loop. No test calls a real model.

## Known limits

- Job scraping (JobSpy) can break or hit rate limits; it may breach a site's terms. Keep volumes small.
- The bot prepares applications. It never submits them.
- Wording conflicts in the master (for example "Led" vs the older PDF's "Supported" for Sol Garage) are passed through as written. Decide the canonical strength of each claim in the master file.
