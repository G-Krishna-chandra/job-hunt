#!/usr/bin/env python3
"""
Fit control: prove a posting that is not technical work is refused BEFORE a resume
is tailored to it, and prove the refusal can fail.

This exists because of seven folders. run_sources took the role category from the
listing feed, the feed called a reservoir engineering post at an oil company
`AI/ML/Data`, and the loop tailored a software resume to it, gated it, and filed it
as ready to submit. Six more like it followed. The label was a scraper's guess from
a title and nothing ever read the posting.

Each control is stated as the pair that matters. A checker that only ever says
off-target is as useless as one that never does, so an on-target posting must pass
and an off-target one must refuse, on the same code path.

THE WIRING IS CONTROLLED, NOT JUST THE CLASSIFIER. A correct verdict that nothing
acts on would have saved none of those seven folders, so the last controls drive
run_sources itself with the fetch stubbed and assert that an off-target row creates
no folder and never reaches generate.

    .venv/bin/python tests/fit_control.py

Exit codes: 0 all controls passed, 1 a control failed, 2 the runner itself failed.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
FIX = os.path.join(HERE, "fixtures", "fit")
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def report(results, label, ok, detail=""):
    print(f"  {label:<48} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def check(name, *args):
    proc = subprocess.run(
        [PY, os.path.join(ROOT, "scripts", "fit_check.py"),
         "--file", os.path.join(FIX, name), *args],
        capture_output=True, text=True, cwd=ROOT)
    return proc.returncode, proc.stdout + proc.stderr


def main():
    print("=" * 78)
    print("FIT CONTROL: the posting is read, not the label it arrived with")
    print("=" * 78)
    print()
    results = []

    # ------------------------------------------------------------------
    # 1 and 2. The pair. Same checker, same flags, opposite answers.
    # ------------------------------------------------------------------
    code, out = check("off_target_petroleum.md")
    report(results, "an off-target posting is REFUSED", code == 1
           and "OFF-TARGET" in out and "petroleum" in out,
           f"exit {code}, names the domain it is actually about")

    code, out = check("on_target_backend.md")
    report(results, "an on-target posting PASSES", code == 0
           and "ON-TARGET" in out,
           f"exit {code}, so the refusal is not unconditional")

    # 3. The second domain, because one fixture proves one pattern.
    code, out = check("off_target_people_ops.md")
    report(results, "a people-ops posting is REFUSED", code == 1
           and "people ops" in out, f"exit {code}")

    # ------------------------------------------------------------------
    # 4. A stub is not a refusal. Refusing on too little text would trade
    #    the bug that generated seven bad folders for a worse one that
    #    silently skipped good jobs whose postings are thin.
    # ------------------------------------------------------------------
    code, out = check("thin_stub.md")
    report(results, "a posting too thin to read does NOT refuse", code == 0
           and "UNCLEAR" in out, f"exit {code}, reported rather than refused")

    # ------------------------------------------------------------------
    # 5. The feed's label is reported beside the read, and disagreement is
    #    named. That is the number the user asked to be able to see.
    # ------------------------------------------------------------------
    code, out = check("off_target_petroleum.md", "--feed-label", "AI/ML/Data")
    report(results, "the feed's label prints, disagreement is named",
           "AI/ML/Data" in out and "DISAGREES" in out,
           "feed said AI/ML/Data, the read says off-target")

    code, out = check("on_target_backend.md", "--feed-label", "Software")
    report(results, "agreement is reported too", "agrees" in out,
           "so the field is not only written when it fails")

    # ------------------------------------------------------------------
    # 6. THE WIRING. run_sources itself, fetch stubbed, generate stubbed.
    #    An off-target row must create no folder and never reach generate.
    # ------------------------------------------------------------------
    import shutil
    tmp = os.path.join(tempfile.mkdtemp(prefix="fit-control-"), "profile")
    try:
        # A throwaway profile, seeded from the committed example the way
        # onboarding seeds a real one. A bare directory is not a profile: the
        # config it lacks is read before any row is looked at, so the run dies
        # before reaching the guard and every assertion below passes vacuously.
        shutil.copytree(os.path.join(ROOT, "profile.example"), tmp)
        env = dict(os.environ, JOB_HUNT_PROFILE=tmp)
        os.makedirs(os.path.join(tmp, "job-content"), exist_ok=True)
        rows = [{"company_name": "Example Energy", "title": "Reservoir Engineer Intern",
                 "url": "https://boards.greenhouse.io/x/jobs/1", "category": "AI/ML/Data"},
                {"company_name": "Example Systems", "title": "Backend Software Engineer Intern",
                 "url": "https://boards.greenhouse.io/x/jobs/2", "category": "AI/ML/Data"}]
        rows_path = os.path.join(tmp, "rows.json")
        with open(rows_path, "w") as f:
            json.dump(rows, f)
        driver = os.path.join(tmp, "drive.py")
        with open(driver, "w") as f:
            f.write(f'''
import json, os, sys
sys.path.insert(0, {os.path.join(ROOT, "scripts")!r})
import run_cohort, run_sources
FIX = {FIX!r}
def fake_fetch(url, retries=2):
    name = "off_target_petroleum.md" if url.endswith("1") else "on_target_backend.md"
    return open(os.path.join(FIX, name), encoding="utf-8").read(), None
run_cohort.fetch_jd = fake_fetch
CALLS = []
def fake_run(argv, timeout=600):
    # run_sources.run prepends the interpreter itself, so argv[0] IS the script.
    CALLS.append(os.path.basename(argv[0]))
    class P: returncode = 0; stdout = "GATE: PASSED"; stderr = ""
    return P()
run_sources.run = fake_run
sys.argv = ["run_sources", "--rows", {rows_path!r}]
run_sources.main()
print("GENERATE_CALLS=" + ",".join(CALLS))
''')
        proc = subprocess.run([PY, driver], capture_output=True, text=True,
                              cwd=ROOT, env=env)
        out = proc.stdout + proc.stderr
        made = os.path.isdir(os.path.join(tmp, "job-content",
                                          "Example Energy - Reservoir Engineer Intern"))
        report(results, "off-target row creates NO folder", not made,
               "nothing was written for it" if not made else "a folder exists")
        report(results, "off-target row is reported as off-target",
               "off-target" in out, "and the feed's label is named in the line")
        kept = os.path.isdir(os.path.join(
            tmp, "job-content", "Example Systems - Backend Software Engineer Intern"))
        report(results, "the on-target row in the same run DOES proceed", kept,
               "so the guard is selective, not a stop-everything")
        gen = [l for l in out.splitlines() if l.startswith("GENERATE_CALLS=")]
        calls = gen[0].split("=", 1)[1] if gen else ""
        report(results, "generate ran once, for the on-target row only",
               calls.count("generate.py") == 1,
               f"calls: {calls or 'none'}")
    finally:
        shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)

    print()
    if all(results):
        print(f"FIT CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"FIT CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
