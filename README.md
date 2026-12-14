# Seoul Tape: filing pipeline

[![tests](https://github.com/Junpyo0924/seoultape-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/Junpyo0924/seoultape-pipeline/actions/workflows/tests.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![dependencies: standard library only](https://img.shields.io/badge/dependencies-stdlib%20only-lightgrey)

**[seoultape.com](https://seoultape.com)** covers Korea's largest listed companies for overseas readers, working from their regulatory filings on DART (Korea's electronic disclosure system). New filings are collected, translated, checked against the Korean original and published automatically, every 15 minutes on weekdays.

This repository is a public excerpt of the production code, which is private.

![Seoul Tape home page: lead story with the Korean filing excerpt and the translated summary](docs/site-home.png)

## The problem

Material news about Korean companies is filed first in Korean on DART. English coverage comes later, if at all, and numbers get lost or garbled in translation. For an investor, a wrong number is worse than no number.

## What the system does

```mermaid
flowchart LR
    A[Cloudflare Worker<br/>scheduler] --> B[GitHub Actions]
    B --> C[live.py<br/>collect new filings]
    C --> D[translate.py<br/>Korean → English]
    D --> E{verify.py<br/>numbers match<br/>the original?}
    E -- yes --> F[build.py<br/>~700 static pages + JSON API]
    E -- no --> D
    F --> G[Cloudflare<br/>deploy]
    G --> H[IndexNow<br/>search engines]
```

| | |
|---|---|
| Coverage | Top 100 KOSPI companies, plus market-wide events (tender offers, production halts, control changes) |
| Published so far | ~690 filing summaries, 100 company pages with the latest quarterly results and dividends |
| Refresh | Every 15 minutes on weekday market hours, hourly otherwise |
| Data sources | DART Open API (filings, financial statements), Bank of Korea ECOS (rates, FX, indices) |
| Running cost | Near zero: free tiers of GitHub Actions and Cloudflare |

## Files in this repository

| File | What it does |
|---|---|
| [`pipeline/live.py`](pipeline/live.py) | Pulls new filings from the DART Open API, keeps only material ones, extracts key figures and queues them for translation. Only filings not seen before are processed; a failed API call skips the run instead of breaking the site. |
| [`pipeline/verify.py`](pipeline/verify.py) | **The accuracy gate.** Every amount, percentage, date and large integer in the English summary must match a number in the Korean original, allowing for Korean units (원, 억원, 조원) and display rounding. Any unmatched number blocks publication and sends the summary back for re-translation. It also checks that a company's denial of a press report survives translation. |
| [`tests/test_verify.py`](tests/test_verify.py) | Unit tests for the accuracy gate, using real DART filing formats. Run on every push. |

### Example

```python
>>> ko = "1. 계약금액(원) 170,800,000,000 ... 3. 매출액 대비(%) 8.54"
>>> check({"summary": "A ₩170.8 billion contract, 8.54% of revenue."}, ko)
[]
>>> check({"summary": "A ₩178.0 billion contract, 8.45% of revenue."}, ko)
['amount ₩178.0 billion', 'percent 8.45%']
```

### Run the tests

```bash
git clone https://github.com/Junpyo0924/seoultape-pipeline.git
cd seoultape-pipeline
python3 -m unittest discover -s tests -v
```

No installs needed: standard library only.

## Design choices

- **Accuracy over speed.** A summary goes live only if its numbers pass `verify.py`.
- **Latest data.** Company results always use the most recently filed report (Q3 → H1 → Q1 → annual).
- **Reproducible extraction.** Key figures are pulled with deterministic rules, not generated text.
- **Fault tolerance.** A failed DART or ECOS call skips that run and keeps the last good data.
- **Compliance.** Exchange price data is used internally only, because of its redistribution terms. The site gives no investment advice.

![Samsung Electronics company page: latest quarterly results, year to date, dividends](docs/company-page.png)

## My role

I run Seoul Tape on my own and built this pipeline with AI coding agents. I decide what the system should do and check that it does it:

- Set the product rules: cover every material filing for the top 100 companies, always show the most recently filed results, and never publish a number that cannot be traced to the Korean original.
- Defined what counts as an error and reviewed failed checks against the DART originals.
- Asked the Korea Exchange about data licensing and, based on its answer, kept exchange price data off the site.
- Chose the architecture trade-offs: standard library only, static pages, scheduled cloud runs at near-zero cost.
- Run the publication itself: site, weekly newsletter and social channels.

---

Code comments are in Korean. `live.py` depends on private modules (`collect`, `common`, `companies`, `facts`) and will not run on its own; `verify.py` and its tests run anywhere. All rights reserved.
