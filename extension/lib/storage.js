import { mergeSettings } from "./defaults.js";
import { mergeRankings } from "./backup.js";

const area = () => chrome.storage.local;

export async function getSettings() {
  const { settings } = await area().get("settings");
  return mergeSettings(settings);
}
export const saveSettings = (settings) => area().set({ settings });

export async function getResume() {
  const { resume } = await area().get("resume");
  return resume || { text: "", name: "", updatedAt: null };
}
export const saveResume = (text, name) => area().set({ resume: { text, name, updatedAt: new Date().toISOString() } });

export async function getJobs() {
  const { jobs } = await area().get("jobs");
  return Array.isArray(jobs) ? jobs : [];
}

// Jobs are read-modify-write, so serialise writers.
let chain = Promise.resolve();
function mutate(fn) {
  const next = chain.then(async () => {
    const jobs = await getJobs();
    await area().set({ jobs: fn(jobs) });
  });
  chain = next.catch(() => {});
  return next;
}
export const upsertJob = (job) => mutate((jobs) => [job, ...jobs.filter((j) => j.id !== job.id)].slice(0, 500));
export const mapJobs = (fn) => mutate((jobs) => jobs.map(fn));
export const removeJob = (id) => mutate((jobs) => jobs.filter((j) => j.id !== id));
export const clearJobs = () => mutate(() => []);
export async function importJobs(imported) {
  let added = 0;
  await mutate((jobs) => {
    const merged = mergeRankings(jobs, imported);
    added = merged.added;
    return merged.jobs;
  });
  return added;
}
