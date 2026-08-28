#!/usr/bin/env python3
"""
Purge control: prove the wrap-normalised check catches what a literal one misses.

This control exists because of two failures, both found by sweeping a clone of
what had actually been published after every local check reported zero.

FIRST, a third party's address survived a purge because it was split across two
comment lines:

    # ...takes commits from outside the company. nobody@
    # example.invalid committed to a public repo...

The whole address never appears as a string, so a literal search is clean while
the address is readable to anyone who opens the file.

SECOND, that address was never a contact. It belonged to a commit author the
outreach step had considered and rejected, so the term list, which is built from
recorded people, could never have named it. A check that only searches known
terms cannot find what nobody thought to list, so secret SHAPES are searched too.

The lesson is not "grep harder". It is that a purge cannot be declared complete
on a literal search over known names, and that claim now has a check behind it,
and the check has fixtures proving it can fail.

Each control below is stated as the pair that matters: the literal search says
CLEAN and the normalised search FINDS it. A fixture that only proved the second
half would not show that the first half is insufficient, which is the whole
point.

    .venv/bin/python tests/purge_control.py

Exit codes: 0 all controls passed, 1 a control failed, 2 the runner itself failed.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
CHECK = os.path.join(ROOT, "scripts", "purge_check.py")
FIX = os.path.join(HERE, "fixtures", "purge")
TERMS = os.path.join(FIX, "terms.txt")


def report(results, label, ok, detail=""):
    print(f"  {label:<46} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def run_staged(repo, message=None):
    """The hook's own code path: the staged diff, with the fixture term list."""
    argv = [PY, CHECK, "--terms", TERMS, "--repo", repo, "--staged"]
    if message:
        argv += ["--message", message]
    proc = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT)
    return proc.returncode, proc.stdout + proc.stderr


def run(*paths, literal_only=False):
    """-> (exit code, output) from the checker over the given fixture files."""
    argv = [PY, CHECK, "--terms", TERMS, "--paths", *paths]
    if literal_only:
        argv.append("--literal-only")
    proc = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT)
    return proc.returncode, proc.stdout + proc.stderr


def main():
    print("=" * 78)
    print("PURGE CONTROL: a term split across a line break is still the term")
    print("=" * 78)
    print()
    results = []

    for missing in (CHECK, TERMS):
        if not os.path.exists(missing):
            print(f"  runner cannot start: {missing} is missing")
            return 2

    # ------------------------------------------------------------------
    # 1. The literal search still works. Without this, a normalised hit
    #    elsewhere could just as easily be a broken term list.
    # ------------------------------------------------------------------
    code, out = run(os.path.join(FIX, "plain.py"), literal_only=True)
    report(results, "literal search finds an unwrapped term", code == 1
           and "nobody@example.invalid" in out,
           f"exit {code}, which is a finding")

    # ------------------------------------------------------------------
    # 2. THE GAP, demonstrated. An address split across a line break is
    #    invisible to the literal search, which must report CLEAN here, and a
    #    clean answer is the defect the whole control exists for.
    # ------------------------------------------------------------------
    wrapped_addr = os.path.join(FIX, "wrapped_address.py")
    code, out = run(wrapped_addr, literal_only=True)
    report(results, "literal search MISSES a wrapped address", code == 0
           and "clean" in out,
           f"exit {code}: the address is in the file and the search says clean")

    # 3. THE FIX. The same file, the same term, normalised.
    code, out = run(wrapped_addr)
    report(results, "normalised search FINDS the wrapped address", code == 1
           and "nobody@example.invalid" in out and "joined with nothing" in out
           and "HIDDEN" in out,
           "reported as HIDDEN from a literal search")

    # ------------------------------------------------------------------
    # 4 and 5. The other wrap: a personal name broken at a word boundary,
    #    which rejoins with a space rather than with nothing.
    # ------------------------------------------------------------------
    wrapped_name = os.path.join(FIX, "wrapped_name.md")
    code, out = run(wrapped_name, literal_only=True)
    report(results, "literal search MISSES a wrapped name", code == 0
           and "clean" in out, f"exit {code}: says clean")

    code, out = run(wrapped_name)
    report(results, "normalised search FINDS the wrapped name", code == 1
           and "Ada Placeholder" in out and "joined with one space" in out,
           "rejoined across the line break")

    # ------------------------------------------------------------------
    # 6a and 6b. THE SECOND GAP: an address nobody listed. The term search
    #    cannot find it, by construction, and the shape search must.
    # ------------------------------------------------------------------
    unknown = os.path.join(FIX, "unknown_address.py")
    code, out = run(unknown, literal_only=True)
    report(results, "literal search MISSES an unlisted address", code == 0
           and "clean" in out,
           f"exit {code}: not on the term list and wrapped, so nothing sees it")

    # Asserted in two halves on purpose. Spelling the address out here would
    # put a live address shape in this file, which the repo sweep would then
    # have to explain away every run.
    code, out = run(unknown)
    report(results, "shape search FINDS the unlisted address", code == 1
           and "stranger@" in out and "unlisted-host" in out
           and "joined with nothing" in out and "HIDDEN" in out,
           "found by shape, never having been named")

    # ------------------------------------------------------------------
    # 7. It does not cry wolf. A check that fires on everything proves
    #    nothing when it fires on the real thing.
    # ------------------------------------------------------------------
    code, out = run(os.path.join(FIX, "clean.py"))
    report(results, "quiet on clean prose, and on 'part of'", code == 0
           and "clean" in out,
           f"exit {code}: a term inside a longer word is not a finding")

    # ------------------------------------------------------------------
    # 8. The regression the failures earned: this repo, all three surfaces,
    #    every person the profile knows plus every secret shape, normalised.
    #    This is the check that should have run before the first push.
    # ------------------------------------------------------------------
    proc = subprocess.run([PY, CHECK, "--repo", ROOT], capture_output=True,
                          text=True, cwd=ROOT)
    out = proc.stdout + proc.stderr
    if proc.returncode == 2 and "no terms" in out:
        report(results, "this repo is clean, wrap-normalised", True,
               "SKIP: no profile on this machine to take terms from")
    else:
        report(results, "this repo is clean, wrap-normalised",
               proc.returncode == 0,
               out.strip().splitlines()[-1][:60] if out.strip() else "")

    # ------------------------------------------------------------------
    # 9. THE HOOK. A public repo cannot be fixed by a later commit, so the
    #    guard has to refuse the commit. Staged mode is what makes that
    #    affordable, and it is controlled as the same pair: a diff that
    #    adds a name refuses, a diff that does not passes.
    # ------------------------------------------------------------------
    import shutil as _sh
    import subprocess as _sp
    repo = tempfile.mkdtemp(prefix="purge-hook-")
    try:
        _sp.run(["git", "init", "-q", repo], check=True)
        _sp.run(["git", "-C", repo, "config", "user.email", "t@example.invalid"])
        _sp.run(["git", "-C", repo, "config", "user.name", "T"])
        clean_f = os.path.join(repo, "a.md")
        open(clean_f, "w").write("ordinary prose that names nobody\n")
        _sp.run(["git", "-C", repo, "add", "a.md"], check=True)
        code, out = run_staged(repo)
        report(results, "a staged diff naming nobody passes", code == 0,
               "the hook lets ordinary work through")

        open(os.path.join(repo, "b.md"), "w").write(
            "a note about Ada Placeholder and her team\n")
        _sp.run(["git", "-C", repo, "add", "b.md"], check=True)
        code, out = run_staged(repo)
        report(results, "a staged diff adding a name is REFUSED", code == 1
               and "Ada Placeholder" in out, f"exit {code}")

        # A REMOVAL is the fix, not the defect. Scanning it would refuse the
        # very commit that takes a name out, which would be perverse.
        _sp.run(["git", "-C", repo, "commit", "-qm", "add"], check=True)
        open(os.path.join(repo, "b.md"), "w").write("the name is gone now\n")
        _sp.run(["git", "-C", repo, "add", "b.md"], check=True)
        code, out = run_staged(repo)
        report(results, "removing a name is not refused", code == 0,
               "only added lines can leak")

        msg = os.path.join(repo, "msg.txt")
        open(msg, "w").write("mentions Ada Placeholder in the message\n")
        code, out = run_staged(repo, message=msg)
        report(results, "a message naming somebody is REFUSED", code == 1
               and "Ada Placeholder" in out,
               "the message is a surface a diff scan never sees")
    finally:
        _sh.rmtree(repo, ignore_errors=True)

    print()
    if all(results):
        print(f"PURGE CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"PURGE CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
