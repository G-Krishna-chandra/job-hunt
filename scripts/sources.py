#!/usr/bin/env python3
"""
Every listing source, normalised to one row shape, deduped ACROSS sources.

    python scripts/sources.py --days 7
    python scripts/sources.py --days 7 --json /tmp/rows.json

Two feeds today. Simplify, which scripts/batch.py already reads, and zshah101's
Automated-List, which publishes a JSON API. THE README IS NOT PARSED: it is a
rendered artifact of the same data and it lags, which is measurable rather than
assumed. On 2026-08-13 the README render carried nothing newer than Aug 3 while the
API's generated_at was that same afternoon and it held five postings dated that day.

WHAT IS TAKEN FROM THE SECOND FEED. Summer 2027, plus the rows it marks "Not stated",
which it keeps separate rather than guessing at. Fall 2026 is dropped: it lands in
the middle of the user's school year. The feed also carries a sponsorship flag it
auto-detects and tells you to confirm on the posting, so it is recorded and NOT
acted on; run_cohort's eligibility check still reads the fetched posting itself.

DEDUPE IS ACROSS SOURCES, NOT WITHIN ONE. The same requisition appears in both under
different titles and different URLs, so the key is the company, the role with its
decoration stripped, and the apply URL's host plus path with tracking and session
noise removed. Matching on title alone merges two real roles at one company;
matching on URL alone misses the same role posted through two boards.
"""
import argparse
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

AUTOMATED_LIST = ("https://zshah101.github.io/"
                  "Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships/"
                  "api/jobs.json")

# The cycle the user can actually take. Fall 2026 is term time.
WANTED_SEASONS = ("Summer 2027", "Not stated")

# Decoration that varies between feeds for the same requisition.
ROLE_NOISE = re.compile(
    r"\b(20\d\d|summer|fall|spring|winter|intern(ship)?s?|co[- ]?op|program|"
    r"student|university|campus|new\s+grad|graduate|us|usa|remote|hybrid|onsite)\b",
    re.I)


def normalize_role(title):
    """A role title with the decoration both feeds add stripped off.

    "Software Engineer Intern - Summer 2027 (US)" and "Software Engineering
    Internship 2027" are one requisition; "Software Engineer Intern" and "Machine
    Learning Engineer Intern" are two. What is kept is the job family.
    """
    t = ROLE_NOISE.sub(" ", title or "")
    t = re.sub(r"[^a-z0-9 ]+", " ", t.lower())
    t = re.sub(r"\b(engineering|engineer)\b", "eng", t)
    return " ".join(sorted(set(t.split())))


def normalize_company(name):
    n = re.sub(r"\b(inc|llc|lp|ltd|corp|corporation|technologies|group|the)\b", " ",
               (name or "").lower())
    return re.sub(r"[^a-z0-9]+", "", n)


def url_key(url):
    """Host plus path, with tracking and session noise dropped. -> str

    A query string carries gh_src, utm_*, session ids and a board's own referrer,
    none of which identify the requisition. The path does. gh_jid is the exception
    and is kept, because on an embedded Greenhouse board the path is the careers
    page and the id is the only thing that says which job.
    """
    if not url:
        return ""
    p = urllib.parse.urlparse(url)
    host = p.netloc.lower().removeprefix("www.")
    path = re.sub(r"/+$", "", p.path)
    jid = urllib.parse.parse_qs(p.query).get("gh_jid")
    return f"{host}{path}" + (f"?gh_jid={jid[0]}" if jid else "")


def _row(source, company, title, url, posted, category=None, locations=None,
         sponsorship=None, season=None):
    return {"source": source, "company_name": company, "title": title, "url": url,
            "date_posted": posted, "category": category,
            "locations": locations or [], "sponsorship": sponsorship,
            "season": season}


def from_simplify(days, cache=None, now=None):
    """The feed batch.py already reads, filtered to the window."""
    import batch
    now = now or datetime.datetime.now(datetime.timezone.utc)
    out = []
    for r in batch.fetch_listings(cache=cache):
        ts = r.get("date_posted") or r.get("date_updated")
        if not ts:
            continue
        when = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
        if (now - when).days > days:
            continue
        out.append(_row("Simplify", r.get("company_name"), r.get("title"),
                        r.get("url"), when.isoformat(), r.get("category"),
                        r.get("locations"), r.get("sponsorship"),
                        ", ".join(r.get("terms") or []) or None))
    return out


def from_automated_list(days, url=AUTOMATED_LIST, now=None):
    """-> (rows, meta). Summer 2027 and cycle-not-stated only."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    with urllib.request.urlopen(url, timeout=60) as fh:
        doc = json.loads(fh.read().decode())
    meta = {k: doc.get(k) for k in ("generated_at", "data_as_of", "count")}
    out, dropped = [], {"season": 0, "old": 0}
    for j in doc.get("jobs", []):
        if j.get("season") not in WANTED_SEASONS:
            dropped["season"] += 1
            continue
        posted = j.get("posted_at") or j.get("first_seen_at")
        if posted:
            when = datetime.datetime.fromisoformat(posted.replace("Z", "+00:00"))
            if when.tzinfo is None:          # some rows carry a bare date
                when = when.replace(tzinfo=datetime.timezone.utc)
            if (now - when).days > days:
                dropped["old"] += 1
                continue
        else:
            when = None
        out.append(_row("AutomatedList", j.get("company"), j.get("title"),
                        j.get("url"), when.isoformat() if when else None,
                        j.get("category"), [j["location"]] if j.get("location") else [],
                        j.get("sponsorship"), j.get("season")))
    meta["dropped"] = dropped
    return out, meta


# A pre-fetch estimate, and labelled one. The real fit score reads a record that
# only exists after a posting is fetched, so ordering the unfetchable ones needs
# something that works on a title and a category alone. It ranks what the user has
# evidence for; it is not the score the queue shows once a folder exists.
FIT_HINTS = (
    (4, ("inference", "compiler", "kernel", "cuda", "gpu", "runtime", "serving",
         "distributed systems", "low latency", "performance")),
    (3, ("machine learning", "ml ", " ml", "deep learning", "ai ", "llm",
         "data engineer", "data platform", "backend", "infrastructure", "systems")),
    (2, ("software engineer", "software developer", "full stack", "fullstack",
         "platform", "data")),
    (1, ("quantitative", "quant", "research")),
)


def prefetch_fit(row):
    """-> (score, why). Title and category only, before anything is fetched."""
    title = (row.get("title") or "").lower()
    score, why = 0, []
    for points, words in FIT_HINTS:
        hit = [w for w in words if w in title]
        if hit:
            score += points
            why.append(hit[0].strip())
            break
    cat = row.get("category")
    if cat == "Data & ML/AI":
        score += 2; why.append("Data & ML/AI")
    elif cat == "Software":
        score += 1; why.append("Software")
    if (row.get("sponsorship") or "") in ("offers",):
        score += 1; why.append("offers sponsorship")
    return score, ", ".join(why)


def keep_row(r):
    """The loop's own hard filters, applied to a normalised row. -> reason or None.

    Reproduced from batch.filter_rows rather than called, because that reads
    Simplify's raw shape and this has to judge a row from either feed on the fields
    both actually carry. Same rules, same words: category, off-topic substance, and
    a citizenship flag the FEED states. A feed's flag never keeps a row out on its
    own judgment of eligibility, and it never lets one in either; run_cohort still
    reads the fetched posting.
    """
    import batch
    if (r.get("sponsorship") or "").lower() in ("u.s. citizenship is required",
                                                "citizens-only"):
        return "the feed flags US citizenship"
    cat = r.get("category")
    if cat and cat not in batch.KEEP_CATEGORIES and cat not in (
            "Software", "Data & ML/AI", "Quant"):
        return f"category outside software and AI/ML: {cat}"
    if batch.OFFTOPIC.search(r.get("title") or ""):
        return "substance unrelated to software or AI/ML"
    return None


def merge(*groups):
    """Dedupe across sources. -> (rows, [duplicate pairs])

    A row already seen under a different source keeps the first sighting and records
    the second, so the report can say how many rows were the same posting rather
    than how many were dropped.
    """
    seen, out, dupes = {}, [], []
    for rows in groups:
        for r in rows:
            key = (normalize_company(r["company_name"]),
                   normalize_role(r["title"]), url_key(r["url"]))
            # Two rows for one requisition agree on company and role; the URL may
            # differ when one feed links the board and the other the careers page.
            loose = (key[0], key[1])
            hit = seen.get(key) or seen.get(loose)
            if hit:
                hit.setdefault("also_seen_in", []).append(r["source"])
                # Two kinds, counted apart. Within one feed a repeat is that feed
                # listing a requisition twice; across feeds it is the thing this
                # dedupe exists for, and only the second says the sources overlap.
                dupes.append({"first": hit["source"], "again": r["source"],
                              "cross": hit["source"] != r["source"],
                              "company": r["company_name"], "title": r["title"]})
                continue
            seen[key] = seen[loose] = r
            out.append(r)
    return out, dupes


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--cache")
    ap.add_argument("--json", help="write the merged rows here")
    ap.add_argument("--unfetchable", action="store_true",
                    help="list only the rows needing a paste, best estimated fit first")
    args = ap.parse_args()

    simp = from_simplify(args.days, cache=args.cache)
    auto, meta = from_automated_list(args.days)
    rows, dupes = merge(simp, auto)
    kept, filtered = [], []
    for r in rows:
        why = keep_row(r)
        (filtered if why else kept).append((r, why))
    kept = [r for r, _w in kept]

    print(f"AutomatedList API generated_at {meta['generated_at']}, "
          f"{meta['count']} job(s) published")
    print(f"  dropped {meta['dropped']['season']} for season (Fall 2026 and other "
          f"cycles), {meta['dropped']['old']} outside the {args.days} day window")
    if args.unfetchable:
        import run_sources
        rows_u = [r for r in kept if not run_sources.fetchable(r.get("url"))]
        scored = sorted(((prefetch_fit(r), r) for r in rows_u),
                        key=lambda t: (-t[0][0], t[1]["company_name"]))
        print(f"{len(scored)} posting(s) need pasting, best estimated fit first.")
        print("The score is a PRE-FETCH estimate from the title and category; the "
              "real one needs the posting.\n")
        for i, ((sc, why), r) in enumerate(scored, 1):
            print(f"{i:>3}. [{sc}] {r['company_name'][:24]:<25} {r['title'][:52]}")
            print(f"      {why}")
            print(f"      {r['url']}")
        return 0

    cross = [d for d in dupes if d["cross"]]
    within = [d for d in dupes if not d["cross"]]
    print(f"\nSimplify        {len(simp):>4} row(s) in the last {args.days} days")
    print(f"AutomatedList   {len(auto):>4} row(s) in the last {args.days} days")
    print(f"repeat in feed  {len(within):>4} row(s) the same feed listed twice")
    print(f"SAME POSTING    {len(cross):>4} row(s) present in BOTH sources")
    print(f"merged          {len(rows):>4} distinct posting(s)")
    print(f"filtered out    {len(filtered):>4} by the loop's own hard filters")
    print(f"TO WORK         {len(kept):>4} posting(s)")
    for d in cross[:15]:
        print(f"    both: {d['company']} - {d['title'][:48]}")
    from collections import Counter
    print("\n  filter reasons: " + "; ".join(
        f"{n} {why[:44]}" for why, n in
        Counter(w for _r, w in filtered).most_common(5)))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(kept, f, indent=2)
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
