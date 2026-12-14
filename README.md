# Seoul Tape: filing pipeline (excerpt)

[Seoul Tape](https://seoultape.com) covers Korea's largest listed companies for overseas readers, working from their regulatory filings on DART (Korea's electronic disclosure system). New filings are collected, translated, checked and published automatically, every 15 minutes on weekdays.

This repository is a showcase excerpt of the production code, which is private. It contains two files from the pipeline:

| File | What it does |
|---|---|
| [`pipeline/live.py`](pipeline/live.py) | Pulls new filings from the DART Open API, keeps only material ones for the top 100 KOSPI companies (plus market-wide events such as tender offers and production halts), extracts key figures and queues them for translation. Only filings not seen before are processed; a failed API call skips the run instead of breaking the site. |
| [`pipeline/verify.py`](pipeline/verify.py) | The accuracy gate. Every amount, percentage, date and large integer in the English summary must match a number in the Korean original, allowing for Korean units (원, 천원, 백만원, 억원, 조원) and display rounding. A summary with any unmatched number is not published and is sent back for re-translation. |

## How the full system fits together

```
Cloudflare Worker (cron)        picks run times in Korean time, retries once on failure
  → GitHub Actions              runs the pipeline in the cloud
    → live.py                   new DART filings for the top 100 KOSPI companies
    → translate.py              Korean filing text → English summary (Claude API)
    → verify.py                 numbers in the English text checked against the original
    → build.py                  ~700 static HTML pages + JSON API
    → Cloudflare deploy         publish
    → IndexNow                  notify search engines of new pages
```

About 3,200 lines of Python, shell and JavaScript in total. The pipeline uses only the Python standard library.

## Design choices

- **Accuracy over speed.** A summary goes live only if its numbers pass `verify.py`.
- **Latest data.** Company results always use the most recently filed report (Q3 → H1 → Q1 → annual).
- **Reproducible extraction.** Key figures are pulled with deterministic rules, not generated text.
- **Fault tolerance.** A failed DART or Bank of Korea (ECOS) call skips that run and keeps the last good data.
- **Compliance.** Exchange price data is used internally only, because of its redistribution terms. The site gives no investment advice.

## My role

I run Seoul Tape on my own and built this pipeline with AI coding agents. I decide what the system should do and check that it does it:

- Set the product rules: cover every material filing for the top 100 companies, always show the most recently filed results, and never publish a number that cannot be traced to the Korean original.
- Defined what counts as an error and reviewed failed checks against the DART originals.
- Asked the Korea Exchange about data licensing and, based on its answer, kept exchange price data off the site.
- Chose the architecture trade-offs: standard library only, static pages, scheduled cloud runs at near-zero cost.
- Run the publication itself: site, weekly newsletter and social channels.

Code comments are in Korean.

These files are shared for reading. They depend on private modules (`collect`, `common`, `companies`, `facts`) and will not run on their own. All rights reserved.
