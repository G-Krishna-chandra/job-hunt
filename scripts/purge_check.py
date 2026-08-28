#!/usr/bin/env python3
"""Prove a purge removed a name, including where a line break hides it.

A purge is verified by searching for what was removed, and the obvious search is
a literal one over a list of known names. That is not enough, twice over, and
both gaps were found the same way: by sweeping a clone of what had actually been
published, after every local check had reported zero.

GAP ONE, WRAPPING. Source and prose wrap, and a wrapped term is invisible to a
literal search. An address split as

    # ...takes commits from outside the company. nobody@
    # example.invalid committed to a public repo...

never appears as a whole string, so a grep for it is clean while it sits there
readable. Every term is therefore searched three ways:

    as written              finds an unwrapped term
    joined with nothing     `nobody@` + newline + `# example.invalid`
    joined with one space   `Ada` + newline + `Placeholder`

GAP TWO, THE UNKNOWN. A term list is built from people the profile knows, and
the address that caused this was never a contact: it was a commit author the
outreach step considered and rejected, so no list of contacts would ever name
it. Known terms cannot find what nobody thought to list. So the same three views
are also scanned for the SHAPE of a secret, an address or a credential, and
anything that is not obviously synthetic is reported.

A hit found only by a normalised view is reported as HIDDEN, because that is the
one a human check misses.

    scripts/purge_check.py                      terms from the profile, this repo
    scripts/purge_check.py --repo /tmp/clone    sweep a fresh clone instead
    scripts/purge_check.py --terms f.txt        terms from a file, one per line
    scripts/purge_check.py --paths a.py b.md    sweep those files, not a repo
    scripts/purge_check.py --since <rev>        per commit, for rev..HEAD
    scripts/purge_check.py --staged             the staged diff, for the hook
    scripts/purge_check.py --literal-only       the weaker check, for the control

WHY A STAGED MODE EXISTS. The full sweep reads every blob in history and takes
long enough that nobody would accept it on every commit, and a check that is too
slow to run is a check that does not run. What a commit can newly leak is what it
ADDS, so the hook scans the added lines of the staged diff and the message, which
is small and fast. The history sweep stays as its own target for before a push.

Surfaces swept for a repo: every tracked file, every blob in history, and every
commit message. History and messages matter more than the tree, because a purge
that fixes only the current files leaves the name one `git log` away.

Exit codes: 0 nothing found, 1 something was found, 2 the checker itself broke.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# One line break, the indentation around it, and any comment marker that
# continues the line. One break only: joining is what makes a wrapped term
# visible, and a rule that collapsed everything would report two unrelated words
# a paragraph apart as a name.
WRAP = re.compile(r"[ \t]*\n[ \t]*(?:#+|//+|\*)?[ \t]*")


def joined_nothing(text):
    """`nobody@` + newline + `# example.invalid` -> `nobody@example.invalid`."""
    return WRAP.sub("", text)


def joined_space(text):
    """`Ada` + newline + `Placeholder` -> `Ada Placeholder`."""
    return WRAP.sub(" ", text)


VIEWS = (("literal", lambda t: t),
         ("joined with nothing", joined_nothing),
         ("joined with one space", joined_space))

# Shapes worth finding without being told to look for them.
SHAPES = {
    # The whole domain, every label of it. Matching only the last two labels
    # read a host sitting UNDER a reserved domain as though the reserved label
    # were the domain, and waved it through as synthetic. That is the false
    # negative this check exists to refuse. No full address is written in this
    # file or in the control: an address in the source is an address the sweep
    # then has to explain away, and three earlier drafts published one.
    "address": re.compile(r"[\w.+-]+@(?:[\w-]+\.)+[a-zA-Z]{2,24}"),
    "credential": re.compile(r"\b(?:hf_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|"
                             r"github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9-]{20,}|"
                             r"xox[bapsr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16})"),
}
# Domains and mailboxes that exist to be examples. RFC 2606 reserves .test,
# .example and .invalid for exactly this, and the rest are the placeholder hosts
# this repo's fixtures and docs already use. Anything outside this list is
# treated as somebody's real address, which is the safe direction to be wrong in.
SYNTHETIC_DOMAIN = re.compile(
    r"\.(test|example|invalid|localhost)$|"
    r"^(example\.(com|org|net|edu)|acme\.com|company\.com|domain\.tld|"
    r"anthropic\.com|b\.com|d\.com)$", re.I)
SYNTHETIC_LOCAL = re.compile(
    r"^(jane|john|jobs|noreply|no-reply|you|your|user|someone|somebody|nobody|"
    r"first\.last|name|test|sample|a|b|c|d|p|x)$", re.I)
# The fixture corpus holds deliberately planted addresses and is covered by
# tests/purge_control.py, the same reasoning that excludes it from the writing
# sweep. Names are still searched there: a fixture must never carry a real one.
FIXTURES = re.compile(r"(^|/)tests/fixtures/")


def compile_term(term):
    """A term matched as whole words, not as a substring.

    Without this, a two token name that is also ordinary English matches prose
    that has nothing to do with anyone: a contact named `Art Of` is found inside
    `the rest is part of the entry above`, and a check that reports that is a
    check people learn to ignore. The boundary is added only where the term
    itself starts or ends on a word character, so an address keeps matching.

    The example above is invented. Naming the real contact this rule was written
    for would put a real name in a published file, which is the leak this whole
    script exists to catch.
    """
    lead = r"\b" if term[:1].isalnum() or term[:1] == "_" else ""
    tail = r"\b" if term[-1:].isalnum() or term[-1:] == "_" else ""
    return re.compile(lead + re.escape(term) + tail, re.I)


def is_synthetic(address):
    local, _, domain = address.rpartition("@")
    return bool(SYNTHETIC_DOMAIN.search(domain) or SYNTHETIC_LOCAL.match(local))


def find(text, terms, literal_only=False, shapes=True):
    """-> [(what, view_name)] for every term or shape present in any view."""
    views = VIEWS[:1] if literal_only else VIEWS
    rendered = [(name, fn(text)) for name, fn in views]
    out = []
    for term in terms:
        if not term:
            continue
        pat = compile_term(term)
        for name, body in rendered:
            if pat.search(body):
                out.append((term, name))
                break
    if not shapes:
        return out
    seen = set()
    for name, body in rendered:
        for kind, pat in SHAPES.items():
            for m in pat.finditer(body):
                hit = m.group(0)
                if kind == "address" and is_synthetic(hit):
                    continue
                if kind == "credential":
                    hit = f"{hit[:6]}... ({kind} shape)"
                if hit in seen:
                    continue
                seen.add(hit)
                out.append((hit, name))
    return out


def terms_from_profile():
    """Every person the profile knows, which is who a purge is asked about.

    Read from the live profile rather than a checked-in list on purpose: the
    list of people to stay silent about is exactly the list of people recorded,
    and a second copy of it would go stale the first time a contact was added.
    """
    import profile_paths
    terms = set()
    try:
        path = profile_paths.profile_path("content", "contacts.yaml")
    except SystemExit:
        return terms
    if os.path.exists(path):
        body = open(path, encoding="utf-8").read()
        for m in re.finditer(r"(?m)^\s*(?:-\s*)?(?:who|name):\s*[\"']?([^\"'#\n]{3,60})",
                             body):
            terms.add(m.group(1).strip())
        terms.update(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", body))
        terms.update(re.findall(r"linkedin\.com/in/([\w-]+)", body))
    jobs = profile_paths.profile_path("job-content", required=False)
    for rec in glob.glob(os.path.join(jobs, "*", "application.json")):
        try:
            with open(rec, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        for t in data.get("outreach", {}).get("targets", []):
            if not isinstance(t, dict):
                continue
            for k in ("who", "name", "email"):
                if t.get(k):
                    terms.add(str(t[k]).strip())
    # A short or single-token term matches ordinary prose rather than a person,
    # which is a false positive and not a leak. Provenance needs two tokens or
    # an @, and compile_term adds the word boundary that does the rest.
    return {t for t in terms if len(t) >= 6 and (" " in t or "@" in t)}


def git(repo, *args, binary=False):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if binary:
        return r.stdout
    return r.stdout.decode("utf-8", "replace")


def added_lines(diff):
    """The lines a diff INTRODUCES, without the +++ header lines.

    Only additions can leak: a name being deleted is the fix, not the defect, and
    scanning removals would refuse the very commit that takes a name out.
    """
    out = []
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            out.append(line[1:])
    return "\n".join(out)


def sweep_commits(repo, terms, since, literal_only=False):
    """-> [(commit, subject, [(surface, where, term, view)])] for since..HEAD."""
    rng = f"{since}..HEAD"
    revs = git(repo, "log", "--format=%H", rng).split()
    out = []
    for rev in reversed(revs):
        subject = git(repo, "log", "-1", "--format=%s", rev).strip()
        findings = []
        diff = git(repo, "show", rev, "--format=", "--unified=0")
        for what, view in find(added_lines(diff), terms, literal_only):
            findings.append(("added", "the diff", what, view))
        body = git(repo, "log", "-1", "--format=%B", rev)
        for what, view in find(body, terms, literal_only):
            findings.append(("message", rev[:9], what, view))
        out.append((rev, subject, findings))
    return out


def sweep_staged(repo, terms, message_file=None, literal_only=False):
    """What THIS commit would add: the staged diff, and the message if given."""
    findings = []
    diff = git(repo, "diff", "--cached", "--unified=0")
    for what, view in find(added_lines(diff), terms, literal_only):
        findings.append(("staged", "the diff", what, view))
    if message_file and os.path.exists(message_file):
        with open(message_file, encoding="utf-8", errors="replace") as f:
            body = f.read()
        for what, view in find(body, terms, literal_only):
            findings.append(("message", os.path.basename(message_file), what, view))
    return findings


def sweep_repo(repo, terms, literal_only=False):
    """-> [(surface, where, what, view)] over tree, history and messages."""
    findings = []
    paths = {}
    for line in git(repo, "rev-list", "--all", "--objects").splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2:
            paths[parts[0]] = parts[1]
    head = {}
    for line in git(repo, "ls-tree", "-r", "HEAD").splitlines():
        bits = line.split()
        if len(bits) >= 4 and "\t" in line:
            head[bits[2]] = line.split("\t", 1)[1]
    listing = git(repo, "cat-file", "--batch-check=%(objectname) %(objecttype)",
                  "--batch-all-objects").splitlines()
    for row in listing:
        if not row.endswith(" blob"):
            continue
        oid = row.split()[0]
        where = head.get(oid) or paths.get(oid, oid[:10])
        text = git(repo, "cat-file", "blob", oid, binary=True).decode("utf-8", "replace")
        for what, view in find(text, terms, literal_only,
                               shapes=not FIXTURES.search(where)):
            surface = "tree" if oid in head else "history"
            findings.append((surface, where, what, view))
    for commit in git(repo, "log", "--all", "--format=%H").split():
        body = git(repo, "log", "-1", "--format=%B", commit)
        for what, view in find(body, terms, literal_only):
            findings.append(("message", commit[:9], what, view))
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=ROOT, help="checkout to sweep")
    ap.add_argument("--terms", help="file of terms, one per line, # comments ok")
    ap.add_argument("--paths", nargs="+", help="sweep these files, not a repo")
    ap.add_argument("--since", help="report per commit for <rev>..HEAD")
    ap.add_argument("--staged", action="store_true",
                    help="scan the staged diff, which is what the hook does")
    ap.add_argument("--message", help="a commit message file to scan too")
    ap.add_argument("--literal-only", action="store_true",
                    help="skip the normalised views, which is the weaker check "
                         "this control exists to rule out")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    terms = set()
    if args.terms:
        with open(args.terms, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if line:
                    terms.add(line)
    elif not args.paths:
        terms = terms_from_profile()
        if not terms:
            print("purge-check: no terms to search for. Pass --terms, or fill "
                  "in the profile's contacts.yaml.", file=sys.stderr)
            return 2

    if args.since:
        rows = sweep_commits(args.repo, terms, args.since, args.literal_only)
        bad = 0
        print(f"purge-check: {len(terms)} term(s) plus secret shapes, "
              f"{len(rows)} commit(s) since {args.since}")
        for rev, subject, findings in rows:
            mark = "clean" if not findings else f"{len(findings)} FINDING(S)"
            print(f"  {rev[:9]}  {mark:<14} {subject[:52]}")
            for surface, where, what, view in findings:
                flag = "" if view == "literal" else "  HIDDEN from a literal search"
                print(f"      {surface} {where}: {what!r} found {view}{flag}")
                bad += 1
        print(f"\npurge-check: {bad} finding(s) across {len(rows)} commit(s)")
        return 1 if bad else 0

    if args.staged:
        findings = sweep_staged(args.repo, terms, args.message, args.literal_only)
        if not findings:
            if not args.quiet:
                print("purge-check: staged changes carry no contact name and no "
                      "unexpected address")
            return 0
        print("purge-check: REFUSED. The staged commit would add:")
        for surface, where, what, view in findings:
            flag = "" if view == "literal" else "   HIDDEN from a literal search"
            print(f"  {surface} {where}: {what!r} found {view}{flag}")
        print("\nThis repo is public. A name pushed cannot be taken back by a "
              "later commit.")
        return 1

    if args.paths:
        findings = []
        for p in args.paths:
            try:
                text = open(p, encoding="utf-8", errors="replace").read()
            except OSError as exc:
                print(f"purge-check: cannot read {p}: {exc}", file=sys.stderr)
                return 2
            for what, view in find(text, terms, args.literal_only):
                findings.append(("file", p, what, view))
    else:
        if not os.path.isdir(os.path.join(args.repo, ".git")):
            print(f"purge-check: {args.repo} is not a git checkout", file=sys.stderr)
            return 2
        findings = sweep_repo(args.repo, terms, args.literal_only)

    scope = "literal only" if args.literal_only else "literal and normalised"
    if not args.quiet:
        print(f"purge-check: {len(terms)} term(s) plus secret shapes, {scope}")
    if not findings:
        if not args.quiet:
            print("clean: no purged term and no unexpected secret was found")
        return 0
    hidden = [f for f in findings if f[3] != "literal"]
    for surface, where, what, view in sorted(findings):
        flag = "" if view == "literal" else "   HIDDEN from a literal search"
        print(f"  {surface:<8} {where:<44} {what!r} found {view}{flag}")
    print(f"\npurge-check: {len(findings)} finding(s), {len(hidden)} of them "
          f"invisible to a literal search")
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(2)
