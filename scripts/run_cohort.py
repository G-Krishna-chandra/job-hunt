#!/usr/bin/env python3
"""
Fetch and record one age cohort from the batch, before anything is generated.

    python scripts/run_cohort.py --cohort 0 --cache /tmp/listings.json

Does the mechanical half of a run and nothing that needs judgment: creates the job
folder, fetches the posting, applies the eligibility checks that can only be made
against the FETCHED TEXT, and writes the application record. Selection, the cover
letter, and the gate are separate steps, because they are not mechanical.

Two rules from the brief are enforced here rather than remembered.

NEVER INFER A JD. If the fetch fails, or returns so little text that it is clearly
the page chrome rather than the posting, the row is recorded as a fetch failure and
skipped. A resume tailored against a posting guessed from a title or a URL slug is
worse than no application.

ELIGIBILITY IS CONFIRMED, NOT SUSPECTED. A row is dropped for citizenship only when
the fetched text says so. The structured listing does not carry it for this window,
and a defense contractor in the company name is a suspicion rather than a fact. So
every row is fetched, and only a confirmed requirement drops it.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths

# Below this, what came back is navigation and boilerplate rather than a posting.
# Measured: a real posting in this batch runs 600 to 1800 words; the Quantbot page,
# a JavaScript shell, returned 143 and all of it was site chrome.
MIN_JD_WORDS = 250


def fetch_jd(url, timeout=90, retries=3):
    """-> (text, error). Never returns a guess.

    Retried with backoff, because a 503 is not the same failure as an unsupported
    board: lifeattiktok.com answered 503 on three rows while jobs.bytedance.com, the
    same infrastructure, answered fine. A transient block that is recorded as
    unfetchable costs the application.
    """
    import time
    proc = None
    for attempt in range(retries):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "fetch_jd.py"), url],
            capture_output=True, text=True, timeout=timeout)
        blob = proc.stdout + proc.stderr
        transient = any(c in blob for c in ("503", "429", "502", "504",
                                            "timed out", "Temporary failure"))
        if proc.returncode == 0 or not transient or attempt == retries - 1:
            break
        time.sleep(4 * (2 ** attempt))          # 4s, 8s
    if proc.returncode != 0:
        return None, (proc.stderr.strip().splitlines() or ["fetch_jd failed"])[-1][:200]
    text = proc.stdout
    words = len(text.split())
    if words < MIN_JD_WORDS:
        return None, (f"returned {words} words, below the {MIN_JD_WORDS} word floor; "
                      f"that is page chrome, not a posting")
    return text, None


# A posting can be closed to the user without saying a word about citizenship. Truist
# opened a requisition to its own 2026 interns only and said outright that anyone
# else "will not be considered"; the citizenship check read the whole page and
# passed it, a folder was created, and a resume was cut for a role he could not be
# considered for. Narrow on purpose: it wants a returning-intern or internal-only
# restriction stated in those words, not any sentence containing "only".
CLOSED_POOL = re.compile(
    r"(?is)\b(?:open|available|limited)\s+(?:only\s+)?to\s+[^.]{0,60}?"
    r"(?:current|former|returning|\d{4})\s+[^.]{0,30}?intern"
    r"|\bwill\s+not\s+be\s+considered\b"
    r"|\binternal\s+(?:candidates|applicants)\s+only\b")


# A degree floor stated in the BODY. batch.filter_rows drops a row whose feed says
# it needs an advanced degree, but a feed carries that field only sometimes and the
# merged sources often do not carry it at all. Atoms' "ML PhD Software Engineer
# Internship" fetched clean, generated, gated, and sat in the queue as ready to
# submit for a requisition that says "Actively pursuing a PhD degree". Narrow: it
# wants the requirement stated about the CANDIDATE, not the word PhD appearing in a
# list of nice-to-haves or in somebody's team description.
ADVANCED_DEGREE = re.compile(
    r"(?is)\b(?:currently\s+)?(?:actively\s+)?(?:pursuing|enrolled\s+in|working\s+"
    r"toward|candidate\s+for|must\s+(?:be|have))\b[^.]{0,60}?"
    r"\b(?:ph\.?d|doctoral|doctorate)\b"
    r"|\bph\.?d\.?\s+(?:students?|candidates?)\s+only\b"
    r"|\brequires?\s+a\s+(?:ph\.?d|doctorate|master'?s)\b")


# Work authorisation is a fact about WHERE, and nothing in this loop was reading it.
# the user is an F-1 student in the United States: CPT and OPT authorise work IN THE
# US and nowhere else, so a Montreal or London requisition needs a Canadian or UK
# permit an employer would have to sponsor, which is a different conversation from
# the one every draft in this repo is having. Eleven gated postings were outside the
# US when this was added, three of them Autodesk reqs that had just been capped and
# staffed to five profiles each.
#
# Matched on the LISTING's location rather than the posting text, because the text
# often never says: Marshall Wace's restriction is in its title, "Imperial 6 month
# placement", and its body says nothing at all.
NON_US = re.compile(
    r"(?i)\b(london|manchester|edinburgh|united kingdom|england|scotland"
    r"|toronto|montr.al|vancouver|ottawa|calgary|waterloo, on|canada"
    r"|dublin|ireland|singapore|hong kong|tokyo|japan|sydney|australia"
    r"|bangalore|bengaluru|hyderabad|pune|mumbai|delhi|india"
    r"|berlin|munich|paris|amsterdam|zurich|zug|madrid|barcelona|stockholm"
    r"|shanghai|beijing|shenzhen|seoul|tel aviv|dubai)\b")


def location_eligibility(locations):
    """-> reason to drop, or None. Read from the listing's own location field."""
    joined = " ".join(locations or [])
    if not joined:
        return None
    m = NON_US.search(joined)
    if not m:
        return None
    # A posting listing a US site as well is workable; only one with no US option
    # at all is a stop.
    if re.search(r"(?i)\b(usa|united states|remote, us|[A-Z]{2},? (USA|United States))\b",
                 joined) or re.search(r", (AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|"
                                      r"IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|"
                                      r"NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|"
                                      r"VT|VA|WA|WV|WI|WY)\b", joined):
        return None
    return (f"the posting is outside the United States ({m.group(0)}); F-1 CPT and "
            f"OPT authorise work in the US only, so this needs a permit the employer "
            f"would have to sponsor")


def eligibility(jd_text):
    """-> reason to drop, or None. Read from the posting, never from the title."""
    import batch
    m = CLOSED_POOL.search(jd_text)
    if m:
        i = m.start()
        context = " ".join(jd_text[max(0, i - 110):i + 130].split())
        return f"the posting is closed to outside applicants: {context!r}"
    m = ADVANCED_DEGREE.search(jd_text)
    # "Currently enrolled in a Bachelor's, Master's, or Ph.D program" is an OPEN
    # requisition that happens to name a doctorate. The match window is re-read for
    # a bachelor's before the row is dropped, because dropping this one costs a real
    # application: CCC's R&D internship was dismissed by the first version of this.
    if m and re.search(r"(?i)bachelor", jd_text[max(0, m.start() - 60):m.end() + 60]):
        m = None
    if m:
        i = m.start()
        context = " ".join(jd_text[max(0, i - 80):i + 140].split())
        return f"the posting requires a degree the user will not hold: {context!r}"
    m = batch.CITIZENSHIP.search(jd_text)
    if m:
        # The surrounding text, not a line lookup. Looking the match up by line
        # printed the wrong line for Booz Allen, which made a correct drop look like
        # a false positive; a dropped row has to carry the sentence that dropped it.
        i = m.start()
        context = " ".join(jd_text[max(0, i - 90):i + 110].split())
        return f"the posting requires US citizenship or a clearance: {context!r}"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--cohort", type=int, required=True, help="age in whole days")
    ap.add_argument("--cache", help="listings JSON cache")
    ap.add_argument("--window", type=int, default=5)
    ap.add_argument("--limit", type=int, help="stop after this many, for a dry run")
    args = ap.parse_args()

    import application
    import batch

    listings = batch.fetch_listings(cache=args.cache)
    kept, _dropped = batch.filter_rows(listings, window_days=args.window)
    rows = [r for r in kept if int(batch.age_days(r)) == args.cohort]
    if args.limit:
        rows = rows[: args.limit]
    print(f"cohort {args.cohort}d: {len(rows)} row(s)\n")

    results = []
    for row in rows:
        job = application.Job.for_posting(row["company_name"], row["title"])
        # The folder is created only once there is something to put in it. An empty
        # job folder is not an application, and leaving one behind would put a row
        # the run rejected into the same shape as a row it accepted.
        text, error = fetch_jd(row["url"])
        if error:
            results.append((row, "fetch failed", error))
            print(f"  FETCH FAILED  {job.name[:64]}\n      {error}")
            continue
        drop = location_eligibility(row.get("locations")) or eligibility(text)
        if drop:
            results.append((row, "ineligible", drop))
            print(f"  INELIGIBLE    {job.name[:64]}\n      {drop}")
            continue
        # A later cohort can carry the same company and title as an earlier one:
        # boards repost. Same folder means same application, so the second sighting
        # is recorded on the existing record rather than overwriting it.
        #
        # "Same folder" is decided by the FILESYSTEM, not by the string. APFS is case
        # insensitive, so ByteDance's "- AML-ARK" and "- Aml-Ark" are one directory,
        # and treating them as two let the later cohort overwrite the earlier one's
        # record while looking like a new application.
        # COMPANY PLUS ROLE IS THE IDENTITY, and an existing record is added to,
        # never rewritten. Age is relative to the fetch date, so the same posting
        # comes back a day older every run; the previous version of this only
        # skipped when the URL had ALSO changed, and a re-run of the same listing
        # therefore overwrote a record that already carried the gate result, the
        # resume selection, the applied and sent dates, and the outreach
        # assignments. A fetch knows none of those. Measured: one pass over cohort
        # 1d wiped four live applications, two of which had already been sent.
        if os.path.exists(job.record):
            existing = job.read_record()
            seen = {"url": row["url"], "age_days": int(batch.age_days(row)),
                    "seen_on": datetime.date.today().isoformat()}
            if existing.get("source_url") and existing["source_url"] != row["url"]:
                existing.setdefault("duplicate_postings", []).append(seen)
                detail = "same company and role, reposted under a different URL"
            else:
                existing.setdefault("resightings", []).append(seen)
                detail = "same company and role as an application already generated"
            job.write_record(existing)
            results.append((row, "already generated", detail))
            print(f"  ALREADY       {job.name[:64]}")
            continue
        # The employer's own cap, enforced before a folder exists. ByteDance takes
        # two; a later cohort carrying a third would otherwise recreate what an
        # earlier decision removed, and the folder is what everything downstream
        # reads.
        capped = application.cap_refusal(row["company_name"], folder=job.name)
        if capped:
            results.append((row, "capped", capped))
            print(f"  CAPPED        {job.name[:64]}\n      {capped}")
            continue
        job.ensure()
        with open(job.jd, "w", encoding="utf-8") as f:
            f.write(text)
        record = application.new_record(
            company=row["company_name"], role=row["title"],
            source_url=row["url"])
        record["listing"] = {"category": row.get("category"),
                             "source": row.get("source"),
                             "sponsorship": row.get("sponsorship"),
                             "degrees": row.get("degrees"),
                             "locations": row.get("locations"),
                             "age_days_at_fetch": int(batch.age_days(row))}
        job.write_record(record)
        results.append((row, "fetched", f"{len(text.split())} words"))
        print(f"  ok            {job.name[:64]}  ({len(text.split())} words)")

    print()
    for state in ("fetched", "already generated", "capped", "ineligible",
                  "fetch failed"):
        n = sum(1 for _r, s, _d in results if s == state)
        print(f"  {state:<14} {n}")
    out = profile_paths.profile_path("job-content",
                       f"_cohort-{args.cohort}d-fetch.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump([{"company": r["company_name"], "title": r["title"],
                    "url": r["url"], "state": s, "detail": d}
                   for r, s, d in results], f, indent=2)
    print(f"\nwrote {os.path.relpath(out, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
