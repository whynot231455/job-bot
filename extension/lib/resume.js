// Resume helpers: redact contact details before anything leaves the browser, and
// estimate years of experience from dated roles ("Jan 2026 – Jun 2026", "May 2025 – Present").

export function redactResume(md) {
  return String(md || "")
    .replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, "[email]")
    .replace(/\+\d[\d\s().-]{7,}\d/g, "[phone]")
    .replace(/\b\d{10}\b/g, "[phone]");
}

const MONTHS = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
const RANGE = /\b([A-Za-z]{3})[a-z]*\.?\s+(\d{4})\s*[–—-]\s*(?:([A-Za-z]{3})[a-z]*\.?\s+(\d{4})|(Present|Current|Now|Ongoing))/gi;

/** Union of all month-precision ranges in the text, in years (1 decimal). Overlapping roles count once. */
export function yearsExperience(md, now = new Date()) {
  const nowIdx = now.getFullYear() * 12 + now.getMonth();
  const spans = [];
  for (const m of String(md || "").matchAll(RANGE)) {
    const sm = MONTHS[m[1].toLowerCase()];
    if (sm === undefined) continue;
    const start = Number(m[2]) * 12 + sm;
    let end;
    if (m[5]) end = nowIdx;
    else {
      const em = MONTHS[m[3].toLowerCase()];
      if (em === undefined) continue;
      end = Number(m[4]) * 12 + em;
    }
    end = Math.min(end, nowIdx);
    if (end >= start) spans.push([start, end]);
  }
  spans.sort((a, b) => a[0] - b[0]);
  let months = 0;
  let cur = null;
  for (const [s, e] of spans) {
    if (cur && s <= cur[1] + 1) cur[1] = Math.max(cur[1], e);
    else { if (cur) months += cur[1] - cur[0] + 1; cur = [s, e]; }
  }
  if (cur) months += cur[1] - cur[0] + 1;
  return Math.round((months / 12) * 10) / 10;
}
