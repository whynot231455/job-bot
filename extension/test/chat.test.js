import { test } from "node:test";
import assert from "node:assert/strict";
import { chatSystemOne, chatEndpoint, convertAnswers, extractJson } from "../lib/chatAdapter.js";
import { resolveProvider, openRouterSlug, endpoint, JevError } from "../lib/jev.js";
import { callModel, evaluateJob } from "../lib/evaluate.js";
import { buildQuestions } from "../lib/questions.js";
import { mergeSettings } from "../lib/defaults.js";

const Q = {
  req: { type: "score", instructions: "x", criteria: ["none", "some", "most", "all"] },
  role: { type: "choice", instructions: "y", criteria: { a: "A", b: "B", c: "C" } },
  flag: { type: "noul", instructions: "z" },
};
const ok = (content, extra = {}) => ({ ok: true, status: 200, json: async () => ({ model: "typesafe/jev-router", choices: [{ message: { content } }], usage: { prompt_tokens: 10, completion_tokens: 5 }, ...extra }) });
const fail = (status, text = "") => ({ ok: false, status, headers: { get: () => null }, text: async () => text });

test("convertAnswers builds Jev-shaped answers from probabilities", () => {
  const { answers, problems } = convertAnswers({ answers: {
    req: { probabilities: { 0: 0, 1: 0, 2: 0.5, 3: 0.5 } },
    role: { probabilities: { a: 0.8, b: 0.1, c: 0.1 } },
    flag: { p: 1.4 },
  } }, Q);
  assert.deepEqual(problems, []);
  assert.equal(answers.req.score, 2.5);
  assert.equal(answers.role.choice, "a");
  assert.ok(answers.role.confidence > 0.3 && answers.role.confidence < 1);
  assert.equal(answers.flag.noul, 1); // clamped
  assert.equal(answers.req.legend[3], "all");
});

test("convertAnswers normalises sums, treats omitted zeros as 0, reports gaps", () => {
  const { answers, problems } = convertAnswers({ req: { probabilities: { 3: 2 } }, role: {}, flag: "oops" }, Q);
  assert.equal(answers.req.score, 3);
  assert.equal(answers.req.confidence, 1);
  assert.equal(problems.length, 2);
});

test("extractJson handles fences and prose", () => {
  assert.deepEqual(extractJson('Sure!\n```json\n{"a":1}\n```'), { a: 1 });
  assert.throws(() => extractJson("no json"));
});

test("chatSystemOne: endpoint, headers, body, usage; accepts fenced reply", async () => {
  let seen;
  const fetchImpl = async (url, init) => { seen = { url, init }; return ok('```json\n{"answers":{"req":{"probabilities":{"3":1}},"role":{"probabilities":{"b":1}},"flag":{"p":0.2}}}\n```'); };
  const r = await chatSystemOne({ baseUrl: "https://openrouter.ai/api/v1/", apiKey: "k", model: "typesafe/jev-router", state: { s: 1 }, questions: Q }, { fetchImpl });
  assert.equal(seen.url, "https://openrouter.ai/api/v1/chat/completions");
  assert.equal(seen.init.headers.Authorization, "Bearer k");
  const body = JSON.parse(seen.init.body);
  assert.equal(body.model, "typesafe/jev-router");
  assert.equal(body.temperature, 0);
  assert.deepEqual(JSON.parse(body.messages[1].content).questions.req.criteria.length, 4);
  assert.equal(r.answers.role.choice, "b");
  assert.deepEqual(r.usage, { input_tokens: 10, output_tokens: 5 });
});

test("chatSystemOne: corrects a bad first reply, falls back from json_object on 400", async () => {
  const bodies = [];
  const replies = [fail(400, "response_format unsupported"), ok("not json at all"), ok('{"answers":{"req":{"probabilities":{"1":1}},"role":{"probabilities":{"a":1}},"flag":{"p":0.5}}}')];
  const fetchImpl = async (_u, init) => { bodies.push(JSON.parse(init.body)); return replies.shift(); };
  const r = await chatSystemOne({ baseUrl: "https://x/v1", apiKey: "k", model: "m", state: {}, questions: Q }, { fetchImpl, sleep: async () => {} });
  assert.equal(r.answers.req.score, 1);
  assert.ok(bodies[0].response_format && !bodies[1].response_format, "json_object dropped after 400");
  assert.ok(bodies[2].messages.at(-1).content.includes("invalid"), "corrective message sent");
});

test("chatSystemOne: clear errors for 401, 402, 404, missing key, endless garbage", async () => {
  const run = (res, args = {}) => chatSystemOne({ baseUrl: "https://x/v1", apiKey: "k", model: "jev-latest", state: {}, questions: Q, ...args }, { fetchImpl: async () => res, sleep: async () => {} });
  await assert.rejects(run(fail(401)), /rejected the API key/);
  await assert.rejects(run(fail(402)), /out of credits/);
  await assert.rejects(run(fail(404, "No endpoints")), /model "jev-latest"/);
  await assert.rejects(run(ok("x"), { apiKey: "" }), /No API key/);
  await assert.rejects(run(ok("still not json")), (e) => e instanceof JevError && /did not return valid answers/.test(e.message));
});

test("provider is inferred from the host for settings saved before the option existed", () => {
  assert.equal(resolveProvider({ baseUrl: "https://openrouter.ai/api/v1" }), "chat");
  assert.equal(resolveProvider({ baseUrl: "https://api.typesafe.ai" }), "typesafe");
  assert.equal(resolveProvider({ baseUrl: "https://api.typesafe.ai", provider: "chat" }), "chat");
  assert.equal(chatEndpoint("https://openrouter.ai/api/v1/chat/completions"), "https://openrouter.ai/api/v1/chat/completions");
});

test("end to end on OpenRouter settings: scores a job through the chat adapter", async () => {
  const settings = { jev: { baseUrl: "https://openrouter.ai/api/v1", apiKey: "k", model: "typesafe/jev-router" } };
  const jd = "AI Engineer in Dubai, UAE. Build LLM agents and RAG pipelines with Python and LangChain. 1+ years experience. Nice to have\n- Kubernetes";
  const fetchImpl = async (url, init) => {
    assert.ok(url.endsWith("/chat/completions"), url);
    const { questions } = JSON.parse(JSON.parse(init.body).messages[1].content);
    const answers = {};
    for (const [id, q] of Object.entries(questions)) {
      if (q.type === "noul") answers[id] = { p: id === "loc_AE" ? 0.95 : id.startsWith("skill_") ? 0.9 : 0.05 };
      if (q.type === "score") answers[id] = { probabilities: { 3: 0.7, 4: 0.3 } };
      if (q.type === "choice") answers[id] = { probabilities: { [Object.keys(q.criteria)[id === "role_family" ? 0 : 1]]: 1 } };
    }
    return ok(JSON.stringify({ answers }));
  };
  const orig = globalThis.fetch;
  globalThis.fetch = fetchImpl;
  try {
    const r = await evaluateJob({ job: { title: "AI Engineer", url: "https://x/9", description: jd }, resumeText: "Python LangChain\nMay 2025 – Present", settings }, { call: callModel });
    assert.ok(r.score > 60, `score ${r.score}`);
    assert.equal(r.model, "typesafe/jev-router");
    assert.ok(r.answers.requirements.score > 3);
  } finally { globalThis.fetch = orig; }
});

test("native Jev model ids always use System One, even if saved as 'chat'", () => {
  // The exact configuration from the bug report: provider chat + OpenRouter /api/v1 + a Jev model.
  const saved = { provider: "chat", baseUrl: "https://openrouter.ai/api/v1", model: "typesafe/jev-1.14" };
  assert.equal(resolveProvider(saved), "typesafe");
  assert.equal(endpoint(saved.baseUrl), "https://openrouter.ai/api/v1/systemone");
  for (const m of ["jev-latest", "jev-1.13", "~typesafe/jev-latest", "typesafe/jev-1.14"]) assert.equal(resolveProvider({ provider: "chat", model: m }), "typesafe", m);
  // The router and ordinary models are chat models.
  assert.equal(resolveProvider({ provider: "chat", model: "typesafe/jev-router" }), "chat");
  assert.equal(resolveProvider({ provider: "chat", model: "openai/gpt-6-luna" }), "chat");
});

test("openRouterSlug maps bare Jev ids to OpenRouter's namespace", () => {
  assert.equal(openRouterSlug("jev-1.14"), "typesafe/jev-1.14");
  assert.equal(openRouterSlug("jev-latest"), "~typesafe/jev-latest");
  assert.equal(openRouterSlug("typesafe/jev-1.14"), "typesafe/jev-1.14");
  assert.equal(openRouterSlug("~typesafe/jev-latest"), "~typesafe/jev-latest");
  assert.equal(openRouterSlug("anthropic/claude-haiku-5.5"), "anthropic/claude-haiku-5.5");
});

test("end to end on OpenRouter with native Jev: POST /api/v1/systemone with the pinned model", async () => {
  const settings = { jev: { provider: "chat", baseUrl: "https://openrouter.ai/api/v1", apiKey: "sk-or", model: "typesafe/jev-1.14" } };
  const jd = "AI Engineer in Dubai, UAE. Build LLM agents and RAG pipelines with Python and LangChain. 1+ years experience. Nice to have\n- Kubernetes";
  let seen;
  const fetchImpl = async (url, init) => {
    seen = { url, init, body: JSON.parse(init.body) };
    const answers = {};
    for (const [id, q] of Object.entries(seen.body.questions)) {
      if (q.type === "noul") answers[id] = { type: "noul", noul: id === "loc_AE" ? 0.95 : 0.3 };
      if (q.type === "score") answers[id] = { type: "score", score: 3, confidence: 0.8, probabilities: { 3: 1 } };
      if (q.type === "choice") { const k = Object.keys(q.criteria)[id === "role_family" ? 0 : 1]; answers[id] = { type: "choice", choice: k, confidence: 0.9, probabilities: { [k]: 1 } }; }
    }
    return { ok: true, status: 200, json: async () => ({ model: "jev-1.14.0", answers, usage: { input_tokens: 9, output_tokens: 1 } }) };
  };
  const orig = globalThis.fetch;
  globalThis.fetch = fetchImpl;
  try {
    const r = await evaluateJob({ job: { title: "AI Engineer", url: "https://x/11", description: jd }, resumeText: "Python LangChain\nMay 2025 – Present", settings }, { call: callModel });
    assert.equal(seen.url, "https://openrouter.ai/api/v1/systemone");
    assert.equal(seen.init.headers.Authorization, "Bearer sk-or");
    assert.equal(seen.body.model, "typesafe/jev-1.14");
    assert.ok(!("messages" in seen.body), "no chat payload");
    assert.equal(r.model, "jev-1.14.0");
    assert.ok(r.score > 0);
  } finally { globalThis.fetch = orig; }
});
