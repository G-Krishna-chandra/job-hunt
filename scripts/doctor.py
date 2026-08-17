#!/usr/bin/env python3
"""What is configured, what is not, and what to do about each.

One command whose output someone stuck can read. It changes nothing.

Every line is a fact with a verdict, not a traceback: a missing profile, an
unfilled field and a failing suite are all ordinary states on the way to a working
setup, and none of them should arrive as a stack trace.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths  # noqa: E402

OK, WARN, BAD = "ok  ", "note", "MISS"

# Strings that mean a field is still the shipped dummy rather than someone's data.
EXAMPLE_MARKERS = ("Your Full Name", "you@example.edu", "Your University",
                   "yourhandle", "+1 555 0100", "Example Company",
                   "Example Parser", "Example Pipeline")


def row(state, label, detail=""):
    print(f"  [{state}] {label:<34} {detail}")


def check_tex(findings):
    import shutil
    if not shutil.which("pdflatex"):
        row(BAD, "pdflatex", "not installed; run make setup for the command")
        findings.append("pdflatex missing: nothing can render")
        return
    try:
        out = subprocess.run(["pdflatex", "--version"], capture_output=True,
                             text=True, timeout=30).stdout.splitlines()[0]
    except Exception as exc:                                    # noqa: BLE001
        row(WARN, "pdflatex", f"found but not readable: {exc}")
        return
    # The gate asserts the engine matches the pin, so report the comparison here
    # rather than letting a first render fail with it.
    pin = None
    try:
        cfg = _config()
        pin = ((cfg.get("render") or {}).get("engine")
               or (cfg.get("renderer") or {}).get("engine"))
    except Exception:                                           # noqa: BLE001
        pass
    row(OK, "pdflatex", out)
    if pin:
        row(OK if pin.split()[0] in out else WARN, "engine pin", f"config says {pin}")


def _config():
    import tomllib
    with open(profile_paths.config_path(), "rb") as f:
        return tomllib.load(f)


def check_profile(findings):
    target = profile_paths.profile_dir(required=False)
    rel = profile_paths.rel_to_engine(target)
    if not os.path.isdir(target):
        row(BAD, "profile directory", f"{rel}/ does not exist; run make setup")
        findings.append("no profile: run make setup")
        return False
    row(OK, "profile directory", rel + "/")

    wanted = [("writing-rules.toml", True), ("profile.toml", True),
              ("templates/master-resume.tex", True),
              ("content/portfolio.yaml", True),
              ("content/contacts.yaml", False), (".env", False)]
    for rel_path, required in wanted:
        path = os.path.join(target, rel_path)
        if os.path.exists(path):
            row(OK, rel_path, f"{os.path.getsize(path)} bytes")
        elif required:
            row(BAD, rel_path, "missing; run make setup")
            findings.append(f"{rel_path} missing")
        else:
            row(WARN, rel_path, "absent, which is fine until you need it")

    # filled in, or still the shipped dummy
    for rel_path in ("profile.toml", "templates/master-resume.tex",
                     "content/portfolio.yaml"):
        path = os.path.join(target, rel_path)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            body = f.read()
        hits = sorted({m for m in EXAMPLE_MARKERS if m in body})
        if hits:
            row(WARN, f"{rel_path} content",
                "still example: " + ", ".join(hits[:3])
                + ("..." if len(hits) > 3 else ""))
            findings.append(f"{rel_path} is still example content")
        else:
            row(OK, f"{rel_path} content", "filled in")
    return True


def check_env(findings):
    path = profile_paths.env_path(required=False)
    if not os.path.exists(path):
        row(WARN, ".env", "absent: outreach still runs, addresses stay guesses")
        return
    keys = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                keys[k.strip()] = v.strip()
    for name, effect in (("GITHUB_TOKEN", "raises the GitHub rate limit"),
                         ("HUNTER_API_KEY", "enables address verification")):
        if keys.get(name):
            row(OK, name, "set")
        else:
            row(WARN, name, f"not set: {effect}")


def check_entry_pairing(findings):
    """Ids in the library must match the markers in the master resume.

    Mismatch is the single most common way a first tailored resume comes out wrong,
    and the failure is confusing: a cut silently keeps nothing.
    """
    import re
    master = profile_paths.profile_path("templates", "master-resume.tex",
                                        required=False)
    lib = profile_paths.profile_path("content", "portfolio.yaml", required=False)
    if not (os.path.exists(master) and os.path.exists(lib)):
        return
    tex_ids = set(re.findall(r"%% ENTRY: (\S+)", open(master, encoding="utf-8").read()))
    try:
        import yaml
        d = yaml.safe_load(open(lib, encoding="utf-8")) or {}
    except Exception as exc:                                    # noqa: BLE001
        row(BAD, "portfolio.yaml", f"does not parse: {exc}")
        findings.append("portfolio.yaml does not parse")
        return
    lib_ids = {e.get("id") for e in (d.get("experience") or []) + (d.get("projects") or [])}
    lib_ids.discard(None)
    # One direction only. The library is deliberately a SUPERSET: it holds things
    # that are not currently on the resume, which is the point of a content library.
    # A master entry with no library entry is the defect, because nothing tags it,
    # so selection cannot reason about it and not-ready-entry cannot see it.
    only_tex = tex_ids - lib_ids - {"technologies"}
    if not only_tex:
        extra = len(lib_ids - tex_ids)
        row(OK, "entry ids", f"{len(tex_ids)} in the master, all paired"
                             + (f"; {extra} more in the library" if extra else ""))
    else:
        row(WARN, "entry ids",
            "in the master with no library entry: " + ", ".join(sorted(only_tex)))
        findings.append("master resume entries missing from portfolio.yaml: "
                        + ", ".join(sorted(only_tex)))


def check_suites(findings, run_suites):
    if not run_suites:
        row(WARN, "suites", "skipped; run make doctor SUITES=1 to include them")
        return
    for label, argv in (("lint", [sys.executable, "scripts/lint_writing.py"]),
                        ("negative controls",
                         [sys.executable, "tests/negative_control.py"])):
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT,
                                  timeout=1800)
        except Exception as exc:                                # noqa: BLE001
            row(BAD, label, str(exc)[:60])
            findings.append(f"{label} could not run")
            continue
        if proc.returncode == 0:
            row(OK, label, "passes")
        else:
            tail = [l for l in (proc.stdout + proc.stderr).splitlines() if l.strip()]
            row(BAD, label, (tail[-1] if tail else "failed")[:64])
            findings.append(f"{label} fails")


def main():
    run_suites = os.environ.get("SUITES") not in (None, "", "0")
    print("=" * 72)
    print("DOCTOR")
    print("=" * 72)
    findings = []
    print("\n  toolchain")
    check_tex(findings)
    print("\n  profile")
    ok = check_profile(findings)
    if ok:
        check_entry_pairing(findings)
        print("\n  keys")
        check_env(findings)
    print("\n  checks")
    check_suites(findings, run_suites)

    print()
    print("-" * 72)
    if not findings:
        print("  Nothing outstanding. `make queue` serves the work queue.")
        return 0
    print(f"  {len(findings)} thing(s) to deal with:")
    for f in findings:
        print(f"    - {f}")
    print()
    print("  A `note` above is not a failure. Example content and absent keys are")
    print("  normal until you get to them; a MISS is what stops a run.")
    # Reporting is the job. A doctor that exits non-zero on an unfilled optional
    # field would make `make doctor` unusable in exactly the situation it exists for.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
