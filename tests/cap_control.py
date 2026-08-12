#!/usr/bin/env python3
"""
Control for the per company application cap: it refuses, and it lets the rest pass.

    .venv/bin/python tests/cap_control.py

A cap that refuses everything and a cap that refuses nothing both look like a
working cap from the outside if you only test one direction. So each refusal here is
paired with a case that must still be allowed through.

The cap is read from [applications] in writing-rules.toml. ByteDance is two, set
because that employer withdraws the surplus rather than reading it.

Exit codes: 0 passed, 1 a control failed, 2 the runner itself failed.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
PY = os.path.join(ROOT, ".venv", "bin", "python")


def report(results, label, ok, detail=""):
    print(f"  {label:<48} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def main():
    import application

    print("=" * 78)
    print("CAP CONTROL: the employer cap refuses a surplus and passes the rest")
    print("=" * 78)
    results = []
    cfg = application.load_config()

    capped_company = next(iter(cfg["applications"]["per_company"]))
    cap = application.company_cap(capped_company)
    held = application.company_folders(capped_company)
    report(results, f"{capped_company} cap is read from the config", cap == 2,
           f"cap {cap}, {len(held)} folder(s) open")

    # 1. one more at a capped company is refused, and the refusal names the count
    reason = application.cap_refusal(capped_company,
                                     folder=f"{capped_company} - Probe Role")
    report(results, "a new application at a capped company is refused",
           bool(reason) and str(cap) in (reason or ""),
           (reason or "not refused")[:44])

    # 2. a folder already inside the cap is not counted against itself, or every
    #    existing application would refuse to regenerate
    inside = held[0] if held else None
    report(results, "an existing folder inside the cap still generates",
           inside is not None
           and application.cap_refusal(capped_company, folder=inside) is None,
           inside or "no folder to check")

    # 3. a company UNDER its cap is allowed. Without this the check would pass by
    #    refusing everything.
    other = next((c for c in {j.read_record().get("company")
                              for j in application.all_jobs()}
                  if c and c != capped_company
                  and len(application.company_folders(c)) == 1), None)
    probe_cfg = {**cfg, "applications": {
        "default_cap": 0, "per_company": {other: 2}}}
    report(results, "a company under its cap is allowed",
           application.cap_refusal(other, cfg=probe_cfg,
                                   folder=f"{other} - Probe Role") is None,
           f"{other}: 1 open, cap 2")

    # 4. a company with no cap declared is allowed however many are open
    uncapped = next((c for c in {j.read_record().get("company")
                                 for j in application.all_jobs()}
                     if c and application.company_cap(c) is None), None)
    report(results, "a company with no declared cap is allowed",
           application.cap_refusal(uncapped, folder="x") is None,
           f"{uncapped}: {len(application.company_folders(uncapped))} open")

    # 5. a closed record is history, not an open application, so it frees a slot
    probe_cfg = {**cfg, "applications": {
        "default_cap": 0, "per_company": {"RESPEC": 1}}}
    report(results, "a closed record does not consume a slot",
           application.cap_refusal("RESPEC", cfg=probe_cfg, folder="x") is None,
           "RESPEC is closed and capped at 1")

    # 6. generate.py itself refuses, exit nonzero, naming the rule. This is the
    #    check that stops a restored or hand made folder being generated into.
    probe = application.Job.for_posting(capped_company, "Probe Engineer Intern")
    probe.ensure()
    with open(probe.jd, "w", encoding="utf-8") as f:
        f.write("a posting body long enough to exist\n")
    probe.write_record(application.new_record(
        company=capped_company, role="Probe Engineer Intern"))
    try:
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "generate.py"), "--job", probe.name,
             "--keep", "rite", "--prefer", "languages", "--coursework", "Algorithms",
             "--primary", "systems"],
            capture_output=True, text=True, cwd=ROOT)
        blob = proc.stdout + proc.stderr
        report(results, "generate.py refuses an over-cap folder",
               proc.returncode != 0 and "company-cap" in blob,
               f"exit={proc.returncode}")
    finally:
        shutil.rmtree(probe.dir, ignore_errors=True)

    print()
    if all(results):
        print(f"CAP CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"CAP CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
