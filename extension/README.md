# Job Fit Ranker (Jev) — Chrome extension

Open a job posting, click the extension, get a **score out of 100** for how well it fits the experience in your master resume. Every job you score goes into a ranked list.

It uses [Jev](https://typesafe.ai/blog/introducing-system-one-models-and-jev) from TypeSafe, either natively (`POST https://api.typesafe.ai/v1/systemone`) or through OpenRouter's chat API.

## Install

1. `chrome://extensions` → turn on **Developer mode** → **Load unpacked** → choose this `extension` folder.
2. The options page opens with **OpenRouter** selected. Get an [API key](https://openrouter.ai/keys), paste it, load your own resume as Markdown or plain text, and press **Save** (allow access to the provider's host), then **Test connection**. Optionally set your countries, languages and scoring preferences.
   - **OpenRouter (native Jev), recommended**: Base URL `https://openrouter.ai/api`, model `typesafe/jev-1.14` (pinned) or `~typesafe/jev-latest`, key from [openrouter.ai/keys](https://openrouter.ai/keys). OpenRouter serves Jev's native System One endpoint (`POST /api/v1/systemone`), so you get typed, calibrated answers with your OpenRouter credits. Jev models are hidden from OpenRouter's normal model list (their output type is "decisions"); the connection test looks the model up directly.
   - **TypeSafe direct (native Jev)**: Base URL `https://api.typesafe.ai`, model `jev-latest`, key from [console.typesafe.ai/keys](https://console.typesafe.ai/keys) (early access).
   - **Chat model (fallback)**: any ordinary chat model on OpenRouter or an OpenAI-compatible endpoint. The model is asked to write its probabilities as JSON (`lib/chatAdapter.js`), which are converted to the same typed answers. These are the model's own estimates, not Jev's. **Do not use `typesafe/jev-router` here**: it is a router that forwards your request to other vendors' models (for example OpenAI's), not Jev itself.
3. Open a job page (LinkedIn, Indeed, Glassdoor, Naukri, Bayt or any page with the JD), click the icon → **Score this job**.

Tips: if the page text is noisy, select the job description first; selected text wins. "Paste text instead" works on any page, including ones Chrome won't let extensions read.

## Updates

Starting in version 0.6.0, opening the popup checks the public GitHub manifest at most once every six hours and displays a notice when a newer version is available. Starting in 0.7.1, the options page shows the same notice and shares the check's cache. The check sends no resume, job description or API key to GitHub. If GitHub is unavailable, scoring continues normally.

To update an unpacked installation, download the latest repository from GitHub, replace the contents of the extension folder you originally loaded with the newer `extension` folder contents, then open `chrome://extensions` and click the reload icon for Job Fit Ranker. Keep the existing installation rather than removing it to retain its stored data. Versions before 0.6.0 cannot show this notice and must be updated manually once. Chrome Web Store installations use Chrome's automatic updates.

Rankings, settings, and the resume are stored in the browser and remain available when the same extension installation is updated or reloaded. Removing the extension or installing it separately may lose access to that data. In the Ranking tab, **Back up rankings** downloads a JSON file; **Restore backup** merges its rankings into the current installation without overwriting existing jobs (up to 500 total). The backup includes job details and model answers, but not your resume, settings, or API key. The CSV export is for viewing and cannot be restored. Backups are useful before reinstalling or moving browsers; they are not automatic.

## How the score works

Jev doesn't write text; it answers typed questions with probabilities. So the extension sends one request containing:

- `state.candidate_resume`: your resume with emails and phone numbers removed
- `state.job_posting`: title, company, location, description
- fixed questions (score / choice / yes-no) plus one yes/no per tech skill found in the posting ("the resume shows hands-on experience with *langchain*")

Plain code (`lib/scoring.js`) turns the answers into points, so you can see exactly why a job got its number:

| Factor | Default pts | From |
|---|---|---|
| Tech skills | 25 | per-skill yes/no probabilities; must-haves count double nice-to-haves |
| Required qualifications | 20 | Jev score 0–4 |
| Past work vs duties | 15 | Jev score 0–4 |
| Experience level | 15 | stated minimum years (vs your years, computed from dated roles in the resume) or seniority |
| Role family | 15 | AI eng / UI-UX / product eng / data / other, weighted by your preference |
| Location & logistics | 10 | in an allowed country, remote-friendly, or unknown |

**Hard gates** cap the score at 40: a stated minimum more than three years above your experience, a required language you don't list, or a location outside your selected countries and not remote. Location and language filters are skipped when left blank, and all role families have equal default weight. Seniority is compared with your experience instead of automatically excluding senior roles. **70+ = strong, 50–69 = stretch, below = skip.** Weights, thresholds, countries and languages are editable in options. Saved answers allow re-ranking without another API call when possible; changing location or language preferences, or editing the resume, may require a fresh score.

Under **Role experience**, choose a career field and rate any relevant role families; switch fields to rate more. These ratings influence the role-family component, while unrated roles remain neutral. Adding or removing rated role families requires a fresh job score; changing an existing rating can reuse the saved answers. Older customized role weights remain active until you add a rating or reset scoring defaults.

## Limits to know about

- This measures fit to the posting, not your odds of being hired. Jev's probabilities aren't guaranteed to be calibrated (their docs say so for noul answers); treat 5-point differences as noise. A "low confidence" tag appears when Jev was unsure on several graded questions.
- Tech skills come from a fixed list of ~300 terms (`lib/lexicon.js`). A skill outside the list isn't scored individually, though it still informs the graded questions.
- The posting is untrusted web text. Jev can't take actions, but a hostile posting could still skew its answers.
- Your API key is stored unencrypted in `chrome.storage.local` on this machine. The resume (without contact details) and the posting text are sent to the Base URL you configure, and nowhere else. Scored jobs are kept locally (latest 500).
- Site selectors for LinkedIn/Indeed/etc. depend on their current markup and will break over time; the extension falls back to structured `JobPosting` data, then page text.

## Develop

```
cd extension
node --test test/*.test.js     # scoring, parsing, Jev client (fake model, no network)
```

`test/options-harness.html` does the same for the options page. `test/harness.html` runs the real popup against stubbed `chrome.*` and a fake Jev: serve this folder (`python -m http.server 8765`) and open `/test/harness.html`.
