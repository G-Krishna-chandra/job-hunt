#!/usr/bin/env python3
"""
Onboarding control: prove `make onboard` builds a working profile from a resume,
and prove it refuses before it invents.

onboard.py promises that `--answers file.json` replays recorded answers, "which is
how the flow is tested from a clean clone". This is that test. It runs the real
flow, all seven steps, against a throwaway profile named by JOB_HUNT_PROFILE, so
the profile in this checkout is never touched, and a clean clone with no profile
at all can run it.

The refusals print first, because a flow that can only be seen succeeding has not
been seen at all:

    1. a required answer nobody recorded stops the run and names the key, rather
       than defaulting a person's name
    2. a resume no entries can be read out of stops the master step, rather than
       proposing an empty master
    3. a tag outside {systems, ai_ml, fullstack, infra} stops the portfolio step
       and names the valid set, rather than quietly becoming fullstack
    4. a tag question nobody answered stops the run, rather than defaulting
    5. a recorded choice() answer outside the options stops the run the same way
       the interactive prompt would reject it, because a validation that only
       runs interactively does not run in the path that matters

Then the scripted run, and the asserts are on the artifacts: the identity in
profile.toml, paired entry markers in the master, provenance in the skills bank
with the 'nowhere' skill dropped, the renderer pin, a MEASURED fill floor, and a
gated sample application. Finally the same command runs again and every step
skips, which is the idempotence the docstring claims.

    .venv/bin/python tests/onboard_control.py

Exit codes: 0 all controls passed, 1 a control failed, 2 the runner itself failed.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
FIXTURES = os.path.join(HERE, "fixtures", "onboard")
SAMPLE_RESUME = os.path.join(FIXTURES, "sample-resume.md")
ANSWERS = os.path.join(FIXTURES, "answers.json")

ENTRY_IDS = ("widgetcorp", "queuedepth", "staticsite", "benchlogger")


def report(results, label, ok, detail=""):
    print(f"  {label:<38} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def onboard(profile, *argv, timeout=1800):
    """Run onboard.py against a throwaway profile, stdin closed so nothing can
    fall back to asking a person."""
    env = os.environ.copy()
    env["JOB_HUNT_PROFILE"] = profile
    return subprocess.run(
        [PY, os.path.join(ROOT, "scripts", "onboard.py"), *argv],
        capture_output=True, text=True, cwd=ROOT, env=env,
        stdin=subprocess.DEVNULL, timeout=timeout)


def file_hash(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def sections_of(master_text):
    """entry id -> the \\section it sits under."""
    out, cur = {}, None
    for line in master_text.splitlines():
        s = re.match(r"\s*\\section\{([^}]*)\}", line)
        if s:
            cur = s.group(1)
        m = re.match(r"%%\s*ENTRY:\s*(\S+)", line)
        if m:
            out[m.group(1)] = cur
    return out


def main():
    print("=" * 78)
    print("ONBOARD CONTROL: the seven step flow, refusals first")
    print("=" * 78)
    print()

    results = []
    real_profile = os.path.join(ROOT, "profile")
    before = {p: file_hash(os.path.join(real_profile, p))
              for p in ("profile.toml", "templates/master-resume.tex",
                        "content/portfolio.yaml", "writing-rules.toml")}

    tmp = tempfile.mkdtemp(prefix="onboard-control-")
    try:
        # ------------------------------------------------------------------
        # Refusal 1: a required answer nobody recorded. The Asker must stop and
        # name the key, because a flow that quietly defaults a person's name has
        # invented a person.
        # ------------------------------------------------------------------
        answers = json.load(open(ANSWERS))
        answers.pop("identity.full_name")
        gapped = os.path.join(tmp, "answers-without-a-name.json")
        json.dump(answers, open(gapped, "w"))
        proc = onboard(os.path.join(tmp, "p-refusal-1"),
                       "--only", "identity", "--answers", gapped,
                       "--resume", SAMPLE_RESUME)
        out = proc.stdout + proc.stderr
        report(results, "refuses a run with no recorded name",
               proc.returncode != 0 and "identity.full_name" in out,
               f"exit {proc.returncode}, names the key: "
               f"{'identity.full_name' in out}")

        # ------------------------------------------------------------------
        # Refusal 2: a resume no entries can be read out of. The master step must
        # stop rather than write a master with nothing in it.
        # ------------------------------------------------------------------
        thin = os.path.join(tmp, "thin.md")
        open(thin, "w", encoding="utf-8").write("Sample Person\n")
        proc = onboard(os.path.join(tmp, "p-refusal-2"),
                       "--only", "master", "--answers", ANSWERS,
                       "--resume", thin)
        report(results, "refuses a resume with no entries",
               proc.returncode != 0 and "no entries" in
               (proc.stdout + proc.stderr),
               f"exit {proc.returncode}")

        # ------------------------------------------------------------------
        # Refusal 3: a tag outside the engine's set. It must refuse and name the
        # four valid tags, never quietly become fullstack. The portfolio step
        # needs a master to read, so this runs against the example profile, whose
        # master ensure_profile copies in.
        # ------------------------------------------------------------------
        example_master = os.path.join(ROOT, "profile.example", "templates",
                                      "master-resume.tex")
        ex_ids = re.findall(r"%%\s*ENTRY:\s*(\S+)",
                            open(example_master, encoding="utf-8").read())
        first = next(i for i in ex_ids if i != "technologies")
        bad_tag = os.path.join(tmp, "answers-bad-tag.json")
        json.dump({f"portfolio.tags.{first}": "mechanical"}, open(bad_tag, "w"))
        proc = onboard(os.path.join(tmp, "p-refusal-3"),
                       "--only", "portfolio", "--answers", bad_tag)
        out = proc.stdout + proc.stderr
        report(results, "refuses an unrecognised tag, names the set",
               proc.returncode != 0 and "mechanical" in out
               and all(t in out for t in ("systems", "ai_ml", "fullstack",
                                          "infra"))
               and f"portfolio.tags.{first}" in out,
               f"exit {proc.returncode}, names mechanical and all four tags")

        # ------------------------------------------------------------------
        # Refusal 4: a tag question nobody answered. It used to default to
        # fullstack; now it must stop and name the key.
        # ------------------------------------------------------------------
        no_tags = os.path.join(tmp, "answers-empty.json")
        json.dump({}, open(no_tags, "w"))
        proc = onboard(os.path.join(tmp, "p-refusal-4"),
                       "--only", "portfolio", "--answers", no_tags)
        out = proc.stdout + proc.stderr
        report(results, "refuses an unanswered tag question",
               proc.returncode != 0 and f"portfolio.tags.{first}" in out,
               f"exit {proc.returncode}, names the key")

        # ------------------------------------------------------------------
        # Refusal 5: a recorded choice() answer outside the options. The answers
        # file is the path that matters, so it gets the same validation the
        # interactive prompt applies.
        # ------------------------------------------------------------------
        answers = json.load(open(ANSWERS))
        answers["master.section.widgetcorp"] = "Marketing"
        bad_choice = os.path.join(tmp, "answers-bad-choice.json")
        json.dump(answers, open(bad_choice, "w"))
        proc = onboard(os.path.join(tmp, "p-refusal-5"),
                       "--only", "master", "--answers", bad_choice,
                       "--resume", SAMPLE_RESUME)
        out = proc.stdout + proc.stderr
        report(results, "refuses a recorded invalid choice",
               proc.returncode != 0 and "Marketing" in out
               and "master.section.widgetcorp" in out
               and "Experience, Projects" in out,
               f"exit {proc.returncode}, names the answer and the options")

        # ------------------------------------------------------------------
        # The scripted run: all seven steps against recorded answers.
        # ------------------------------------------------------------------
        profile = os.path.join(tmp, "p-main")
        proc = onboard(profile, "--resume", SAMPLE_RESUME, "--answers", ANSWERS)
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-8:]
        if not report(results, "the full flow exits 0", proc.returncode == 0,
                      f"exit {proc.returncode}"):
            print()
            for l in tail:
                print(f"    {l}")

        # 0. the run states its scope before asking anything
        head = proc.stdout.split("1/7")[0]
        report(results, "the run states its scope up front",
               "SCOPE" in head and "software" in head
               and "listing feeds" in head,
               "software and adjacent technical roles, before step 1")

        def read(*parts):
            p = os.path.join(profile, *parts)
            return open(p, encoding="utf-8").read() if os.path.exists(p) else ""

        # 1. identity landed in profile.toml, exactly as recorded
        facts = read("profile.toml")
        report(results, "profile.toml carries the identity",
               'full_name = "Sample Person"' in facts
               and 'graduation = "June 2028"' in facts
               and "needs_citizenship_is_blocker = true" in facts,
               "name, graduation, and the citizenship blocker")

        # 2. the master holds paired markers, jobs under Experience
        master = read("templates", "master-resume.tex")
        opens = re.findall(r"%%\s*ENTRY:\s*(\S+)", master)
        closes = re.findall(r"%%\s*END ENTRY:\s*(\S+)", master)
        secs = sections_of(master)
        report(results, "entry markers are paired",
               sorted(opens) == sorted(closes)
               and set(ENTRY_IDS) <= set(opens) and "technologies" in opens,
               f"{len(opens)} entries, ids {', '.join(sorted(opens))}")
        report(results, "the job is pinned, the projects are not",
               secs.get("widgetcorp") == "Experience"
               and all(secs.get(i) == "Projects"
                       for i in ("queuedepth", "staticsite", "benchlogger")),
               "widgetcorp under Experience, the rest under Projects")
        report(results, "the master rendered and was locked",
               os.path.exists(os.path.join(profile, ".master-lock.json")),
               ".master-lock.json exists")

        # 3. the skills bank has provenance, and 'nowhere' removed the skill
        import yaml
        lib = yaml.safe_load(read("content", "portfolio.yaml")) or {}
        bank = {s["name"]: s for s in lib.get("skills_bank", [])}
        report(results, "skills carry used_in provenance",
               set(bank) == {"Python", "Rust"}
               and all(s["used_in"] and set(s["used_in"]) <= set(ENTRY_IDS)
                       for s in bank.values()),
               f"bank: {', '.join(sorted(bank)) or 'empty'}")
        report(results, "a 'nowhere' skill was dropped, and said so",
               "Kubernetes" not in bank and "Kubernetes" in proc.stdout,
               "Kubernetes is not in the bank and the run named it")

        # 4. the rules file was re-pointed at this person and this engine
        rules = read("writing-rules.toml")
        pin = re.search(r'(?ms)^\[renderer\].*?^version\s*=\s*"([^"]+)"', rules)
        report(results, "artifact filenames carry the name",
               "Sample Person's Resume.tex" in rules,
               'resume_tex = "Sample Person\'s Resume.tex"')
        report(results, "the renderer pin was measured here",
               bool(pin and pin.group(1).strip()),
               f"version {pin.group(1) if pin else 'MISSING'}")

        # 5. the fill floor is a measurement, not an inherited number. The floor
        #    step writes its MEASURED note directly above the assignment, so that
        #    is where it is asserted; the example's own commentary also says
        #    target_fill and must not satisfy this.
        floor = re.search(
            r"(?m)^# MEASURED[^\n]*\n(?:#[^\n]*\n)*target_fill\s*=\s*([0-9.]+)",
            rules)
        report(results, "target_fill measured from own subsets", bool(floor),
               f"target_fill = {floor.group(1) if floor else 'MISSING'}, "
               f"the MEASURED note sits above it")

        # 6. the sample application generated and its resume gated clean
        state = json.loads(read(".onboard-state.json") or "{}")
        report(results, "state says every step completed",
               set(state.get("done", [])) == {"identity", "master", "portfolio",
                                              "rules", "renderer", "floor",
                                              "demo"},
               f"done: {', '.join(state.get('done', [])) or 'none'}")
        report(results, "the demo resume gated clean",
               state.get("demo", {}).get("resume_clean") is True,
               f"demo: {state.get('demo')}")
        record = json.loads(read("job-content",
                                 "Sample Corp - Software Engineer Intern",
                                 "application.json") or "{}")
        report(results, "the demo folder has a record",
               record.get("company") == "Sample Corp",
               f"gate.result = {record.get('gate', {}).get('result')!r}")

        # 7. a question with no recorded answer is reported, not swallowed.
        #    identity.website is omitted from the fixture on purpose.
        report(results, "an unanswered question is reported",
               "QUESTIONS THAT TOOK A DEFAULT" in proc.stdout
               and "identity.website" in proc.stdout,
               "identity.website listed as a guess to check")

        # 8. running it again changes nothing and says so
        proc = onboard(profile, "--resume", SAMPLE_RESUME, "--answers", ANSWERS,
                       timeout=600)
        report(results, "a second run skips every step",
               proc.returncode == 0
               and proc.stdout.count("already done, skipping") == 7,
               f"exit {proc.returncode}, "
               f"{proc.stdout.count('already done, skipping')} of 7 skipped")

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The whole point of JOB_HUNT_PROFILE: the profile in this checkout, if there
    # is one, came through untouched.
    after = {p: file_hash(os.path.join(real_profile, p)) for p in before}
    if any(before.values()):
        report(results, "the real profile was not touched", before == after,
               "hashes unchanged")

    print()
    if all(results):
        print(f"ONBOARD CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"ONBOARD CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
