import { mergeSettings } from "./defaults.js";
import { chatSystemOne } from "./chatAdapter.js";
import { resolveProvider, systemOne } from "./jev.js";
import { buildQuestions, detectSkills } from "./questions.js";
import { redactResume, yearsExperience } from "./resume.js";
import { computeScore } from "./scoring.js";

const MAX_RESUME = 40000;
const MAX_JD = 12000;

export function hashId(s) {
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0;
  return (h >>> 0).toString(36);
}

/** Native Jev for api.typesafe.ai, chat-completions adapter for OpenRouter and other providers. */
export const callModel = (args) => (resolveProvider(args) === "chat" ? chatSystemOne(args) : systemOne(args));

/** Scores one posting against the resume with a single model call. */
export async function evaluateJob({ job, resumeText, settings }, { call = callModel, now = new Date() } = {}) {
  const cfg = mergeSettings(settings);
  const description = String(job.description || "").slice(0, MAX_JD);
  if (description.trim().length < 80) throw new Error("The job description looks empty. Select the text or paste it in.");
  if (!String(resumeText || "").trim()) throw new Error("No resume loaded. Add your master resume in the extension options.");

  const skills = detectSkills(`${job.title || ""}\n${description}`);
  const questions = buildQuestions({ settings: cfg, skills });
  const state = {
    candidate_resume: redactResume(resumeText).slice(0, MAX_RESUME),
    job_posting: [job.title && `Title: ${job.title}`, job.company && `Company: ${job.company}`, job.location && `Location: ${job.location}`]
      .filter(Boolean).concat("", description).join("\n"),
  };
  const res = await call({ ...cfg.jev, state, questions });
  const candYears = cfg.profile.yearsOverride == null ? yearsExperience(resumeText, now) : Number(cfg.profile.yearsOverride);
  const result = computeScore({ answers: res.answers, skills, candYears, settings: cfg });
  return {
    id: hashId(job.url || `${job.title}|${job.company}|${description.slice(0, 200)}`),
    url: job.url || "",
    title: job.title || "Untitled role",
    company: job.company || "",
    location: job.location || "",
    candYears,
    model: res.model || cfg.jev.model,
    usage: res.usage || null,
    scoredAt: now.toISOString(),
    questionProfile: { allowedCountries: cfg.profile.allowedCountries, languages: cfg.profile.languages },
    questionRoles: Object.keys(cfg.scoring.roleRatings).sort(),
    answers: res.answers, // raw Jev answers, so weights/thresholds can change without another API call
    ...result,
  };
}

/**
 * Recomputes a saved job's score from its stored Jev answers under new settings (no API call).
 * Returns null when it can't: job predates stored answers, or settings now ask something Jev wasn't
 * asked (e.g. a newly added country), in which case the job needs a fresh score.
 */
export function rescoreJob(job, settings) {
  if (!job.answers) return null;
  const cfg = mergeSettings(settings);
  const roleKeys = Object.keys(cfg.scoring.roleRatings).sort();
  if (roleKeys.length && JSON.stringify(roleKeys) !== JSON.stringify(job.questionRoles)) return null;
  for (const key of ["allowedCountries", "languages"]) {
    if (cfg.profile[key].length && JSON.stringify(cfg.profile[key]) !== JSON.stringify(job.questionProfile?.[key])) return null;
  }
  try {
    const result = computeScore({
      answers: job.answers,
      skills: job.skills.map(({ term, tier }) => ({ term, tier })),
      candYears: cfg.profile.yearsOverride == null ? job.candYears : Number(cfg.profile.yearsOverride),
      settings: cfg,
    });
    return { ...job, ...result };
  } catch {
    return null;
  }
}
