#!/usr/bin/env python3
"""Read a fetched posting and say whether it is technical work, before generating.

THE FEED'S LABEL IS NOT A READING OF THE JOB. run_sources took the role category
from the listing feed, which is how a reservoir engineering post at an oil company
arrived tagged `AI/ML/Data` and had a software resume tailored to it, gated, and
filed for submission. Seven folders were deleted by hand for this. The label says
what a scraper guessed from a title; this reads the posting.

WHAT IT DECIDES. On-target is software, ML, data, or adjacent technical work: the
posting has to show the work, in its own words, through the languages, systems and
practices it asks for. Off-target is everything else, and the run stops there: no
cut, no render, no folder presented as ready. A resume tailored to a job the person
cannot do is worse than no application, because it costs a real submission slot.

THIS IS A HEURISTIC AND SAYS SO. It counts evidence rather than understanding the
job, so it reports what it found and how it decided, and both verdicts print the
feed's label beside the read. Disagreement is the interesting signal and it is
surfaced rather than resolved silently: the feed and this file are two opinions,
and the second one is auditable.

    scripts/fit_check.py --job "<folder>"           read that folder's JD
    scripts/fit_check.py --file posting.md          read a file
    scripts/fit_check.py --job "<f>" --feed-label "AI/ML/Data"
    scripts/fit_check.py --job "<f>" --json         machine readable

Exit codes: 0 on-target, 1 off-target, 2 the checker itself broke.
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# Evidence that the job is built, not merely described. Grouped so that one
# posting saying "Python" nine times counts once, and a posting that names a
# language AND a system AND a practice counts three times: breadth of technical
# vocabulary is what separates an engineering post from one that mentions a tool.
SIGNALS = {
    "language": r"\b(python|java|javascript|typescript|c\+\+|golang|\bgo\b|rust|"
                r"scala|kotlin|swift|ruby|c#|matlab|\br\b|sql)\b",
    "build": r"\b(software|develop\w+ (?:applications?|services?|features?)|"
             r"write (?:code|software)|codebase|source code|programming|coding|"
             r"scripting|computer science|build (?:tools?|systems?|services?|"
             r"pipelines?|features?))\b",
    "systems": r"\b(distributed systems?|microservices?|backend|back[- ]end|"
               r"frontend|front[- ]end|full[- ]stack|api|rest|grpc|database|"
               r"kubernetes|docker|containers?|aws|azure|gcp|cloud infrastructure|"
               r"compiler|kernel|operating systems?|embedded|firmware|"
               r"robotics?|automation|simulation)\b",
    "ml": r"\b(machine learning|deep learning|neural networks?|nlp|"
          r"natural language|computer vision|llms?|large language models?|"
          r"pytorch|tensorflow|scikit|hugging ?face|model (?:training|inference|"
          r"deployment)|reinforcement learning|transformers?|"
          r"artificial intelligence|generative ai|gen ai|\bai\b)\b",
    "data": r"\b(data (?:pipelines?|engineering|warehouse|modeling|science)|etl|"
            r"elt|spark|hadoop|kafka|airflow|snowflake|databricks|dbt|"
            r"feature engineering|statistical model\w*|predictive model\w*)\b",
    "practice": r"\b(git|github|version control|ci/cd|continuous integration|"
                r"unit tests?|test coverage|code review|agile|debugging|"
                r"algorithms? and data structures|data structures)\b",
}

# Domains whose postings routinely carry a technical word or two and are still not
# this person's work. Each entry is a domain the loop actually mis-selected, or one
# of the same shape. These do not veto on their own: a data engineering post at an
# oil company is still data engineering. They veto when they OUTWEIGH the technical
# evidence, which is what "the job is really about something else" looks like.
DOMAINS = {
    "petroleum": r"\b(reservoir|petroleum|drilling|upstream|downstream|"
                 r"wellbore|subsurface|seismic|refinery|hydrocarbon)\b",
    "people ops": r"\b(workforce analytics|human resources|hris|talent "
                  r"acquisition|recruiting|onboarding experience|employee "
                  r"engagement|compensation and benefits|culture team)\b",
    "marketing": r"\b(brand|campaign|advertis\w+|marketing strateg\w+|"
                 r"social media|consumer insights|market research|copywriting)\b",
    "legal": r"\b(legal operations|paralegal|contract review|litigation|"
             r"compliance filings?|regulatory counsel)\b",
    "clinical": r"\b(clinical trials?|patient care|nursing|pharmac\w+|"
                r"medical affairs|biolog\w+ assays?)\b",
    "mechanical": r"\b(mechanical engineer\w*|cad|solidworks|thermal analysis|"
                  r"tolerance stack|machining|hvac|structural analysis)\b",
    "hardware": r"\b(pcb|circuit design|schematic capture|rtl|verilog|vhdl|"
                r"asic|analog design|silicon validation|electronics hardware|"
                r"hardware)\b",
    # The office cluster. A data role names a database; a business analytics role
    # names PowerPoint. Neither word alone decides anything, which is why this is
    # weighed against the technical evidence rather than vetoing on its own.
    "business analytics": r"\b(powerpoint|excel|slide deck|presentations?|"
                          r"storytelling|audience insights?|consumer insights?|"
                          r"business insights?|market research|brand)\b",
    "finance ops": r"\b(accounting|audit|tax|accounts payable|treasury "
                   r"operations|financial reporting|bookkeeping|underwriting)\b",
}

# A posting under this is page chrome or a stub, not a description of a job, and
# nothing can be read out of it either way. 250 is the fetcher's own floor in
# run_cohort.MIN_JD_WORDS, measured there against real postings in this window;
# reusing it keeps one number rather than inventing a second.
MIN_WORDS = 250

# What actually went wrong was never a shortage of technical words. It was a
# posting whose SUBJECT was something else: reservoir engineering, workforce
# analytics, electronics hardware. So the veto is domain dominance, not a
# technical floor. A thin technical vocabulary refuses only when there is none at
# all, because postings written by recruiters rather than engineers are vague and
# still real: the Citadel data science post runs 264 words and names one tool.
MIN_DOMAIN_PHRASES = 2


def classify(text, feed_label=None):
    """-> dict with the verdict, the evidence behind it, and the feed's label.

    Three verdicts, because two would force a guess. `unclear` is what a posting
    too thin to read gets: it does not block, it is reported, and the run goes on.
    Refusing on a stub would trade the bug that generated seven bad folders for a
    worse one that silently skipped good jobs.
    """
    body = (text or "").lower()
    words = len(body.split())
    found = {k: sorted({m.group(0).strip()
                        for m in re.finditer(p, body)})[:6]
             for k, p in SIGNALS.items()}
    found = {k: v for k, v in found.items() if v}
    domains = {k: sorted({m.group(0).strip()
                          for m in re.finditer(p, body)})[:6]
               for k, p in DOMAINS.items()}
    domains = {k: v for k, v in domains.items() if v}

    tech = len(found)
    # A domain's weight is how many DISTINCT phrases from it appear, not how many
    # domains matched: one stray word is a mention, several are what the job is
    # about. Data engineering at an oil company is still data engineering.
    domain_weight = max((len(v) for v in domains.values()), default=0)
    top = max(domains, key=lambda k: len(domains[k])) if domains else None

    if words < MIN_WORDS:
        verdict, reason = "unclear", (
            f"{words} words, under the {MIN_WORDS} word floor: too little text to "
            f"read the job either way, so this does not refuse it")
    elif domain_weight >= MIN_DOMAIN_PHRASES and domain_weight > tech:
        verdict, reason = "off-target", (
            f"the posting is about {top}: {domain_weight} {top} phrase(s) against "
            f"{tech} technical signal group(s)")
    elif tech == 0:
        verdict, reason = "off-target", (
            f"{words} words and not one technical signal group in any of them")
    else:
        verdict, reason = "on-target", (
            f"{tech} of {len(SIGNALS)} technical signal groups present "
            f"({', '.join(sorted(found))})"
            + (f", against {domain_weight} {top} phrase(s)" if top else ""))

    out = {"verdict": verdict, "reason": reason, "signals": found,
           "domains": domains, "tech_groups": tech, "words": words,
           "domain_weight": domain_weight, "feed_label": feed_label}
    if feed_label:
        # The feed calls almost everything it keeps technical, so agreement is
        # only interesting when it fails. Both are reported either way.
        out["agrees_with_feed"] = (verdict != "off-target")
    return out


def render(res, where=""):
    mark = {"on-target": "ON-TARGET ", "off-target": "OFF-TARGET",
            "unclear": "UNCLEAR   "}[res["verdict"]]
    line = f"{mark}  {where}".rstrip()
    if res.get("feed_label"):
        agree = "agrees" if res.get("agrees_with_feed") else "DISAGREES"
        line += f"\n  feed label: {res['feed_label']!r}, and this read {agree}"
    line += f"\n  {res['reason']}"
    if res["domains"]:
        line += "\n  domain phrases: " + "; ".join(
            f"{k} ({len(v)}): {', '.join(v[:4])}" for k, v in res["domains"].items())
    return line


def calibrate():
    """Print what the rule does to every real fetched posting in the profile."""
    import profile_paths
    import glob
    base = profile_paths.profile_path("job-content", required=False)
    rows = []
    for jd in sorted(glob.glob(os.path.join(base, "*", "job-description.md"))):
        folder = os.path.basename(os.path.dirname(jd))
        with open(jd, encoding="utf-8", errors="replace") as f:
            res = classify(f.read())
        rows.append((res["tech_groups"], res["domain_weight"],
                     res["verdict"], folder))
    rows.sort()
    from collections import Counter
    dist = Counter(r[0] for r in rows)
    print(f"{len(rows)} fetched posting(s) in the profile")
    print("\ntechnical signal groups -> how many postings")
    for k in sorted(dist):
        mark = ""
        print(f"    {k}  {'#' * dist[k]} ({dist[k]}){mark}")
    off = [r for r in rows if r[2] == "off-target"]
    print(f"\n{len(off)} would be refused, {len(rows) - len(off)} would generate")
    for t, d, _v, folder in off:
        print(f"    tech={t} domain={d}  {folder[:66]}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--job", help="folder under job-content")
    ap.add_argument("--file", help="a posting on disk")
    ap.add_argument("--feed-label", help="what the listing feed called it")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--calibrate", action="store_true",
                    help="print the distribution behind MIN_SIGNALS")
    args = ap.parse_args()

    if args.calibrate:
        return calibrate()

    if args.job:
        import application
        job = application.Job(args.job)
        path = job.jd
    elif args.file:
        path = args.file
    else:
        ap.error("pass --job, --file, or --calibrate")
    if not os.path.exists(path):
        print(f"fit-check: no posting at {path}", file=sys.stderr)
        return 2
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()

    res = classify(text, args.feed_label)
    if args.json:
        print(json.dumps(res, indent=2, sort_keys=True))
    else:
        print(render(res, args.job or args.file))
    # unclear does not refuse: it is reported and the run continues.
    return 1 if res["verdict"] == "off-target" else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(2)
