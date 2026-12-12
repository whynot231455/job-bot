// Backups contain rankings only, including their model answers, not settings or resumes.
export function createRankingBackup(jobs, now = new Date()) {
  return { format: "job-fit-ranker-rankings", version: 1, exportedAt: now.toISOString(), jobs };
}

export function parseRankingBackup(text) {
  const data = JSON.parse(text);
  if (data?.format !== "job-fit-ranker-rankings" || data.version !== 1 || !Array.isArray(data.jobs) || data.jobs.length > 500) throw new Error("Not a valid rankings backup.");
  const ids = new Set();
  for (const job of data.jobs) {
    if (!job || typeof job !== "object" || typeof job.id !== "string" || !job.id || ids.has(job.id) || typeof job.title !== "string" || typeof job.scoredAt !== "string" || !Number.isFinite(Date.parse(job.scoredAt)) || !Number.isFinite(job.score) || job.score < 0 || job.score > 100 || !["strong", "stretch", "skip"].includes(job.band) || !Array.isArray(job.gates) || !Array.isArray(job.components) || !Array.isArray(job.skills) || (job.url && !/^https?:\/\//i.test(job.url))) throw new Error("The backup contains an invalid ranking.");
    if (job.components.some((c) => !c || typeof c.label !== "string" || !Number.isFinite(c.points) || !Number.isFinite(c.max) || !Number.isFinite(c.fraction)) || job.skills.some((s) => !s || typeof s.term !== "string" || !["yes", "partial", "no"].includes(s.verdict) || !Number.isFinite(s.p))) throw new Error("The backup contains an invalid ranking breakdown.");
    ids.add(job.id);
  }
  return data.jobs;
}

// Keep existing copies when the same job appears in both lists.
export function mergeRankings(existing, imported) {
  const ids = new Set(existing.map((job) => job.id));
  const additions = imported.filter((job) => !ids.has(job.id));
  return { jobs: [...existing, ...additions].slice(0, 500), added: Math.min(additions.length, Math.max(0, 500 - existing.length)) };
}
