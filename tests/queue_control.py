#!/usr/bin/env python3
"""
Control for the work queue: a tick must survive a rebuild.

    .venv/bin/python tests/queue_control.py

The whole value of the workbook is that the user ticks boxes in it and `make queue`
does not wipe them. That is a claim about a read-modify-write cycle, and the failure
mode is silent: a regenerate that truncated the file first would produce a workbook
that looks perfectly correct and has lost every tick. So this ticks a box the way
Excel would, regenerates, and asserts.

It runs against a COPY in a temp directory rather than the real workbook, because a
control that can destroy the thing it is checking is not a control.

Exit codes: 0 passed, 1 a control failed, 2 the runner itself failed.
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def report(results, label, ok, detail=""):
    print(f"  {label:<44} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def cell_of(path, sheet, company, role_or_email, column):
    import openpyxl
    wb = openpyxl.load_workbook(path)
    ws = wb[sheet]
    head = [c.value for c in ws[1]]
    key_col = "Role" if sheet == "Applications" else "Reach at"
    for row in ws.iter_rows(min_row=2, values_only=True):
        r = dict(zip(head, row))
        if r.get("Company") == company and r.get(key_col) == role_or_email:
            return r.get(column)
    return None


def paint_cell(path, sheet, company, role_or_email, column):
    """Style a cell, standing in for the checkbox format Numbers applies."""
    import openpyxl
    from openpyxl.styles import PatternFill, Font
    wb = openpyxl.load_workbook(path)
    ws = wb[sheet]
    head = [c.value for c in ws[1]]
    key_col = "Role" if sheet == "Applications" else "Reach at"
    ci = head.index(column) + 1
    for r in range(2, ws.max_row + 1):
        vals = {h: ws.cell(row=r, column=i + 1).value for i, h in enumerate(head)}
        if vals.get("Company") == company and vals.get(key_col) == role_or_email:
            cell = ws.cell(row=r, column=ci)
            cell.fill = PatternFill("solid", fgColor="FF00B050")
            cell.font = Font(bold=True)
            wb.save(path)
            return True
    return False


def cell_format(path, sheet, company, role_or_email, column):
    """-> (fill colour, bold) for that cell."""
    import openpyxl
    wb = openpyxl.load_workbook(path)
    ws = wb[sheet]
    head = [c.value for c in ws[1]]
    key_col = "Role" if sheet == "Applications" else "Reach at"
    ci = head.index(column) + 1
    for r in range(2, ws.max_row + 1):
        vals = {h: ws.cell(row=r, column=i + 1).value for i, h in enumerate(head)}
        if vals.get("Company") == company and vals.get(key_col) == role_or_email:
            cell = ws.cell(row=r, column=ci)
            return (cell.fill.fgColor.rgb if cell.fill and cell.fill.fgColor else None,
                    bool(cell.font and cell.font.bold))
    return (None, None)


def set_cell(path, sheet, company, role_or_email, column, value):
    """Tick a box the way Excel does: write a boolean into the cell, save, close."""
    import openpyxl
    wb = openpyxl.load_workbook(path)
    ws = wb[sheet]
    head = [c.value for c in ws[1]]
    key_col = "Role" if sheet == "Applications" else "Reach at"
    ci = head.index(column) + 1
    for r in range(2, ws.max_row + 1):
        vals = {h: ws.cell(row=r, column=i + 1).value for i, h in enumerate(head)}
        if vals.get("Company") == company and vals.get(key_col) == role_or_email:
            ws.cell(row=r, column=ci).value = value
            wb.save(path)
            return True
    return False


def main():
    import queue_xlsx
    import application

    print("=" * 78)
    print("QUEUE CONTROL: a tick survives a rebuild, and a new row still appears")
    print("=" * 78)
    results = []
    work = tempfile.mkdtemp(prefix="queue-control-")
    path = os.path.join(work, "_QUEUE.xlsx")

    # 1. build
    apps, cons, carried, _touched = queue_xlsx.build(path)
    report(results, "built from the records", apps > 0 and cons > 0,
           f"{apps} application(s), {cons} contact(s)")

    jobs = application.all_jobs()
    target = next((j for j in jobs if j.read_record().get("company")), None)
    rec = target.read_record()
    company, role = rec["company"], rec["role"]

    # 2. tick two boxes and write a note, the way Excel would
    ok = set_cell(path, "Applications", company, role, "Applied", True)
    ok &= set_cell(path, "Applications", company, role, "Notes",
                   "recruiter replied, phone screen Thursday")
    contact_email = None
    for j in jobs:
        rec_j = j.read_record()
        people = (rec_j.get("outreach") or {}).get("assigned_contacts") or []
        person = people[0] if people else {}
        reach = person.get("email") or person.get("url")
        if reach:
            contact_email = (rec_j["company"], reach)
            break
    if contact_email:
        ok &= set_cell(path, "Contacts", contact_email[0], contact_email[1],
                       "Sent", True)
    report(results, "ticked Applied, a note, and a contact Sent", ok,
           f"{company[:22]} / {role[:26]}")

    # 3. format a cell the way Numbers would, on a column the user would style
    paint_cell(path, "Applications", company, role, "Applied")
    report(results, "formatted a status cell", True, "green fill, bold")

    # 4. a NEW application appears between rebuilds, which is the case that makes
    #    matching on company plus role load bearing rather than positional
    probe = application.Job.for_posting("Control Corp", "Probe Engineer Intern")
    probe.ensure()
    probe.write_record(application.new_record(
        company="Control Corp", role="Probe Engineer Intern"))

    try:
        # 4. regenerate
        apps2, cons2, carried2, touched = queue_xlsx.build(path, today="2026-08-12")
        report(results, "regenerated", apps2 == apps + 1,
               f"{apps2} application(s), was {apps}")

        # 5. the ticks survived
        applied = cell_of(path, "Applications", company, role, "Applied")
        note = cell_of(path, "Applications", company, role, "Notes")
        report(results, "Applied tick survived", applied is True, f"value {applied!r}")
        report(results, "Notes text survived", note == "recruiter replied, phone screen Thursday",
               f"{str(note)[:34]!r}")
        if contact_email:
            sent = cell_of(path, "Contacts", contact_email[0], contact_email[1], "Sent")
            report(results, "contact Sent tick survived", sent is True, f"value {sent!r}")

        # 6. the new row is there, unticked
        new_fit = cell_of(path, "Applications", "Control Corp", "Probe Engineer Intern",
                          "Applied")
        report(results, "new application appeared, unticked", new_fit is False,
               f"value {new_fit!r}")

        # 7. an untouched row did NOT acquire a tick, or "survived" would be trivially
        #    true because everything is true
        others = [j for j in jobs if j.read_record().get("role") != role]
        if others:
            o = others[0].read_record()
            v = cell_of(path, "Applications", o["company"], o["role"], "Applied")
            report(results, "an untouched row stayed unticked", v is False,
                   f"value {v!r}")

        # 8. CELL FORMATTING survives. the user formats the status columns as
        #    checkboxes in Numbers, and format lives on the cell: a rebuild that
        #    wrote a fresh workbook would hand him new cells with none of it.
        fmt = cell_format(path, "Applications", company, role, "Applied")
        report(results, "cell formatting survived the rebuild",
               fmt == ("FF00B050", True),
               f"fill {fmt[0]}, bold {fmt[1]}")

        # 9. the tick reached the record, which is what followup-window reads
        after = target.read_record()
        report(results, "tick set applied_at on the record",
               after.get("applied_at") == "2026-08-12",
               f"applied_at {after.get('applied_at')!r}, {touched} record(s) touched")
    finally:
        shutil.rmtree(probe.dir, ignore_errors=True)
        rec.pop("applied_at", None)
        target.write_record(rec)
        shutil.rmtree(work, ignore_errors=True)

    print()
    if all(results):
        print(f"QUEUE CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"QUEUE CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
