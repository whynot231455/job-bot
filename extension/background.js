// Scoring runs here (not in the popup) so closing the popup mid-request doesn't lose the result.
import { evaluateJob } from "./lib/evaluate.js";
import { getResume, getSettings, upsertJob } from "./lib/storage.js";

async function score(job) {
  const [settings, resume] = await Promise.all([getSettings(), getResume()]);
  const origin = (() => {
    try { const u = new URL(settings.jev.baseUrl); return `${u.protocol}//${u.hostname}/*`; } catch { return null; }
  })();
  if (!origin) throw new Error("The Jev base URL in options is not a valid URL.");
  if (!(await chrome.permissions.contains({ origins: [origin] }))) {
    throw new Error("The extension has no access to the Jev endpoint yet. Open options and press Save (or Test connection) to grant it.");
  }
  const record = await evaluateJob({ job, resumeText: resume.text, settings });
  await upsertJob(record);
  return record;
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type !== "score") return false;
  score(msg.job)
    .then((job) => sendResponse({ ok: true, job }))
    .catch((e) => sendResponse({ ok: false, error: e.message || String(e) }));
  return true; // async response
});

chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  if (reason !== "install") return;
  const [settings, resume] = await Promise.all([getSettings(), getResume()]);
  if (!settings.jev.apiKey || !resume.text) chrome.runtime.openOptionsPage();
});
