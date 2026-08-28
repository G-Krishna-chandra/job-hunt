#!/usr/bin/env python3
"""Merge researched people into contacts.yaml, refusing what cannot be written to.

Harvesting is a research step, judged by hand, and its RESULT is written here.
This is the writing half: it takes a block of people found by search and merges
them into the store under their employer, and it refuses rather than degrades.

WHAT IT REFUSES, and why each would cost something real:

  no name, kind or identification   the fields every downstream check reads
  an engineer with no `mention`     the outreach build needs the hand written
                                    phrase that completes "your profile came up
                                    while I was reading about ___". Without one
                                    the draft would carry a placeholder into a
                                    message meant for a person
  a url that is not a linkedin
  profile url                       a constructed or guessed link is a link to
                                    the wrong human
  a duplicate                       one person, one entry. Matched on the profile
                                    url first and then on name within the
                                    employer, because the same person found twice
                                    under two spellings is how somebody gets
                                    written to twice

NO EMAILS COME IN THIS WAY. An address is either a public commit author field or
a pattern checked by Hunter, both recorded by their own steps with their own
provenance. Accepting one here would let an unverified guess in with no source.

    scripts/ingest_contacts.py people.yaml            merge
    scripts/ingest_contacts.py people.yaml --dry-run  say what would happen
"""
import argparse
import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths                                          # noqa: E402

RECRUITER_WORDS = ("recruit", "talent", "campus", "university relations",
                   "people ops", "sourcer", "program manager", "early career")
KEEP = ("name", "kind", "identification", "headline", "url", "location",
        "mention", "weak_reason", "location_note", "team", "found_on")


def norm(s):
    return " ".join((s or "").lower().split())


def load():
    import yaml
    path = profile_paths.profile_path("content", "contacts.yaml", required=False)
    if not os.path.exists(path):
        return {}, path, ""
    text = open(path, encoding="utf-8").read()
    head = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            head.append(line)
        else:
            break
    return (yaml.safe_load(text) or {}), path, "\n".join(head)


def check(person, company, existing_urls, existing_names, seen):
    """-> (cleaned, reason_refused)."""
    p = {k: person.get(k) for k in KEEP if person.get(k) is not None}
    p["name"] = (person.get("name") or person.get("who") or "").strip()
    if not p["name"]:
        return None, "no name"
    kind = (person.get("kind") or "").strip().lower()
    head = norm(person.get("headline"))
    # A headline that says recruiter IS a recruiter, whatever the block claimed:
    # the light touch template turns on this field, and an engineer email sent to
    # a recruiter names work they do not do.
    if any(w in head for w in RECRUITER_WORDS):
        kind = "recruiter"
    if kind not in ("engineer", "recruiter"):
        return None, f"kind {person.get('kind')!r} is not engineer or recruiter"
    p["kind"] = kind
    if p.get("identification") not in ("strong", "weak"):
        return None, "identification must be strong or weak"
    if p["identification"] == "weak" and not p.get("weak_reason"):
        return None, "weak identification with no reason"
    url = (p.get("url") or "").strip()
    if not url or "linkedin.com/in/" not in url:
        return None, "no linkedin profile url"
    p["url"] = url
    if kind == "engineer" and not (p.get("mention") or "").strip():
        return None, "an engineer with no mention cannot be written to"
    key_u, key_n = url.rstrip("/").lower(), norm(p["name"])
    if key_u in existing_urls or key_u in seen["urls"]:
        return None, "already recorded, same profile url"
    if (company, key_n) in existing_names or (company, key_n) in seen["names"]:
        return None, "already recorded at this employer, same name"
    seen["urls"].add(key_u)
    seen["names"].add((company, key_n))
    p.setdefault("found_on", datetime.date.today())
    return p, None


def main():
    import yaml
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("block", help="YAML: {company, people:[...]} or a list of those")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    incoming = yaml.safe_load(open(args.block, encoding="utf-8"))
    blocks = incoming if isinstance(incoming, list) else [incoming]
    data, path, head = load()

    existing_urls = {(p.get("url") or "").rstrip("/").lower()
                     for v in data.values() for p in v if p.get("url")}
    existing_names = {(c, norm(p.get("name"))) for c, v in data.items() for p in v}
    seen = {"urls": set(), "names": set()}

    added, refused = 0, []
    for block in blocks:
        company = (block or {}).get("company")
        if not company:
            refused.append(("?", "block has no company"))
            continue
        for person in (block.get("people") or []):
            p, why = check(person, company, existing_urls, existing_names, seen)
            if why:
                refused.append((person.get("name") or person.get("who") or "?", why))
                continue
            data.setdefault(company, []).append(p)
            added += 1

    print(f"  {added} added, {len(refused)} refused")
    for who, why in refused:
        print(f"    refused {who[:34]:<35} {why}")
    if args.dry_run:
        print("  dry run, nothing written")
        return 0
    if added:
        body = yaml.safe_dump(data, sort_keys=True, allow_unicode=True, width=100)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(head + "\n" if head else "")
            f.write(body)
        os.replace(tmp, path)
        print(f"  wrote {profile_paths.rel_to_engine(path)}: "
              f"{sum(len(v) for v in data.values())} people, {len(data)} employers")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
