// Defaults mirror job-bot's config.yaml (scoring.* and profile) so extension and CLI agree.

export const COUNTRY_NAMES = {
  AE: "the United Arab Emirates", IN: "India", SA: "Saudi Arabia", QA: "Qatar", KW: "Kuwait",
  BH: "Bahrain", OM: "Oman", US: "the United States", GB: "the United Kingdom", CA: "Canada",
  AU: "Australia", DE: "Germany", FR: "France", NL: "the Netherlands", IE: "Ireland",
  SG: "Singapore", PK: "Pakistan", EG: "Egypt", NZ: "New Zealand", CH: "Switzerland",
};

export const ROLE_FAMILIES = {
  ai_engineer: { label: "AI / ML engineering", desc: "AI, ML, LLM, GenAI, RAG or AI-agent engineering" },
  ui_ux: { label: "UI/UX & product design", desc: "UI/UX, product, visual or brand design" },
  product_engineer: { label: "Product / full-stack engineering", desc: "Front-end, full-stack or product software engineering" },
  data_analyst: { label: "Data & analytics", desc: "Data analysis, BI, analytics or data engineering" },
  other: { label: "Other", desc: "Anything else" },
};

// Presets. `protocol` is how requests are made: "typesafe" = native System One (POST {base}/v1/systemone,
// served by api.typesafe.ai and also proxied by OpenRouter); "chat" = ordinary chat-completions models.
export const PROVIDERS = {
  openrouter: { label: "OpenRouter (native Jev)", protocol: "typesafe", baseUrl: "https://openrouter.ai/api", model: "typesafe/jev-1.14", keyUrl: "https://openrouter.ai/keys" },
  typesafe: { label: "TypeSafe direct (native Jev)", protocol: "typesafe", baseUrl: "https://api.typesafe.ai", model: "jev-latest", keyUrl: "https://console.typesafe.ai/keys" },
  chat: { label: "Chat model (OpenRouter / OpenAI-compatible)", protocol: "chat", baseUrl: "https://openrouter.ai/api/v1", model: "anthropic/claude-haiku-5.5", keyUrl: "https://openrouter.ai/keys" },
};

export const DEFAULT_SETTINGS = {
  jev: { baseUrl: "https://api.typesafe.ai", apiKey: "", model: "jev-latest" },
  profile: {
    allowedCountries: ["AE", "IN"],          // where you can work without sponsorship
    languages: ["English", "Malayalam", "Hindi"],
    yearsOverride: null,                      // null = computed from dated roles in the resume
  },
  scoring: {
    // Points out of 100 (normalised if they don't sum to 100).
    weights: { skills: 25, requirements: 20, responsibilities: 15, experience: 15, role: 15, logistics: 10 },
    roleWeights: { ai_engineer: 1, ui_ux: 1, product_engineer: 0.7, data_analyst: 0.6, other: 0.2 },
    strong: 70,
    stretch: 50,
    gateCap: 40,                              // a hard gate caps the score here
  },
};

export function mergeSettings(saved) {
  const s = saved || {};
  return {
    jev: { ...DEFAULT_SETTINGS.jev, ...s.jev },
    profile: { ...DEFAULT_SETTINGS.profile, ...s.profile },
    scoring: {
      ...DEFAULT_SETTINGS.scoring, ...s.scoring,
      weights: { ...DEFAULT_SETTINGS.scoring.weights, ...(s.scoring || {}).weights },
      roleWeights: { ...DEFAULT_SETTINGS.scoring.roleWeights, ...(s.scoring || {}).roleWeights },
    },
  };
}
