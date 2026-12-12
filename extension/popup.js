import { hashId } from "./lib/evaluate.js";
import { extractJobFromPage } from "./lib/pageExtract.js";
import { clearJobs, getJobs, getResume, getSettings, importJobs, removeJob } from "./lib/storage.js";
import { createRankingBackup, parseRankingBackup } from "./lib/backup.js";
import { checkForUpdate, UPDATE_PAGE_URL } from "./lib/updates.js";

const $ = (s) => document.querySelector(s);
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null) el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter((x) => x !== null && x !== undefined && x !== false));
  return el;
}

let jobs = [];
let pageJob = null;

// ---------- tabs ----------
function selectTab(name) {
  for (const t of ["score", "rank"]) {
    $(`#tab-${t}`).setAttribute("aria-selected", String(t === name));
    $(`#pane-${t}`).classList.toggle("hidden", t !== name);
  }
}
$("#tab-score").addEventListener("click", () => selectTab("score"));
$("#tab-rank").addEventListener("click", () => selectTab("rank"));
$("#open-options").addEventListener("click", () => chrome.runtime.openOptionsPage());

// ---------- rendering ----------
function ring(score, band) {
  const R = 38, C = 2 * Math.PI * R;
  const color = `var(--${band})`;
  return h("div", { class: "ring", role: "img", "aria-label": `Score ${score} out of 100` },
    svg(R, C, score, color),
    h("div", { class: "n" }, String(score), h("small", {}, "/ 100")));
}
function svg(R, C, score, color) {
  const ns = "http://www.w3.org/2000/svg";
  const s = document.createElementNS(ns, "svg");
  s.setAttribute("width", "88"); s.setAttribute("height", "88"); s.setAttribute("viewBox", "0 0 88 88");
  for (const [stroke, off] of [["var(--line)", 0], [color, C * (1 - score / 100)]]) {
    const c = document.createElementNS(ns, "circle");
    for (const [k, v] of Object.entries({ cx: 44, cy: 44, r: R, fill: "none", "stroke-width": 8, stroke, "stroke-linecap": "round", "stroke-dasharray": C, "stroke-dashoffset": off })) c.setAttribute(k, v);
    s.append(c);
  }
  return s;
}

const BAND_TEXT = { strong: "Strong fit", stretch: "Stretch", skip: "Skip" };
const MARK = { yes: "✓", partial: "~", no: "✗" };

function renderResult(job) {
  const box = $("#result");
  box.replaceChildren();
  if (!job) return;
  const meta = h("div", { class: "meta" },
    h("div", { class: "row wrap" }, h("span", { class: `chip ${job.band}` }, BAND_TEXT[job.band]),
      job.lowConfidence ? h("span", { class: "chip stretch", title: "Jev was unsure on several graded questions" }, "low confidence") : null),
    h("div", { class: "t" }, job.title),
    h("div", { class: "muted small" }, [job.company, job.location].filter(Boolean).join(" · ") || "—"),
    h("div", { class: "muted small" }, `Your experience: ~${job.candYears} yrs`));
  box.append(h("div", { class: "hero" }, ring(job.score, job.band), meta));
  if (job.gates.length) {
    box.append(h("div", { style: "margin-top:10px" },
      h("div", { class: "small muted" }, `Hard gates hit (score would be ${job.raw} without them):`),
      h("ul", { class: "gates" }, job.gates.map((g) => h("li", {}, g)))));
  }
  box.append(h("div", { class: "bars", style: "margin-top:12px" }, job.components.map((c) =>
    h("div", { class: "bar" },
      h("div", { class: "l" }, h("span", {}, c.label), h("span", { class: "muted" }, `${c.points} / ${c.max}`)),
      h("div", { class: "track" }, h("div", { class: "fill", style: `width:${Math.round(c.fraction * 100)}%` })),
      h("div", { class: "muted small" }, c.note)))));
  if (job.skills.length) {
    box.append(h("details", { class: "sk", style: "margin-top:12px", open: "" },
      h("summary", {}, "Skills in the posting vs your resume"),
      h("ul", { class: "skills" }, job.skills.map((s) =>
        h("li", {}, h("span", { class: `v ${s.verdict}`, title: `${Math.round(s.p * 100)}% likely evidenced` }, MARK[s.verdict]),
          h("span", {}, s.term), h("span", { class: "muted small" }, s.tier === "nice" ? "nice to have" : "")))),
      h("div", { class: "muted small", style: "margin-top:6px" }, "✓ evidenced  ~ related  ✗ no evidence in your resume")));
  }
  box.append(h("div", { class: "muted small", style: "margin-top:10px" },
    `Scored ${new Date(job.scoredAt).toLocaleString()} · ${job.model}`));
}

function showError(msg) {
  const el = $("#error");
  el.textContent = msg || "";
  el.classList.toggle("hidden", !msg);
}

function renderRank() {
  const list = $("#rank");
  const sorted = [...jobs].sort((a, b) => b.score - a.score || b.scoredAt.localeCompare(a.scoredAt));
  list.replaceChildren(...sorted.map((j, i) => h("li", {},
    h("span", { class: "pos" }, `#${i + 1}`),
    h("span", { class: "sc", style: `color:var(--${j.band})` }, String(j.score)),
    h("button", { class: "info", title: "Show breakdown", onclick: () => { renderResult(j); selectTab("score"); showError(""); } },
      h("span", { class: "t" }, j.title), h("span", { class: "c" }, [j.company, BAND_TEXT[j.band]].filter(Boolean).join(" · "))),
    h("span", { class: "row" },
      j.url ? h("button", { class: "icon", title: "Open job page", "aria-label": "Open job page", onclick: () => chrome.tabs.create({ url: j.url }) }, "↗") : null,
      h("button", { class: "icon", title: "Remove", "aria-label": "Remove", onclick: async () => { await removeJob(j.id); await refreshJobs(); } }, "✕")))));
  $("#rank-empty").classList.toggle("hidden", sorted.length > 0);
  $("#count").textContent = sorted.length ? `(${sorted.length})` : "";
  $("#rank-sub").textContent = sorted.length ? "Highest score first" : "";
  for (const id of ["export", "clear"]) $(`#${id}`).classList.toggle("hidden", !sorted.length);
}

async function refreshJobs() {
  jobs = await getJobs();
  renderRank();
}

// ---------- actions ----------
async function runScore(job) {
  showError("");
  const btns = ["#score-btn", "#paste-score"].map($);
  const label = btns.map((b) => b.textContent);
  btns.forEach((b) => { b.disabled = true; b.textContent = "Scoring…"; });
  try {
    const res = await chrome.runtime.sendMessage({ type: "score", job });
    if (!res?.ok) throw new Error(res?.error || "Scoring failed.");
    renderResult(res.job);
    await refreshJobs();
  } catch (e) {
    showError(e.message);
  } finally {
    btns.forEach((b, i) => { b.disabled = !pageJob && b.id === "score-btn"; b.textContent = label[i]; });
  }
}

$("#score-btn").addEventListener("click", () => pageJob && runScore(pageJob));
$("#paste-toggle").addEventListener("click", () => $("#paste").classList.toggle("hidden"));
$("#paste-score").addEventListener("click", () => runScore({
  title: $("#p-title").value.trim(), company: $("#p-company").value.trim(),
  location: $("#p-location").value.trim(), description: $("#p-desc").value,
}));

$("#export").addEventListener("click", () => {
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const rows = [["rank", "score", "band", "title", "company", "location", "url", "gates", "scored_at"]];
  [...jobs].sort((a, b) => b.score - a.score).forEach((j, i) =>
    rows.push([i + 1, j.score, j.band, j.title, j.company, j.location, j.url, j.gates.join("; "), j.scoredAt]));
  const blob = new Blob(["﻿" + rows.map((r) => r.map(esc).join(",")).join("\r\n")], { type: "text/csv" });
  const a = h("a", { href: URL.createObjectURL(blob), download: "job-ranking.csv" });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});

$("#backup").addEventListener("click", async () => {
  const backup = createRankingBackup(await getJobs());
  const url = URL.createObjectURL(new Blob([JSON.stringify(backup, null, 2)], { type: "application/json" }));
  h("a", { href: url, download: "job-fit-rankings-backup.json" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  $("#backup-status").textContent = "Backup downloaded. It includes ranking details and model answers.";
});
$("#restore").addEventListener("click", () => $("#backup-file").click());
$("#backup-file").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    if (file.size > 10 * 1024 * 1024) throw new Error("Backup is too large (maximum 10 MB).");
    const imported = parseRankingBackup(await file.text());
    const added = await importJobs(imported);
    await refreshJobs();
    $("#backup-status").textContent = `Restored ${added} ranking${added === 1 ? "" : "s"}. Existing rankings were kept; the limit is 500.`;
  } catch (error) {
    $("#backup-status").textContent = `Could not restore: ${error.message}`;
  } finally {
    e.target.value = "";
  }
});

let armed = null;
$("#clear").addEventListener("click", async (e) => {
  if (!armed) {
    e.target.textContent = "Really clear?";
    armed = setTimeout(() => { armed = null; e.target.textContent = "Clear all"; }, 3000);
    return;
  }
  clearTimeout(armed); armed = null; e.target.textContent = "Clear all";
  await clearJobs();
  await refreshJobs();
});

// ---------- init ----------
async function init() {
  $("#ver").textContent = `v${chrome.runtime.getManifest?.().version ?? ""}`;
  checkForUpdate(chrome.runtime.getManifest().version, { storage: chrome.storage.local }).then((version) => {
    if (!version) return;
    const notice = $("#update-notice");
    notice.replaceChildren(`Version ${version} is available. `, h("a", { href: UPDATE_PAGE_URL, target: "_blank", rel: "noopener" }, "Download and update"), ".");
    notice.classList.remove("hidden");
  });
  const [settings, resume] = await Promise.all([getSettings(), getResume()]);
  const missing = [!settings.jev.apiKey && "a Jev API key", !resume.text && "your master resume"].filter(Boolean);
  if (missing.length) {
    const b = $("#setup");
    b.classList.remove("hidden");
    b.append(`Add ${missing.join(" and ")} in `, h("a", { href: "#", onclick: (e) => { e.preventDefault(); chrome.runtime.openOptionsPage(); } }, "options"), ".");
  }
  await refreshJobs();

  const page = $("#page");
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: extractJobFromPage });
    pageJob = result;
    const srcText = { selection: "selected text", site: "job description", jsonld: "job description (structured data)", page: "whole page text (select the JD for better results)" }[result.source];
    page.replaceChildren(h("div", { class: "t" }, result.title || "Untitled page"),
      h("div", { class: "muted small" }, [result.company, result.location].filter(Boolean).join(" · ")),
      h("div", { class: "muted small" }, `Reading: ${srcText} · ${result.description.length.toLocaleString()} chars`));
    const prior = jobs.find((j) => j.id === hashId(result.url));
    if (prior) { renderResult(prior); $("#score-btn").textContent = "Re-score"; }
  } catch {
    page.replaceChildren(h("div", { class: "muted" }, "Can't read this tab (browser pages and the Web Store are off limits). Use “Paste text instead”."));
    $("#score-btn").disabled = true;
  }
}
init();
