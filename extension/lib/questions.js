// The typed questions sent to Jev. State has two labelled parts, `candidate_resume` and `job_posting`;
// Jev only answers (probabilities), code does all arithmetic (see scoring.js).
import { CAREER_ROLES, COUNTRY_NAMES, ROLE_FAMILIES } from "./defaults.js";
import { LEXICON } from "./lexicon.js";

export const MAX_SKILLS = 14;
export const SCORE_MAX = 4; // requirements / responsibilities use 5 levels: 0..4

const NICE_HEADING = /^[\s\-*#>•]*(nice[- ]to[- ]have|preferred|bonus|good to have|desirable|advantageous|a plus|plus points?|pluses)\b/i;

const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Recognised skill terms in the posting, tagged must/nice by position relative to a "nice to have" heading. */
export function detectSkills(text) {
  const t = String(text || "");
  const lower = t.toLowerCase();
  let niceStart = Infinity;
  let off = 0;
  for (const line of t.split("\n")) {
    if (line.length <= 70 && NICE_HEADING.test(line)) { niceStart = off; break; }
    off += line.length + 1;
  }
  const found = [];
  for (const term of LEXICON) {
    const re = new RegExp(`(?<![a-z0-9+#.])${escapeRe(term)}(?![a-z0-9+#])`, "g");
    const idx = [...lower.matchAll(re)].map((m) => m.index);
    if (!idx.length) continue;
    found.push({ term, count: idx.length, tier: idx.some((i) => i < niceStart) ? "must" : "nice" });
  }
  // multi-word terms win over their parts (e.g. "machine learning" vs "learning" never listed, but "next.js"/"node.js")
  found.sort((a, b) => (a.tier === b.tier ? b.count - a.count : a.tier === "must" ? -1 : 1));
  return found.slice(0, MAX_SKILLS).map(({ term, tier }) => ({ term, tier }));
}

const nameOf = (cc) => COUNTRY_NAMES[cc] || cc;
const joinNames = (codes) => codes.map(nameOf).join(" or ");

export function buildQuestions({ settings, skills }) {
  const { allowedCountries, languages } = settings.profile;
  const q = {
    requirements: {
      type: "score",
      instructions:
        "How well does `candidate_resume` demonstrate the required skills and qualifications in `job_posting`? Judge only from concrete experience (roles, projects, certifications) shown in the resume.",
      criteria: [
        "None of the requirements are shown",
        "Only a few minor requirements are shown",
        "About half of the requirements are shown",
        "Most requirements are shown",
        "Essentially all requirements are shown",
      ],
    },
    responsibilities: {
      type: "score",
      instructions:
        "How closely does work the candidate has already done in `candidate_resume` match the day-to-day responsibilities described in `job_posting`?",
      criteria: [
        "Unrelated work",
        "Loosely related work",
        "Partly the same kind of work",
        "Largely the same kind of work",
        "Directly the same work",
      ],
    },
    role_family: {
      type: "choice",
      instructions: "What kind of role is `job_posting`?",
      criteria: Object.fromEntries(Object.entries(ROLE_FAMILIES).map(([k, v]) => [k, v.desc])),
    },
    seniority: {
      type: "choice",
      instructions: "What seniority level does `job_posting` ask for?",
      criteria: {
        entry: "Internship, graduate, fresher or entry-level",
        junior: "Junior or associate level, roughly 0-2 years",
        mid: "Mid level, roughly 3-5 years",
        senior: "Senior level, roughly 5+ years or owning a function",
        lead: "Lead, principal, staff, manager or head-of level",
        unspecified: "Seniority is not indicated",
      },
    },
    years_required: {
      type: "choice",
      instructions: "What is the minimum years of professional experience `job_posting` asks for?",
      criteria: {
        not_stated: "No minimum is stated",
        "0_1": "Up to 1 year",
        "2_3": "2 to 3 years",
        "4_5": "4 to 5 years",
        "6_plus": "6 or more years",
      },
    },
  };
  if (languages.length) q.language_gate = {
    type: "noul",
    instructions: `\`job_posting\` makes fluency in a human language other than ${languages.join(", ")} a requirement.`,
  };
  if (allowedCountries.length) {
    q.remote_open = { type: "noul", instructions: `The job in \`job_posting\` can be done remotely by someone living in ${joinNames(allowedCountries)}.` };
    q.location_unknown = { type: "noul", instructions: "`job_posting` does not say where the job is based or whether it is remote." };
  }
  for (const cc of allowedCountries) {
    q[`loc_${cc}`] = {
      type: "noul",
      instructions: `The job in \`job_posting\` is based in ${nameOf(cc)}.`,
    };
  }
  for (const key of Object.keys(settings.scoring.roleRatings)) {
    if (CAREER_ROLES[key]) q[`career_${key}`] = {
      type: "noul",
      instructions: `The primary work in \`job_posting\` belongs to the role family ${CAREER_ROLES[key]}.`,
    };
  }
  skills.forEach((s, i) => {
    q[`skill_${i}`] = {
      type: "noul",
      instructions: `\`candidate_resume\` shows hands-on experience with ${s.term}.`,
      criteria: {
        true: `The resume shows the candidate has used or built with ${s.term} in a role, project, certification or skills list`,
        false: `${s.term} is not mentioned, or only a loosely related technology appears`,
      },
    };
  });
  return q;
}
