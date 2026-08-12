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

# The order groups appear in when the line is grouped, and the label for each.
GROUP_ORDER = [
    ("languages", "Languages"),
    ("systems_ml", "Systems & ML"),
    ("infrastructure", "Infrastructure"),
    ("data", "Data"),
]


def load_portfolio():
    import yaml
    with open(os.path.join(ROOT, "content", "portfolio.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_config():
    import tomllib
    with open(os.path.join(ROOT, "writing-rules.toml"), "rb") as f:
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


def select(bank, jd_text, cap_chars, grouped=False, prefer=None):
    """-> (emitted, trace, rejected_empty)

    Ordering: the posting's own keywords first, in bank order, then the rest, until
    the character cap. Blocked skills never enter, whether the posting asks or not.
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
    if prefer:
        rank = {g: i for i, g in enumerate(prefer)}
        rest.sort(key=lambda s: rank.get(s.get("group", "other"), len(rank)))
    ordered = hit + rest

    emitted, trace = [], []
    if grouped:
        # Groups keep their internal ordering, and a group leads if any of its
        # members matched the posting.
        by_group = {}
        for s in ordered:
            by_group.setdefault(s.get("group", "other"), []).append(s)
        lead = [g for g, _l in GROUP_ORDER
                if any(s in hit for s in by_group.get(g, []))]
        order = lead + [g for g, _l in GROUP_ORDER if g not in lead]
        length = 0
        for g in order:
            members = by_group.get(g, [])
            if not members:
                continue
            label = dict(GROUP_ORDER).get(g, g)
            taken = []
            for s in members:
                cost = len(s["name"]) + 2
                if length + cost > cap_chars:
                    continue
                taken.append(s)
                length += cost
                trace.append((s, s in hit))
            if taken:
                length += len(label) + 2
                emitted.append((label, [s["name"] for s in taken]))
        return emitted, trace, blocked

    length = 0
    flat = []
    for s in ordered:
        cost = len(s["name"]) + 2
        if length + cost > cap_chars:
            continue
        flat.append(s["name"])
        length += cost
        trace.append((s, s in hit))
    return [(None, flat)], trace, blocked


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
    ap.add_argument("--grouped", action="store_true",
                    help="group the line by category instead of one flat list")
    ap.add_argument("--trace", action="store_true",
                    help="print the used_in provenance for every emitted skill")
    ap.add_argument("--cap", type=int, help="override the character cap")
    ap.add_argument("--prefer",
                    help="comma separated group order for the remainder after the "
                         "posting's own keywords, e.g. systems_ml,languages")
    args = ap.parse_args()

    import application
    job = application.Job(args.job)
    if not os.path.exists(job.jd):
        raise SystemExit(f"no {job.rel(job.jd)}; fetch the posting first")
    jd_text = open(job.jd, encoding="utf-8").read()
    cfg = load_config()
    cap = args.cap or cfg.get("skills", {}).get("cap_chars", 200)
    bank = load_portfolio().get("skills_bank", [])

    prefer = [g.strip() for g in (args.prefer or "").split(",") if g.strip()]
    emitted, trace, blocked = select(bank, jd_text, cap, grouped=args.grouped,
                                     prefer=prefer)
    print(render_line(emitted, args.grouped))

    if args.trace:
        keywords = jd_keywords(jd_text)
        print(f"\n  cap {cap} characters, {len(trace)} of {len(bank)} bank entries emitted")
        print("\n  emitted, with provenance:")
        for s, was_hit in trace:
            mark = "JD" if was_hit else "  "
            ev = s.get("evidence", "production")
            # Printed because the Technologies line is exempt from the
            # evaluated/production distinction and PROSE is not. Seeing "evaluated"
            # here is the reminder that a bullet or a letter naming this skill has
            # to say evaluated, compared, or benchmarked.
            flag = "" if ev == "production" else f"   [{ev}: say evaluated in prose]"
            print(f"    {mark}  {s['name']:<38} used_in: "
                  f"{', '.join(s['used_in'])}{flag}")
        if blocked:
            print("\n  blocked, used_in is empty, cannot be emitted at any cap:")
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
