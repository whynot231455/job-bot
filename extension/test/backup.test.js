import { test } from "node:test";
import assert from "node:assert/strict";
import { createRankingBackup, mergeRankings, parseRankingBackup } from "../lib/backup.js";

const job = (id) => ({ id, title: "Analyst", score: 80, band: "strong", scoredAt: "2026-01-01T00:00:00Z", url: "https://example.com/job", gates: [], components: [], skills: [], answers: { sample: { noul: 0.8 } } });

test("backup round trips full ranking details and merges without overwriting", () => {
  const existing = job("a");
  const saved = createRankingBackup([{ ...job("a"), score: 20 }, job("b")], new Date("2026-01-01T00:00:00Z"));
  const imported = parseRankingBackup(JSON.stringify(saved));
  const merged = mergeRankings([existing], imported);
  assert.equal(merged.added, 1);
  assert.deepEqual(merged.jobs, [existing, job("b")]);
  assert.deepEqual(imported[1].answers, job("b").answers);
});

test("invalid backups are rejected and the 500-job limit is respected", () => {
  assert.throws(() => parseRankingBackup('{"jobs":[]}'), /valid/);
  assert.throws(() => parseRankingBackup(JSON.stringify(createRankingBackup([job("a"), job("a")]))), /invalid/);
  assert.throws(() => parseRankingBackup(JSON.stringify(createRankingBackup([{ ...job("a"), url: "javascript:alert(1)" }]))), /invalid/);
  const existing = Array.from({ length: 499 }, (_, i) => job(String(i)));
  const merged = mergeRankings(existing, [job("new1"), job("new2")]);
  assert.equal(merged.jobs.length, 500);
  assert.equal(merged.added, 1);
});
