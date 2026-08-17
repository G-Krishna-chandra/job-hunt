#!/usr/bin/env python3
"""
Cut the two page master resume down to a tailored one page .tex.

templates/master-resume.tex holds every entry at final wording. Each entry sits
between `%% ENTRY: <id>` and `%% END ENTRY: <id>`, so tailoring is deleting whole
blocks by id. Wording is never edited here: this tool only removes.

    python scripts/cut_resume.py --list
    python scripts/cut_resume.py --keep rite,satven,mlcompiler --out resumes/X.tex
    python scripts/cut_resume.py --verify-each

Three things the master's structure requires this tool to handle, found by
reading it rather than by assuming a delete is enough:

  1. `\\section{Experience}` and `\\section{Projects}` sit OUTSIDE every entry
     block, so dropping all the entries under one leaves a heading and a rule
     line over nothing. A section is dropped when it owned entries and all of
     them were cut. `\\section{Education}` owns no entries and always survives.
  2. The `\\vspace` between two entries sits outside both, so a cut leaves it
     behind and the gaps accumulate. Runs are collapsed and trailing ones before
     a section or the end of the document are removed.
  3. `\\section{Technologies}` sits INSIDE its entry block, so it needs no
     special handling; cutting that id removes its heading too.

--verify-each deletes each block in turn and compiles the result. It checked brace
and environment balance only for as long as no engine was installed, which was the
weaker claim. Balance is still checked first, so an unbalanced cut is reported as
unbalanced rather than as a compile failure.
"""
import argparse
import difflib
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths  # noqa: E402

MASTER = profile_paths.profile_path("templates", "master-resume.tex",
                                    required=False)

ENTRY_RE = re.compile(r"^%%\s*ENTRY:\s*(\S+)\s*$")
END_RE = re.compile(r"^%%\s*END ENTRY:\s*(\S+)\s*$")
SECTION_RE = re.compile(r"\\section\{([^}]*)\}")
VSPACE_RE = re.compile(r"^\s*\\vspace\{[^}]*\}\s*$")


def parse(lines):
    """-> ({id: (start, end)} 1-indexed inclusive, [(line, title)])"""
    blocks, open_id, sections = {}, None, []
    for i, line in enumerate(lines, 1):
        m = ENTRY_RE.match(line)
        if m:
            if open_id:
                raise SystemExit(f"line {i}: ENTRY {m.group(1)} inside unclosed {open_id}")
            open_id, start = m.group(1), i
            continue
        m = END_RE.match(line)
        if m:
            if m.group(1) != open_id:
                raise SystemExit(f"line {i}: END ENTRY {m.group(1)} closes {open_id}")
            blocks[open_id] = (start, i)
            open_id = None
            continue
        if SECTION_RE.search(line):
            sections.append((i, SECTION_RE.search(line).group(1)))
    if open_id:
        raise SystemExit(f"unclosed ENTRY {open_id}")
    return blocks, sections


def section_owns(blocks, sections, lines):
    """-> {section line: [entry ids under it]}, skipping sections inside a block."""
    owns = {}
    inside = {ln for s, e in blocks.values() for ln in range(s, e + 1)}
    outer = [(ln, title) for ln, title in sections if ln not in inside]
    # A block carrying its own \section heads its own section and is not owned by
    # the preceding one. Without this, keeping `technologies` kept the `Projects`
    # heading alive after every project entry had been cut.
    self_headed = {bid for bid, (s, e) in blocks.items()
                   if any(SECTION_RE.search(lines[i - 1]) for i in range(s, e + 1))}
    for idx, (ln, _title) in enumerate(outer):
        nxt = outer[idx + 1][0] if idx + 1 < len(outer) else len(lines) + 1
        owns[ln] = [bid for bid, (s, _e) in blocks.items()
                    if ln < s < nxt and bid not in self_headed]
    return owns


def load_cut_config():
    try:
        import tomllib
    except ImportError:
        return {}
    path = profile_paths.config_path()
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f).get("cut", {})


def pinned_ids(lines, blocks, sections, cfg):
    """Work experience is never cut. Pinned by section, so a job added to the master
    is pinned the day it lands rather than the day someone remembers to list it."""
    names = set(cfg.get("pinned_sections", []))
    if not names:
        return set()
    owns = section_owns(blocks, sections, lines)
    out = set()
    for ln, title in sections:
        if title.strip() in names:
            out |= set(owns.get(ln, []))
    return out


def render_and_measure(lines, workdir):
    """Compile a candidate cut and measure how full its last page is."""
    engine = shutil.which("pdflatex")
    if not engine:
        raise SystemExit(
            "--fit needs a TeX engine to measure what fits, and none is installed. "
            "Install BasicTeX, then re-run. Until then pass --keep explicitly and "
            "check the page yourself; see tex-pdf-unchecked in WRITING-RULES.md."
        )
    os.makedirs(workdir, exist_ok=True)
    tex = os.path.join(workdir, "candidate.tex")
    with open(tex, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    proc = subprocess.run([engine, "-interaction=nonstopmode", "-halt-on-error",
                           "-output-directory", workdir, tex],
                          capture_output=True, text=True)
    pdf = os.path.join(workdir, "candidate.pdf")
    if proc.returncode != 0 or not os.path.exists(pdf):
        tail = "\n".join(proc.stdout.splitlines()[-15:])
        raise SystemExit(f"candidate did not compile:\n{tail}")
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import pdf_text
    return pdf_text.page_count(pdf), pdf_text.page_fill(pdf)


def fit(lines, ranked, cfg, workdir):
    """Largest set that fits, not the smallest set that is relevant.

    Greedy by rank: start from the pinned entries, then work down the ranking taking
    every entry that still leaves one page. Filtering by relevance alone produced a
    page a quarter empty, which is a defect the one page ceiling could not see.

    An entry that would spill is skipped rather than ending the walk, because rank
    order and height are unrelated. Stopping at the first one that does not fit
    stranded rank mlcompiler,hackmarket,cris,technologies at 93.0% fill, under the
    floor, while technologies was still unplaced and would have taken it to 101.3%.
    That is this tool handing the gate something the gate then refuses.
    """
    blocks, sections = parse(lines)
    keep = set(pinned_ids(lines, blocks, sections, cfg))
    pages, fill = render_and_measure(cut(lines, keep), workdir)
    print(f"  pinned {sorted(keep)}: {pages} page(s), fill {fill * 100:.1f}%")
    for bid in ranked:
        if bid in keep or bid not in blocks:
            continue
        pages, fill = render_and_measure(cut(lines, keep | {bid}), workdir)
        if pages > cfg.get("max_pages", 1):
            print(f"  + {bid:<14} would spill to {pages} pages, skipped")
            continue
        keep.add(bid)
        print(f"  + {bid:<14} {pages} page(s), fill {fill * 100:.1f}%")
    unranked = sorted(set(blocks) - keep - set(ranked))
    if unranked:
        print(f"  not ranked, never considered: {unranked}")
    return keep


def bullet_diff(master_lines, tailored_lines):
    """Word level diff of every reframed bullet against its closest master original.

    Reframing overrides the use-as-written note on approved bullets deliberately, so
    the diff is how that decision stays visible instead of being discovered later.
    """
    grab = lambda ls: [l.strip() for l in ls if l.strip().startswith("\\item")]
    master, tailored = grab(master_lines), grab(tailored_lines)
    master_set = set(master)
    out = []
    for bullet in tailored:
        if bullet in master_set:
            continue
        match = difflib.get_close_matches(bullet, master, n=1, cutoff=0.3)
        out.append((bullet, match[0] if match else None))
    return out


SKILLS_RE = re.compile(r"(\\textbf\{Languages, Technologies)")
COURSEWORK_RE = re.compile(r"(\\textbf\{Relevant Coursework: \})(.*)$")


def substitute(lines, skills=None, coursework=None):
    """Replace the Technologies payload and the coursework list.

    The ONE bounded exception to never editing wording. Both lines may be SELECTED
    FROM and REORDERED and may never gain an item, which is enforced upstream by
    scripts/select_skills.py reading a bank whose entries carry provenance, and
    downstream by skill-provenance on the rendered file. Every other kind of
    tailoring cuts whole entries.

    The coursework line is not inside an entry block, so a cut cannot reach it at
    all; that is why it is handled here rather than by choosing ids.
    """
    out = []
    for line in lines:
        if skills and SKILLS_RE.search(line):
            indent = line[: len(line) - len(line.lstrip())]
            out.append(indent + skills)
            continue
        if coursework:
            m = COURSEWORK_RE.search(line)
            if m:
                out.append(line[: m.start(2)] + coursework)
                continue
        out.append(line)
    return out


def cut(lines, keep):
    blocks, sections = parse(lines)
    unknown = set(keep) - set(blocks)
    if unknown:
        raise SystemExit(f"no such entry id: {sorted(unknown)}. Known: {sorted(blocks)}")
    drop_lines = set()
    for bid, (s, e) in blocks.items():
        if bid not in keep:
            drop_lines |= set(range(s, e + 1))
    for ln, owned in section_owns(blocks, sections, lines).items():
        if owned and not any(b in keep for b in owned):
            drop_lines.add(ln)

    out = [l for i, l in enumerate(lines, 1) if i not in drop_lines]

    # collapse the \vspace runs that a cut leaves stranded
    cleaned, pending = [], []
    for line in out:
        if VSPACE_RE.match(line):
            pending.append(line)
            continue
        if pending:
            if line.strip() and not SECTION_RE.search(line) and "\\end{document}" not in line:
                cleaned.append(pending[0])
            pending = []
        cleaned.append(line)
    return cleaned


def balanced(lines):
    text = re.sub(r"(?<!\\)%.*$", "", "\n".join(lines), flags=re.M)
    nb = text.replace("\\{", "").replace("\\}", "")
    begins = sorted(re.findall(r"\\begin\{(\w+)\}", text))
    ends = sorted(re.findall(r"\\end\{(\w+)\}", text))
    return nb.count("{") == nb.count("}") and begins == ends


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--master", default=MASTER)
    ap.add_argument("--keep", help="comma separated entry ids to keep")
    ap.add_argument("--out", help="write the tailored .tex here")
    ap.add_argument("--list", action="store_true", help="list entry ids")
    ap.add_argument("--fit", action="store_true",
                    help="greedy: add ranked entries while it still fits one page")
    ap.add_argument("--rank", help="relevance order for --fit, comma separated")
    ap.add_argument("--diff", help="word level diff of a tailored .tex against the master")
    ap.add_argument("--skills",
                    help="replacement Technologies payload from select_skills.py; "
                         "selection and reordering only, never an addition")
    ap.add_argument("--coursework",
                    help="replacement coursework list, comma separated")
    ap.add_argument("--verify-each", action="store_true",
                    help="delete each block in turn and check the result is balanced")
    args = ap.parse_args()

    lines = open(args.master, encoding="utf-8").read().splitlines()
    blocks, sections = parse(lines)

    if args.list:
        owns = section_owns(blocks, sections, lines)
        for bid, (s, e) in sorted(blocks.items(), key=lambda kv: kv[1][0]):
            sec = next((t for ln, t in sections
                        if ln in owns and bid in owns[ln]), "(own section)")
            print(f"  {bid:<14} lines {s:>3}-{e:<3} {e - s + 1:>3} lines   under: {sec}")
        return 0

    if args.verify_each:
        workdir = profile_paths.profile_path(".fit-work", required=False)
        engine = shutil.which("pdflatex")
        if not engine:
            raise SystemExit(
                "--verify-each compiles each cut and needs pdflatex, which is not "
                "installed. Balance alone was the weaker claim this replaced."
            )
        print(f"deleting each of {len(blocks)} blocks in turn, compiling every result")
        bad = 0
        cases = [(bid, set(blocks) - {bid}) for bid in sorted(blocks)]
        cases.append(("(everything)", set()))
        for bid, keep in cases:
            out = cut(lines, keep)
            if not balanced(out):
                print(f"  drop {bid:<14} UNBALANCED, not offered to the engine")
                bad += 1
                continue
            try:
                pages, fill = render_and_measure(out, workdir)
            except SystemExit as e:
                print(f"  drop {bid:<14} DID NOT COMPILE")
                for line in str(e).splitlines()[-4:]:
                    print(f"      {line}")
                bad += 1
                continue
            print(f"  drop {bid:<14} compiles, {pages} page(s), fill {fill * 100:5.1f}%")
        print("\nverification " + ("PASSED" if not bad else f"FAILED ({bad})"))
        print("Each cut was compiled, not merely checked for balance. Page counts\n"
              "above are of the cut alone and are not a claim about any tailored file.")
        return 1 if bad else 0

    if args.diff:
        pairs = bullet_diff(lines, open(args.diff, encoding="utf-8").read().splitlines())
        if not pairs:
            print("no reframed bullets: every bullet is verbatim from the master")
            return 0
        print(f"{len(pairs)} reframed bullet(s), master original first:")
        for new, old in pairs:
            print()
            if old is None:
                print(f"  NEW, no close match in the master:\n    + {new}")
                continue
            print(f"    - {old}")
            print(f"    + {new}")
            diff = difflib.ndiff(old.split(), new.split())
            changes = [d for d in diff if d[0] in "+-"]
            print(f"    words: {' '.join(changes)}")
        return 0

    cutcfg = load_cut_config()
    if args.fit:
        ranked = [r.strip() for r in (args.rank or "").split(",") if r.strip()]
        keep = fit(lines, ranked, cutcfg,
                   profile_paths.profile_path(".fit-work", required=False))
    elif args.keep:
        keep = {k.strip() for k in args.keep.split(",") if k.strip()}
    else:
        ap.error("pass --keep, --fit, --list, --diff, or --verify-each")

    forced = pinned_ids(lines, blocks, sections, cutcfg) - keep
    if forced:
        print(f"pinned by section, added back: {sorted(forced)}")
        keep |= forced
    out = cut(lines, keep)
    if args.skills or args.coursework:
        out = substitute(out, skills=args.skills, coursework=args.coursework)
    if not balanced(out):
        raise SystemExit("cut produced an unbalanced document, refusing to write")
    dropped = sorted(set(blocks) - keep)
    text = "\n".join(out) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {os.path.relpath(args.out, ROOT)}: kept {sorted(keep)}, "
              f"dropped {dropped}")
        print(f"  {len(lines)} lines -> {len(out)} lines")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
