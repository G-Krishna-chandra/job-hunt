#!/usr/bin/env python3
"""
Take merged listing rows all the way to gated folders, on the existing scripts.

    python scripts/sources.py --days 7 --json /tmp/rows.json
    python scripts/run_sources.py --rows /tmp/rows.json --fetchable --limit 200

Fetch, eligibility, cap, generate, gate. Every step is a script this repo already
has, invoked the way a hand run invokes it, so nothing here can produce an artifact
by a route the gate has not seen.

CONTACTS ARE NOT PART OF THIS. Applying is what the user can do today and outreach
follows it, so a folder is finished here when it is gated and ready to submit. The
five-profile floor gates outreach, not applying, and a staffing pass comes later.

The selection a cut needs is derived from the feed's category rather than invented:
Data & ML/AI leads with the inference and pipeline work, Quant and Software lead
with the systems and backend work. It is a starting point that the queue page can
edit, not a judgment this script is claiming to have made well.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths                                            # noqa: E402
PY = sys.executable

# Boards fetch_jd can read. Everything else needs a human to paste the text, and
# guessing at a posting from its title is the one thing this loop never does.
FETCHABLE = ("greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com",
             "quantbot.com")

PLAN = {
    "Data & ML/AI": dict(primary="ai_ml", secondary="systems",
                         rank="homeability,technologies,mlcompiler,hackmarket,cris",
                         prefer="systems_ml,languages,data,infrastructure",
                         coursework="Data Structures \\& Algorithms, Probability \\& "
                                    "Statistics, Linear Algebra, Advanced "
                                    "Programming, Discrete Mathematics"),
    "Quant": dict(primary="systems", secondary="ai_ml",
                  rank="mlcompiler,technologies,hackmarket,homeability,cris",
                  prefer="languages,systems_ml,infrastructure,data",
                  coursework="Data Structures \\& Algorithms, Probability \\& "
                             "Statistics, Linear Algebra, Advanced Programming, "
                             "Discrete Mathematics"),
    "Software": dict(primary="fullstack", secondary="systems",
                     rank="hackmarket,technologies,homeability,mlcompiler,cris",
                     prefer="languages,infrastructure,data,systems_ml",
                     coursework="Data Structures \\& Algorithms, Advanced "
                                "Programming, Discrete Mathematics, Probability \\& "
                                "Statistics, Linear Algebra"),
}


def run(argv, timeout=600):
    return subprocess.run([PY] + argv, capture_output=True, text=True, cwd=ROOT,
                          timeout=timeout)


def fetchable(url):
    return any(h in (url or "") for h in FETCHABLE)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--rows", required=True)
    ap.add_argument("--fetchable", action="store_true",
                    help="only rows on a board fetch_jd can read")
    ap.add_argument("--limit", type=int)
    # Resolved under the PROFILE, not the repo root. job-content moved when the
    # engine and the profile were split, so the old default pointed at a
    # directory that does not exist and the run died after doing all the work.
    ap.add_argument("--out", default=None,
                    help="where to write the run summary; default is the "
                         "profile's job-content/_sources-run.json")
    args = ap.parse_args()

    import application
    import fit_check
    import run_cohort

    rows = json.load(open(args.rows, encoding="utf-8"))
    if args.fetchable:
        rows = [r for r in rows if fetchable(r.get("url"))]
    if args.limit:
        rows = rows[: args.limit]
    print(f"{len(rows)} row(s) to work\n", flush=True)

    results = []

    def record(row, state, detail):
        results.append({"company": row["company_name"], "title": row["title"],
                        "url": row["url"], "state": state, "detail": detail})
        print(f"  {state:<14} {row['company_name'][:20]:<21} "
              f"{row['title'][:44]}", flush=True)
        if state in ("failed", "gate refused", "off-target"):
            print(f"      {detail[:150]}", flush=True)

    for row in rows:
        job = application.Job.for_posting(row["company_name"], row["title"])
        if os.path.exists(job.record):
            record(row, "already", "a folder for this company and role exists")
            continue
        capped = application.cap_refusal(row["company_name"], folder=job.name)
        if capped:
            record(row, "capped", capped)
            continue
        try:
            text, err = run_cohort.fetch_jd(row["url"], retries=2)
        except Exception as exc:                          # noqa: BLE001
            text, err = None, f"{type(exc).__name__}: {exc}"
        if err:
            record(row, "fetch failed", err)
            continue
        drop = (run_cohort.location_eligibility(row.get("locations"))
                or run_cohort.eligibility(text))
        if drop:
            record(row, "ineligible", drop)
            continue

        # READ THE POSTING, not the feed's label for it. The label is a scraper's
        # guess from a title, and taking it as the classification is how a
        # reservoir engineering role at an oil company arrived tagged AI/ML/Data
        # and had a software resume tailored to it. Seven folders were deleted by
        # hand for this. An off-target posting stops here: no cut, no render, no
        # folder offered as ready. Both readings are recorded, because the
        # interesting number is how often they disagree.
        fit = fit_check.classify(text, row.get("category"))
        if fit["verdict"] == "off-target":
            record(row, "off-target",
                   f"{fit['reason']}; the feed called it "
                   f"{(row.get('category') or 'nothing')!r}")
            continue

        job.ensure()
        with open(job.jd, "w", encoding="utf-8") as f:
            f.write(text)
        rec = application.new_record(company=row["company_name"],
                                     role=row["title"], source_url=row["url"])
        rec["fit_read"] = {k: fit[k] for k in
                           ("verdict", "reason", "tech_groups", "domain_weight",
                            "words", "feed_label")}
        rec["listing"] = {"category": row.get("category"),
                          "source": row.get("source"),
                          "also_seen_in": row.get("also_seen_in"),
                          "sponsorship": row.get("sponsorship"),
                          "season": row.get("season"),
                          "locations": row.get("locations"),
                          "age_days_at_fetch": 0}
        job.write_record(rec)

        plan = PLAN.get(row.get("category")) or PLAN["Software"]
        proc = run([os.path.join(ROOT, "scripts", "generate.py"), "--job", job.name,
                    "--rank", plan["rank"], "--prefer", plan["prefer"],
                    "--coursework", plan["coursework"],
                    "--primary", plan["primary"],
                    "--secondary", plan["secondary"]])
        if proc.returncode != 0:
            record(row, "failed", (proc.stderr or proc.stdout).strip()[:300])
            continue
        # Snapshot immediately before each gate. The gate compares what a run wrote
        # against the snapshot, so one taken at the top of a batch makes every
        # folder generated since look like an unregistered write, and the whole
        # batch refuses for the crime of not being first.
        run([os.path.join(ROOT, "scripts", "apply_gate.py"), "--snapshot"])
        proc = run([os.path.join(ROOT, "scripts", "apply_gate.py"), "--run",
                    "--job", job.name])
        if proc.returncode != 0:
            tail = [l for l in (proc.stdout + proc.stderr).splitlines() if l.strip()]
            record(row, "gate refused", " | ".join(tail[-3:])[:300])
            continue
        record(row, "gated", "ready to submit")

    from collections import Counter
    print("\n" + "=" * 60)
    for state, n in Counter(r["state"] for r in results).most_common():
        print(f"  {state:<14} {n}")
    out = (os.path.join(ROOT, args.out) if args.out
           else profile_paths.profile_path("job-content", "_sources-run.json",
                                           required=False))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nwrote {profile_paths.rel_to_engine(out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
