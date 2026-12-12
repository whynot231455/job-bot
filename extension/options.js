import { CAREER_FIELDS, PROVIDERS, mergeSettings } from "./lib/defaults.js";
import { chatBase } from "./lib/chatAdapter.js";
import { modelsEndpoint, normalizeBase, openRouterSlug, resolveProvider } from "./lib/jev.js";
import { yearsExperience } from "./lib/resume.js";
import { rescoreJob } from "./lib/evaluate.js";
import { getResume, getSettings, mapJobs, saveResume, saveSettings } from "./lib/storage.js";
import { checkForUpdate, UPDATE_PAGE_URL } from "./lib/updates.js";

const $ = (s) => document.querySelector(s);
const FACTORS = {
  skills: "Tech skills", requirements: "Required qualifications", responsibilities: "Past work vs duties",
  experience: "Experience level", role: "Role family", logistics: "Location & logistics",
};
const list = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);
let roleRatings = {};
let legacyRoleWeights = {};

function showRoles() {
  const field = CAREER_FIELDS[$("#career-field").value];
  $("#roles").replaceChildren(...Object.entries(field.roles).map(([key, label]) => {
    const wrap = document.createElement("label");
    wrap.className = "f";
    const span = document.createElement("span");
    span.textContent = label;
    const select = document.createElement("select");
    for (const [value, text] of [["", "Not rated"], ["0.25", "Exploring"], ["0.5", "Some experience"], ["0.75", "Experienced"], ["1", "Highly experienced"]]) {
      select.add(new Option(text, value));
    }
    select.value = roleRatings[key] == null ? "" : String(roleRatings[key]);
    select.addEventListener("change", () => {
      if (select.value === "") delete roleRatings[key];
      else roleRatings[key] = Number(select.value);
    });
    wrap.append(span, select);
    return wrap;
  }));
}
$("#career-field").addEventListener("change", showRoles);

function numberField(id, label, value, min, max, step) {
  const wrap = document.createElement("label");
  wrap.className = "f";
  const span = document.createElement("span");
  span.textContent = label;
  const input = Object.assign(document.createElement("input"), { type: "number", id, value, min, max, step });
  wrap.append(span, input);
  return wrap;
}

function fill(settings) {
  const preset = presetOf(settings.jev);
  $("#provider").value = preset;
  $("#baseUrl").value = PROVIDERS[preset].protocol === "chat" ? settings.jev.baseUrl : normalizeBase(settings.jev.baseUrl);
  $("#model").value = settings.jev.model;
  $("#apiKey").value = settings.jev.apiKey;
  $("#countries").value = settings.profile.allowedCountries.join(", ");
  $("#languages").value = settings.profile.languages.join(", ");
  $("#years-override").value = settings.profile.yearsOverride ?? "";
  $("#strong").value = settings.scoring.strong;
  $("#stretch").value = settings.scoring.stretch;
  $("#gateCap").value = settings.scoring.gateCap;
  $("#weights").replaceChildren(...Object.entries(FACTORS).map(([k, l]) => numberField(`w-${k}`, l, settings.scoring.weights[k], 0, 100, 1)));
  roleRatings = { ...settings.scoring.roleRatings };
  legacyRoleWeights = { ...settings.scoring.roleWeights };
  $("#legacy-roles").hidden = Object.values(legacyRoleWeights).every((weight) => weight === 1);
  const fieldSelect = $("#career-field");
  const currentField = fieldSelect.value;
  fieldSelect.replaceChildren(...Object.entries(CAREER_FIELDS).map(([key, field]) => new Option(field.label, key)));
  if (CAREER_FIELDS[currentField]) fieldSelect.value = currentField;
  showRoles();
  for (const k of Object.keys(FACTORS)) $(`#w-${k}`).addEventListener("input", updateTotal);
  updateTotal();
  describeProvider();
  if (settings.jev.provider === "chat" && preset !== "chat") {
    say("#test-status", `"${settings.jev.model}" is a native Jev model, so it now uses the System One endpoint instead of chat. Press Save to keep this.`);
  }
}

function presetOf(jev) {
  if (resolveProvider(jev) === "chat") return "chat";
  try { return new URL(jev.baseUrl).hostname.endsWith("openrouter.ai") ? "openrouter" : "typesafe"; } catch { return "typesafe"; }
}

const NOTES = {
  openrouter: "Native Jev through OpenRouter: typed, calibrated answers using your OpenRouter key. Models: typesafe/jev-1.14 (pinned) or ~typesafe/jev-latest.",
  typesafe: "Native Jev straight from TypeSafe: typed, calibrated answers. Needs a key from the TypeSafe console (early access).",
  chat: "Any ordinary chat model: it is asked to write probabilities as JSON, which the extension converts into typed answers. Not Jev, and not calibrated. Do not use typesafe/jev-router here: it forwards your request to other vendors' models (such as OpenAI's).",
};
function describeProvider() {
  const p = $("#provider").value;
  $("#provider-note").textContent = NOTES[p];
  $("#keyLink").href = PROVIDERS[p].keyUrl;
}
$("#provider").addEventListener("change", () => {
  const to = $("#provider").value;
  const isPresetDefault = (v, key) => Object.values(PROVIDERS).some((p) => p[key] === v);
  const base = $("#baseUrl").value.trim().replace(/\/+$/, ""), model = $("#model").value.trim();
  // Swap in the new preset's values unless the user typed something custom.
  if (!base || isPresetDefault(base, "baseUrl")) $("#baseUrl").value = PROVIDERS[to].baseUrl;
  if (!model || isPresetDefault(model, "model")) $("#model").value = PROVIDERS[to].model;
  describeProvider();
});
function updateTotal() {
  $("#wtotal").textContent = String(Object.keys(FACTORS).reduce((t, k) => t + (Number($(`#w-${k}`).value) || 0), 0));
}

function read() {
  const num = (id, d) => (Number.isFinite(parseFloat($(id).value)) ? parseFloat($(id).value) : d);
  return mergeSettings({
    jev: {
      provider: PROVIDERS[$("#provider").value].protocol,
      baseUrl: (PROVIDERS[$("#provider").value].protocol === "chat" ? chatBase($("#baseUrl").value) : normalizeBase($("#baseUrl").value)) || PROVIDERS[$("#provider").value].baseUrl,
      model: $("#model").value.trim() || PROVIDERS[$("#provider").value].model,
      apiKey: $("#apiKey").value.trim(),
    },
    profile: {
      allowedCountries: list($("#countries").value.toUpperCase()),
      languages: list($("#languages").value),
      yearsOverride: $("#years-override").value === "" ? null : Number($("#years-override").value),
    },
    scoring: {
      strong: num("#strong", 70), stretch: num("#stretch", 50), gateCap: num("#gateCap", 40),
      weights: Object.fromEntries(Object.keys(FACTORS).map((k) => [k, num(`#w-${k}`, 0)])),
      roleWeights: legacyRoleWeights,
      roleRatings: { ...roleRatings },
    },
  });
}

function say(sel, text, ok) {
  const el = $(sel);
  el.textContent = text;
  el.classList.toggle("ok", ok === true);
  el.classList.toggle("bad", ok === false);
}

async function grantHost(baseUrl) {
  const u = new URL(baseUrl); // throws on invalid
  return chrome.permissions.request({ origins: [`${u.protocol}//${u.hostname}/*`] });
}

function showResumeInfo() {
  const t = $("#resume").value;
  $("#years").textContent = t.trim() ? `${yearsExperience(t)} yrs` : "–";
}

$("#file").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  $("#resume").value = await f.text();
  $("#resume-meta").textContent = `${f.name} · ${f.size.toLocaleString()} bytes (not saved yet)`;
  showResumeInfo();
});
$("#resume").addEventListener("input", showResumeInfo);

$("#test").addEventListener("click", async () => {
  say("#test-status", "Testing…");
  try {
    const s = read();
    if (!s.jev.apiKey) return say("#test-status", "Enter an API key first.", false);
    if (!(await grantHost(s.jev.baseUrl))) return say("#test-status", "Permission to reach that host was declined.", false);
    const auth = { headers: { Authorization: `Bearer ${s.jev.apiKey}` } };
    const proto = resolveProvider(s.jev);
    if (new URL(s.jev.baseUrl).hostname.endsWith("openrouter.ai")) {
      const root = "https://openrouter.ai/api/v1";
      const k = await fetch(`${root}/key`, auth);
      if (k.status === 401 || k.status === 403) return say("#test-status", `Key rejected (HTTP ${k.status}).`, false);
      // Jev models are hidden from OpenRouter's /models list (their output type is "decisions"), so look the model up directly.
      const slug = openRouterSlug(s.jev.model);
      const m = await fetch(`${root}/models/${slug}/endpoints`);
      if (m.status === 404) return say("#test-status", `Key works, but OpenRouter has no model "${s.jev.model}". For Jev use typesafe/jev-1.14 or ~typesafe/jev-latest.`, false);
      if (!m.ok) return say("#test-status", `Model lookup failed: HTTP ${m.status}`, false);
      const warn = proto === "chat" && /jev-router/.test(slug) ? " Warning: jev-router forwards requests to other vendors' models, not Jev itself." : "";
      return say("#test-status", `Connected. ${slug} is available (${proto === "typesafe" ? "native Jev / System One" : "chat"}).${warn}`, !warn);
    }
    if (proto === "typesafe") {
      // GET /v1/models lists models without spending tokens (docs.typesafe.ai/api/list-models).
      const url = modelsEndpoint(s.jev.baseUrl);
      const r = await fetch(url, auth);
      if (r.status === 401 || r.status === 403) return say("#test-status", `Key rejected (HTTP ${r.status}).`, false);
      if (!r.ok) return say("#test-status", `HTTP ${r.status} from ${url}. For the native API the Base URL should be just https://api.typesafe.ai`, false);
      const names = ((await r.json().catch(() => ({}))).models || []).map((m) => m.name);
      if (names.length && !names.includes(s.jev.model)) return say("#test-status", `Key works, but model "${s.jev.model}" isn't listed. Available: ${names.join(", ")}`, false);
      return say("#test-status", `Connected. Models: ${names.join(", ") || "ok"}`, true);
    }
    const r = await fetch(`${s.jev.baseUrl}/models`, auth);
    if (r.status === 401 || r.status === 403) return say("#test-status", `Key rejected (HTTP ${r.status}).`, false);
    if (!r.ok) return say("#test-status", `HTTP ${r.status} from ${s.jev.baseUrl}/models. Base URL should look like https://openrouter.ai/api/v1`, false);
    const ids = ((await r.json().catch(() => ({}))).data || []).map((m) => m.id);
    if (ids.length && !ids.includes(s.jev.model)) return say("#test-status", `Key works, but model "${s.jev.model}" isn't offered here.`, false);
    say("#test-status", `Connected. Model "${s.jev.model}" is available.`, true);
  } catch (e) {
    say("#test-status", `Failed: ${e.message}`, false);
  }
});

$("#save").addEventListener("click", async () => {
  try {
    const s = read();
    if (s.scoring.stretch > s.scoring.strong) return say("#save-status", "“Stretch” must not be above “Strong”.", false);
    if (Object.values(s.scoring.weights).every((w) => w <= 0)) return say("#save-status", "At least one weight must be above 0.", false);
    const granted = await grantHost(s.jev.baseUrl);
    await saveSettings(s);
    const previousResume = await getResume();
    const resumeChanged = previousResume.text !== $("#resume").value;
    await saveResume($("#resume").value, ($("#file").files[0] || {}).name || (await getResume()).name || "pasted");
    // Re-rank saved jobs from their stored Jev answers; ones that can't be re-scored keep their old score.
    let rescored = 0, stale = 0;
    await mapJobs((j) => {
      const r = resumeChanged ? null : rescoreJob(j, s);
      if (r) rescored++; else stale++;
      return r || j;
    });
    const tail = rescored || stale ? ` Re-ranked ${rescored} saved job${rescored === 1 ? "" : "s"}${stale ? `; ${stale} need a fresh score` : ""}.` : "";
    say("#save-status", granted ? `Saved.${tail}` : "Saved, but access to the Jev host was declined, so scoring won't work until you allow it.", granted);
  } catch (e) {
    say("#save-status", `Not saved: ${e.message}`, false);
  }
});

$("#reset").addEventListener("click", () => {
  const cur = read();
  fill(mergeSettings({ jev: cur.jev, profile: cur.profile }));
  say("#save-status", "Scoring defaults restored. Press Save to keep them.");
});

(async () => {
  $("#update-link").href = UPDATE_PAGE_URL;
  checkForUpdate(chrome.runtime.getManifest().version, { storage: chrome.storage.local }).then((version) => {
    if (!version) return;
    $("#update-message").textContent = `Version ${version} is available.`;
    $("#update-notice").classList.remove("hidden");
  });
  const [settings, resume] = await Promise.all([getSettings(), getResume()]);
  fill(settings);
  $("#resume").value = resume.text;
  if (resume.text) $("#resume-meta").textContent = `${resume.name || "resume"} · saved ${new Date(resume.updatedAt).toLocaleDateString()}`;
  showResumeInfo();
})();
