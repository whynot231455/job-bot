// Injected into the active tab with chrome.scripting.executeScript({ func }). Must stay self-contained:
// it is serialised and run in the page, so it cannot reference anything outside this function.
export function extractJobFromPage() {
  const clean = (s) =>
    String(s || "").replace(/ /g, " ").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  const txt = (el) => (el ? clean(el.innerText || el.textContent) : "");
  const first = (sels, min = 1) => {
    for (const s of sels) {
      try {
        const t = txt(document.querySelector(s));
        if (t.length >= min) return t;
      } catch (_) { /* bad selector */ }
    }
    return "";
  };
  const htmlToText = (html) => {
    let s = String(html || "");
    for (let i = 0; i < 2; i++) {
      s = s.replace(/<\s*br\s*\/?>/gi, "\n").replace(/<\/(p|div|ul|ol|h\d)>/gi, "\n").replace(/<li[^>]*>/gi, "- ");
      s = new DOMParser().parseFromString(s, "text/html").documentElement.textContent || "";
      if (!/<\w+[^>]*>/.test(s)) break;
    }
    return clean(s);
  };
  const jsonLd = () => {
    for (const el of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        const data = JSON.parse(el.textContent);
        const items = Array.isArray(data) ? data : data["@graph"] || [data];
        const jp = items.find((x) => x && [].concat(x["@type"]).includes("JobPosting"));
        if (jp) {
          const loc = [].concat(jp.jobLocation || [])[0] || {};
          const a = loc.address || {};
          return {
            title: jp.title || "",
            company: (jp.hiringOrganization && jp.hiringOrganization.name) || "",
            location: [a.addressLocality, a.addressRegion, a.addressCountry && (a.addressCountry.name || a.addressCountry)]
              .filter(Boolean).join(", ") + (jp.jobLocationType === "TELECOMMUTE" ? " (remote)" : ""),
            description: htmlToText(jp.description),
          };
        }
      } catch (_) { /* not JSON */ }
    }
    return null;
  };

  const SITES = [
    { host: /linkedin\.com/, desc: [".jobs-description__content", ".jobs-box__html-content", ".show-more-less-html__markup", "#job-details", '[class*="jobs-description"]', '[class*="job-details-about-the-job"]', '[class*="jobs-search__job-details"]'],
      title: [".job-details-jobs-unified-top-card__job-title", ".jobs-unified-top-card__job-title", '[class*="job-details-jobs-unified-top-card__job-title"]', "h1"],
      company: [".job-details-jobs-unified-top-card__company-name", ".jobs-unified-top-card__company-name", '[class*="unified-top-card__company-name"]'],
      location: [".job-details-jobs-unified-top-card__primary-description-container", ".jobs-unified-top-card__bullet"] },
    { host: /indeed\./, desc: ["#jobDescriptionText"],
      title: ['[data-testid="jobsearch-JobInfoHeader-title"]', ".jobsearch-JobInfoHeader-title", "h1"],
      company: ['[data-testid="inlineHeader-companyName"]', '[data-company-name="true"]'],
      location: ['[data-testid="inlineHeader-companyLocation"]', '[data-testid="job-location"]'] },
    { host: /glassdoor\./, desc: ['[class*="JobDetails_jobDescription"]', ".jobDescriptionContent"],
      title: ['[data-test="job-title"]', "h1"], company: ['[data-test="employer-name"]'], location: ['[data-test="location"]'] },
    { host: /naukri\.com/, desc: ['[class*="dang-inner-html"]', ".job-desc"], title: ["h1"],
      company: ['[class*="comp-name"]'], location: ['[class*="location"]'] },
    { host: /bayt\.com/, desc: ["#job_desc", ".t-break"], title: ["h1"], company: [], location: [] },
  ];

  const ld = jsonLd();
  const site = SITES.find((s) => s.host.test(location.hostname));
  const selection = clean(String(window.getSelection() || ""));

  let description = "";
  let source = "";
  if (selection.length >= 200) { description = selection; source = "selection"; }
  else if (site && (description = first(site.desc, 150))) source = "site";
  else if (ld && ld.description.length >= 150) { description = ld.description; source = "jsonld"; }
  else {
    description = txt(document.querySelector("main, [role=main], article") || document.body);
    source = "page";
  }

  // Tab titles look like "Role | Company | LinkedIn": use the first two parts when nothing better is found.
  const tabParts = document.title.split(/\s+[|–—-]\s+/).map((x) => x.trim()).filter(Boolean);
  const siteWord = /^(linkedin|indeed|glassdoor|naukri|bayt)/i;
  const title = (site && first(site.title)) || (ld && ld.title) || txt(document.querySelector("h1")) || tabParts[0] || document.title;
  const company = (site && first(site.company)) || (ld && ld.company) ||
    (tabParts.length > 2 && !siteWord.test(tabParts[1]) ? tabParts[1] : "") ||
    (document.querySelector('meta[property="og:site_name"]') || {}).content || "";
  const loc = (site && first(site.location)) || (ld && ld.location) || "";

  return {
    title: clean(title).slice(0, 200),
    company: clean(company).slice(0, 120),
    location: clean(loc).slice(0, 200),
    description: description.slice(0, 12000),
    source,
    url: location.href.split("#")[0],
  };
}
