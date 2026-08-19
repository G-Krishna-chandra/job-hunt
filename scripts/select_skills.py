#!/usr/bin/env python3
"""
Select and order the Technologies line and the coursework line for one posting.

This is the ATS keyword surface. Mirroring a posting's keywords does not change a
resume's score, but it is what makes the application findable when a recruiter
searches inside the ATS, and that search drives a large share of surfacing at big
companies. So the ordering is not cosmetic: recruiter search and human skim both
read left to right, and what leads is what gets found.

It is also the one place this system would otherwise happily lie. The Dynamo posting
asks for Kubernetes, Rust, and Golang, and none of the three is true. So:

  - selection may DROP and REORDER. It may never add. Everything emitted comes from
    the bank in content/portfolio.yaml.
  - a skill whose used_in is empty cannot be emitted at all, whatever the posting
    asks for. That is the anti-stuffing rule and skill-provenance enforces it.
  - the line is capped, because a skills section running several lines reads as
    stuffing to a human even when every item is true, and it dilutes the items that
    matter.

    python scripts/select_skills.py --job "NVIDIA - ..." [--grouped] [--trace]

The bounded exception this implements: the technologies block and the coursework
line may be SELECTED FROM and REORDERED. They may never gain an item. Everywhere
else, tailoring cuts whole entries and never edits wording.
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths

# The order groups appear in when the line is grouped, and the label for each.
GROUP_ORDER = [
    ("languages", "Languages"),
    ("systems_ml", "Systems & ML"),
    ("infrastructure", "Infrastructure"),
    ("data", "Data"),
]


def load_portfolio():
    import yaml
    with open(profile_paths.profile_path("content", "portfolio.yaml"),
              encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_config():
    import tomllib
    with open(profile_paths.config_path(), "rb") as f:
        return tomllib.load(f)


def jd_keywords(jd_text):
    """Tokens the posting uses, lowercased. Deliberately dumb: the point is to find
    which of OUR skills the posting mentions, not to parse the posting."""
    return {t.lower() for t in re.findall(r"[A-Za-z][A-Za-z0-9+#._-]*", jd_text)}


def matches(skill_name, keywords):
    """A bank entry matches the posting when every word of its name appears there.
    Multi word entries such as "continuous batching" therefore need both words."""
    parts = [p for p in re.findall(r"[A-Za-z][A-Za-z0-9+#._-]*", skill_name.lower())
             if len(p) > 1]
    return bool(parts) and all(p in keywords for p in parts)


def ordered_candidates(bank, jd_text, prefer=None):
    """The full ordered candidate list, longest first. -> (ordered, hit, blocked)

    Order is the whole judgment: the posting's own keywords first, then the
    remainder by the operator's group preference, and within that a shipped skill
    ahead of a benchmarked one. How MANY of them fit is not decided here, because
    character count cannot answer it. See fit_by_render.
    """
    keywords = jd_keywords(jd_text)
    usable, blocked = [], []
    for s in bank:
        (usable if s.get("used_in") else blocked).append(s)

    hit = [s for s in usable if matches(s["name"], keywords)]
    rest = [s for s in usable if s not in hit]
    # The posting's own words lead, then the remainder in the operator's group
    # order. Which of two true skills is worth more to a given reader is a judgment,
    # so it is made explicitly per posting, the same way --fit takes a --rank, rather
    # than guessed from a weight baked into the bank.
    # Among the remainder, a shipped thing outranks a benchmarked one. LangChain and
    # LlamaIndex displaced Docker and Redis on a posting whose JD names none of the
    # four, which put two things the user evaluated ahead of two things they shipped.
    # This never reorders a JD keyword: a posting that names an evaluated skill still
    # gets it first, because the reader asked for it.
    evidence_rank = {"production": 0, "evaluated": 1}
    # Evidence is the PRIMARY key here, ahead of the group preference. A shipped
    # thing beats a benchmarked one even when the benchmarked one sits in the group
    # this posting cares about most, because the group preference is a guess about
    # relevance and evidence is a fact about the work.
    rank = {g: i for i, g in enumerate(prefer)} if prefer else {}
    rest.sort(key=lambda s: (evidence_rank.get(s.get("evidence", "production"), 1),
                             rank.get(s.get("group", "other"), len(rank))))
    ordered = hit + rest
    return ordered, hit, blocked


def emit(ordered, hit, count, grouped=False):
    """The first `count` candidates, as (label, [names]) groups plus a trace."""
    taken = ordered[:count]
    trace = [(s, s in hit) for s in taken]
    if not grouped:
        return [(None, [s["name"] for s in taken])], trace
    by_group = {}
    for s in taken:
        by_group.setdefault(s.get("group", "other"), []).append(s)
    lead = [g for g, _l in GROUP_ORDER if any(s in hit for s in by_group.get(g, []))]
    order = lead + [g for g, _l in GROUP_ORDER if g not in lead]
    out = []
    for g in order:
        members = by_group.get(g, [])
        if members:
            out.append((dict(GROUP_ORDER).get(g, g), [s["name"] for s in members]))
    return out, trace


def fit_by_render(ordered, hit, keep_ids, grouped=False, max_pages=1):
    """The largest prefix of `ordered` that still renders to one page. -> count

    The same move --fit makes for entries, for the same reason. A character cap was
    a proxy for a wrapping constraint and the proxy failed in the only way that
    matters: a 160 character payload spilled the page while a 170 character one did
    not, because where the words break depends on the words. So this renders instead
    of estimating, and there is no number left to tune.

    Binary search rather than growing one at a time, because the predicate is
    monotone: adding an item to the line never makes the document shorter. Five
    renders instead of twenty.
    """
    import cut_resume
    lines = open(profile_paths.profile_path("templates", "master-resume.tex"),
                 encoding="utf-8").read().splitlines()
    base = cut_resume.cut(lines, set(keep_ids))
    work = profile_paths.profile_path(".fit-work", required=False)

    def fits(count):
        emitted, _trace = emit(ordered, hit, count, grouped)
        candidate = cut_resume.substitute(base, skills=render_line(emitted, grouped))
        pages, _fill = cut_resume.render_and_measure(candidate, work)
        return pages <= max_pages

    if not fits(0):
        raise SystemExit(
            "the cut does not hold one page with NO skills line at all, so no "
            "selection can rescue it. Cut an entry first."
        )
    lo, hi = 0, len(ordered)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def plan(bank, jd_text, ranked, cfg, prefer=None, grouped=False, max_pages=1):
    """Place ENTRIES first, then fill the remaining space with skills.

    -> (keep_ids, skills_count, ordered, hit)

    Both --fit and the skills search consume the same page, so the order they run in
    decides what gets dropped. Skills first is the wrong order: the line pads to the
    largest prefix that holds one page, and an entry that would have fitted never
    gets offered. A resume thin on experience carrying a long keyword list is worse
    than one carrying an extra project.

    So entries are fitted against the MINIMUM line the resume must carry, which is
    the skills the posting itself names. Those are the keyword surface and are not
    negotiable; everything after them is filler and waits its turn. Then the filler
    fills whatever the entries left.
    """
    import cut_resume
    lines = open(profile_paths.profile_path("templates", "master-resume.tex"),
                 encoding="utf-8").read().splitlines()
    blocks, sections = cut_resume.parse(lines)
    ordered, hit, _blocked = ordered_candidates(bank, jd_text, prefer=prefer)
    work = profile_paths.profile_path(".fit-work", required=False)

    floor_line = render_line(emit(ordered, hit, len(hit), grouped)[0], grouped)

    def pages_for(keep, skills_line):
        candidate = cut_resume.substitute(cut_resume.cut(lines, set(keep)),
                                          skills=skills_line)
        return cut_resume.render_and_measure(candidate, work)[0]

    keep = set(cut_resume.pinned_ids(lines, blocks, sections, cfg))
    for bid in ranked:
        if bid in keep or bid not in blocks:
            continue
        if pages_for(keep | {bid}, floor_line) <= max_pages:
            keep.add(bid)
    count = fit_by_render(ordered, hit, keep, grouped=grouped, max_pages=max_pages)
    return keep, count, ordered, hit


def render_line(emitted, grouped):
    """The LaTeX body of the Technologies entry."""
    esc = lambda t: t.replace("&", r"\&")
    if not grouped:
        return (r"\textbf{Languages, Technologies \& Frameworks:} "
                + esc(", ".join(emitted[0][1])))
    parts = [rf"\textbf{{{esc(label)}:}} " + esc(", ".join(names))
             for label, names in emitted]
    return r" \\ ".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--job", required=True, help="job folder name under job-content/")
    ap.add_argument("--keep", required=True,
                    help="the entry ids this resume keeps; the line is fitted by "
                         "rendering against that cut, so it has to know it")
    ap.add_argument("--grouped", action="store_true",
                    help="group the line by category instead of one flat list")
    ap.add_argument("--trace", action="store_true",
                    help="print the used_in provenance for every emitted skill")
    ap.add_argument("--prefer",
                    help="comma separated group order for the remainder after the "
                         "posting's own keywords, e.g. systems_ml,languages")
    args = ap.parse_args()

    import application
    job = application.Job(args.job)
    if not os.path.exists(job.jd):
        raise SystemExit(f"no {job.rel(job.jd)}; fetch the posting first")
    jd_text = open(job.jd, encoding="utf-8").read()
    bank = load_portfolio().get("skills_bank", [])
    prefer = [g.strip() for g in (args.prefer or "").split(",") if g.strip()]
    keep = [k.strip() for k in args.keep.split(",") if k.strip()]

    ordered, hit, blocked = ordered_candidates(bank, jd_text, prefer=prefer)
    count = fit_by_render(ordered, hit, keep, grouped=args.grouped)
    emitted, trace = emit(ordered, hit, count, grouped=args.grouped)
    print(render_line(emitted, args.grouped))

    if args.trace:
        keywords = jd_keywords(jd_text)
        print(f"\n  fitted by rendering: {count} of {len(ordered)} usable bank "
              f"entries, the largest prefix that holds one page")
        print("\n  emitted, with provenance:")
        for s, was_hit in trace:
            mark = "JD" if was_hit else "  "
            ev = s.get("evidence", "production")
            flag = "" if ev == "production" else f"   [{ev}: say evaluated in prose]"
            print(f"    {mark}  {s['name']:<38} used_in: "
                  f"{', '.join(s['used_in'])}{flag}")
        dropped = ordered[count:]
        if dropped:
            print("\n  ranked below the fold, the page would not hold them:")
            for s in dropped:
                print(f"        {s['name']}")
        if blocked:
            print("\n  blocked, used_in is empty, cannot be emitted at any length:")
            for s in blocked:
                print(f"        {s['name']}")
        asked = sorted({w for w in keywords
                        if w in {"kubernetes", "rust", "golang", "go", "sglang",
                                 "tensorrt-llm", "k8s", "nlp"}})
        if asked:
            print("\n  asked for by the posting and NOT emitted, because no bank entry"
                  "\n  carries them, which means no entry in the portfolio evidences them:")
            for w in asked:
                print(f"        {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
