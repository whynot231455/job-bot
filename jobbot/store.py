"""SQLite store: jobs, scores, tailored resumes, application status."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .models import JobPosting, ScoreResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, source TEXT, title TEXT, company TEXT, location TEXT, url TEXT,
  description TEXT, posted TEXT, is_remote INTEGER, fetched_at TEXT,
  status TEXT DEFAULT 'new');
CREATE TABLE IF NOT EXISTS scores(
  job_id TEXT PRIMARY KEY, score REAL, band TEXT, detail TEXT, scored_at TEXT);
CREATE TABLE IF NOT EXISTS resumes(
  job_id TEXT PRIMARY KEY, dir TEXT, pages INTEGER, before_100 INTEGER, after_100 INTEGER, created_at TEXT);
"""

STATUSES = ("new", "shortlisted", "applied", "interview", "offer", "rejected", "ignored")


class Store:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def add_jobs(self, jobs: list[JobPosting]) -> int:
        n = 0
        for j in jobs:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO jobs(id,source,title,company,location,url,description,posted,is_remote,fetched_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (j.id, j.source, j.title, j.company, j.location, j.url, j.description, j.posted,
                 None if j.is_remote is None else int(j.is_remote), datetime.now().isoformat(timespec="seconds")))
            n += cur.rowcount
        self.db.commit()
        return n

    def unscored(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM jobs WHERE id NOT IN (SELECT job_id FROM scores) "
                               "AND status='new'").fetchall()

    def save_score(self, job_id: str, r: ScoreResult) -> None:
        self.db.execute("INSERT OR REPLACE INTO scores VALUES(?,?,?,?,?)",
                        (job_id, r.score, r.band, r.model_dump_json(), datetime.now().isoformat(timespec="seconds")))
        self.db.commit()

    def save_resume(self, job_id: str, res: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO resumes VALUES(?,?,?,?,?,?)",
                        (job_id, str(res["dir"]), res["pages"], res["before"], res["after"],
                         datetime.now().isoformat(timespec="seconds")))
        self.db.commit()

    def set_status(self, job_id: str, status: str) -> int:
        cur = self.db.execute("UPDATE jobs SET status=? WHERE id LIKE ?", (status, job_id + "%"))
        self.db.commit()
        return cur.rowcount

    def ranked(self, min_score: float = 0.0) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT j.*, s.score, s.band, s.detail, r.dir AS resume_dir FROM jobs j JOIN scores s ON s.job_id=j.id "
            "LEFT JOIN resumes r ON r.job_id=j.id WHERE s.score>=? ORDER BY s.score DESC, j.fetched_at DESC",
            (min_score,)).fetchall()

    def get(self, job_id: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM jobs WHERE id LIKE ?", (job_id + "%",)).fetchone()

    @staticmethod
    def detail(row: sqlite3.Row) -> ScoreResult:
        return ScoreResult.model_validate(json.loads(row["detail"]))
