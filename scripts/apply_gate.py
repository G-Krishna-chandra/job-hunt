#!/usr/bin/env python3
"""
The /apply gate. Nothing is presented as ready to send until this exits 0.

Order of operations, which is the whole point:

    snapshot -> generate -> lint sources -> render -> lint the FRESH artifacts -> present

Run it in two steps, around generation:

    python scripts/apply_gate.py --snapshot
    ...cut the tailored .tex, draft the outreach, add the tracker row...
    python scripts/apply_gate.py --run --resume-tex resumes/X.tex --outreach outreach/X.md

--resume-tex is linted as source, then rendered with pdflatex and linted again as a
PDF. It stopped at source while no engine was installed, which was recorded as
tex-pdf-unchecked and printed as four NOT CHECKED rule names on every run.

What it refuses on:

  unregistered-artifact    a file was written that writing-rules.toml does not register
  template-identity        the master this was cut from is not the committed master
  renderer-version         the engine is not the one the transform table was measured on
  stale-artifact           the PDF linted is not the one this run rendered
  linter-error-is-refusal  the linter exited 2, so its checks never ran
  any lint violation       in a generated source file or in the rendered PDF

Exit codes: 0 ready to present, 1 refused, 2 the gate itself failed.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths  # noqa: E402

LINTER = os.path.join(ROOT, "scripts", "lint_writing.py")
TEMPLATE = profile_paths.profile_path("templates", "master-resume.tex",
                                      required=False)
SNAPSHOT = profile_paths.profile_path(".apply-snapshot.json", required=False)
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "tests"}


class GateError(Exception):
    """The gate could not do its job. Exit 2, never a silent pass."""


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_config():
    import tomllib
    try:
        with open(profile_paths.config_path(), "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise GateError(f"cannot read writing-rules.toml, so no check can run: {e}")


def walk(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if rel.startswith(".apply-snapshot"):
                continue
            yield rel, path


def data_root():
    """What a run can produce. Only profile artifacts, so only the profile is
    walked: walking the engine too would make every registry pattern miss, since
    they are written relative to the profile."""
    return profile_paths.profile_dir(required=False)


def take_snapshot():
    snap = {rel: sha(path) for rel, path in walk(data_root())}
    with open(SNAPSHOT, "w") as f:
        json.dump(snap, f, indent=0, sort_keys=True)
    return snap


def changed_since_snapshot():
    if not os.path.exists(SNAPSHOT):
        raise GateError(
            "no snapshot: run `python scripts/apply_gate.py --snapshot` before "
            "generating, so the gate can tell what this run produced"
        )
    with open(SNAPSHOT) as f:
        before = json.load(f)
    now = {rel: sha(path) for rel, path in walk(data_root())}
    return sorted([rel for rel, digest in now.items() if before.get(rel) != digest])


# --- checks ---------------------------------------------------------------

def check_registry_covers_job_folder(cfg):
    """Every filename [job_folder] names must be covered by a registry pattern.

    The registry names each per job file exactly rather than globbing
    job-content/*/*.tex, so a stray .tex dropped in a job folder still fails closed.
    The cost of naming them twice is that the two lists can drift, so they are
    checked against each other instead of trusted."""
    jf = cfg.get("job_folder", {})
    if not jf:
        return []
    patterns = [e["pattern"] for e in cfg.get("artifacts", {}).get("registry", [])]
    root = jf.get("root", "job-content")
    missing = []
    for key, name in sorted(jf.items()):
        if key == "root":
            continue
        probe = f"{root}/Some Company - Some Role/{name}"
        if not any(fnmatch.fnmatch(probe, p) for p in patterns):
            missing.append(f"{key} = {name!r}")
    if missing:
        return [
            "unregistered-artifact  [job_folder] names files the registry does not "
            "cover:\n      " + "\n      ".join(missing) +
            "\n      Add an [[artifacts.registry]] entry for each, or stop emitting it."
        ]
    return []


def check_registry_is_unique(cfg):
    """No pattern registered twice.

    resumes/*.tex was registered identically at two places for a while. It was
    harmless, because the first match wins and both said the same thing, and it is
    exactly the duplication this config exists to remove: two entries for one
    artifact are two places to edit and one place to forget.
    """
    seen, dupes = {}, []
    for entry in cfg.get("artifacts", {}).get("registry", []):
        pattern = entry["pattern"]
        if pattern in seen:
            dupes.append(pattern)
        seen[pattern] = entry
    if dupes:
        return ["unregistered-artifact  writing-rules.toml registers these patterns "
                "more than once:\n      " + "\n      ".join(sorted(set(dupes))) +
                "\n      One artifact, one entry."]
    return []


def check_registry(cfg, produced):
    """Fail closed: anything this run wrote must be a registered artifact."""
    registry = cfg.get("artifacts", {}).get("registry", [])
    findings, scoped = [], {}
    for rel in produced:
        match = next((e for e in registry if fnmatch.fnmatch(rel, e["pattern"])), None)
        if match is None:
            findings.append(
                f"unregistered-artifact  {rel}\n"
                f"      this run wrote it and writing-rules.toml does not register it.\n"
                f"      Add an [[artifacts.registry]] entry naming its lint scope, or "
                f"do not write it."
            )
        else:
            scoped[rel] = match["scope"]
    return findings, scoped


def check_template_identity():
    """The master a tailored resume was cut from must be the one recorded here.

    The claim is weaker than the Typst one it replaces, and the difference is worth
    stating. That version asserted content never reached .typ source, which is what
    made the markup transform table safe for resume copy. The .tex master holds
    final wording AS markup, so that guarantee is not available at any price and
    tex-markup-shorthand checks the copy directly instead. What is left still earns
    its place: a cut taken from an unrecorded master is an artifact that cannot be
    reproduced, and the tailored file alone does not record which master it came
    from.

    It used to read the master out of git HEAD. It cannot any more, and the reason
    is deliberate rather than incidental: the master holds one person's real resume,
    so it lives in the profile and the profile is never committed. Git is therefore
    not available as the record of "the master as it was meant to be", and asking it
    would make this check fail for everyone, on every run, forever.

    The lock replaces it exactly. Editing the master and cutting again refuses until
    the edit is recorded, which is the same discipline the commit used to impose,
    and the same one sentence fix: `make lock-master`.
    """
    lock = profile_paths.profile_path(".master-lock.json", required=False)
    if not os.path.exists(TEMPLATE):
        return [f"template-identity  no master resume at {TEMPLATE}.\n"
                f"      Run make setup, then fill it in."]
    current = sha(TEMPLATE)
    if not os.path.exists(lock):
        return [
            "template-identity  the master resume is not recorded, so a cut from it\n"
            "      cannot be shown to be reproducible.\n"
            "      Record it with:  make lock-master"
        ]
    try:
        with open(lock) as f:
            recorded = json.load(f).get("sha256")
    except (OSError, json.JSONDecodeError) as e:
        return [f"template-identity  cannot read {lock}: {e}"]
    if recorded != current:
        return [
            "template-identity  the master resume differs from the recorded copy.\n"
            "      A cut taken from an unrecorded master cannot be reproduced. If the\n"
            "      edit is deliberate, record it with `make lock-master` and cut again."
        ]
    return []


def lock_master():
    """Record the master as it stands. Deliberate, never automatic."""
    if not os.path.exists(TEMPLATE):
        raise GateError(f"no master resume at {TEMPLATE}")
    path = profile_paths.profile_path(".master-lock.json", required=False)
    import datetime
    with open(path, "w") as f:
        json.dump({"sha256": sha(TEMPLATE),
                   "locked_at": datetime.datetime.now().isoformat(timespec="seconds"),
                   "note": "The master a tailored resume must be cut from. Written by "
                           "make lock-master."}, f, indent=2)
    print(f"recorded {profile_paths.rel_to_engine(TEMPLATE)}\n  sha256 {sha(TEMPLATE)}")
    return 0



def assert_renderer_pinned(engine):
    """The transform table in writing-rules.toml is only true of the engine it was
    measured on, so a render against an unmeasured version refuses. Carried over
    from the Typst path, where the same pin lived in the builder that is now gone;
    an engine upgrade quietly changing a substitution is the reintroduction path
    this repo exists to close."""
    pin = load_config().get("renderer", {})
    want = pin.get("version")
    if not want:
        return
    proc = subprocess.run([engine, "--version"], capture_output=True, text=True)
    have = proc.stdout.splitlines()[0] if proc.stdout else ""
    if want not in have:
        raise GateError(
            f"renderer version mismatch: pinned to {pin.get('engine')} {want} in "
            f"writing-rules.toml, and `{engine} --version` reports:\n"
            f"      {have.strip() or '(nothing)'}\n"
            f"      The transforms were characterized on {want} on "
            f"{pin.get('characterized')}. Re-run {pin.get('fixture')} against the "
            f"installed engine, confirm the table still holds, then move the pin."
        )


def render_tex(tex_path):
    """Compile the tailored .tex and put the PDF beside it. -> (pdf path, error).

    Rendered in a scratch directory and copied in, because pdflatex writes .aux and
    .log next to its output and a job folder's contents are read by the registry
    check, which fails closed on anything it does not recognise.

    A missing engine is a gate failure, not a refusal with a note. This path stopped
    at source for a day under tex-pdf-unchecked, with the four PDF rules printed as
    NOT CHECKED every run. Printing that again while an engine is installed would be
    the gate lying about its own coverage.
    """
    engine = shutil.which("pdflatex")
    if not engine:
        raise GateError(
            "no pdflatex on PATH, so the tailored .tex cannot be rendered and "
            "pdf-banned-codepoint, pdf-unknown-non-ascii, resume-one-page, and "
            "resume-page-fill cannot run against it. Install BasicTeX and re-run."
        )
    assert_renderer_pinned(engine)
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import application
    # Rendering goes through application.render_pdf, which copies the source to a
    # plain name in a scratch directory first. The recipient facing filenames hold a
    # space and an apostrophe, and TeX mishandles both in its own file parsing,
    # where shell quoting cannot help.
    return application.render_pdf(tex_path)


def record_result(job, refusals, rendered):
    """Write the gate verdict and the measured page count and fill into the job's
    application.json, so the record says what was actually checked rather than what
    was intended. A refused run is recorded as refused, not left at the last pass."""
    import datetime
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import pdf_text
    record = job.read_record()
    if not record:
        return
    record.setdefault("gate", {})
    record["gate"]["result"] = "refused" if refusals else "passed"
    record["gate"]["at"] = datetime.datetime.now().replace(microsecond=0).isoformat()
    for path, _digest in rendered:
        if os.path.abspath(path) != os.path.abspath(job.resume_pdf):
            continue
        try:
            record.setdefault("resume", {})["pages"] = pdf_text.page_count(path)
            record["resume"]["fill"] = round(pdf_text.page_fill(path), 4)
        except pdf_text.PdfTextError:
            pass                      # the lint above already refused on this file
    job.write_record(record)


def run_linter(paths, label):
    """Exit 2 means the checks never ran. That is a refusal, not a pass."""
    proc = subprocess.run([sys.executable, LINTER, "--paths", *paths],
                          capture_output=True, text=True)
    if proc.returncode == 2:
        return [f"linter-error-is-refusal  the linter exited 2 while linting {label}, "
                f"so its checks never ran:\n      {proc.stderr.strip()}"], proc.returncode
    return [l for l in proc.stdout.splitlines() if l.strip()], proc.returncode


def resolve_job(args, cfg):
    """--job names a folder under job-content/. It expands to every artifact in it,
    so a run cannot check the resume and quietly skip the cover letter beside it."""
    if not args.job:
        return None
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import application
    job = application.Job(args.job, cfg)
    if not os.path.isdir(job.dir):
        raise GateError(f"no such job folder: {job.rel(job.dir)}")
    return job


def gate(args):
    cfg = load_config()
    job = resolve_job(args, cfg)
    produced = changed_since_snapshot()
    refusals = []

    tex_targets = []
    source_targets = []
    if job:
        for path in (job.resume_tex, job.cover_tex):
            if os.path.exists(path):
                tex_targets.append(path)
        for path in (job.outreach, job.record, job.questions):
            if os.path.exists(path):
                source_targets.append(path)
        if os.path.exists(job.jd):
            # Registered with scope "input" and deliberately not linted. Said out
            # loud every run, because a file the gate skips should never be a file
            # the gate is silent about.
            print(f"gate: {job.rel(job.jd)} is scope input, fetched verbatim from "
                  f"the employer, not linted")
        if not os.path.exists(job.resume_tex):
            refusals.append(
                f"missing-artifact  {job.rel(job.resume_tex)} does not exist.\n"
                f"      A job folder without a resume is not an application."
            )
    if args.resume_tex:
        tex_targets.append(os.path.abspath(args.resume_tex))

    print("gate: files this run produced")
    for rel in produced:
        print(f"  {rel}")
    if not produced:
        print("  (none)")

    refusals += check_registry_is_unique(cfg)
    refusals += check_registry_covers_job_folder(cfg)
    reg_findings, scoped = check_registry(cfg, produced)
    refusals += reg_findings

    # 1. lint the generated sources, including deliberately gitignored ones
    sources = [os.path.join(data_root(), r) for r, s in scoped.items() if s == "source"]
    if args.outreach and os.path.abspath(args.outreach) not in sources:
        sources.append(os.path.abspath(args.outreach))
    for path in source_targets:
        if path not in sources:
            sources.append(path)
    if sources:
        out, code = run_linter(sources, "generated sources")
        if code != 0:
            refusals += out
        print(f"gate: linted {len(sources)} generated source file(s), "
              f"{'refused' if code else 'clean'}")

    # 1b. the .tex artifacts: lint the source, then render and lint what it renders
    for path in tex_targets:
        out, code = run_linter([path], os.path.basename(path))
        if code != 0:
            refusals += out
        print(f"gate: linted {os.path.relpath(path, ROOT)}, "
              f"{'refused' if code else 'clean'}")

    # 2. the template must be the committed one before anything is rendered
    refusals += check_template_identity()

    # 3. render, and remember exactly what was produced
    rendered = []
    for path in tex_targets:
        out_pdf, err = render_tex(path)
        if err:
            refusals.append(f"render failed for {os.path.relpath(path, ROOT)}:"
                            f"\n      {err}")
        else:
            rendered.append((out_pdf, sha(out_pdf)))

    for out_pdf, digest in rendered:
        if args.test_swap_with:
            # Test only. Simulates the subtle failure this check exists for:
            # a previous run's PDF sitting where the fresh one should be.
            shutil.copyfile(args.test_swap_with, out_pdf)
        print(f"gate: rendered {os.path.relpath(out_pdf, ROOT)} sha {digest[:12]}")

    # 4. lint the FRESH artifact, and prove it is the one just rendered
    for path, at_render in rendered:
        if not os.path.exists(path):
            refusals.append(f"stale-artifact  {path} vanished between render and lint")
            continue
        at_lint = sha(path)
        if at_lint != at_render:
            refusals.append(
                f"stale-artifact  {os.path.relpath(path, ROOT)} changed between "
                f"render and lint\n"
                f"      rendered sha {at_render[:12]}, linted sha {at_lint[:12]}.\n"
                f"      The file checked is not the file this run produced."
            )
            continue
        print(f"gate: artifact identity confirmed, sha {at_lint[:12]} "
              f"unchanged from render to lint")
        out, code = run_linter([path], "the rendered PDF")
        if code != 0:
            refusals += out
        print(f"gate: linted {os.path.relpath(path, ROOT)}, "
              f"{'refused' if code else 'clean'}")

    if job:
        record_result(job, refusals, rendered)

    print()
    if refusals:
        print("=" * 72)
        print(f"GATE: REFUSED ({len(refusals)} reason(s)). Nothing is ready to send.")
        print("=" * 72)
        for r in refusals:
            print(f"  {r}")
        return 1
    print("=" * 72)
    print("GATE: PASSED. Artifacts are staged and ready for review.")
    print("=" * 72)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--snapshot", action="store_true",
                    help="record repo state before generation")
    ap.add_argument("--run", action="store_true", help="gate what was generated")
    ap.add_argument("--resume-tex",
                    help="tailored .tex from scripts/cut_resume.py; linted as source, "
                         "then rendered with pdflatex and linted as a PDF")
    ap.add_argument("--job",
                    help="job folder name under job-content/, gates every artifact "
                         "in it: resume, cover letter, outreach, JD, and record")
    ap.add_argument("--outreach", help="outreach draft to lint, gitignored or not")
    ap.add_argument("--lock-master", action="store_true",
                    help="record the master resume as the one cuts must come from")
    ap.add_argument("--test-swap-with", help=argparse.SUPPRESS)  # control only
    args = ap.parse_args()

    try:
        if args.lock_master:
            return lock_master()
        if args.snapshot:
            snap = take_snapshot()
            print(f"snapshot: {len(snap)} files recorded")
            return 0
        if not args.run:
            ap.error("pass --snapshot or --run")
        return gate(args)
    except GateError as e:
        print(f"apply_gate: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
