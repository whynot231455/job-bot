"""Job discovery via JobSpy (LinkedIn, Indeed, Glassdoor, Google, Bayt, Naukri, ...).

Scraping can break or be rate-limited (HTTP 429) and may breach a site's terms: keep volumes
small and run it once or twice a day. Each (site, search) failure is logged and skipped.
"""
from __future__ import annotations

import hashlib
import re

from .models import JobPosting


def _country_for(location: str) -> str:
    l = location.lower()
    if "uae" in l or "dubai" in l or "sharjah" in l or "abu dhabi" in l or "emirates" in l:
        return "united arab emirates"
    if "india" in l:
        return "india"
    return "usa"


def job_id(title: str, company: str, location: str) -> str:
    key = re.sub(r"[^a-z0-9]", "", f"{title}|{company}|{location.split(',')[0]}".lower())
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def fetch_jobs(cfg: dict, log=print) -> list[JobPosting]:
    from jobspy import scrape_jobs
    jc = cfg["jobs"]
    seen: dict[str, JobPosting] = {}
    for search in jc["searches"]:
        for loc in search["locations"]:
            remote = loc.lower() == "remote"
            for site in jc["sites"]:
                try:
                    df = scrape_jobs(
                        site_name=[site], search_term=search["term"], location="" if remote else loc,
                        is_remote=remote, results_wanted=jc.get("results_per_search", 25),
                        hours_old=jc.get("hours_old", 168), country_indeed=_country_for(loc),
                        fetch_description=jc.get("fetch_descriptions", True), verbose=0)
                except Exception as e:      # noqa: BLE001 - one bad site must not stop the run
                    log(f"[fetch] {site} / {search['term']} / {loc}: {type(e).__name__}: {str(e)[:120]}")
                    continue
                log(f"[fetch] {site} / {search['term']} / {loc}: {len(df)} rows")
                for _, row in df.iterrows():
                    title, company = str(row.get("title") or ""), str(row.get("company") or "")
                    if not title or not company:
                        continue
                    location = str(row.get("location") or loc)
                    jid = job_id(title, company, location)
                    desc = str(row.get("description") or "")
                    prev = seen.get(jid)
                    if prev and len(prev.description) >= len(desc):
                        continue
                    rem = row.get("is_remote")
                    seen[jid] = JobPosting(
                        id=jid, source=site, title=title, company=company, location=location,
                        url=str(row.get("job_url") or ""), description=desc if desc != "nan" else "",
                        posted=str(row.get("date_posted") or ""),
                        is_remote=None if rem is None or str(rem) == "nan" else bool(rem))
    return list(seen.values())
