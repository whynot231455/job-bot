import { test } from "node:test";
import assert from "node:assert/strict";
import { redactResume, yearsExperience } from "../lib/resume.js";
import { buildQuestions, detectSkills } from "../lib/questions.js";
import { evaluateJob, rescoreJob } from "../lib/evaluate.js";
import { systemOne, endpoint, modelsEndpoint, normalizeBase, JevError } from "../lib/jev.js";
import { mergeSettings } from "../lib/defaults.js";

const resume = "Product Engineer - Sol Analytics\nJul 2025 – Present\nBuilt on AWS CDK, React, TypeScript, Python, LangGraph.\nEmail a@b.com +971 50 123 4567";
const NOW = new Date("2026-10-21T00:00:00Z");

const JD_AI = `AI Engineer — Dubai, UAE
Acme Analytics is hiring an AI Engineer to build LLM agents and RAG pipelines.
Requirements
- 1+ years experience with Python and LangChain
- Experience building RAG systems and FastAPI services
- Strong SQL
Nice to have
- Kubernetes
- Terraform
`;

// Fake Jev: answers every question id with fixed, plausible probabilities.
function fakeJev(overrides = {}) {
  return async ({ questions }) => {
    const answers = {};
    for (const [id, q] of Object.entries(questions)) {
      if (q.type === "noul") answers[id] = { type: "noul", noul: 0.5 };
      if (q.type === "score") answers[id] = { type: "score", score: 3, confidence: 0.8, probabilities: { 3: 1 } };
      if (q.type === "choice") {
        const keys = Object.keys(q.criteria);
        answers[id] = { type: "choice", choice: keys[0], confidence: 0.9, probabilities: Object.fromEntries(keys.map((k, i) => [k, i ? 0 : 1])) };
      }
    }
    answers.role_family = { type: "choice", choice: "ai_engineer", confidence: 0.95, probabilities: { ai_engineer: 0.95, other: 0.05 } };
    answers.seniority = { type: "choice", choice: "junior", confidence: 0.9, probabilities: { junior: 0.9, mid: 0.1 } };
    answers.years_required = { type: "choice", choice: "0_1", confidence: 0.9, probabilities: { "0_1": 1 } };
    answers.language_gate = { type: "noul", noul: 0.02 };
    answers.remote_open = { type: "noul", noul: 0.1 };
    answers.location_unknown = { type: "noul", noul: 0.05 };
    answers.loc_AE = { type: "noul", noul: 0.97 };
    answers.loc_IN = { type: "noul", noul: 0.01 };
    for (const id of Object.keys(questions)) if (id.startsWith("skill_")) answers[id] = { type: "noul", noul: 0.9 };
    Object.assign(answers, overrides);
    return { model: "jev-fake", answers, usage: { input_tokens: 1, output_tokens: 1 } };
  };
}

test("redactResume removes email and phone numbers but keeps dates", () => {
  const out = redactResume("a.b@gmail.com | +971 50 123 4567 | 9876543210 | Jan 2026 – Jun 2026");
  assert.ok(!out.includes("@") && !out.includes("4567") && !out.includes("9876543210"));
  assert.ok(out.includes("Jan 2026 – Jun 2026"));
});

test("yearsExperience unions overlapping roles", () => {
  const md = "A\nMay 2025 – Present\nB\nJan 2026 – Jun 2026\nC\nApr 2024 – Sep 2024\nEducation 2022 – 2026";
  // Apr–Sep 2024 = 6 mo; May 2025–Oct 2026 = 18 mo (overlap counted once) => 2.0 yrs
  assert.equal(yearsExperience(md, NOW), 2);
});

test("real master resume parses to a sane experience estimate", () => {
  const y = yearsExperience(resume, NOW);
  assert.ok(y >= 1 && y <= 4, `got ${y}`);
});

test("detectSkills splits must vs nice and prefers real terms", () => {
  const s = detectSkills(JD_AI);
  const by = Object.fromEntries(s.map((x) => [x.term, x.tier]));
  assert.equal(by["python"], "must");
  assert.equal(by["langchain"], "must");
  assert.equal(by["fastapi"], "must");
  assert.equal(by["kubernetes"], "nice");
  assert.equal(by["terraform"], "nice");
  assert.ok(!("java" in by), "java must not match inside javascript/other words");
  assert.ok(detectSkills("We use JavaScript and C++ and .NET").some((x) => x.term === "c++"));
  assert.ok(!detectSkills("We use JavaScript").some((x) => x.term === "java"));
});

test("buildQuestions: ids, types and per-country/skill questions", () => {
  const skills = [{ term: "python", tier: "must" }];
  const q = buildQuestions({ settings: mergeSettings({ profile: { allowedCountries: ["AE", "IN"], languages: ["English"] } }), skills });
  for (const id of ["requirements", "responsibilities", "role_family", "seniority", "years_required", "language_gate", "remote_open", "location_unknown", "loc_AE", "loc_IN", "skill_0"]) {
    assert.ok(q[id], id);
  }
  assert.ok(q.requirements.criteria.length >= 2 && q.requirements.criteria.length <= 10);
  assert.equal(q.skill_0.type, "noul");
});

test("defaults are neutral and use OpenRouter without changing saved provider settings", () => {
  const cfg = mergeSettings();
  assert.equal(cfg.jev.baseUrl, "https://openrouter.ai/api");
  assert.equal(cfg.jev.model, "typesafe/jev-1.14");
  assert.deepEqual(cfg.profile.allowedCountries, []);
  assert.deepEqual(cfg.profile.languages, []);
  assert.ok(Object.values(cfg.scoring.roleWeights).every((w) => w === 1));
  assert.equal(mergeSettings({ jev: { baseUrl: "https://api.typesafe.ai", model: "jev-latest" } }).jev.baseUrl, "https://api.typesafe.ai");
  const q = buildQuestions({ settings: cfg, skills: [] });
  assert.equal(q.language_gate, undefined);
  assert.equal(q.remote_open, undefined);
});

test("experienced candidates are not capped merely for senior roles", async () => {
  const call = fakeJev({ seniority: { type: "choice", probabilities: { senior: 1 } }, years_required: { type: "choice", probabilities: { "6_plus": 1 } } });
  const r = await evaluateJob({ job: { description: JD_AI }, resumeText: resume, settings: { profile: { yearsOverride: 10 } } }, { call, now: NOW });
  assert.equal(r.gates.length, 0);
  assert.ok(r.score > 40);
});

test("career ratings affect matching roles and changed role selections require fresh answers", async () => {
  const settings = { scoring: { roleRatings: { animation: 0.25, supply_chain: 0.75 } } };
  const call = fakeJev({ career_animation: { type: "noul", noul: 1 }, career_supply_chain: { type: "noul", noul: 0 } });
  const job = await evaluateJob({ job: { description: JD_AI }, resumeText: resume, settings }, { call, now: NOW });
  assert.equal(job.components.find((c) => c.key === "role").fraction, 0.25);
  const higher = rescoreJob(job, { scoring: { roleRatings: { animation: 1, supply_chain: 0.75 } } });
  assert.equal(higher.components.find((c) => c.key === "role").fraction, 1);
  assert.equal(rescoreJob(job, { scoring: { roleRatings: { animation: 1, logistics_ops: 1 } } }), null);
  const q = buildQuestions({ settings: mergeSettings(settings), skills: [] });
  assert.match(q.career_animation.instructions, /Animation/);
  assert.match(q.career_supply_chain.instructions, /Supply chain/);
});

test("strong fit scores high, with the breakdown summing to the score", async () => {
  const r = await evaluateJob({ job: { title: "AI Engineer", company: "Acme", url: "https://x/1", description: JD_AI }, resumeText: resume, settings: null }, { call: fakeJev(), now: NOW });
  assert.equal(r.band, "strong");
  assert.ok(r.score >= 70 && r.score <= 100, `score ${r.score}`);
  assert.equal(r.gates.length, 0);
  const sum = r.components.reduce((t, c) => t + c.points, 0);
  assert.ok(Math.abs(sum - r.raw) <= 1);
  assert.equal(r.components.reduce((t, c) => t + c.max, 0).toFixed(0), "100");
});

test("senior role in the wrong country is gated and capped at 40", async () => {
  const call = fakeJev({
    seniority: { type: "choice", choice: "lead", confidence: 0.9, probabilities: { lead: 0.8, senior: 0.2 } },
    years_required: { type: "choice", choice: "6_plus", confidence: 0.9, probabilities: { "6_plus": 1 } },
    loc_AE: { type: "noul", noul: 0.01 },
    remote_open: { type: "noul", noul: 0.02 },
    location_unknown: { type: "noul", noul: 0.01 },
  });
  const r = await evaluateJob({ job: { title: "Head of AI", url: "https://x/2", description: JD_AI }, resumeText: resume, settings: { profile: { allowedCountries: ["AE"], languages: ["English"] } } }, { call, now: NOW });
  assert.ok(r.gates.length >= 2, r.gates.join("|"));
  assert.ok(r.score <= 40);
  assert.equal(r.band, "skip");
});

test("sends redacted state and never contact details", async () => {
  let sent;
  const call = async (args) => { sent = args; return fakeJev()(args); };
  await evaluateJob({ job: { title: "AI Engineer", description: JD_AI }, resumeText: resume, settings: { jev: { apiKey: "k", model: "jev-latest" } } }, { call, now: NOW });
  const blob = JSON.stringify(sent.state);
  assert.ok(!/noeljosephvarghese@gmail\.com|971 58 665|97514 06969/.test(blob));
  assert.ok(sent.state.candidate_resume && sent.state.job_posting.includes("Title: AI Engineer"));
  assert.ok(Object.values(sent.state).every((v) => typeof v === "string"), "state values are plain strings");
  assert.equal(sent.apiKey, "k");
});

test("missing answers and empty inputs fail loudly", async () => {
  const bad = async () => ({ answers: {} });
  await assert.rejects(evaluateJob({ job: { description: JD_AI }, resumeText: resume }, { call: bad }), /missing/);
  await assert.rejects(evaluateJob({ job: { description: "short" }, resumeText: resume }, { call: fakeJev() }), /empty/);
  await assert.rejects(evaluateJob({ job: { description: JD_AI }, resumeText: "" }, { call: fakeJev() }), /No resume/);
});

test("jev client: endpoint, auth header, body, retry on 529, 401 message", async () => {
  assert.equal(endpoint("https://api.typesafe.ai/"), "https://api.typesafe.ai/v1/systemone");
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    if (calls.length === 1) return { ok: false, status: 529, headers: { get: () => null }, text: async () => "" };
    return { ok: true, status: 200, json: async () => ({ answers: {} }) };
  };
  const out = await systemOne({ baseUrl: "https://api.typesafe.ai", apiKey: "sk", model: "jev-latest", state: {}, questions: {} }, { fetchImpl, sleep: async () => {} });
  assert.deepEqual(out, { answers: {} });
  assert.equal(calls.length, 2);
  assert.equal(calls[0].init.headers.Authorization, "Bearer sk");
  assert.equal(JSON.parse(calls[0].init.body).model, "jev-latest");
  const f401 = async () => ({ ok: false, status: 401, headers: { get: () => null }, text: async () => "no" });
  await assert.rejects(systemOne({ baseUrl: "x", apiKey: "k", state: {}, questions: {} }, { fetchImpl: f401, sleep: async () => {} }), (e) => e instanceof JevError && /rejected the API key/.test(e.message));
  await assert.rejects(systemOne({ baseUrl: "x", apiKey: "", state: {}, questions: {} }), /No Jev API key/);
});

test("rescoreJob re-ranks from stored answers with no API call", async () => {
  let calls = 0;
  const call = async (a) => { calls++; return fakeJev()(a); };
  const job = await evaluateJob({ job: { title: "AI Engineer", url: "https://x/3", description: JD_AI }, resumeText: resume, settings: null }, { call, now: NOW });
  assert.equal(calls, 1);
  // Put everything on role fit: the score must change, and no second call may happen.
  const heavy = { scoring: { weights: { skills: 0, requirements: 0, responsibilities: 0, experience: 0, role: 100, logistics: 0 } } };
  const again = rescoreJob(job, heavy);
  assert.equal(calls, 1);
  assert.notEqual(again.score, job.score);
  assert.equal(again.score, 100);
  assert.equal(again.id, job.id);
  // A newly added country was never asked of Jev -> cannot rescore, caller keeps the old score.
  assert.equal(rescoreJob(job, { profile: { allowedCountries: ["AE", "IN", "SA"] } }), null);
  // Jobs saved without answers are skipped.
  const { answers, ...old } = job;
  assert.equal(rescoreJob(old, null), null);
});

test("question text refers to state with backticked paths", () => {
  const q = buildQuestions({ settings: mergeSettings(), skills: [{ term: "python", tier: "must" }] });
  assert.ok(q.requirements.instructions.includes("`candidate_resume`") && q.requirements.instructions.includes("`job_posting`"));
  assert.ok(q.skill_0.instructions.startsWith("`candidate_resume`"));
});

test("base URL tolerates /v1, /v1/systemone and trailing slashes", () => {
  for (const u of ["https://api.typesafe.ai", "https://api.typesafe.ai/", " https://api.typesafe.ai/v1 ", "https://api.typesafe.ai/v1/", "https://api.typesafe.ai/v1/systemone", "https://api.typesafe.ai/v1/models?x=1"]) {
    assert.equal(normalizeBase(u), "https://api.typesafe.ai", u);
    assert.equal(endpoint(u), "https://api.typesafe.ai/v1/systemone");
    assert.equal(modelsEndpoint(u), "https://api.typesafe.ai/v1/models");
  }
});
