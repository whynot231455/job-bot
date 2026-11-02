// Minimal client for TypeSafe's Jev: POST {baseUrl}/v1/systemone (docs.typesafe.ai/api/system-one).
// Jev returns typed answers (choice / score / noul) with probabilities, never free text.

export class JevError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "JevError";
    this.status = status;
  }
}

const RETRYABLE = new Set([429, 500, 502, 503, 504, 529]);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

/** Accepts "https://api.typesafe.ai", ".../v1" or ".../v1/systemone" and returns the bare origin + path prefix. */
export function normalizeBase(baseUrl) {
  return String(baseUrl || "").trim().replace(/[?#].*$/, "").replace(/\/+$/, "").replace(/\/v1(\/(systemone|models))?$/i, "");
}

// Jev models answer System One requests only; they have no chat interface.
const NATIVE_JEV = /^(~?typesafe\/)?jev-(latest|\d)/i;

/** "typesafe" = POST /v1/systemone, "chat" = chat completions. A native Jev model id always means "typesafe". */
export function resolveProvider(jev) {
  if (NATIVE_JEV.test(String(jev?.model || "").trim())) return "typesafe";
  if (jev?.provider === "typesafe" || jev?.provider === "chat") return jev.provider;
  try { return new URL(jev.baseUrl).hostname.endsWith("typesafe.ai") ? "typesafe" : "chat"; } catch { return "typesafe"; }
}

/** OpenRouter model slug for lookups: bare "jev-1.14" -> "typesafe/jev-1.14", "jev-latest" -> "~typesafe/jev-latest". */
export function openRouterSlug(model) {
  const m = String(model || "").trim();
  if (/^~?[\w.-]+\/./.test(m)) return m;
  if (/^jev-latest$/i.test(m)) return "~typesafe/jev-latest";
  return /^jev-/i.test(m) ? `typesafe/${m}` : m;
}

export const endpoint = (baseUrl) => `${normalizeBase(baseUrl)}/v1/systemone`;
export const modelsEndpoint = (baseUrl) => `${normalizeBase(baseUrl)}/v1/models`;

export async function systemOne(
  { baseUrl, apiKey, model, state, questions },
  { fetchImpl = globalThis.fetch, sleep = wait, timeoutMs = 60000, retries = 3 } = {},
) {
  if (!apiKey) throw new JevError("No Jev API key set. Add one in the extension options.", 401);
  const body = JSON.stringify({ state, model: model || "jev-latest", questions });
  let lastStatus = 0;
  for (let attempt = 0; attempt <= retries; attempt++) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), timeoutMs);
    let res;
    try {
      res = await fetchImpl(endpoint(baseUrl), {
        method: "POST",
        headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" },
        body,
        signal: ctl.signal,
      });
    } catch (e) {
      clearTimeout(timer);
      if (attempt < retries) { await sleep(1000 * 2 ** attempt); continue; }
      throw new JevError(
        e.name === "AbortError"
          ? "Jev request timed out."
          : `Could not reach Jev at ${endpoint(baseUrl)} (${e.message}). Check the base URL and that you granted access to it in options.`,
      );
    }
    clearTimeout(timer);
    if (res.ok) return res.json();
    lastStatus = res.status;
    if (RETRYABLE.has(res.status) && attempt < retries) {
      const ra = Number(res.headers?.get?.("retry-after"));
      await sleep(ra > 0 ? Math.min(ra, 30) * 1000 : 1000 * 2 ** attempt);
      continue;
    }
    const text = (await res.text().catch(() => "")).slice(0, 400);
    if (res.status === 401) throw new JevError("Jev rejected the API key (401). Check it in options.", 401);
    if (res.status === 400 && /max_tokens_exceeded/.test(text)) {
      throw new JevError("Resume plus posting is too long for Jev's context window. Trim the resume or select less text.", 400);
    }
    if (res.status === 429) throw new JevError("Jev rate limit hit (429). Wait a moment and retry.", 429);
    throw new JevError(`Jev returned HTTP ${res.status} from ${endpoint(baseUrl)}${text ? `: ${text}` : ""}`, res.status);
  }
  throw new JevError(`Jev request failed after retries (HTTP ${lastStatus}).`, lastStatus);
}
