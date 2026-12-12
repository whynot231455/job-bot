// Update checks only read the public manifest; no resume, job or API key is sent.
export const UPDATE_MANIFEST_URL = "https://raw.githubusercontent.com/whynot231455/job-bot/main/extension/manifest.json";
export const UPDATE_PAGE_URL = "https://github.com/whynot231455/job-bot/tree/main/extension#updates";
export const UPDATE_INTERVAL_MS = 6 * 60 * 60 * 1000;

export function compareVersions(a, b) {
  const parse = (v) => {
    if (typeof v !== "string" || !/^\d+(\.\d+){0,3}$/.test(v)) return null;
    const parts = v.split(".").map(Number);
    return parts.every((n) => Number.isSafeInteger(n) && n <= 65535) ? parts : null;
  };
  const left = parse(a), right = parse(b);
  if (!left || !right) return null;
  for (let i = 0; i < Math.max(left.length, right.length); i++) {
    const diff = (left[i] || 0) - (right[i] || 0);
    if (diff) return Math.sign(diff);
  }
  return 0;
}

export async function checkForUpdate(currentVersion, { storage, fetchImpl = fetch, now = Date.now() }) {
  try {
    const { updateCheck } = await storage.get("updateCheck");
    let latest = updateCheck?.version;
    if (!updateCheck || !Number.isFinite(updateCheck.checkedAt) || now - updateCheck.checkedAt >= UPDATE_INTERVAL_MS || now < updateCheck.checkedAt || compareVersions(latest, currentVersion) === null) {
      const response = await fetchImpl(UPDATE_MANIFEST_URL, { cache: "no-store", signal: AbortSignal.timeout(5000) });
      if (!response.ok) return null;
      latest = (await response.json()).version;
      if (compareVersions(latest, currentVersion) === null) return null;
      await storage.set({ updateCheck: { version: latest, checkedAt: now } });
    }
    return compareVersions(latest, currentVersion) > 0 ? latest : null;
  } catch {
    return null;
  }
}
