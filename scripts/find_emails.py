#!/usr/bin/env python3
"""
Find likely contact emails for outreach, cheaply.

Two free-first strategies, in order of signal:

1) GitHub commit emails (BEST for engineers). If your target has public commits,
   their author email is often exposed. Give a GitHub username or a repo they
   contribute to. This is free, needs no API key, and hits the exact engineers
   you want to reach.

     python scripts/find_emails.py github --user somedev
     python scripts/find_emails.py github --repo owner/project

2) Pattern permutation. Given a name + company domain, generate the standard
   corporate email patterns to then verify (Hunter free tier, or an SMTP check).
   Guessing alone is not enough; ALWAYS verify before sending.

     python scripts/find_emails.py pattern --name "Jane Doe" --domain stripe.com

Optional: if HUNTER_API_KEY is set, `verify` checks an address via Hunter.
     export HUNTER_API_KEY=...   # free tier: ~25-50/mo, no card
     python scripts/find_emails.py verify --email jane@stripe.com
"""
import argparse
import json
import os
import sys
import urllib.request
import urllib.error

UA = {"User-Agent": "outreach-helper"}


def _get(url: str, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def github_user_emails(user: str):
    """Pull author emails from a user's recent public push events + commits."""
    emails = {}
    token = os.environ.get("GITHUB_TOKEN")
    hdr = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        events = _get(f"https://api.github.com/users/{user}/events/public", hdr)
    except urllib.error.HTTPError as e:
        print(f"github error: {e}", file=sys.stderr)
        return emails
    for ev in events:
        if ev.get("type") == "PushEvent":
            for c in ev.get("payload", {}).get("commits", []):
                a = c.get("author", {})
                em, nm = a.get("email"), a.get("name")
                if em and not em.endswith("noreply.github.com"):
                    emails.setdefault(em, nm)
    return emails


def github_repo_emails(repo: str, pages: int = 2):
    """Pull author emails from a repo's recent commits (owner/name)."""
    emails = {}
    token = os.environ.get("GITHUB_TOKEN")
    hdr = {"Authorization": f"Bearer {token}"} if token else {}
    for page in range(1, pages + 1):
        try:
            commits = _get(
                f"https://api.github.com/repos/{repo}/commits?per_page=100&page={page}", hdr
            )
        except urllib.error.HTTPError as e:
            print(f"github error: {e}", file=sys.stderr)
            break
        if not commits:
            break
        for c in commits:
            a = (c.get("commit") or {}).get("author") or {}
            em, nm = a.get("email"), a.get("name")
            login = ((c.get("author") or {}) or {}).get("login")
            if em and not em.endswith("noreply.github.com"):
                emails.setdefault(em, f"{nm} ({login})" if login else nm)
    return emails


def patterns(name: str, domain: str):
    parts = name.lower().split()
    if len(parts) < 2:
        first, last = parts[0], ""
    else:
        first, last = parts[0], parts[-1]
    f, l = first[:1], (last[:1] if last else "")
    cand = [
        f"{first}@{domain}",
        f"{first}.{last}@{domain}" if last else None,
        f"{f}{last}@{domain}" if last else None,
        f"{first}{l}@{domain}" if last else None,
        f"{first}_{last}@{domain}" if last else None,
        f"{last}.{first}@{domain}" if last else None,
        f"{first}-{last}@{domain}" if last else None,
    ]
    return [c for c in cand if c]


def hunter_verify(email: str):
    key = os.environ.get("HUNTER_API_KEY")
    if not key:
        print("set HUNTER_API_KEY to verify (free tier at hunter.io)", file=sys.stderr)
        return None
    url = f"https://api.hunter.io/v2/email-verifier?email={email}&api_key={key}"
    data = _get(url).get("data", {})
    return {"email": email, "status": data.get("status"), "score": data.get("score")}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("github")
    g.add_argument("--user")
    g.add_argument("--repo")

    p = sub.add_parser("pattern")
    p.add_argument("--name", required=True)
    p.add_argument("--domain", required=True)

    v = sub.add_parser("verify")
    v.add_argument("--email", required=True)

    args = ap.parse_args()

    if args.cmd == "github":
        found = {}
        if args.user:
            found.update(github_user_emails(args.user))
        if args.repo:
            found.update(github_repo_emails(args.repo))
        if not found:
            print("no public commit emails found (they may use the GitHub noreply address)")
        for em, nm in found.items():
            print(f"{em}\t{nm}")
    elif args.cmd == "pattern":
        for c in patterns(args.name, args.domain):
            print(c)
        print("\n# verify these before sending (they are guesses).", file=sys.stderr)
    elif args.cmd == "verify":
        res = hunter_verify(args.email)
        if res:
            print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
