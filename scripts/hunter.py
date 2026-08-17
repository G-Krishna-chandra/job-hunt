#!/usr/bin/env python3
"""
Hunter.io, spent against a budget that is read rather than assumed.

    .venv/bin/python scripts/hunter.py --account
    .venv/bin/python scripts/hunter.py --domain dvtrading.com
    .venv/bin/python scripts/hunter.py --verify first.last@example.com

Two endpoints matter here and they draw on DIFFERENT allowances, which is the whole
reason to prefer one over the other:

  domain-search  returns addresses Hunter already holds for a domain, with the
                 person's name and job title. It costs a `search`. This is not a
                 guess: it is the closest thing to a fact available for a company
                 with no public code, and the title is what separates an engineer
                 from a recruiter.
  email-verifier checks one address. It costs a `verification`, and it is the only
                 thing that turns a pattern guess into a target.

THE BUDGET IS READ FROM HUNTER, NOT GUESSED. The free plan was assumed to be 25 to 50
verifications a month; the account endpoint says 100 verifications and 50 searches,
resetting 2026-09-12. That call is free. Anything that spends is refused once the
remaining allowance reaches RESERVE, so a run stops rather than exhausting the month
silently, and every call is appended to the ledger with what it returned.

Nothing here reads a key from anywhere but .env, which is gitignored.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

import profile_paths

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = profile_paths.profile_path("content", "hunter-ledger.json",
                                    required=False)
UA = {"User-Agent": "outreach-helper"}

# Kept back so a later, better target is still reachable. A month's allowance spent
# on the first company that happened to be processed is not a budget, it is a race.
RESERVE = {"verifications": 10, "searches": 5}


class Exhausted(Exception):
    """The allowance is down to its reserve. Stop rather than spend it."""


def load_env(path=None):
    """Read .env into the environment. No dependency, no overwrite of a real export."""
    path = path or profile_paths.env_path(required=False)
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def key():
    load_env()
    k = os.environ.get("HUNTER_API_KEY")
    if not k:
        raise SystemExit("HUNTER_API_KEY is not set; put it in .env (gitignored)")
    return k


def _get(url):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:300]
        raise SystemExit(f"hunter {e.code}: {body}")


def account():
    """Live allowance. This call is free and does not draw on either budget."""
    d = _get(f"https://api.hunter.io/v2/account?api_key={key()}")["data"]
    r = d.get("requests", {})
    return {"plan": d.get("plan_name"), "resets": d.get("reset_date"),
            "searches": r.get("searches", {}), "verifications": r.get("verifications", {})}


def read_ledger():
    if not os.path.exists(LEDGER):
        return []
    with open(LEDGER, encoding="utf-8") as f:
        return json.load(f)


def record(entry):
    rows = read_ledger()
    rows.append(entry)
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")


def guard(kind, live=None):
    """-> remaining, or raise Exhausted. `kind` is searches or verifications."""
    live = live or account()
    remaining = live[kind].get("remaining", 0)
    if remaining <= RESERVE[kind]:
        raise Exhausted(f"{kind}: {remaining} left, reserve is {RESERVE[kind]}. "
                        f"Resets {live['resets']}.")
    return remaining


def domain_search(domain, limit=25, department=None, today=None):
    """Addresses Hunter holds for a domain. -> [{email, name, position, ...}]"""
    guard("searches")
    q = {"domain": domain, "limit": limit, "api_key": key()}
    if department:
        q["department"] = department
    data = _get("https://api.hunter.io/v2/domain-search?"
                + urllib.parse.urlencode(q)).get("data", {})
    out = []
    for e in data.get("emails", []) or []:
        name = " ".join(x for x in (e.get("first_name"), e.get("last_name")) if x)
        out.append({"email": e.get("value"), "name": name or None,
                    "position": e.get("position"), "department": e.get("department"),
                    "seniority": e.get("seniority"), "confidence": e.get("confidence"),
                    "linkedin": e.get("linkedin"),
                    "sources": len(e.get("sources") or [])})
    record({"at": today or datetime.date.today().isoformat(), "kind": "search",
            "arg": domain, "returned": len(out),
            "pattern": data.get("pattern")})
    return out, data.get("pattern")


def verify(email, today=None):
    """One address, checked. -> {status, score, ...}. Costs a verification."""
    guard("verifications")
    d = _get(f"https://api.hunter.io/v2/email-verifier?"
             + urllib.parse.urlencode({"email": email, "api_key": key()})).get("data", {})
    out = {"email": email, "status": d.get("status"), "score": d.get("score"),
           "smtp_check": d.get("smtp_check"), "accept_all": d.get("accept_all"),
           "disposable": d.get("disposable")}
    record({"at": today or datetime.date.today().isoformat(), "kind": "verification",
            "arg": email, "status": out["status"], "score": out["score"]})
    return out


# Hunter's own words for what it found. Only the first two are safe to send to.
SENDABLE = ("valid",)
RISKY = ("accept_all", "webmail", "unknown")


def sendable(result):
    """Is this address a target, or still a guess?

    "accept_all" means the server accepts anything at that domain, so a valid answer
    proves nothing about the person. It stays labelled a guess.
    """
    return result.get("status") in SENDABLE and not result.get("accept_all")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--account", action="store_true")
    ap.add_argument("--domain")
    ap.add_argument("--verify")
    ap.add_argument("--ledger", action="store_true")
    args = ap.parse_args()

    if args.account:
        a = account()
        print(f"plan {a['plan']}, resets {a['resets']}")
        for k in ("searches", "verifications"):
            b = a[k]
            print(f"  {k:<14} used {b.get('used')}, remaining {b.get('remaining')} "
                  f"of {b.get('available')}  (reserve {RESERVE[k]})")
    if args.domain:
        rows, pattern = domain_search(args.domain)
        print(f"pattern {pattern}, {len(rows)} address(es)")
        for r in rows:
            print(f"  {r['email']:<38} {str(r['name'])[:22]:<24} "
                  f"{str(r['position'])[:34]:<36} conf {r['confidence']}")
    if args.verify:
        print(json.dumps(verify(args.verify), indent=2))
    if args.ledger:
        rows = read_ledger()
        spent = {k: sum(1 for r in rows if r["kind"] == k)
                 for k in ("search", "verification")}
        print(f"{len(rows)} call(s): {spent['search']} search, "
              f"{spent['verification']} verification")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
