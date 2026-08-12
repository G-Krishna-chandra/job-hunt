#!/usr/bin/env python3
"""
Filter a posting list down to the rows worth applying to, recording every exclusion.

    python scripts/batch.py --window 5

Source: the SimplifyJobs Summer2027-Internships repo. It ships
`.github/scripts/listings.json`, which is the structured data the README is
GENERATED from, so nothing here parses rendered markdown. Measured on that file
rather than assumed:

  - It is a SHARED database across the SimplifyJobs repos. 14488 rows, 1639 active,
    carrying eight different term values. Filtering to `Summer 2027` is not optional;
    without it the list is mostly Fall 2026 and Summer 2026.
  - `sponsorship` takes four values across the file, one of which is
    "U.S. Citizenship is Required". It is a real field and it is usable as a filter.
  - `degrees` lists the degrees a posting accepts. A row without "Bachelor's" is an
    advanced degree requirement.

Every exclusion is written into the batch file with its reason, so the cost of the
filters is visible rather than implicit. The citizenship filter runs twice: once here
on the structured field, and again at generation time against the FETCHED posting
text, because the structured field is not always populated and a title never says it.
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

LISTINGS = ("https://raw.githubusercontent.com/SimplifyJobs/"
            "Summer2027-Internships/dev/.github/scripts/listings.json")
TERM = "Summer 2027"
KEEP_CATEGORIES = {"Software", "AI/ML/Data", "Software Engineering",
                   "Data Science, AI & Machine Learning"}

# Substance, not section heading. A Thermal Application Engineer filed under Software
# Engineering is still a thermal engineering role.
OFFTOPIC = re.compile(
    r"thermal|mechanical|electrical|silicon|asic|\brf\b|analog|power electronic|"
    r"manufactur|supply chain|technical program|product manage|business|marketing|"
    r"\bsales\b|recruit|design verification|validation engineer|test technician", re.I)

# Read against the FETCHED posting text at generation time, not against a title.
CITIZENSHIP = re.compile(
    r"u\.?s\.? citizen|united states citizen|must be a citizen|security clearance|"
    r"active clearance|top secret|\bitar\b|export control", re.I)


def fetch_listings(url=LISTINGS, cache=None):
    if cache and os.path.exists(cache):
        with open(cache, "rb") as f:
            return json.load(f)
    req = urllib.request.Request(url, headers={"User-Agent": "job-hunt-batch"})
    raw = urllib.request.urlopen(req, timeout=60).read()
    if cache:
        with open(cache, "wb") as f:
            f.write(raw)
    return json.loads(raw)


def age_days(row, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc).timestamp()
    return (now - row["date_posted"]) / 86400 if row.get("date_posted") else 1e9


def filter_rows(listings, window_days=5, now=None):
    """-> (kept, dropped) where dropped is [(row, reason)]

    Order matters only for which reason gets recorded first. Every row that leaves
    carries exactly one reason, the first that applied, so the counts add up.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc).timestamp()
    kept, dropped = [], []
    for row in listings:
        if not (row.get("active") and row.get("is_visible")):
            continue
        if TERM not in (row.get("terms") or []):
            continue
        if age_days(row, now) >= window_days + 1:
            continue
        degrees = set(row.get("degrees") or [])
        if row.get("sponsorship") == "U.S. Citizenship is Required":
            dropped.append((row, "requires US citizenship"))
        elif degrees and "Bachelor's" not in degrees:
            dropped.append((row, "requires an advanced degree: "
                            + ", ".join(sorted(degrees))))
        elif row.get("category") not in KEEP_CATEGORIES:
            dropped.append((row, f"category outside software and AI/ML: "
                            f"{row.get('category')}"))
        elif OFFTOPIC.search(row["title"]):
            dropped.append((row, "substance unrelated to software or AI/ML "
                            "regardless of the section it is filed under"))
        else:
            kept.append(row)
    kept.sort(key=lambda r: (age_days(r, now), r["company_name"], r["title"]))
    return kept, dropped


def render(kept, dropped, window_days, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc).timestamp()
    out = []
    add = out.append
    add(f"# Batch: Summer 2027, postings {window_days}d or newer")
    add("")
    add(f"Source: `.github/scripts/listings.json` in "
        f"SimplifyJobs/Summer2027-Internships, the structured file the README is "
        f"generated from. Nothing here parsed rendered markdown.")
    add("")
    add(f"**{len(kept)} rows passed. {len(dropped)} were excluded.** Every exclusion "
        f"is below with its reason, so the cost of the filters is visible.")
    add("")
    add("## Passed, by age cohort")
    add("")
    cohorts = collections.defaultdict(list)
    for r in kept:
        cohorts[int(age_days(r, now))].append(r)
    for day in sorted(cohorts):
        add(f"### {day}d ({len(cohorts[day])} rows)")
        add("")
        add("| Company | Role | Category | Source |")
        add("|---|---|---|---|")
        for r in cohorts[day]:
            add(f"| {r['company_name']} | {r['title']} | {r.get('category')} | "
                f"{r.get('source', '')} |")
        add("")
    add("## Excluded, with reasons")
    add("")
    by_reason = collections.defaultdict(list)
    for r, why in dropped:
        by_reason[why.split(":")[0]].append((r, why))
    for reason in sorted(by_reason, key=lambda k: -len(by_reason[k])):
        rows = by_reason[reason]
        add(f"### {reason} ({len(rows)} rows)")
        add("")
        for r, why in sorted(rows, key=lambda x: x[0]["company_name"]):
            detail = why.split(": ", 1)[1] if ": " in why else ""
            add(f"- **{r['company_name']}**, {r['title']}"
                + (f" ({detail})" if detail else ""))
        add("")
    add("## Sponsorship")
    add("")
    add("The sponsorship marker is a soft signal, not a filter. An internship on CPT "
        "needs no sponsorship, so a row saying the employer does not sponsor is kept "
        "and noted rather than dropped.")
    add("")
    counts = collections.Counter(r.get("sponsorship") for r in kept)
    for value, n in counts.most_common():
        add(f"- {value}: {n} row(s)")
    add("")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--window", type=int, default=5, help="max age in days")
    ap.add_argument("--cache", help="read or write the listings JSON here")
    ap.add_argument("--out", default="job-content/_batch-summer-2027.md")
    args = ap.parse_args()

    listings = fetch_listings(cache=args.cache)
    kept, dropped = filter_rows(listings, window_days=args.window)
    path = os.path.join(ROOT, args.out)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(render(kept, dropped, args.window))
    print(f"wrote {os.path.relpath(path, ROOT)}")
    print(f"  {len(kept)} passed, {len(dropped)} excluded, "
          f"{len({r['company_name'] for r in kept})} companies")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
