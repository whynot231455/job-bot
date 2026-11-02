"""jobbot command line."""
from __future__ import annotations

import html
import sys
from pathlib import Path

import typer

from .parse_master import load_factbank, years_experience
from .pipeline import load_config, resolve, tailor as run_tailor
from .prompts import NAMES, load_prompts

app = typer.Typer(add_completion=False, help="Tailored, fact-checked resumes and a ranked job feed.")
CONFIG_OPT = typer.Option(None, "--config", help="Path to config.yaml")


def _read_jd(jd: str) -> str:
    if jd == "-":
        return sys.stdin.read()
    return Path(jd).read_text(encoding="utf-8")


@app.command()
def doctor(config: Path = CONFIG_OPT):
    """Check files, prompts, model settings, API key and the PDF engine."""
    import os
    cfg = load_config(config)
    ok = True

    def line(good: bool, msg: str):
        nonlocal ok
        ok &= good
        typer.echo(f"[{'ok' if good else 'FAIL'}] {msg}")

    m = resolve(cfg, "master")
    line(m.exists(), f"master file: {m}")
    if m.exists():
        b = load_factbank(m)
        line(True, f"fact bank: {len(b.roles)} roles, {len(b.projects)} projects, {len(b.certs)} certs, "
                   f"{len(b.skills)} skills, ~{years_experience(b)} years experience")
    p = resolve(cfg, "prompts_file")
    try:
        ps = load_prompts(p)
        line(True, f"prompts file: 4 prompts ({', '.join(f'{NAMES[k]}={h}' for k, h in ps.hashes.items())})")
    except Exception as e:      # noqa: BLE001
        line(False, f"prompts file {p}: {e}")
    key_env = cfg["llm"]["api_key_env"]
    line(bool(os.environ.get(key_env)), f"environment variable {key_env} is set")
    for role, mod in cfg["llm"]["models"].items():
        line(bool(mod), f"llm.models.{role} = {mod or '(empty: run `jobbot models`)'}")
    try:
        from .render import WordRenderer
        with WordRenderer():
            line(True, "Microsoft Word starts (used to count pages and export the PDF)")
    except Exception as e:      # noqa: BLE001
        line(False, f"Word engine: {e}")
    raise typer.Exit(0 if ok else 1)


@app.command()
def parse(config: Path = CONFIG_OPT):
    """Parse the master file and print the fact bank (ids you can cite)."""
    cfg = load_config(config)
    b = load_factbank(resolve(cfg, "master"))
    for r in b.roles:
        typer.echo(f"{r.id}  [{r.dates}]  {len(r.bullets)} bullets")
    for p in b.projects:
        typer.echo(f"{p.id}  {len(p.bullets)} bullets")
    typer.echo(f"{len(b.certs)} certs, {len(b.skills)} skills; experience ~{years_experience(b)} years")


@app.command()
def prompts(config: Path = CONFIG_OPT):
    """Show the four prompts currently loaded from your prompts file."""
    cfg = load_config(config)
    ps = load_prompts(resolve(cfg, "prompts_file"))
    for n, name in NAMES.items():
        typer.echo(f"--- {n} {name} [{ps.hashes[n]}]\n{ps.get(n)}\n")


@app.command()
def models(config: Path = CONFIG_OPT):
    """List model ids served by the configured endpoint."""
    from .llm import OpenAICompatLLM
    cfg = load_config(config)
    for m in OpenAICompatLLM(cfg).list_models():
        typer.echo(m)


@app.command()
def tailor(jd: str = typer.Argument(..., help="Path to a JD text file, or - for stdin"),
           title: str = typer.Option("", help="Job title"), company: str = typer.Option("", help="Company"),
           phone: str = typer.Option(None, help="uae | india (which phone number to print)"),
           config: Path = CONFIG_OPT):
    """Tailor a 1-2 page resume to one job description."""
    cfg = load_config(config)
    res = run_tailor(_read_jd(jd), title or "Role", company or "Company", cfg, phone=phone)
    typer.echo(f"\nPDF:    {res['pdf']}\nDOCX:   {res['docx']}\nReport: {res['report']}")
    typer.echo(f"Pages: {res['pages']} | match before {res['before']}/100 -> after {res['after']}/100")
    if res["gaps"]:
        typer.echo("Honest gaps (not added): " + ", ".join(res["gaps"]))
    bad = [k for k, v in res["checks"].items() if not v]
    if bad:
        typer.echo("ATS checks failed: " + ", ".join(bad), err=True)


@app.command()
def score(jd: str = typer.Argument(...), title: str = typer.Option(""), company: str = typer.Option(""),
          config: Path = CONFIG_OPT):
    """Score one job description /10 against your master file."""
    from .llm import OpenAICompatLLM
    from .scoring import score_job
    cfg = load_config(config)
    r = score_job(OpenAICompatLLM(cfg), title, company, _read_jd(jd), load_factbank(resolve(cfg, "master")), cfg)
    typer.echo(f"{r.score}/10 ({r.band})  components: {r.components}")
    for g in r.gates:
        typer.echo(f"  gate: {g}")
    for x in r.must:
        typer.echo(f"  must  {x.verdict:7} {x.requirement}  {x.evidence_ids}")


@app.command()
def answer(question: str, jd: str = typer.Option(..., help="JD text file"), config: Path = CONFIG_OPT):
    """Write a human-sounding, fact-checked answer to a screening question (prompt 3)."""
    from .answers import write_answer
    from .llm import OpenAICompatLLM
    cfg = load_config(config)
    text, _ = write_answer(OpenAICompatLLM(cfg), load_prompts(resolve(cfg, "prompts_file")),
                           load_factbank(resolve(cfg, "master")), cfg, question, _read_jd(jd))
    typer.echo(text)


@app.command()
def fetch(config: Path = CONFIG_OPT):
    """Fetch jobs from the web into the local database (deduplicated)."""
    from .jobs import fetch_jobs
    from .store import Store
    cfg = load_config(config)
    jobs = fetch_jobs(cfg)
    n = Store(resolve(cfg, "db")).add_jobs(jobs)
    typer.echo(f"{len(jobs)} unique jobs fetched, {n} new")


@app.command()
def rank(limit: int = typer.Option(40, help="Max jobs to score this run (controls LLM cost)"),
         tailor_strong: bool = typer.Option(False, "--tailor", help="Also tailor a resume for every job scoring >= strong threshold"),
         config: Path = CONFIG_OPT):
    """Score new jobs /10 and (optionally) tailor resumes for the strong ones."""
    from .llm import OpenAICompatLLM
    from .scoring import score_job, title_prefilter
    from .store import Store
    cfg = load_config(config)
    bank = load_factbank(resolve(cfg, "master"))
    st, llm = Store(resolve(cfg, "db")), OpenAICompatLLM(cfg)
    done = 0
    for row in st.unscored():
        if done >= limit:
            break
        if not title_prefilter(row["title"], row["description"] or "", cfg) or len(row["description"] or "") < 200:
            st.set_status(row["id"], "ignored")
            continue
        try:
            r = score_job(llm, row["title"], row["company"], row["description"], bank, cfg)
        except Exception as e:      # noqa: BLE001
            typer.echo(f"skip {row['id']}: {e}", err=True)
            continue
        st.save_score(row["id"], r)
        done += 1
        typer.echo(f"{r.score:>4}  {r.band:8} {row['title']} @ {row['company']}")
    if tailor_strong:
        for row in st.ranked(cfg["scoring"]["strong_threshold"]):
            if row["resume_dir"]:
                continue
            typer.echo(f"tailoring: {row['title']} @ {row['company']}")
            res = run_tailor(row["description"], row["title"], row["company"], cfg)
            st.save_resume(row["id"], res)
    _write_ranking(st, cfg)


def _write_ranking(st, cfg) -> Path:
    rows = st.ranked(cfg["scoring"]["stretch_threshold"])
    out = resolve(cfg, "out_dir") / "ranking.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    trs = []
    for r in rows:
        d = st.detail(r)
        color = {"strong": "#1a7f37", "stretch": "#b08800"}.get(r["band"], "#888")
        gates = "; ".join(d.gates)
        res = f'<a href="file:///{Path(r["resume_dir"]).as_posix()}/resume.pdf">resume</a>' if r["resume_dir"] else ""
        trs.append(f"<tr><td style='color:{color};font-weight:700'>{r['score']}</td><td>{html.escape(r['band'])}</td>"
                   f"<td><a href='{html.escape(r['url'])}'>{html.escape(r['title'])}</a></td>"
                   f"<td>{html.escape(r['company'])}</td><td>{html.escape(r['location'] or '')}</td>"
                   f"<td>{html.escape(r['status'])}</td><td>{html.escape(gates)}</td><td>{res}</td>"
                   f"<td><code>{r['id']}</code></td></tr>")
    out.write_text("<!doctype html><meta charset='utf-8'><title>Job ranking</title>"
                   "<style>body{font:14px system-ui;margin:24px}td,th{padding:6px 10px;border-bottom:1px solid #ddd;text-align:left}</style>"
                   "<h1>Ranked jobs</h1><table><tr><th>/10</th><th>band</th><th>title</th><th>company</th><th>where</th>"
                   "<th>status</th><th>why capped</th><th>resume</th><th>id</th></tr>" + "".join(trs) + "</table>",
                   encoding="utf-8")
    return out


@app.command()
def report(config: Path = CONFIG_OPT):
    """Regenerate out/ranking.html from the database."""
    from .store import Store
    cfg = load_config(config)
    typer.echo(str(_write_ranking(Store(resolve(cfg, "db")), cfg)))


@app.command()
def tailor_job(job_id: str, config: Path = CONFIG_OPT):
    """Tailor a resume for a job already in the database (by id prefix)."""
    from .store import Store
    cfg = load_config(config)
    st = Store(resolve(cfg, "db"))
    row = st.get(job_id)
    if not row:
        raise typer.BadParameter(f"no job with id starting {job_id}")
    res = run_tailor(row["description"], row["title"], row["company"], cfg)
    st.save_resume(row["id"], res)
    typer.echo(f"{res['pdf']}  ({res['pages']} page(s), {res['before']} -> {res['after']}/100)")


@app.command()
def status(job_id: str, new_status: str, config: Path = CONFIG_OPT):
    """Record progress (applied/interview/offer/rejected/...) so scores can be calibrated later."""
    from .store import STATUSES, Store
    if new_status not in STATUSES:
        raise typer.BadParameter(f"status must be one of {STATUSES}")
    cfg = load_config(config)
    n = Store(resolve(cfg, "db")).set_status(job_id, new_status)
    typer.echo(f"updated {n} job(s)")


if __name__ == "__main__":
    app()
