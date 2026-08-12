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
LINTER = os.path.join(ROOT, "scripts", "lint_writing.py")
TEMPLATE = os.path.join(ROOT, "templates", "master-resume.tex")
SNAPSHOT = os.path.join(ROOT, ".apply-snapshot.json")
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
        with open(os.path.join(ROOT, "writing-rules.toml"), "rb") as f:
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


def take_snapshot():
    snap = {rel: sha(path) for rel, path in walk(ROOT)}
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
    now = {rel: sha(path) for rel, path in walk(ROOT)}
    return sorted([rel for rel, digest in now.items() if before.get(rel) != digest])


# --- checks ---------------------------------------------------------------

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
    """The master a tailored resume was cut from must be the committed master.

    The claim is weaker than the Typst one it replaces, and the difference is worth
    stating. That version asserted content never reached .typ source, which is what
    made the markup transform table safe for resume copy. The .tex master holds
    final wording AS markup, so that guarantee is not available at any price and
    tex-markup-shorthand checks the copy directly instead. What is left still earns
    its place: a cut taken from an uncommitted master is an artifact the repo cannot
    reproduce, and the tailored file alone does not record which master it came
    from."""
    proc = subprocess.run(
        ["git", "-C", ROOT, "show", "HEAD:templates/master-resume.tex"],
        capture_output=True)
    if proc.returncode != 0:
        return [f"template-identity  cannot read the committed template from git: "
                f"{proc.stderr.decode().strip()}"]
    committed = hashlib.sha256(proc.stdout).hexdigest()
    if committed != sha(TEMPLATE):
        return [
            "template-identity  templates/master-resume.tex differs from the "
            "committed copy.\n"
            "      A cut taken from an uncommitted master cannot be reproduced from the\n"
            "      repo. If the edit is deliberate, commit it and cut again."
        ]
    return []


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
    .log next to its output and resumes/ is an artifact directory whose contents the
    registry check reads.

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
    src = os.path.abspath(tex_path)
    work = tempfile.mkdtemp(prefix="apply-gate-render-")
    try:
        proc = subprocess.run(
            [engine, "-interaction=nonstopmode", "-halt-on-error",
             "-output-directory", work, src],
            capture_output=True, text=True)
        built = os.path.join(work, os.path.splitext(os.path.basename(src))[0] + ".pdf")
        if proc.returncode != 0 or not os.path.exists(built):
            return None, "\n".join(proc.stdout.splitlines()[-15:])
        out_pdf = os.path.splitext(src)[0] + ".pdf"
        shutil.copyfile(built, out_pdf)
        return out_pdf, None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_linter(paths, label):
    """Exit 2 means the checks never ran. That is a refusal, not a pass."""
    proc = subprocess.run([sys.executable, LINTER, "--paths", *paths],
                          capture_output=True, text=True)
    if proc.returncode == 2:
        return [f"linter-error-is-refusal  the linter exited 2 while linting {label}, "
                f"so its checks never ran:\n      {proc.stderr.strip()}"], proc.returncode
    return [l for l in proc.stdout.splitlines() if l.strip()], proc.returncode


def gate(args):
    cfg = load_config()
    produced = changed_since_snapshot()
    refusals = []

    print("gate: files this run produced")
    for rel in produced:
        print(f"  {rel}")
    if not produced:
        print("  (none)")

    reg_findings, scoped = check_registry(cfg, produced)
    refusals += reg_findings

    # 1. lint the generated sources, including deliberately gitignored ones
    sources = [os.path.join(ROOT, r) for r, s in scoped.items() if s == "source"]
    if args.outreach and os.path.abspath(args.outreach) not in sources:
        sources.append(os.path.abspath(args.outreach))
    if sources:
        out, code = run_linter(sources, "generated sources")
        if code != 0:
            refusals += out
        print(f"gate: linted {len(sources)} generated source file(s), "
              f"{'refused' if code else 'clean'}")

    # 1b. the .tex path: lint the source, then render it and lint what it renders
    if args.resume_tex:
        out, code = run_linter([os.path.abspath(args.resume_tex)], "the tailored .tex")
        if code != 0:
            refusals += out
        print(f"gate: linted {os.path.relpath(args.resume_tex, ROOT)}, "
              f"{'refused' if code else 'clean'}")

    # 2. the template must be the committed one before anything is rendered
    refusals += check_template_identity()

    # 3. render, and remember exactly what was produced
    rendered = []
    if args.resume_tex:
        out_pdf, err = render_tex(args.resume_tex)
        if err:
            refusals.append(f"render failed:\n      {err}")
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
    ap.add_argument("--outreach", help="outreach draft to lint, gitignored or not")
    ap.add_argument("--test-swap-with", help=argparse.SUPPRESS)  # control only
    args = ap.parse_args()

    try:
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
