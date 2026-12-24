# seo-workbench

A read-only command-line workbench for the SEO of a small site: it pulls Google Search Console
data, crawls the site from its sitemap, and turns both into short, ranked reports.

## In plain words

Google shows a site owner thousands of numbers, but not what to fix first. This tool downloads those
numbers, walks through the site like a search engine, and writes a short list: these pages are close to
the first page of results, these are losing visitors, these compete with each other.

Useful for a small business site, a freelancer or an agency that wants the same check every week without
a paid SEO suite, and wants to see how each number was made.

## Problem

Search Console shows what happened, not what to do first. For a site of a few hundred pages
the useful questions are narrower: which queries rank close to page one but get few clicks,
which pages are losing clicks and why, which pages compete for the same query, what the crawl
finds that Google may be choking on, and whether a drop lines up with a Google update or is
just a bad week. This tool answers those from a dated snapshot on disk, so every report can be
re-run and compared later.

## How it works

```mermaid
flowchart LR
  GSC[Search Console API] -->|gsc, inspect| S[(data/site/YYYY-MM-DD)]
  Site[sitemap + raw HTML] -->|crawl| S
  PSI[PageSpeed Insights] -->|psi| S
  S --> R[wins / audit / weekly / update / sum]
  R --> O[JSON + Markdown next to the snapshot]
```

Pull commands write CSV, JSON and JSONL into one folder per day. Report commands only read
that folder; the analysis modules under `src/seo_workbench/analysis/` are pure functions with
no network or file access, and rendering is kept apart from computation.

## Why it is built this way

- **First download, then think.** Pulling data and analysing it are separate steps with a dated folder
  between them. A report can be repeated without calling Google again, and last month can be compared with
  today.
- **Code counts, not a language model.** Every number comes from a rule in the source, so the same snapshot
  gives the same report. An AI assistant can help to read the result, but it does not invent the figures.
- **The site is compared with itself.** Expected click rates come from the site's own queries, because
  an average from the whole internet says little about one small site.
- **Easy to test.** The analysis functions take data and return data. They need no network and no
  credentials, and whole reports are compared with saved ones.
- **Careful with the site.** The tool only reads. It obeys robots.txt by default and limits its own speed.

## Quick start (synthetic data, no credentials)

`examples/make_sample.py` writes a seeded, fictional site (`example.com`) with planted
problems. These are the commands as run from a fresh virtual environment:

```
pip install -e .[dev]
python examples/make_sample.py --out sample
seo-workbench --sites sample/sites.json --data-dir sample/data wins example
seo-workbench --sites sample/sites.json --data-dir sample/data audit example
seo-workbench --sites sample/sites.json --data-dir sample/data weekly example
seo-workbench --sites sample/sites.json --data-dir sample/data update example core-2026-11
seo-workbench --sites sample/sites.json --data-dir sample/data sum example "tent|zelt"
```

Excerpts of the output:

```
| # | kind | object | page | impr | ctr | pos | +clicks/mo | time |
| 1 | decay | https://example.com/en/tools/pace-calculator/ |  | 5037 | 0.167 | 3.09 | 224.0 | half day |
| 2 | page_low_ctr | https://example.com/en/guides/knots/ |  | 5301 | 0.017 | 4.37 | 95.3 | 15 min |
| 6 | striking | best rain jacket hiking | https://example.com/en/blog/rain-gear/ | 2215 | 0.011 | 12.38 | 42.2 | 1 h |

| /blog/ | 108 / 2289 | 108 / 2289 | 60 / 1192 | 0.52 | 0.64 | 0.85 | hit |
| /tools/ | 45 / 358 | 45 / 358 | 26 / 212 | 0.59 | 1.19 | 0.66 | no signs (fell without a step at the update) |
```

Run the tests with `pytest`; lint with `ruff check .` and `ruff format --check .`.

## Connecting a real Search Console property

1. Create a Google Cloud service account, enable the Search Console API, and add the
   account's e-mail as a user of the property in Search Console.
2. Point `SEO_GSC_KEY` at the JSON key file. The path is read only from this variable; without
   it every Google call stops with an error. Keep the key outside the repository.
3. Copy `sites.example.json` to `sites.json` and fill in domain, property and brand terms.
4. `seo-workbench gsc-sites`, then `seo-workbench gsc <site>`, `seo-workbench crawl <site>`,
   `seo-workbench psi <site>` and `seo-workbench inspect <site> --dropped`.

`sites.json` and `data/` are git-ignored. The crawler sends the user agent
`seo-workbench/0.1.0 (+site owner audit)` (change it with `--user-agent`), obeys robots.txt
for that agent unless `--ignore-robots` is given, queues only URLs on the site's host, and is
capped at 4 requests per second and 1500 URLs.

## How each finding is computed

All thresholds live in the frozen `Thresholds` dataclass in `src/seo_workbench/config.py` and
are written into every `wins.json`. Brand queries (whole-word match of the brand terms) are
left out of the query findings.

- **CTR curve.** Median CTR per rounded position 1-20 from the site's own non-brand queries
  with at least 100 impressions (20 if fewer than 30 queries qualify). Positions with fewer
  than 5 rows borrow from their group (1-3 or 4-5); fewer than 3 rows gives no value.
- **striking**: multi-word query at position 8-20, valued as if it reached the median CTR of
  positions 3-5. **low_ctr**: top-5 query with under half the curve's CTR at its position.
  **page_low_ctr**: top-10 page with under a third of the page curve's CTR.
- **question**: a query starting with a question word (English, Russian or Estonian)
  with CTR under the site's weighted CTR.
- **decay**: page with at least 10 clicks before that lost 30% or more. Cause: `position` if
  it fell by 1.0 or more, else `demand` if impressions fell below 80% of before, else `ctr`.
- **dropped**: page with at least 100 impressions before and 5 or fewer now. The URL
  Inspection result classifies it as moved, removed, canonical, noindex or lost; moved and
  canonical pages count no lost clicks.
- **cannibal**: non-brand query where two or more pages each have 20+ impressions and 10%+
  of the query's impressions.
- **Gain** is extra clicks per month: impressions x (target CTR - current CTR) / 3 months.
- **audit**: status codes, redirect chains, robots-blocked URLs, noindex in the sitemap,
  snippet limits under 160 characters, titles over 60 and descriptions over 155 characters,
  duplicates, H1 count, JSON-LD validity, FAQ questions not visible on the page, article author
  and dates, orphans, hreflang without a return link, under 250 body words (a signal only).
- **near_duplicate**: per page, the 128 smallest CRC32 hashes of its 4-word runs; a bottom-k
  estimate of shared text of 0.5 or more links two pages, and linked pages form a group.
  Pages with fewer than 64 hashes are skipped.
- **update**: impressions in the 7 days before the release against the 7 days after the
  rollout. `hit` needs a fall of 30% or more, the same fall in the 3 days either side (a step,
  not a slide), and a fall larger than the worst week-over-week change before the release.
  Segments under 300 impressions are left out; single pages and countries get `drop`, not
  `hit`. Overlapping rollouts are named.
- **weekly**: the last 7 days against the 7 before, the 5 biggest losses and gains, and the
  wins that appeared or went away since the previous snapshot.

## Limits

- Raw HTML only: content rendered by JavaScript is invisible to the crawler and the audit.
- Search Console hides anonymised queries; query totals cover only part of the clicks (the
  `query coverage` line shows how much). Pages without impressions are absent from GSC data.
- Built for one person looking after a few sites, not for scale or many users.
- The thresholds are starting values, not research results; tune them per site.
- A fall around a Google update is a correlation in time, not proof of cause.
- robots.txt is read with Python's `RobotFileParser`, which applies the first matching rule
  rather than Google's longest match.
- Redirects are followed wherever they lead, so a page that redirects to another host causes one
  request there; robots.txt of the target is not checked.
- Relative hreflang addresses are not resolved, so their return links are not checked.

## How this was made

Written with AI coding agents (Claude Code) under the owner's direction. The owner set the
method and the rules. The refactor into this package was checked against the output of the earlier scripts on the synthetic sample
(`tests/test_golden.py`).

## Licence

[MIT](LICENSE)
