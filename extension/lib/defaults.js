// General-purpose defaults; users can customize them in options.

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

// Each field groups roles for the preferences UI. Keys remain stable in saved settings.
export const CAREER_FIELDS = {
  technology: { label: "Technology & data", roles: { software: "Software engineering", ai: "AI & machine learning", data: "Data & analytics", cybersecurity: "Cybersecurity", it: "IT & cloud operations" } },
  business: { label: "Business & management", roles: { strategy: "Business strategy & consulting", operations: "Business operations", project: "Project & program management", product: "Product management", administration: "Administration" } },
  finance: { label: "Finance & accounting", roles: { accounting: "Accounting & audit", financial_analysis: "Financial analysis", banking: "Banking & investments", finance_ops: "Financial operations" } },
  logistics: { label: "Logistics & supply chain", roles: { supply_chain: "Supply chain planning", logistics_ops: "Logistics & transportation", procurement: "Procurement & purchasing", warehouse: "Warehouse & inventory" } },
  creative: { label: "Creative, design & animation", roles: { animation: "Animation & motion graphics", illustration: "Illustration & visual art", graphic_design: "Graphic & brand design", ux_design: "UX & product design", video: "Video & media production" } },
  marketing: { label: "Marketing & communications", roles: { digital_marketing: "Digital marketing", content: "Content & copywriting", communications: "Communications & PR", market_research: "Market research" } },
  sales: { label: "Sales & customer service", roles: { sales_role: "Sales & business development", account_management: "Account management", customer_success: "Customer success", support: "Customer support" } },
  people: { label: "Human resources & recruiting", roles: { recruiting: "Recruiting & talent acquisition", hr: "Human resources", learning: "Learning & development", people_ops: "People operations" } },
  engineering: { label: "Engineering & manufacturing", roles: { mechanical: "Mechanical engineering", electrical: "Electrical engineering", civil: "Civil engineering", manufacturing: "Manufacturing & quality" } },
  healthcare: { label: "Healthcare & life sciences", roles: { clinical: "Clinical care", healthcare_admin: "Healthcare administration", research: "Life sciences & research", public_health: "Public health" } },
  education: { label: "Education & training", roles: { teaching: "Teaching & instruction", curriculum: "Curriculum & instructional design", education_admin: "Education administration", training: "Professional training" } },
  hospitality: { label: "Hospitality & tourism", roles: { hospitality_ops: "Hotel & hospitality operations", food_service: "Food service", travel: "Travel & tourism", events: "Events management" } },
  legal: { label: "Legal & compliance", roles: { legal_role: "Legal services", compliance: "Compliance & risk", contracts: "Contracts & legal operations" } },
};
export const CAREER_ROLES = Object.fromEntries(Object.values(CAREER_FIELDS).flatMap((field) => Object.entries(field.roles)));

// Presets. `protocol` is how requests are made: "typesafe" = native System One (POST {base}/v1/systemone,
// served by api.typesafe.ai and also proxied by OpenRouter); "chat" = ordinary chat-completions models.
export const PROVIDERS = {
  openrouter: { label: "OpenRouter (native Jev)", protocol: "typesafe", baseUrl: "https://openrouter.ai/api", model: "typesafe/jev-1.14", keyUrl: "https://openrouter.ai/keys" },
  typesafe: { label: "TypeSafe direct (native Jev)", protocol: "typesafe", baseUrl: "https://api.typesafe.ai", model: "jev-latest", keyUrl: "https://console.typesafe.ai/keys" },
  chat: { label: "Chat model (OpenRouter / OpenAI-compatible)", protocol: "chat", baseUrl: "https://openrouter.ai/api/v1", model: "anthropic/claude-haiku-5.5", keyUrl: "https://openrouter.ai/keys" },
};

export const DEFAULT_SETTINGS = {
  jev: { baseUrl: PROVIDERS.openrouter.baseUrl, apiKey: "", model: PROVIDERS.openrouter.model },
  profile: {
    allowedCountries: [],                    // empty = no location preference
    languages: [],                           // empty = no language preference
    yearsOverride: null,                      // null = computed from dated roles in the resume
  },
  scoring: {
    // Points out of 100 (normalised if they don't sum to 100).
    weights: { skills: 25, requirements: 20, responsibilities: 15, experience: 15, role: 15, logistics: 10 },
    roleWeights: { ai_engineer: 1, ui_ux: 1, product_engineer: 1, data_analyst: 1, other: 1 },
    roleRatings: {},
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
      roleRatings: { ...(s.scoring || {}).roleRatings },
    },
  };
}
