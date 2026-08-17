#!/usr/bin/env python3
"""
Enforce the writing rules in writing-rules.toml.

The rules used to live in prose in three files with three different scopes, next
to templates that violated them. Examples beat instructions, so every generated
file inherited the violation and nothing ever looked. This script is the looking.

    python scripts/lint_writing.py                    # sweep the repo
    python scripts/lint_writing.py --paths a.md b.pdf # lint given paths, ignored ones included
    git diff --cached -z --name-only | python scripts/lint_writing.py --paths0
    python scripts/lint_writing.py --manifest         # regenerate WRITING-RULES.md

Two modes matter. A sweep honours the exclusions in the config and, for the
tracked-file rule, asks git what is tracked. Explicit paths are linted as given,
which is how the generation boundary covers files that are deliberately
gitignored, such as outreach drafts.

Suppress a single line with a pragma carrying a reason:

    some line with a banned word   # writing-lint: allow=banned-word reason="declares the ban"

The pragma covers its own line only. A pragma without a reason is a violation.

Exit codes: 0 clean, 1 violation found, 2 the linter itself failed.
"""
import argparse
import fnmatch
import glob
import os
import re
import subprocess
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_NAME = "writing-rules.toml"

PRAGMA_RE = re.compile(r"writing-lint:\s*allow=([A-Za-z0-9_-]+)(.*)$")
REASON_RE = re.compile(r'reason\s*=\s*"([^"]+)"')
# \fontsize{10 pt}{12 pt} and \documentclass[10pt, letterpaper]. The Typst form
# `size: 10pt` went with the Typst template; this reads the two places a .tex states
# a size numerically. Named macros such as \small carry no number and are not read
# here, which is a limit of this check and is written down in the rule's note.
SIZE_RE = re.compile(r"\\fontsize\{\s*(\d+(?:\.\d+)?)\s*pt\s*\}"
                     r"|\\documentclass\[[^\]]*?(\d+(?:\.\d+)?)pt")


class LinterError(Exception):
    """The linter could not do its job. Exit 2, never a silent pass."""


class Finding:
    __slots__ = ("rule", "path", "line", "col", "message")

    def __init__(self, rule, path, line, col, message):
        self.rule, self.path, self.line = rule, path, line
        self.col, self.message = col, message

    def __str__(self):
        return f"{self.path}:{self.line}:{self.col}: {self.rule} {self.message}"


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------

def load_config(root):
    try:
        import tomllib
    except ImportError as e:                                   # pragma: no cover
        raise LinterError(f"needs Python 3.11+ for tomllib: {e}")
    path = os.path.join(root, CONFIG_NAME)
    if not os.path.exists(path):
        # Fixture roots carry their own config and fall back to the canonical one,
        # which lives in the PROFILE now: the rules are one person's preferences and
        # a second person edits their own copy without touching the linter.
        import profile_paths
        path = profile_paths.config_path(required=False)
    if not os.path.exists(path):
        raise LinterError(
            f"no {CONFIG_NAME} found for root {root}, and none in the profile at "
            f"{profile_paths.profile_dir(required=False)}. Run make setup.")
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    cfg["_path"] = path
    return cfg


def enforced_rule_ids(cfg, enforcer=None):
    """Rules enforced by `enforcer`. Rules carrying a different enforcer are checked
    by that tool, not this one, and must not be demanded of this one."""
    return [r["id"] for r in cfg.get("rules", [])
            if r.get("status") == "enforced"
            and r.get("enforcer", "scripts/lint_writing.py") == (
                enforcer or "scripts/lint_writing.py")]


def _chars(cfg, key):
    section = cfg.get("codepoints", {})
    if key == "banned":
        return {chr(int(cp, 16)) for cp in section.get("banned", [])}
    return {chr(int(e["cp"], 16)) for e in section.get(key, [])}


def _name(ch):
    try:
        return unicodedata.name(ch)
    except ValueError:
        return "<unnamed>"


# --------------------------------------------------------------------------
# file collection
# --------------------------------------------------------------------------

def _data_root(root):
    """Where THIS root's personal artifacts live.

    A fixture root is self-contained: it carries its own job-content/ and its own
    config, so personal patterns resolve inside it exactly as before. The engine
    root is not self-contained any more. Its resume, portfolio and applications are
    in the profile, so a config pattern like "job-content/*/outreach.md" is
    profile-relative, the same way [job_folder] root always was.

    Without this the rules quietly stop applying: the sweep walks the profile and
    finds the files, but every scope and glob keyed off a repo-relative pattern
    misses them, so postings get linted as if they were the user's prose and his
    drafts get checked by nothing.
    """
    import profile_paths
    if os.path.abspath(root) == profile_paths.ENGINE_ROOT:
        return profile_paths.profile_dir(required=False)
    return root


def _excluded(rel, cfg):
    for entry in cfg.get("scan", {}).get("exclude_paths", []):
        p = entry["path"]
        if rel == p or rel.startswith(p.rstrip("/") + os.sep):
            return True
    return False


def _input_scoped(rel, cfg):
    """Registry entries with scope "input" are fetched verbatim from someone else.
    They are registered, so the gate still fails closed on an unexpected file, and
    they are not linted, because the user's writing rules do not govern an employer's
    posting. The sweep has to know that too, or the rules apply in one entry point
    and not the other, which is the drift this config exists to remove."""
    rel = rel.replace(os.sep, "/")
    for entry in cfg.get("artifacts", {}).get("registry", []):
        if entry.get("scope") == "input" and fnmatch.fnmatch(rel, entry["pattern"]):
            return True
    return False


def _scope_rel(path, root, data):
    """The path a config pattern is matched against."""
    ap = os.path.abspath(path)
    if data and data != root and ap.startswith(os.path.abspath(data) + os.sep):
        return os.path.relpath(ap, data)
    return os.path.relpath(ap, root)


def collect_files(root, cfg):
    scan = cfg.get("scan", {})
    exts = set(scan.get("extensions", []))
    extra = set(scan.get("extra_files", []))
    skip_dirs = set(scan.get("exclude_dirs", []))
    out = []
    data = _data_root(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fn in filenames:
            path = os.path.join(dirpath, fn)
            # A file inside the profile is matched by its path RELATIVE TO THE
            # PROFILE, because that is what the config's patterns are written
            # against. Matched against the engine root instead, every scope silently
            # stops applying: a fetched posting stops being input-scoped and gets
            # linted as if an employer's prose were the user's to fix.
            rel = _scope_rel(path, root, data)
            if _excluded(rel, cfg) or _input_scoped(rel, cfg):
                continue
            if os.path.splitext(fn)[1].lower() in exts or fn in extra:
                out.append(path)
    return sorted(out)


def read_lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()
    except UnicodeDecodeError as e:
        raise LinterError(f"{path} is not valid UTF-8: {e}")


# --------------------------------------------------------------------------
# pragmas
# --------------------------------------------------------------------------

def parse_pragmas(lines, path):
    """-> ({line number: {rule ids}}, findings for pragmas with no reason)"""
    allowed, findings = {}, []
    for i, line in enumerate(lines, 1):
        m = PRAGMA_RE.search(line)
        if not m:
            continue
        rule, tail = m.group(1), m.group(2)
        if not REASON_RE.search(tail):
            findings.append(Finding(
                "pragma-missing-reason", path, i, m.start() + 1,
                f'pragma allow={rule} carries no reason="..."; an exemption without '
                f"a reason outlives the reason",
            ))
            continue
        allowed.setdefault(i, set()).add(rule)
    return allowed, findings


def suppress(findings, allowed):
    return [f for f in findings if f.rule not in allowed.get(f.line, ())]


# --------------------------------------------------------------------------
# text rules
# --------------------------------------------------------------------------

def check_text(path, cfg):
    lines = read_lines(path)
    allowed, findings = parse_pragmas(lines, path)
    banned = _chars(cfg, "banned")
    allow = _chars(cfg, "source_allow")
    words = cfg.get("words", {}).get("banned", [])
    # Match inflections, not just the bare stem. A past tense slipped through this
    # rule because the word boundary immediately after the stem never matched. None
    # of the configured stems prefixes an unrelated English word, so a trailing
    # [a-z]* is safe here and would not be on a longer or more general list.
    word_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")[a-z]*\b",
                         re.I) if words else None

    for i, line in enumerate(lines, 1):
        for j, ch in enumerate(line, 1):
            if ch in banned:
                findings.append(Finding(
                    "banned-codepoint", path, i, j,
                    f"U+{ord(ch):04X} {_name(ch)} is banned",
                ))
            elif ord(ch) > 127 and ch not in allow:
                findings.append(Finding(
                    "unknown-non-ascii", path, i, j,
                    f"U+{ord(ch):04X} {_name(ch)} is neither banned nor allowlisted; "
                    f"add it to the config with a reason, or remove it",
                ))
        if word_re:
            for m in word_re.finditer(line):
                findings.append(Finding(
                    "banned-word", path, i, m.start() + 1,
                    f'"{m.group(1)}" is on the banned word list',
                ))

    findings += check_caps(path, lines, cfg)
    return suppress(findings, allowed)


def check_caps(path, lines, cfg):
    pattern = cfg.get("caps", {}).get("heading_regex")
    if not pattern:
        return []
    heading_re = re.compile(pattern)
    findings = []
    for i, line in enumerate(lines, 1):
        m = heading_re.match(line)
        if not m:
            continue
        cap = int(m.group(1))
        body = []
        for nxt in lines[i:]:
            if nxt.startswith("#") or nxt.strip() == "---":
                break
            body.append(nxt)
        text = "\n".join(body).strip()
        if len(text) > cap:
            findings.append(Finding(
                "char-cap", path, i, 1,
                f"block under this heading is {len(text)} characters against its "
                f"declared cap of {cap}",
            ))
    return findings


# --------------------------------------------------------------------------
# artifact rules
# --------------------------------------------------------------------------

def _load_yaml(path):
    try:
        import yaml
    except ImportError as e:
        raise LinterError(f"needs pyyaml (already in requirements.txt): {e}")
    try:
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:                                     # noqa: BLE001
        raise LinterError(f"{path} is not loadable YAML: {e}")


def _resume_data_files(root, cfg):
    """Tailored resumes. The glob moved from resumes/*.yaml to resumes/*.tex when
    the Typst data path was retired; leaving it on .yaml would have left these
    checks running over nothing while still reporting clean."""
    pattern = cfg.get("artifacts", {}).get("resume_data_glob", "resumes/*.tex")
    return sorted(glob.glob(os.path.join(_data_root(root), pattern)))


def check_placeholders(root, cfg):
    markers = cfg.get("artifacts", {}).get("placeholder_markers", [])
    findings = []
    for path in _resume_data_files(root, cfg):
        lines = read_lines(path)
        allowed, _ = parse_pragmas(lines, path)
        found = []
        for i, line in enumerate(lines, 1):
            # A TeX comment is not typeset, and the entry markers a cut is made
            # from are comments, so only what renders is read.
            code = re.sub(r"(?<!\\)%.*$", "", line) if path.endswith(".tex") else line
            for marker in markers:
                col = code.find(marker)
                if col >= 0:
                    found.append(Finding(
                        "placeholder-marker", path, i, col + 1,
                        f'unresolved marker "{marker}" would render into the artifact',
                    ))
            # The trailing question mark form. This was scoped to the skills block of
            # a resume YAML, which the .tex path does not have; it now reads every
            # line that renders. Resume copy asks no questions, so the wider scope
            # costs nothing, and a genuine one takes a pragma.
            for m in re.finditer(r"[A-Za-z0-9)\]]\?(?=[,\]\s]|$)", code):
                found.append(Finding(
                    "placeholder-marker", path, i, m.start() + 2,
                    "an unconfirmed marker is still attached to this entry",
                ))
        findings += suppress(found, allowed)
    return findings


ENTRY_MARKER_RE = re.compile(r"^%%\s*ENTRY:\s*(\S+)\s*$")


def check_not_ready(root, cfg):
    """An entry the portfolio flags not ready must not survive into a tailored cut.

    Matched on the entry id in both files rather than on an org or project name.
    The old shape compared the org string in a generated data file against the org
    string in the portfolio, which the .tex path has nothing to offer: a cut carries
    `%% ENTRY: <id>` markers, and the portfolio keys its entries by the same ids.
    Matching ids is both simpler and stricter than matching prose.
    """
    art = cfg.get("artifacts", {})
    marker = art.get("not_ready_marker")
    portfolio = os.path.join(_data_root(root),
                             art.get("portfolio", "content/portfolio.yaml"))
    if not marker or not os.path.exists(portfolio):
        return []
    data = _load_yaml(portfolio)
    flagged = {}
    for key in ("experience", "projects"):
        for entry in data.get(key, []) or []:
            if marker in str(entry.get("bullets", {})) and entry.get("id"):
                flagged[entry["id"]] = entry.get("org") or entry.get("name") or entry["id"]
    if not flagged:
        return []

    findings = []
    for path in _resume_data_files(root, cfg):
        for i, line in enumerate(read_lines(path), 1):
            m = ENTRY_MARKER_RE.match(line)
            if m and m.group(1) in flagged:
                findings.append(Finding(
                    "not-ready-entry", path, i, 1,
                    f'"{flagged[m.group(1)]}" is flagged not ready in the portfolio '
                    f"({marker}) and must not be sent on a resume",
                ))
    return findings


def check_font_floor(root, cfg):
    font = cfg.get("font", {})
    floor = font.get("floor_pt")
    if floor is None:
        return []
    named = {(s["file"], s["line"]): s["size_pt"] for s in font.get("sub_floor_sites", [])}
    findings = []
    for rel in font.get("files", []):
        path = os.path.join(_data_root(root), rel)
        if not os.path.exists(path):
            continue
        for i, line in enumerate(read_lines(path), 1):
            for m in SIZE_RE.finditer(line):
                size = float(m.group(1) or m.group(2))
                if size >= floor:
                    continue
                want = named.get((rel, i))
                if want is None:
                    findings.append(Finding(
                        "font-floor", path, i, m.start() + 1,
                        f"{size:g}pt is below the {floor}pt floor and this call site "
                        f"is not named in {CONFIG_NAME}",
                    ))
                elif float(want) != size:
                    findings.append(Finding(
                        "font-floor", path, i, m.start() + 1,
                        f"{size:g}pt does not match the {want}pt named for this site "
                        f"in {CONFIG_NAME}",
                    ))
    return findings


def check_internal_only(root, cfg, paths=None):
    key = cfg.get("wiring", {}).get("internal_only_key", "internal_only")
    key_re = re.compile(rf"^\s*{re.escape(key)}\s*:", re.M)
    if paths is None:
        targets = _tracked_text_files(root, cfg)
    else:
        targets = paths
    findings = []
    for path in targets:
        for i, line in enumerate(read_lines(path), 1):
            if key_re.match(line):
                findings.append(Finding(
                    "internal-only-tracked", path, i, 1,
                    f"{key} must live in a gitignored sidecar, never in a tracked file",
                ))
    return findings


def _tracked_text_files(root, cfg):
    exts = set(cfg.get("scan", {}).get("extensions", []))
    proc = subprocess.run(["git", "-C", root, "ls-files", "-z"],
                          capture_output=True)
    if proc.returncode != 0:
        return [p for p in collect_files(root, cfg)]
    out = []
    for rel in proc.stdout.decode("utf-8").split("\0"):
        if not rel or _excluded(rel, cfg):
            continue
        if os.path.splitext(rel)[1].lower() in exts:
            path = os.path.join(root, rel)
            if os.path.exists(path):
                out.append(path)
    return out


def check_tex_markup_shorthands(root, cfg):
    """pdfTeX converts a double hyphen to an en dash and a triple to an em dash in
    body text. Measured, see tests/characterize_tex.py.

    This carries more weight than its Typst counterpart. Under Typst a resume bullet
    arrived as a data value that was never parsed as markup, so it could not acquire
    a dash at render time, and template-identity was what guaranteed that. The .tex
    master holds final wording as markup, so every bullet travels this path.

    Comments are stripped, because the marker comments delimiting entries and the
    preamble's own notes are not typeset. The URL argument of \\href goes with them:
    a link target is not body text, and the LinkedIn URLs in the master are full of
    hyphens.
    """
    tm = cfg.get("tex_markup", {})
    shorthands = tm.get("shorthands", [])
    if not shorthands:
        return []
    targets = [os.path.join(_data_root(root), rel) for rel in tm.get("files", [])]
    for pattern in tm.get("globs", []):
        targets += sorted(glob.glob(os.path.join(_data_root(root), pattern)))
    findings = []
    for path in dict.fromkeys(targets):
        if not os.path.exists(path):
            continue
        lines = read_lines(path)
        allowed, _ = parse_pragmas(lines, path)
        found = []
        for i, line in enumerate(lines, 1):
            code = re.sub(r"(?<!\\)%.*$", "", line)
            code = re.sub(r"\\href\{[^}]*\}", " ", code)
            for seq in shorthands:
                start = 0
                while (col := code.find(seq, start)) >= 0:
                    found.append(Finding(
                        "tex-markup-shorthand", path, i, col + 1,
                        f'"{seq}" in .tex body text renders as a different '
                        f"character; see tests/characterize_tex.py",
                    ))
                    start = col + len(seq)
        findings += suppress(found, allowed)
    return findings


def check_citations(root, cfg):
    """Every manifest citation must still resolve to the text it quotes. Nineteen
    went stale in Phase 2 the moment collapsing the rules shifted line numbers, and
    they were caught by hand once."""
    findings = []
    config_path = cfg.get("_path", os.path.join(root, CONFIG_NAME))
    # Citations are relative to the config that declares them, not to the sweep
    # root. Resolving them against the root made every fixture mini repo inherit
    # the canonical config's citations and report all of them as dangling.
    base = os.path.dirname(config_path)
    if os.path.abspath(root) != os.path.abspath(base):
        return []          # a fixture root borrowing this config is not its repo
    config_lines = read_lines(config_path)
    for rule in cfg.get("rules", []):
        for src in rule.get("sources", []):
            if not isinstance(src, dict) or "file" not in src:
                continue
            path = os.path.join(base, src["file"])
            # Anchor on the file and line pair: a quote containing a double quote
            # is escaped in the config and would not match literally.
            anchor = (f'file = "{src["file"]}"', f'line = {src.get("line")}')
            where = next((i for i, l in enumerate(config_lines, 1)
                          if all(a in l for a in anchor)), 1)
            if not os.path.exists(path):
                findings.append(Finding(
                    "stale-citation", config_path, where, 1,
                    f"rule {rule['id']} cites {src['file']}, which does not exist",
                ))
                continue
            lines = read_lines(path)
            n = src.get("line", 0)
            if not (1 <= n <= len(lines)) or src.get("quote", "") not in lines[n - 1]:
                actual = lines[n - 1].strip()[:48] if 1 <= n <= len(lines) else "(past end of file)"
                findings.append(Finding(
                    "stale-citation", config_path, where, 1,
                    f"rule {rule['id']} cites {src['file']}:{n} for "
                    f'"{src.get("quote", "")}", but that line now reads "{actual}"',
                ))
    return findings


TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#._-]*|[0-9][0-9,.]*")


def _tex_tokens(text):
    """Body-text tokens from a .tex: comments, control sequences, and URLs removed."""
    text = re.sub(r"(?<!\\)%.*$", "", text, flags=re.M)
    text = re.sub(r"\\href\{[^}]*\}", " ", text)      # the URL, not the link label
    text = re.sub(r"\\[A-Za-z@]+", " ", text)          # control sequences
    return {t.lower().strip(".,") for t in TOKEN_RE.findall(text)}


def _stem(tok):
    """A crude suffix strip, applied to both sides of the vocabulary comparison.

    An inflection is not a new claim. Without this, "kernels" in the master did not
    cover "kernel" in a letter, and five of the first twenty five findings on a real
    letter were nothing but tense and plural. It can in principle stem a genuinely
    new word onto an existing one; the words that matter here are technology names,
    which do not inflect.
    """
    for suf in ("ically", "ingly", "edly", "ing", "ed", "es", "ly", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 4:
            base = tok[: -len(suf)]
            if len(base) > 4 and base[-1] == base[-2] and base[-1] not in "aeiou":
                base = base[:-1]                        # capped -> cap
            return base
    return tok


# A token that carries a claim: a technology, a product, a proper noun, a version.
# Capitalised away from the start of a line, or holding a digit or an identifier
# character. Kubernetes, Golang, TensorRT-LLM, C++17, and PyTorch all match; welcome,
# myself, and underneath do not.
CLAIM_SHAPED = re.compile(r"^[A-Z]|[0-9+#._]")


def _vocabulary(root, sources):
    root = _data_root(root)
    vocab = set()
    for rel in sources:
        path = os.path.join(root, rel)
        if os.path.exists(path):
            vocab |= _tex_tokens("\n".join(read_lines(path)))
    return vocab


def check_reframe_vocabulary(root, cfg):
    """A tailored resume may reorder, drop, and re-emphasise. It may not introduce.

    Enforced as a vocabulary subset, which is the rule stated literally rather than
    a guess at which tokens look like a technology. Anything in a tailored .tex that
    appears in none of the sources is reported.

    A cover letter gets one more source, the fetched posting sitting in its own
    folder, because a letter legitimately names the company, the team, and the
    product, and none of those appear on a resume. That is a real widening and it is
    bounded to that one file: the letter may say what the posting says, not what a
    generator wishes it said.

    What it cannot catch, stated because a checker whose blind spots are unwritten
    gets trusted past its range:
      - a false claim assembled entirely from words already in the master, for
        instance recombining existing nouns into a capability that never existed
      - a true sentence reordered until it implies something untrue
      - a figure moved from the project that earned it to one that did not, since
        both numbers are already in the vocabulary
      - a word that appears in the master inside a package name or a URL label and
        is reused as prose
      - a padded skills line. content/portfolio.yaml is a vocabulary source, so
        every entry in the skills bank is permitted vocabulary by construction. The
        used_in provenance check is what holds that line honest, not this rule.
    It catches exactly one thing: a token that was not there before.
    """
    rf = cfg.get("reframe", {})
    sources = rf.get("vocabulary_sources", [])
    if not sources:
        return []
    base = _vocabulary(root, sources)
    extra_name = rf.get("cover_letter_extra_source")
    findings = []
    targets = []
    for pattern in (rf.get("tailored_glob"), rf.get("cover_letter_glob")):
        if not pattern:
            continue
        is_letter = pattern == rf.get("cover_letter_glob")
        for path in sorted(glob.glob(os.path.join(_data_root(root), pattern))):
            targets.append((path, is_letter))

    for path, is_letter in targets:
        vocab = set(base)
        if is_letter and extra_name:
            extra = os.path.join(os.path.dirname(path), extra_name)
            if not os.path.exists(extra):
                findings.append(Finding(
                    "reframe-vocabulary", path, 1, 1,
                    f"this cover letter has no {extra_name} beside it, so the "
                    f"posting's own words cannot be told apart from invented ones; "
                    f"fetch the posting into the job folder first",
                ))
                continue
            vocab |= _tex_tokens("\n".join(read_lines(extra)))
            # The application record too: it holds the addressee's name and the
            # company, which a letter has to be able to say out loud.
            record = os.path.join(os.path.dirname(path),
                                  cfg.get("job_folder", {}).get("record",
                                                                "application.json"))
            if os.path.exists(record):
                vocab |= _tex_tokens("\n".join(read_lines(record)))
        stems = {_stem(t) for t in vocab}
        lines = read_lines(path)
        allowed, _ = parse_pragmas(lines, path)
        # A letter is checked between its body markers only. Everything outside them
        # is furniture the scaffold wrote, and the scaffold's own default salutation,
        # "Dear Hiring Team", failed this rule: "Hiring" is capitalised, is not line
        # initial, and appears in no vocabulary source. cover-letter-length already
        # reads the body only, for the same reason.
        body_range = None
        if is_letter:
            starts = [i for i, l in enumerate(lines, 1) if "%% BODY START" in l]
            ends = [i for i, l in enumerate(lines, 1) if "%% BODY END" in l]
            if starts and ends:
                body_range = (starts[0], ends[0])
        found = []
        for i, line in enumerate(lines, 1):
            if body_range and not (body_range[0] < i < body_range[1]):
                continue
            for tok in sorted(_tex_tokens(line)):
                if tok in vocab or _stem(tok) in stems:
                    continue
                col = line.lower().find(tok)
                if is_letter:
                    # A letter is new prose by construction: the whole point of one
                    # is that it does NOT restate the resume. A whole vocabulary
                    # subset rule therefore fights the document's purpose, and on a
                    # real letter it reported "welcome", "myself", and "underneath".
                    # So for letters it narrows to tokens that carry a claim. That is
                    # a heuristic where the resume rule is literal, and its blind
                    # spot is written down: an all lowercase technology name slips
                    # through, and a capitalised ordinary word mid sentence is a
                    # false positive that takes a pragma.
                    original = line[col:col + len(tok)] if col >= 0 else tok
                    # Line initial, allowing for indentation: a capital there is
                    # sentence case, not a proper noun. "Dear" opening a salutation
                    # is the case that found this.
                    line_initial = col == len(line) - len(line.lstrip())
                    # A one character token cannot be a claim. The only common one
                    # is the pronoun "I", which is capitalised, sits mid sentence,
                    # and is therefore claim shaped by every test above. It passed
                    # unnoticed for as long as it did only because it happened to
                    # appear somewhere in one person's vocabulary sources; on a
                    # fresh profile the drafter's own sentence, "The project I would
                    # point at is X", fails the letter it just wrote.
                    if not CLAIM_SHAPED.search(original) or line_initial \
                            or len(tok) < 2:
                        continue
                found.append(Finding(
                    "reframe-vocabulary", path, i, max(col, 0) + 1,
                    f'"{tok}" appears in this tailored file and in none of its '
                    f"vocabulary sources; a tailored file's vocabulary is a subset "
                    f"of what it was drawn from, never a superset",
                ))
        findings += suppress(found, allowed)
    return findings


SKILLS_LINE_RE = re.compile(r"\\textbf\{[^}]*?(?:Technologies|Languages)[^}]*?:\s*\\?\}?(.*)$")


def check_skill_provenance(root, cfg):
    """Every skill on a tailored resume traces to an entry that used it.

    This is the anti-stuffing rule and it is the one place this system would
    otherwise happily lie. The Dynamo posting asks for Kubernetes, Rust, and Golang,
    none of which is true, and a keyword matcher rewarded for coverage has every
    incentive to say them.

    reframe-vocabulary cannot do this job. content/portfolio.yaml is one of its
    vocabulary sources, so anything written into the skills bank is permitted
    vocabulary by construction, and a padded bank would sail through it. What is
    checked here is provenance: the emitted name must be in the bank AND its used_in
    must name at least one entry.
    """
    skills_cfg = cfg.get("skills", {})
    bank_key = skills_cfg.get("bank")
    if not bank_key:
        return []
    portfolio = os.path.join(_data_root(root), cfg.get("artifacts", {}).get(
        "portfolio", "content/portfolio.yaml"))
    if not os.path.exists(portfolio):
        return []
    bank = _load_yaml(portfolio).get(bank_key, []) or []
    known = {}
    for entry in bank:
        if isinstance(entry, dict) and entry.get("name"):
            known[entry["name"].strip().lower()] = entry.get("used_in") or []

    findings = []
    for path in _resume_data_files(root, cfg):
        lines = read_lines(path)
        allowed, _ = parse_pragmas(lines, path)
        found = []
        for i, line in enumerate(lines, 1):
            m = SKILLS_LINE_RE.search(re.sub(r"(?<!\\)%.*$", "", line))
            if not m:
                continue
            payload = re.sub(r"\\\\", ",", m.group(1))
            payload = re.sub(r"\\textbf\{[^}]*\}", ",", payload)
            payload = payload.replace("\\&", "&")
            # Consume known bank names longest first, RECORDING each, then split what
            # is left over. A bank entry may itself contain commas: "AWS (S3, Lambda,
            # Rekognition, Bedrock)" is one skill, and splitting on commas first
            # reported four fragments as four unknown skills. Consuming without
            # recording was the other half of that mistake: it made every known name
            # invisible, including the ones with no provenance, which is the case
            # this rule exists for.
            rest, seen = payload, []
            for known_name in sorted(known, key=len, reverse=True):
                idx = rest.lower().find(known_name)
                while idx >= 0:
                    seen.append(known_name)
                    rest = rest[:idx] + "," + rest[idx + len(known_name):]
                    idx = rest.lower().find(known_name)
            for key in seen:
                if not known[key]:
                    found.append(Finding(
                        "skill-provenance", path, i,
                        max(line.lower().find(key), 0) + 1,
                        f'"{key}" is in the skills bank with an empty used_in, so '
                        f"no entry in the portfolio evidences it and it cannot be "
                        f"sent; point it at an entry or drop it",
                    ))
            for raw in rest.split(","):
                name = raw.strip(" .{}\\")
                if not name or len(name) < 2:
                    continue
                found.append(Finding(
                    "skill-provenance", path, i, max(line.find(name), 0) + 1,
                    f'"{name}" is on this resume and is not in the skills bank '
                    f"in content/portfolio.yaml; a tailored skills line is "
                    f"selected from the bank and never added to",
                ))
        findings += suppress(found, allowed)
    return findings


def _application_records(root, cfg):
    jf = cfg.get("job_folder", {})
    pattern = os.path.join(_data_root(root), jf.get("root", "job-content"), "*",
                           jf.get("record", "application.json"))
    return sorted(glob.glob(pattern))


def check_followup_window(root, cfg):
    """A sent application has two follow-up dates, 5 to 7 and 10 to 14 days out.

    This was declared and unenforceable for one reason: nothing recorded a send
    date, so the gap could only be measured from the day a tracker row was added,
    and enforcing it would have meant inventing a field to satisfy a checker.
    application.json now carries sent_at, set when the user confirms sending, so the
    rule became checkable by recording the data it needs. Same move as splitting
    internal_only into gitignored sidecars: the rule was in the wrong shape, not
    beyond checking.

    Unsent applications are not checked. A follow-up date before a send date is
    meaningless, not late.
    """
    import datetime
    win = cfg.get("outreach", {})
    lo, hi = win.get("followup_min_days"), win.get("followup_max_days")
    lo2, hi2 = win.get("followup2_min_days"), win.get("followup2_max_days")
    if not (lo and hi):
        return []
    findings = []
    for path in _application_records(root, cfg):
        data = _load_yaml(path)                    # JSON is a subset of YAML
        sent = data.get("sent_at")
        if not sent:
            continue
        due = (data.get("outreach") or {}).get("followup_date")
        lines = read_lines(path)
        lineno = next((i for i, l in enumerate(lines, 1) if "sent_at" in l), 1)
        if not due:
            findings.append(Finding(
                "followup-window", path, lineno, 1,
                f"sent on {sent} with no followup_date; the playbook says one "
                f"follow-up {lo} to {hi} days out, then stop",
            ))
            continue
        try:
            gap = (datetime.date.fromisoformat(due)
                   - datetime.date.fromisoformat(sent)).days
        except ValueError as e:
            findings.append(Finding("followup-window", path, lineno, 1,
                                    f"unreadable date: {e}"))
            continue
        if not lo <= gap <= hi:
            findings.append(Finding(
                "followup-window", path, lineno, 1,
                f"follow-up is {gap} day(s) after the send, outside the {lo} to "
                f"{hi} day window",
            ))
        # The second follow-up, where the reply rate actually is. Absent, the
        # sequence stops one message early; outside its window it is either
        # crowding the first or arriving after the reader has forgotten.
        if not (lo2 and hi2):
            continue
        due2 = (data.get("outreach") or {}).get("followup2_date")
        if not due2:
            findings.append(Finding(
                "followup-window", path, lineno, 1,
                f"sent on {sent} with one follow-up and no second; the playbook "
                f"says two, {lo} to {hi} days then {lo2} to {hi2}, both in the same "
                f"thread, then stop",
            ))
            continue
        try:
            gap2 = (datetime.date.fromisoformat(due2)
                    - datetime.date.fromisoformat(sent)).days
        except ValueError as e:
            findings.append(Finding("followup-window", path, lineno, 1,
                                    f"unreadable second follow-up date: {e}"))
            continue
        if not lo2 <= gap2 <= hi2:
            findings.append(Finding(
                "followup-window", path, lineno, 1,
                f"second follow-up is {gap2} day(s) after the send, outside the "
                f"{lo2} to {hi2} day window",
            ))
    return findings


def _require_config(cfg, section, key, rule_id):
    """A check whose config is missing returns nothing and passes everything.

    contact-verification sat enforced for a phase with no [outreach] section in the
    canonical config, so it fired on its own fixture, which supplies one, and never
    once on the repo. A rule that cannot fail is the thing this repo exists to stop,
    so a missing section is now an error rather than an empty result. Fixture configs
    are partial by design, so the demand is made of the canonical config only.
    """
    value = (cfg.get(section) or {}).get(key)
    if value:
        return value
    import profile_paths
    if cfg.get("_path") == profile_paths.config_path(required=False):
        raise LinterError(
            f"{rule_id} is enforced but [{section}] {key} is missing from "
            f"{CONFIG_NAME}, so the check would pass everything silently")
    return None


# Pro-forms that stand in for a thing rather than a person, and the verbs that
# introduce one. "I can send one" is grammatical and empty: the reader has to guess
# what one is, and the guess was "resume" only because nothing else fits.
OFFER_VERB_RE = r"(?:send|share|forward|attach|pass\s+along|pass\s+on)"
PROFORM_RE = r"(?:one|it|them|another|the\s+same)"
# Words that CAN be an antecedent. Deliberately the things the user actually offers,
# rather than every noun in English: a list of everything would make the check pass
# on any sentence with a noun in it, which is no check at all.
ANTECEDENT_NOUNS = (
    "resume", "cv", "repo", "repository", "code", "link", "letter", "application",
    "numbers", "benchmark", "results", "figures", "write-up", "writeup", "notes",
    "portfolio", "transcript", "project",
)
# "question" is deliberately NOT an antecedent. Every engineer email carries the
# word in its subject line, so accepting it would have let the subject supply an
# antecedent for a pronoun four paragraphs down, which is how this check first
# passed the fixture built to break it.
# Definite noun phrases that point at a measurement. If no measurement was stated,
# they point at nothing. This is the shape the 300 character cap produces when it
# drops the evidence sentence and leaves the closing behind.
MEASURE_PHRASES = ("the numbers", "the figures", "the results")


def _message_blocks(path):
    """The generated messages in an outreach draft. -> [(text, first line number)]

    Only the messages. The guidance prose around them is full of pronouns with
    perfectly good antecedents in the surrounding paragraphs, and a reader is not
    copying that into an inbox.
    """
    lines = read_lines(path)
    blocks, buf, start, fenced = [], [], 0, False
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            if fenced:
                blocks.append(("\n".join(buf), start))
                buf, fenced = [], False
            else:
                fenced, buf, start = True, [], i + 1
            continue
        if fenced:
            buf.append(line)
    # A LinkedIn note is a bare paragraph under its own heading.
    for i, line in enumerate(lines, 1):
        if re.match(r"^##+\s+LinkedIn .*\bchar cap\)", line.strip()):
            for j in range(i, min(i + 4, len(lines))):
                if lines[j].strip():
                    blocks.append((lines[j], j + 1))
                    break
    return blocks


def check_unstated_antecedent(root, cfg):
    """A generated message never says "one" or "a copy" without saying of what.

    This is not an AI tell, so the humanizer pass will not catch it; it is ordinary
    unclear writing, and it survived three rewrites of the recruiter note. "If a copy
    in your inbox is easier than the portal, I can send one" made the reader work out
    that a copy meant a resume, and an offer whose object has to be inferred is a
    weaker offer than no offer.

    Bounded on purpose. It reads the messages rather than the guidance around them,
    it knows one list of things the user actually offers rather than pretending to
    resolve reference in general, and it asks only whether a candidate antecedent
    appears EARLIER IN THE SAME MESSAGE. It cannot tell a good antecedent from a bad
    one; it can tell the absence of any.
    """
    glob_pat = _require_config(cfg, "outreach", "message_glob", "unstated-antecedent")
    if not glob_pat:
        return []
    findings = []
    for path in sorted(glob.glob(os.path.join(_data_root(root), glob_pat))):
        for text, first_line in _message_blocks(path):
            low = text.lower()

            def line_of(offset):
                return first_line + low[:offset].count("\n")

            def has_antecedent(before):
                return any(n in before for n in ANTECEDENT_NOUNS)

            for m in re.finditer(
                    rf"\b{OFFER_VERB_RE}\b(?:\s+\w+){{0,2}}?\s+\b{PROFORM_RE}\b", low):
                if not has_antecedent(low[:m.start()]):
                    findings.append(Finding(
                        "unstated-antecedent", path, line_of(m.start()), 1,
                        f'"{m.group(0).strip()}" offers something the message never '
                        f"names; say what is being sent",
                    ))
            for m in re.finditer(r"\b(?:a|the)\s+copy\b(?!\s+of)", low):
                if not has_antecedent(low[:m.start()]):
                    findings.append(Finding(
                        "unstated-antecedent", path, line_of(m.start()), 1,
                        '"a copy" with nothing earlier for it to be a copy OF; name '
                        "the document",
                    ))
            for phrase in MEASURE_PHRASES:
                for m in re.finditer(re.escape(phrase), low):
                    if not re.search(r"\d", low[:m.start()]):
                        findings.append(Finding(
                            "unstated-antecedent", path, line_of(m.start()), 1,
                            f'"{phrase}" points at a measurement this message never '
                            f"states; the evidence sentence was dropped",
                        ))
    return findings


def check_outreach_template_version(root, cfg):
    """Every draft on disk was written by the CURRENT templates.

    This is the one defect in the outreach path that reads as correct. A resume that
    goes stale overflows a page and the gate catches it; a draft that goes stale is
    fluent, on-brand, persuasive English that the user already approved once, and the
    only thing wrong with it is that it is the previous version. Nothing about
    reading it tells you that. It went unnoticed here through four template rewrites.

    So the draft carries the fingerprint of the templates that produced it, and this
    compares it against the templates that exist now. A missing stamp fails the same
    way a wrong one does: a file written before stamping existed is exactly the file
    most likely to be stale.
    """
    glob_pat = _require_config(cfg, "outreach", "message_glob",
                               "outreach-template-version")
    if not glob_pat:
        return []
    sys.path.insert(0, os.path.join(root, "scripts"))
    import outreach
    current = outreach.template_fingerprint()
    prefix = outreach.TEMPLATE_STAMP_PREFIX
    findings = []
    for path in sorted(glob.glob(os.path.join(_data_root(root), glob_pat))):
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        stamped = [(i, l) for i, l in enumerate(lines, 1) if l.startswith(prefix)]
        if not stamped:
            findings.append(Finding(
                "outreach-template-version", path, len(lines) or 1, 1,
                "no template stamp, so this draft predates stamping and cannot be "
                "shown to match the current templates; re-run scripts/outreach.py "
                "--job for this folder",
            ))
            continue
        line_no, line = stamped[-1]
        found = line[len(prefix):].split()[0] if line[len(prefix):].split() else ""
        if found != current:
            findings.append(Finding(
                "outreach-template-version", path, line_no, 1,
                f"written by templates {found}, but the current templates are "
                f"{current}; the prose reads fine and is out of date, so re-run "
                f"scripts/outreach.py --job for this folder",
            ))
    return findings


def check_contact_verification(root, cfg):
    """Every outreach target records where its address came from.

    A pattern address, first.last@company.com, is a hypothesis about the company's
    format, not a fact about the person. Unlabelled, it sits in a table looking
    exactly like an address pulled from a public commit, and it gets sent. So the
    field is required rather than optional, and its value has to be one this repo
    knows how to read.
    """
    allowed_values = _require_config(cfg, "outreach", "verification_values",
                                     "contact-verification")
    if not allowed_values:
        return []
    findings = []
    for path in _application_records(root, cfg):
        data = _load_yaml(path)
        lines = read_lines(path)
        for target in (data.get("outreach") or {}).get("targets", []) or []:
            # A LinkedIn contact has no address, so there is nothing to label. The
            # rule is about an address being mistaken for a checked one.
            if not target.get("email"):
                continue
            name = (target.get("name") or target.get("who")
                    or target.get("email") or "?")
            value = target.get("verification")
            lineno = next((i for i, l in enumerate(lines, 1) if name in l), 1)
            if not value:
                findings.append(Finding(
                    "contact-verification", path, lineno, 1,
                    f'target "{name}" has no verification field, so a guessed '
                    f"address is indistinguishable from a confirmed one",
                ))
            elif value not in allowed_values:
                findings.append(Finding(
                    "contact-verification", path, lineno, 1,
                    f'target "{name}" has verification "{value}", which is not one '
                    f"of {', '.join(allowed_values)}",
                ))
    return findings


def _technologies_payload(tex_path):
    """The Technologies line's items from a tailored resume. -> set of lowercase names"""
    names = set()
    for line in read_lines(tex_path):
        m = SKILLS_LINE_RE.search(re.sub(r"(?<!\\)%.*$", "", line))
        if not m:
            continue
        payload = re.sub(r"\\\\", ",", m.group(1))
        payload = re.sub(r"\\textbf\{[^}]*\}", ",", payload)
        for raw in payload.split(","):
            name = raw.replace("\\&", "&").strip(" .{}\\")
            if len(name) > 1:
                names.add(name.lower())
    return names


def check_letter_resume_consistency(root, cfg):
    """A technology named in a cover letter appears on that resume's Technologies line.

    Two artifacts in one envelope disagreeing is worse than either being thin. The
    live case: the Dynamo letter cited Docker as the adjacent evidence for not having
    Kubernetes, while the tailored line in the same folder had dropped Docker to fit.
    A reader opening both sees a claim the resume does not support.

    Scoped to names in the skills bank, which is the only definition of "a
    technology" this repo has that is not a guess. A word the bank does not know is
    not checked here; reframe-vocabulary is what bounds those.

    The limit worth stating: this cannot tell "I have not used X" from "I used X". A
    bank skill named in a letter as ABSENT would be wrongly required on the line. The
    Kubernetes sentence escapes only because Kubernetes is not in the bank. If that
    case ever arises, the pragma is the answer, not deleting the sentence.
    """
    jf = cfg.get("job_folder", {})
    skills_cfg = cfg.get("skills", {})
    bank_key = skills_cfg.get("bank")
    if not (jf and bank_key):
        return []
    portfolio = os.path.join(_data_root(root), cfg.get("artifacts", {}).get(
        "portfolio", "content/portfolio.yaml"))
    if not os.path.exists(portfolio):
        return []
    bank = [e["name"] for e in (_load_yaml(portfolio).get(bank_key) or [])
            if isinstance(e, dict) and e.get("name")]

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cover_letter
    findings = []
    root_dir = os.path.join(_data_root(root), jf.get("root", "job-content"))
    for folder in sorted(glob.glob(os.path.join(root_dir, "*"))):
        letter = os.path.join(folder, jf.get("cover_tex", ""))
        resume = os.path.join(folder, jf.get("resume_tex", ""))
        if not (os.path.exists(letter) and os.path.exists(resume)):
            continue
        try:
            body = cover_letter.body_text(letter).lower()
        except SystemExit:
            continue                       # cover-letter-length reports that one
        on_resume = _technologies_payload(resume)
        lines = read_lines(letter)
        allowed, _ = parse_pragmas(lines, letter)
        found = []
        # The boundary class has to include the identifier punctuation, or the
        # single letter entry "C" matches inside "C++17" and reports a technology
        # the letter never named.
        edge = r"[A-Za-z0-9+#._-]"
        for name in bank:
            low = name.lower()
            if not re.search(rf"(?<!{edge}){re.escape(low)}(?!{edge})", body):
                continue
            if low in on_resume:
                continue
            lineno = next((i for i, l in enumerate(lines, 1)
                           if re.search(rf"(?<!{edge}){re.escape(low)}(?!{edge})",
                                        l.lower())), 1)
            found.append(Finding(
                "letter-resume-consistency", letter, lineno, 1,
                f'"{name}" is named in this cover letter and is not on the '
                f"Technologies line of the resume sent with it; the two artifacts in "
                f"one envelope must not disagree",
            ))
        findings += suppress(found, allowed)
    return findings


ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{2,6}\b")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'&+.-]*")


def _flatten_for_acronyms(text):
    """One alphabet for both sides of the acronym comparison: lowercase, no
    punctuation that a TeX round trip eats, single spaces."""
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split())


def check_acronym_expansion(root, cfg):
    """An acronym from the posting may be reproduced, never expanded.

    Unless the expansion appears in the posting too. A posting is dense with internal
    acronyms, and expanding one into a plausible wrong expansion is a fabrication
    that reads completely fluently: "Applied Machine Learning Ark" for a team the
    posting calls "Data-AML-Engine Orchestration" was written into two letters here
    and would have gone to the team that named itself.

    reframe-vocabulary caught that one BY ACCIDENT, and the accident is measurable.
    It fired because "applied" and "ark" happen to appear in no vocabulary source.
    Measured against the same posting, "Advanced Machine Learning", "Automated
    Machine Learning", and "Adaptive Model Layer" all pass it clean, because every
    word in them appears somewhere in the sources. So the class was uncovered and one
    novel token tripped a check.

    Three or more letters only. Two letter acronyms match any pair of consecutive
    capitalised words and the false positive rate is not worth it; the fabrication
    risk lives in the longer internal ones.
    """
    jf = cfg.get("job_folder", {})
    rf = cfg.get("reframe", {})
    if not (jf and rf.get("cover_letter_glob")):
        return []
    jd_name = rf.get("cover_letter_extra_source", "job-description.md")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    findings = []
    for path in sorted(glob.glob(os.path.join(_data_root(root),
                                             rf["cover_letter_glob"]))):
        jd_path = os.path.join(os.path.dirname(path), jd_name)
        if not os.path.exists(jd_path):
            continue
        jd_text = "\n".join(read_lines(jd_path))
        # Both sides normalised the SAME way, or the comparison is between two
        # different alphabets. The letter's words come out of a TeX file where an
        # ampersand is escaped and the macro stripper drops it, so a title the
        # posting writes as "External Manager Selection & Monitoring" was being
        # searched for as "external manager selection monitoring" and not found,
        # and the check called a verbatim role title a fabricated expansion.
        jd_flat = _flatten_for_acronyms(jd_text)
        acronyms = {a for a in ACRONYM_RE.findall(jd_text)}
        if not acronyms:
            continue
        lines = read_lines(path)
        allowed, _ = parse_pragmas(lines, path)
        starts = [i for i, l in enumerate(lines, 1) if "%% BODY START" in l]
        ends = [i for i, l in enumerate(lines, 1) if "%% BODY END" in l]
        lo, hi = (starts[0], ends[0]) if starts and ends else (0, len(lines) + 1)

        words = []
        for i, line in enumerate(lines, 1):
            if not (lo < i < hi):
                continue
            code = re.sub(r"(?<!\\)%.*$", "", line)
            code = re.sub(r"\\[A-Za-z@]+", " ", code)
            for m in WORD_RE.finditer(code):
                words.append((m.group(0), i))

        found = []
        for acronym in sorted(acronyms):
            n = len(acronym)
            for start in range(len(words) - n + 1):
                window = words[start:start + n]
                # Real words only. The pronoun "I" is a capitalised word in English
                # and matched "Rite Software I" against an acronym RSI in a posting,
                # which is noise rather than an expansion.
                if not all(w[0][:1].isupper() and len(w[0]) > 1 for w in window):
                    continue
                if "".join(w[0][0] for w in window).upper() != acronym:
                    continue
                phrase = " ".join(w[0] for w in window)
                if _flatten_for_acronyms(phrase) in jd_flat:
                    continue                     # the posting expands it itself
                found.append(Finding(
                    "acronym-expansion", path, window[0][1], 1,
                    f'"{phrase}" expands the posting\'s acronym "{acronym}", and the '
                    f"posting never writes it out. Reproduce an acronym verbatim or "
                    f"leave it alone; a wrong expansion reads fluently and is a "
                    f"fabrication about the reader's own team",
                ))
        findings += suppress(found, allowed)
    return findings


def check_cover_letter_length(root, cfg):
    """A cover letter's body sits inside a word range.

    The sources disagree, which is recorded on the rule rather than smoothed over:
    one argues for under 200 words, and a survey of 625 hiring managers reports a
    preference for around 400. The range here is a judgment between them, and it is
    enforced because a word count is one of the few things about a letter that IS
    mechanically checkable. Measured between the body markers, so furniture cannot
    buy or cost room.
    """
    cl = cfg.get("cover_letter", {})
    lo, hi = cl.get("min_words"), cl.get("max_words")
    pattern = cfg.get("reframe", {}).get("cover_letter_glob")
    if not (lo and hi and pattern):
        return []
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cover_letter
    findings = []
    for path in sorted(glob.glob(os.path.join(_data_root(root), pattern))):
        lines = read_lines(path)
        allowed, _ = parse_pragmas(lines, path)
        try:
            n = cover_letter.word_count(path)
        except SystemExit as e:
            findings.append(Finding("cover-letter-length", path, 1, 1, str(e)))
            continue
        if not lo <= n <= hi:
            findings += suppress([Finding(
                "cover-letter-length", path, 1, 1,
                f"body is {n} words, outside the {lo} to {hi} range; "
                f"{'too short to carry a metric with its conditions' if n < lo else 'long enough that the reader stops'}",
            )], allowed)
    return findings


def check_rule_file_wiring(root, cfg):
    wiring = cfg.get("wiring", {})
    key = wiring.get("generation_rule_key")
    entry_points = wiring.get("entry_points", [])
    if not key:
        return []
    blobs = []
    for rel in entry_points:
        path = os.path.join(root, rel)
        if os.path.exists(path):
            blobs.append("\n".join(read_lines(path)))
    entry_text = "\n".join(blobs)

    key_re = re.compile(rf"^{re.escape(key)}\s*:", re.M)
    findings = []
    for path in collect_files(root, cfg):
        if os.path.splitext(path)[1].lower() not in (".yaml", ".yml"):
            continue
        lines = read_lines(path)
        lineno = next((i for i, l in enumerate(lines, 1) if key_re.match(l)), None)
        if lineno is None:
            continue
        rel = os.path.relpath(path, root)
        if rel not in entry_text and os.path.basename(rel) not in entry_text:
            findings.append(Finding(
                "orphan-rule-file", path, lineno, 1,
                f"declares {key} but no entry point ({', '.join(entry_points)}) "
                f"points at it, so the loop would never read it",
            ))
    return findings


# --------------------------------------------------------------------------
# pdf rules
# --------------------------------------------------------------------------

def _pipeline_pdfs(root, cfg):
    """PDFs this repo produced, told apart from PDFs it was given by whether a
    source of the same stem sits beside them. A .tex sibling counts alongside a
    .yaml one: the resume source moved to .tex, and reading only .yaml would have
    left every rendered resume unswept while looking like it covered them."""
    art = cfg.get("artifacts", {})
    # Derived by swapping the extension, not by substituting ".yaml", which left the
    # glob pointing at .tex sources the moment the source path moved and then handed
    # them to the PDF reader.
    pattern = os.path.splitext(art.get("resume_data_glob", "resumes/*.tex"))[0] + ".pdf"
    sources = art.get("pdf_sibling_extensions", [".yaml", ".tex"])
    out = []
    for path in sorted(glob.glob(os.path.join(_data_root(root), pattern))):
        if art.get("pdf_requires_sibling_data", True):
            stem = os.path.splitext(path)[0]
            if not any(os.path.exists(stem + ext) for ext in sources):
                continue                      # an input artifact, not our output
        out.append(path)
    return out


def check_pdf(path, cfg):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import pdf_text
    except ImportError as e:
        raise LinterError(f"cannot import pdf_text: {e}")
    try:
        text = pdf_text.extract_text(path)
        pages = pdf_text.page_count(path)
    except pdf_text.PdfTextError as e:
        raise LinterError(f"cannot read rendered text from {path}: {e}")

    banned = _chars(cfg, "banned")
    allow = _chars(cfg, "pdf_allow")
    findings = []
    for i, line in enumerate(text.splitlines(), 1):
        for j, ch in enumerate(line, 1):
            # The PDF allowlist is consulted FIRST. Every entry on it that mattered
            # named a codepoint that is also banned in source: the four curly quotes
            # are banned so a pasted one fails, and allowed in rendered output
            # because a renderer emitting them is correct typography. Testing banned
            # first made all four entries dead, and the manifest advertised them as
            # live. It went unnoticed because no rendered resume had contained an
            # apostrophe until the .tex path started rendering.
            if ch in allow:
                continue
            if ch in banned:
                findings.append(Finding(
                    "pdf-banned-codepoint", path, i, j,
                    f"U+{ord(ch):04X} {_name(ch)} in rendered output",
                ))
            elif ord(ch) > 127:
                findings.append(Finding(
                    "pdf-unknown-non-ascii", path, i, j,
                    f"U+{ord(ch):04X} {_name(ch)} in rendered output is not on the "
                    f"PDF allowlist",
                ))
    floor = cfg.get("cut", {}).get("target_fill")
    cover_glob = cfg.get("cover_letter", {}).get("pdf_glob")
    # Matched relative to the PROFILE, like every other artifact pattern. Matched
    # against the engine root instead, this exemption silently stopped applying when
    # the artifacts moved, and the effect was a check getting quietly STRICTER: every
    # cover letter began failing a fill floor that exists for resumes, because a
    # resume that underfills wasted a cut entry and a letter that fills a page is a
    # letter nobody finishes. A rule that starts firing where it was exempted is as
    # wrong as one that stops firing, and harder to notice.
    if cover_glob and fnmatch.fnmatch(
            _scope_rel(path, ROOT, _data_root(ROOT)).replace(os.sep, "/"),
            cover_glob):
        floor = None            # a letter's length is its word count, not its fill
    if floor:
        try:
            fill = pdf_text.page_fill(path)
        except pdf_text.PdfTextError as e:
            raise LinterError(f"cannot measure fill on {path}: {e}")
        if fill < floor:
            findings.append(Finding(
                "resume-page-fill", path, 1, 1,
                f"final page is {fill * 100:.1f}% full against a {floor * 100:.0f}% "
                f"floor; one page is a ceiling with no floor, and an underfilled "
                f"page wastes the space a cut entry could occupy",
            ))
    max_pages = cfg.get("artifacts", {}).get("max_pages")
    if max_pages and pages > max_pages:
        findings.append(Finding(
            "resume-one-page", path, 1, 1,
            f"renders to {pages} pages against a limit of {max_pages}",
        ))
    return findings


# --------------------------------------------------------------------------
# driver
# --------------------------------------------------------------------------

IMPLEMENTED = {
    "banned-codepoint", "unknown-non-ascii", "banned-word", "pragma-missing-reason",
    "char-cap", "placeholder-marker", "not-ready-entry", "font-floor",
    "internal-only-tracked", "orphan-rule-file", "pdf-banned-codepoint",
    "pdf-unknown-non-ascii", "resume-one-page", "resume-page-fill",
    "tex-markup-shorthand",
    "stale-citation", "reframe-vocabulary", "cover-letter-length",
    "skill-provenance", "followup-window", "contact-verification",
    "letter-resume-consistency", "acronym-expansion", "unstated-antecedent",
    "outreach-template-version",
}


def verify_register(cfg):
    """A rule marked enforced with no code, or code with no register entry, is a
    silent hole. Both directions are checked against the canonical config. A
    fixture config overrides a section and may carry a partial register, so the
    unregistered-code direction is checked against the canonical config only."""
    enforced = set(enforced_rule_ids(cfg))
    missing = enforced - IMPLEMENTED
    if missing:
        raise LinterError(
            f"{CONFIG_NAME} marks these enforced with no implementation: {sorted(missing)}")
    import profile_paths
    if cfg.get("_path") == profile_paths.config_path(required=False):
        extra = IMPLEMENTED - enforced
        if extra:
            raise LinterError(
                f"these are implemented but not in the register: {sorted(extra)}")


def lint(root, cfg, paths=None):
    findings = []
    if paths:
        text_paths = []
        for path in paths:
            if not os.path.exists(path):
                raise LinterError(f"no such path: {path}")
            if path.lower().endswith(".pdf"):
                findings += check_pdf(path, cfg)
            else:
                findings += check_text(path, cfg)
                text_paths.append(path)
        findings += check_internal_only(root, cfg, paths=text_paths)
        # Every glob driven check, run and then filtered to the given paths. These
        # used to run in a sweep only, so the gate blessed an artifact against a
        # smaller rule set than the sweep would apply to the same file, and a cover
        # letter passed the gate while `make lint` failed it. One implementation,
        # both entry points.
        wanted = {os.path.abspath(p) for p in paths}
        for check in (check_placeholders, check_not_ready, check_font_floor,
                      check_rule_file_wiring, check_tex_markup_shorthands,
                      check_reframe_vocabulary, check_cover_letter_length,
                      check_skill_provenance, check_followup_window,
                      check_contact_verification, check_letter_resume_consistency,
                      check_acronym_expansion, check_outreach_template_version):
            findings += [f for f in check(root, cfg)
                         if os.path.abspath(f.path) in wanted]
        return findings

    for path in collect_files(root, cfg):
        findings += check_text(path, cfg)
    findings += check_placeholders(root, cfg)
    findings += check_not_ready(root, cfg)
    findings += check_font_floor(root, cfg)
    findings += check_internal_only(root, cfg)
    findings += check_rule_file_wiring(root, cfg)
    findings += check_tex_markup_shorthands(root, cfg)
    findings += check_reframe_vocabulary(root, cfg)
    findings += check_cover_letter_length(root, cfg)
    findings += check_skill_provenance(root, cfg)
    findings += check_followup_window(root, cfg)
    findings += check_contact_verification(root, cfg)
    findings += check_letter_resume_consistency(root, cfg)
    findings += check_acronym_expansion(root, cfg)
    findings += check_unstated_antecedent(root, cfg)
    findings += check_outreach_template_version(root, cfg)
    findings += check_citations(root, cfg)
    for pdf in _pipeline_pdfs(root, cfg):
        findings += check_pdf(pdf, cfg)
    return findings


# --------------------------------------------------------------------------
# manifest
# --------------------------------------------------------------------------

def _sources(rule):
    out = []
    for s in rule.get("sources", []):
        if isinstance(s, dict) and "file" in s:
            out.append(f"`{s['file']}:{s['line']}`")
        elif isinstance(s, dict):
            out.append(s.get("note", ""))
        else:
            out.append(f"`{s}`")
    return ", ".join(out)


CITATION_RE = re.compile(
    r'\{\s*file\s*=\s*"([^"]+)"\s*,\s*line\s*=\s*(\d+)\s*,\s*quote\s*=\s*'
    r'"((?:[^"\\]|\\.)*)"\s*\}')


def refresh_citations(cfg):
    """Re-find each citation's quote in its file and rewrite the line number.

    Every edit to a cited file shifts the lines below it, and stale-citation then
    fires on citations that are correct in substance and wrong in arithmetic. Doing
    that arithmetic by hand is precisely what the check exists to replace, so it is
    done here instead.

    Rewriting is keyed on the citation's own text, matched as a whole triple, not on
    its file and line. Two citations that happened to share a file and a line were
    otherwise indistinguishable, and the first one found was rewritten twice while
    the second kept a number that was already wrong.

    The QUOTE is the anchor and is never changed. If a quote no longer appears
    anywhere in its file, that is a real finding about the citation, not arithmetic,
    and this refuses to paper over it.
    """
    config_path = cfg["_path"]
    base = os.path.dirname(config_path)
    text = open(config_path, encoding="utf-8").read()
    moved, unfindable = [], []

    def rewrite(m):
        rel, old, quote = m.group(1), int(m.group(2)), m.group(3)
        target = os.path.join(base, rel)
        if not os.path.exists(target):
            unfindable.append((rel, old, quote, "file does not exist"))
            return m.group(0)
        needle = quote.replace('\\"', '"').replace("\\\\", "\\")
        hits = [i for i, l in enumerate(read_lines(target), 1) if needle in l]
        if not hits:
            unfindable.append((rel, old, quote, "quote is gone"))
            return m.group(0)
        new_line = old if old in hits else hits[0]
        if new_line != old:
            moved.append((rel, old, new_line))
        return m.group(0).replace(f"line = {old}", f"line = {new_line}", 1)

    updated = CITATION_RE.sub(rewrite, text)
    if moved:
        with open(config_path, "w", encoding="utf-8") as f:
            f.write(updated)
    for rel, old, new_line in moved:
        print(f"  {rel}:{old} -> :{new_line}")
    print(f"{len(moved)} citation(s) moved")
    if unfindable:
        print(f"\n{len(unfindable)} citation(s) this cannot fix by arithmetic. These "
              f"are real findings\nabout the citation and are left for you:")
        for rel, old, quote, why in unfindable:
            print(f"  {rel}:{old} {why}: {quote!r}")
        return 1
    return 0


def render_manifest(cfg):
    meta = cfg.get("meta", {})
    rules = cfg.get("rules", [])
    enforced = [r for r in rules if r.get("status") == "enforced"]
    declared = [r for r in rules if r.get("status") != "enforced"]
    words = ", ".join(cfg.get("words", {}).get("banned", []))

    out = []
    add = out.append
    add("# Writing rules manifest")
    add("")
    add(f"Generated from `{CONFIG_NAME}` by `{meta.get('enforcer')} --manifest`. "
        f"Do not hand edit: hand maintaining this file would reintroduce the drift "
        f"the config exists to remove.")
    add("")
    add(f"Config last updated {meta.get('updated')}. "
        f"{len(enforced)} rules enforced, {len(declared)} declared and not enforced.")
    add("")
    add("## Enforced")
    add("")
    add("| Rule id | Rule | Enforced by | Stated in |")
    add("|---|---|---|---|")
    for r in enforced:
        by = r.get("enforcer", "scripts/lint_writing.py").rsplit("/", 1)[-1]
        add(f"| `{r['id']}` | {r['title']} | `{by}` | {_sources(r)} |")
    add("")
    for r in enforced:
        if r.get("note"):
            add(f"- **`{r['id']}`**: {r['note']}")
    add("")
    add("## Declared, not enforced")
    add("")
    add("A rule stated and not checked should be visible as such rather than implied "
        "to be covered.")
    add("")
    add("| Rule id | Rule | Stated in | Why it is not enforced |")
    add("|---|---|---|---|")
    for r in declared:
        add(f"| `{r['id']}` | {r['title']} | {_sources(r)} | "
            f"{' '.join(r.get('reason', '').split())} |")
    add("")
    add("## Banned codepoints")
    add("")
    add("| Codepoint | Name |")
    add("|---|---|")
    for cp in cfg.get("codepoints", {}).get("banned", []):
        add(f"| U+{cp} | {_name(chr(int(cp, 16)))} |")
    add("")
    add("## Allowlists")
    add("")
    add("Every entry carries a date and a reason. An allowlist is not grown to make a "
        "run pass.")
    add("")
    add("| Scope | Codepoint | Name | Dated | Reason |")
    add("|---|---|---|---|---|")
    for scope, key in (("source", "source_allow"), ("rendered PDF", "pdf_allow")):
        for e in cfg.get("codepoints", {}).get(key, []):
            add(f"| {scope} | U+{e['cp']} | {_name(chr(int(e['cp'], 16)))} | "
                f"{e['dated']} | {' '.join(e['reason'].split())} |")
    add("")
    add("## Named exemptions")
    add("")
    add("| Kind | Where | Dated | Reason |")
    add("|---|---|---|---|")
    for e in cfg.get("scan", {}).get("exclude_paths", []):
        add(f"| scan path | `{e['path']}` | {e['dated']} | {' '.join(e['reason'].split())} |")
    for s in cfg.get("font", {}).get("sub_floor_sites", []):
        add(f"| sub floor font | `{s['file']}:{s['line']}` at {s['size_pt']}pt | "
            f"{s['dated']} | {' '.join(s['reason'].split())} |")
    add("")
    r = cfg.get("renderer", {})
    if r:
        add("## Renderer")
        add("")
        add(f"Pinned to {r.get('engine')} {r.get('version')}, characterized "
            f"{r.get('characterized')} by `{r.get('fixture')}`. A render against a "
            f"different version refuses, because the transform table below is only "
            f"true of the version it was measured on.")
        add("")
        add("Measured transforms. The .tex master holds final wording as markup, so "
            "every bullet travels this path; under the retired Typst path content "
            "arrived as a data value and was not parsed as markup at all.")
        add("")
        add("| Typed in .tex body text | Renders as |")
        add("|---|---|")
        for seq, renders in (("--", "U+2013 EN DASH"), ("---", "U+2014 EM DASH"),
                             ("``x''", "U+201C U+201D curly double quotes"),
                             ("`x'", "U+2018 U+2019 curly single quotes"),
                             ("'", "U+2019, the apostrophe"),
                             ("...", "three ASCII periods, unchanged"),
                             ("~", "an ordinary space, not U+00A0")):
            add(f"| `{seq}` | {renders} |")
        add("")
    add("## Banned words")
    add("")
    # Assembled so this source carries no live pragma while the manifest gets one.
    pragma = "writing-" + 'lint: allow=banned-word reason="the manifest lists them"'
    add(f"{words} <!-- {pragma} -->")
    add("")
    add("Suppress a single line with a pragma carrying a reason. The pragma covers its "
        "own line only, and a pragma without a reason is itself a violation "
        "(`pragma-missing-reason`).")
    add("")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--root", default=ROOT, help="repo root to sweep")
    ap.add_argument("--paths", nargs="+", help="lint these paths only, exclusions ignored")
    ap.add_argument("--paths0", action="store_true",
                    help="read NUL separated paths from stdin instead. The artifact "
                         "filenames hold a space and an apostrophe and the job "
                         "folders hold commas and parentheses, so the pre-commit "
                         "hook pipes `git diff -z` straight in rather than letting a "
                         "shell word split them")
    ap.add_argument("--manifest", action="store_true", help="regenerate the manifest")
    ap.add_argument("--refresh-citations", action="store_true",
                    help="re-find every citation's quote and rewrite its line number. "
                         "Editing a cited file shifts every line below the edit, and "
                         "hand recomputing them is what stale-citation exists to "
                         "replace")
    ap.add_argument("--quiet", action="store_true", help="findings only, no summary")
    ap.add_argument("--respect-exclusions", action="store_true",
                    help="apply scan.exclude_paths to --paths too; the pre-commit "
                         "hook needs this, the generation gate must not have it")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if args.paths0:
        raw = sys.stdin.buffer.read().decode("utf-8")
        args.paths = [p for p in raw.split("\0") if p]
        if not args.paths:
            if not args.quiet:
                print("clean: nothing on stdin", file=sys.stderr)
            return 0
    try:
        cfg = load_config(root)
        verify_register(cfg)
        if args.refresh_citations:
            return refresh_citations(cfg)
        if args.manifest:
            # The manifest is a generated view of THIS profile's rules, so it
            # sits beside them rather than in the shared engine.
            import profile_paths
            out = profile_paths.profile_path(
                cfg.get("meta", {}).get("manifest", "WRITING-RULES.md"))
            with open(out, "w", encoding="utf-8") as f:
                f.write(render_manifest(cfg))
            print(f"wrote {os.path.relpath(out, ROOT)}")
            return 0
        paths = args.paths
        if paths:
            # Registry scope "input" applies however the file is reached, not only
            # in a sweep. A fetched job posting is not the user's prose, and a rule
            # that holds in one entry point and not another is the drift this
            # config exists to remove. Skipped out loud, never in silence.
            kept, skipped = [], []
            for path in paths:
                rel = os.path.relpath(os.path.abspath(path), root)
                (skipped if _input_scoped(rel, cfg) else kept).append(path)
            if skipped and not args.quiet:
                for path in skipped:
                    print(f"skipped {path}: registered scope input, fetched verbatim "
                          f"and not governed by these rules", file=sys.stderr)
            paths = kept
            if not paths:
                if not args.quiet:
                    print("clean: every given path is scope input", file=sys.stderr)
                return 0
        if paths and args.respect_exclusions:
            kept = []
            for p in paths:
                rel = os.path.relpath(os.path.abspath(p), root)
                if not _excluded(rel, cfg):
                    kept.append(p)
            paths = kept
            if not paths:
                if not args.quiet:
                    print("clean: all given paths are excluded by config",
                          file=sys.stderr)
                return 0
        findings = lint(root, cfg, paths)
    except LinterError as e:
        print(f"lint_writing: {e}", file=sys.stderr)
        return 2

    findings.sort(key=lambda f: (f.path, f.line, f.col, f.rule))
    for f in findings:
        print(f)
    if not args.quiet:
        scope = f"{len(args.paths)} path(s)" if args.paths else os.path.relpath(root, ROOT) or "repo"
        if findings:
            rules = sorted({f.rule for f in findings})
            print(f"\n{len(findings)} violation(s) in {scope}: {', '.join(rules)}",
                  file=sys.stderr)
        else:
            print(f"clean: {scope}", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
