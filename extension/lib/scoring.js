// Turns Jev's answers into a 0-100 job-fit score. Same shape as jobbot/scoring.py: the model answers,
// plain code does the arithmetic, hard gates cap the score.
import { CAREER_ROLES, ROLE_FAMILIES } from "./defaults.js";
import { SCORE_MAX } from "./questions.js";

const LABELS = {
  skills: "Tech skills",
  requirements: "Required qualifications",
  responsibilities: "Past work vs duties",
  experience: "Experience level",
  role: "Role family",
  logistics: "Location & logistics",
};
const SENIORITY_YEARS = { entry: 0, junior: 1, mid: 3, senior: 5, lead: 7 };
const MIN_YEARS = { not_stated: null, "0_1": 1, "2_3": 2, "4_5": 4, "6_plus": 6 };
const clamp01 = (x) => Math.max(0, Math.min(1, x));
const pct = (p) => `${Math.round(p * 100)}%`;

function need(answers, id, type) {
  const a = answers?.[id];
  if (!a || (type && a.type && a.type !== type)) throw new Error(`Jev response is missing the "${id}" answer.`);
  return a;
}
const noul = (answers, id) => clamp01(Number(need(answers, id).noul));
function probs(answers, id) {
  const a = need(answers, id);
  return a.probabilities || { [a.choice]: 1 };
}
const topOf = (p) => Object.entries(p).sort((a, b) => b[1] - a[1])[0];

export function bandOf(score, s) {
  return score >= s.strong ? "strong" : score >= s.stretch ? "stretch" : "skip";
}

export function computeScore({ answers, skills, candYears, settings }) {
  const sc = settings.scoring;
  const gates = [];
  const confs = [];

  // Tech skills: one yes/no per recognised term; must-haves count double nice-to-haves.
  const skillRows = skills.map((s, i) => {
    const p = noul(answers, `skill_${i}`);
    return { term: s.term, tier: s.tier, p, verdict: p >= 0.7 ? "yes" : p >= 0.35 ? "partial" : "no" };
  });
  let sw = 0, sp = 0;
  for (const r of skillRows) { const w = r.tier === "must" ? 1 : 0.5; sw += w; sp += w * r.p; }
  const skillsFrac = sw ? sp / sw : 0.5;

  // Graded questions (0..4), normalised.
  const req = need(answers, "requirements", "score");
  const resp = need(answers, "responsibilities", "score");
  const reqFrac = clamp01(Number(req.score) / SCORE_MAX);
  const respFrac = clamp01(Number(resp.score) / SCORE_MAX);
  for (const a of [req, resp]) if (typeof a.confidence === "number") confs.push(a.confidence);

  // Role family: expected role weight under Jev's probabilities.
  const rp = probs(answers, "role_family");
  let roleFrac = clamp01(Object.entries(rp).reduce((t, [k, p]) => t + p * (sc.roleWeights[k] ?? sc.roleWeights.other ?? 1), 0));
  const [roleTop, roleTopP] = topOf(rp);
  let roleNote = `${ROLE_FAMILIES[roleTop]?.label ?? roleTop} (${pct(roleTopP)})`;
  const ratedRoles = Object.entries(sc.roleRatings).filter(([key]) => CAREER_ROLES[key]);
  if (ratedRoles.length) {
    const matches = ratedRoles.map(([key, rating]) => ({ key, rating: clamp01(Number(rating)), p: noul(answers, `career_${key}`) }));
    const best = matches.reduce((a, b) => b.p > a.p ? b : a);
    roleFrac = best.p * best.rating + (1 - best.p);
    roleNote = `${CAREER_ROLES[best.key]}: ${pct(best.p)} match; experience rating ${pct(best.rating)}`;
  }
  if (typeof answers.role_family.confidence === "number") confs.push(answers.role_family.confidence);

  // Compare stated experience, or an approximate seniority expectation, with the candidate.
  const sp2 = probs(answers, "seniority");
  const yp = probs(answers, "years_required");
  const [yTop] = topOf(yp);
  const minYears = MIN_YEARS[yTop] ?? null;
  let expFrac;
  if (minYears === null) {
    expFrac = Object.entries(sp2).reduce((t, [k, p]) => {
      const expected = SENIORITY_YEARS[k];
      if (expected === undefined) return t + p * 0.7;
      const gap = expected - candYears;
      return t + p * (gap <= 0 ? 1 : gap <= 1 ? 0.8 : gap <= 2 ? 0.5 : gap <= 3 ? 0.25 : 0);
    }, 0);
  } else {
    const gap = minYears - candYears;
    expFrac = gap <= 0 ? 1 : gap <= 1 ? 0.8 : gap <= 2 ? 0.5 : gap <= 3 ? 0.25 : 0;
    if (gap > 3) gates.push(`Needs ${minYears}+ years, you have about ${candYears}`);
  }
  for (const id of ["seniority", "years_required"]) if (typeof answers[id].confidence === "number") confs.push(answers[id].confidence);

  // Logistics: allowed country, or remote-friendly, or unknown (neutral).
  const allowed = settings.profile.allowedCountries;
  const locP = Math.max(0, ...allowed.map((cc) => noul(answers, `loc_${cc}`)));
  const remoteP = allowed.length ? noul(answers, "remote_open") : 0;
  const unknownP = allowed.length ? noul(answers, "location_unknown") : 0;
  const logiFrac = allowed.length ? Math.max(locP, remoteP, 0.6 * unknownP) : 1;
  if (allowed.length && logiFrac < 0.25) gates.push(`Not based in ${allowed.join("/")} and not remote-friendly`);
  if (settings.profile.languages.length && noul(answers, "language_gate") >= 0.7) gates.push(`Requires a language you don't list (${pct(noul(answers, "language_gate"))})`);

  const fr = { skills: skillsFrac, requirements: reqFrac, responsibilities: respFrac, experience: expFrac, role: roleFrac, logistics: logiFrac };
  const wsum = Object.values(sc.weights).reduce((a, b) => a + b, 0) || 100;
  const notes = {
    skills: skillRows.length ? `${skillRows.filter((r) => r.verdict === "yes").length}/${skillRows.length} skills evidenced` : "no known skills detected",
    requirements: `${Number(req.score).toFixed(1)} / ${SCORE_MAX}`,
    responsibilities: `${Number(resp.score).toFixed(1)} / ${SCORE_MAX}`,
    experience: minYears === null ? `no stated minimum; you ~${candYears} yrs` : `needs ${minYears}+ yrs; you ~${candYears} yrs`,
    role: roleNote,
    logistics: !allowed.length ? "no location preference set" : locP >= remoteP ? `in-country ${pct(locP)}` : `remote-friendly ${pct(remoteP)}`,
  };
  const components = Object.keys(fr).map((key) => {
    const max = (sc.weights[key] / wsum) * 100;
    return { key, label: LABELS[key], fraction: clamp01(fr[key]), max: round1(max), points: round1(max * clamp01(fr[key])), note: notes[key] };
  });
  const raw = components.reduce((t, c) => t + c.points, 0);
  const score = Math.round(gates.length ? Math.min(raw, sc.gateCap) : raw);
  const confidence = confs.length ? round2(confs.reduce((a, b) => a + b, 0) / confs.length) : null;
  return {
    score, raw: Math.round(raw), band: bandOf(score, sc), gates, components, skills: skillRows,
    confidence, lowConfidence: confidence !== null && confidence < 0.5,
  };
}

const round1 = (x) => Math.round(x * 10) / 10;
const round2 = (x) => Math.round(x * 100) / 100;
