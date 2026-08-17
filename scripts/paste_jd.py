#!/usr/bin/env python3
"""
The manual path for a posting the fetcher cannot reach.

    python scripts/paste_jd.py --pending            # list what needs pasting
    python scripts/paste_jd.py --job "<folder>" < posting.txt
    pbpaste | python scripts/paste_jd.py --job "<folder>"

The loop runs identically on pasted text. It is written to job-description.md, the
record is created, and generation proceeds as if fetch_jd had returned it. What is
NOT allowed is inferring the posting from a title or a URL slug, which is why this
path exists at all: the alternative to pasting is skipping, never guessing.

The same floor applies. Text under the word floor is refused here too, because a
paste that grabbed the page navigation is the same defect as a fetch that did.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths


def pending():
    """Every row a cohort run could not fetch, with its URL. -> [(cohort, row)]"""
    import glob
    out = []
    for path in sorted(glob.glob(profile_paths.profile_path("job-content",
                                              "_cohort-*d-fetch.json"))):
        cohort = os.path.basename(path).split("-")[1]
        for row in json.load(open(path, encoding="utf-8")):
            if row["state"] == "fetch failed":
                out.append((cohort, row))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--pending", action="store_true",
                    help="list the postings waiting for a paste, with their URLs")
    ap.add_argument("--job", help="job folder to write the pasted posting into")
    ap.add_argument("--company")
    ap.add_argument("--role")
    ap.add_argument("--url", default="")
    ap.add_argument("--cohort", type=int,
                    help="age in days of the batch row this posting came from. "
                         "Without it the application sorts blank in the work queue, "
                         "which is how three rows ended up ahead of the 0d cohort.")
    args = ap.parse_args()

    import application
    import run_cohort

    if args.pending:
        rows = pending()
        if not rows:
            print("nothing pending")
            return 0
        print(f"{len(rows)} posting(s) need pasting. For each, open the URL, copy the "
              f"posting text, and pipe it in:\n")
        for cohort, row in rows:
            job = application.Job.for_posting(row["company"], row["title"])
            print(f"  {cohort}  {row['company']} - {row['title'][:56]}")
            print(f"      {row['url']}")
            print(f"      pbpaste | .venv/bin/python scripts/paste_jd.py --job "
                  f"\"{job.name}\" --company \"{row['company']}\" "
                  f"--role \"{row['title']}\" --url \"{row['url']}\" "
                  f"--cohort {cohort.rstrip('d')}")
            print()
        return 0

    if not args.job:
        ap.error("pass --pending, or --job with the posting on stdin")
    text = sys.stdin.read()
    words = len(text.split())
    if words < run_cohort.MIN_JD_WORDS:
        raise SystemExit(
            f"{words} words, below the {run_cohort.MIN_JD_WORDS} word floor. That is "
            f"page chrome rather than a posting; the floor is the same one the "
            f"fetcher uses and it is not lowered for a paste."
        )
    drop = run_cohort.eligibility(text)
    if drop:
        raise SystemExit(f"not eligible: {drop}")

    job = application.Job(args.job)
    job.ensure()
    with open(job.jd, "w", encoding="utf-8") as f:
        f.write(text)
    record = job.read_record() or application.new_record(
        company=args.company or args.job.split(" - ")[0],
        role=args.role or args.job.split(" - ", 1)[-1],
        source_url=args.url or None)
    record["jd_source"] = "pasted by hand; the fetcher could not reach this board"
    if args.cohort is not None:
        record.setdefault("listing", {})["age_days_at_fetch"] = args.cohort
        record["listing"]["age_source"] = "given on the paste command line"
    job.write_record(record)
    print(f"wrote {job.rel(job.jd)} ({words} words). Generate with:")
    print(f"  .venv/bin/python scripts/generate.py --job \"{job.name}\" --rank ... "
          f"--prefer ... --coursework ... --primary ...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
