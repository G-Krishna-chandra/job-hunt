#!/usr/bin/env python3
"""
Build job-content/_QUEUE.xlsx, the one file the user works out of.

    make queue

Two sheets. Applications is one row per application; Contacts is one row per person.
Generated columns are rewritten from the application records every run. STATUS
COLUMNS ARE NOT: they are read back out of the existing workbook first and carried
across, matched on company plus role for an application and company plus email for a
contact. Ticking a box and re-running must not cost the tick, so it does not.

On checkboxes, measured rather than assumed. openpyxl 3.1.5 has no API for Excel's
native cell checkbox and none for a form control; there is no control part it can
write. What it CAN write is a real boolean cell plus a TRUE/FALSE list validation,
which Excel renders as a two click dropdown rather than a one click box.

That is the honest ceiling of the library, and it leaves a one step upgrade open: in
Excel 365, select a status column and use Insert > Checkbox. The native checkbox
stores the cell value as boolean TRUE/FALSE, which is exactly what is written here,
so converting costs nothing and the read-back below keeps working unchanged.

Bodies stay in files. The sheet links to the resume, the letter, the question sheet
and the outreach draft, and never contains one. Notes are short enough for a cell.

Ticks feed the record: applied sets applied_at, emailed or linkedin sent sets
sent_at and a follow-up date six days out, which is what followup-window enforces
against. So the boxes are not decoration; they are how that rule gets its data.
"""
import argparse
import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

QUEUE = os.path.join(ROOT, "job-content", "_QUEUE.xlsx")

APP_GENERATED = ["Company", "Role", "Folder", "Cohort", "Fit", "Apply URL",
                 "Letter accepted by form", "Resume PDF", "Cover letter PDF",
                 "Question sheet", "Outreach draft"]
APP_STATUS = ["Applied", "Emailed", "LinkedIn sent", "Followed up", "Notes"]
APP_TICKS = ["Applied", "Emailed", "LinkedIn sent", "Followed up"]

# One row per person actually being approached, not per address ever found. The
# sheet used to list every commit author mined from a company's repo, most of whom
# nobody is writing to, each carrying a note with [NAME] still in it.
CON_GENERATED = ["Company", "Name", "Kind", "Channel", "Reach at", "Status",
                 "Identification", "Assigned to", "Draft"]
CON_STATUS = ["Sent", "Replied", "Notes"]
CON_TICKS = ["Sent", "Replied"]

WIDTHS = {"Company": 26, "Role": 52, "Cohort": 8, "Fit": 6, "Apply URL": 40,
          "Letter accepted by form": 22, "Resume PDF": 30, "Cover letter PDF": 30,
          "Question sheet": 26, "Outreach draft": 26, "Notes": 46, "Folder": 30,
          "Name": 24, "Kind": 12, "Channel": 12, "Reach at": 44,
          "Identification": 16, "Assigned to": 52, "Draft": 26, "Status": 20}


def read_existing(path):
    """-> ({(company, role): {col: value}}, {(company, email): {col: value}})

    Read BEFORE anything is written. A regenerate that opened the file for writing
    first would truncate it and lose every tick, which is the failure this whole
    function exists to prevent.
    """
    import openpyxl
    apps, cons = {}, {}
    if not os.path.exists(path):
        return apps, cons
    wb = openpyxl.load_workbook(path)
    if "Applications" in wb.sheetnames:
        ws = wb["Applications"]
        head = [c.value for c in ws[1]]
        for row in ws.iter_rows(min_row=2, values_only=True):
            r = dict(zip(head, row))
            key = (r.get("Company"), r.get("Role"))
            if key != (None, None):
                apps[key] = {c: r.get(c) for c in APP_STATUS}
    if "Contacts" in wb.sheetnames:
        ws = wb["Contacts"]
        head = [c.value for c in ws[1]]
        for row in ws.iter_rows(min_row=2, values_only=True):
            r = dict(zip(head, row))
            key = (r.get("Company"), r.get("Reach at"))
            if key != (None, None):
                cons[key] = {c: r.get(c) for c in CON_STATUS}
    return apps, cons


def cohort_of(rec):
    """The age in days of the batch row this application came from, or None."""
    return (rec.get("listing") or {}).get("age_days_at_fetch")


def sort_cohort(value):
    """Blanks sort LAST. Three applications carried no cohort and floated to the top
    of the queue ahead of the freshest postings, which is the opposite of the order
    the sheet exists to impose."""
    return (1, 0) if value is None else (0, value)


def collect(cfg):
    """Generated rows from the application records. -> (app_rows, contact_rows)"""
    import application
    import send_queue
    app_rows, con_rows, seen_contacts = [], [], {}
    for job in application.all_jobs(cfg):
        rec = job.read_record()
        if not rec:
            continue
        # A closed record is history, not work. RESPEC sat in the queue at fit 0 with
        # no apply URL: its resume was deleted with the Typst path and its record was
        # kept deliberately so the tracker did not lose the row. Both are right; what
        # was wrong is that a work queue showed it.
        if rec.get("status") == "closed":
            continue
        fit, _why = send_queue.fit_score(rec)
        cl = rec.get("cover_letter", {})
        accepted = cl.get("accepted_by_form")
        app_rows.append({
            "Company": rec.get("company", ""),
            "Role": rec.get("role", ""),
            "Folder": job.dir,
            "Cohort": cohort_of(rec),
            "Fit": fit,
            "Apply URL": rec.get("source_url") or "",
            "Letter accepted by form": {True: "yes", False: "no, skipped",
                                        None: "unknown, written"}[accepted],
            "Resume PDF": job.resume_pdf,
            "Cover letter PDF": job.cover_pdf,
            "Question sheet": os.path.join(job.dir, "application-questions.md"),
            "Outreach draft": job.outreach,
            "_job": job, "_record": rec,
        })
        out = rec.get("outreach", {})
        for person in (out.get("assigned_contacts") or []):
            # One row per person, and a person is assigned to exactly one folder, so
            # a duplicate here means the assignment itself broke. A duplicated key
            # silently loses a tick: the sheet is ticked on the first matching row
            # and read back from the last.
            reach = person.get("email") or person.get("url") or ""
            key = (rec.get("company", ""), reach)
            if key not in seen_contacts:
                row = {
                    "Company": rec.get("company", ""),
                    "Name": person.get("who", ""),
                    "Kind": person.get("kind", ""),
                    "Channel": person.get("channel", ""),
                    "Reach at": reach,
                    "Status": ("send-ready" if person.get("channel") != "email"
                               or person.get("verification") in
                               ("confirmed", "verified") else "guess, verify first"),
                    "Identification": person.get("identification", ""),
                    "Assigned to": rec.get("role", ""),
                    "Draft": job.outreach,
                    "_fit": fit, "_cohort": cohort_of(rec),
                }
                seen_contacts[key] = row
                con_rows.append(row)
    # Cohort first, freshest on top, then fit within it. A posting closes on its own
    # clock rather than on how well it fits, so a 5d row at fit 7 is still more urgent
    # than a 0d row at fit 3. A blank cohort sorts LAST, never to the top.
    app_rows.sort(key=lambda r: (sort_cohort(r["Cohort"]), -r["Fit"],
                                 r["Company"], r["Role"]))
    # Contacts follow the same clock, by the cohort of the role they lead, then
    # confirmed above guesses, then fit.
    # A confirmed address costs none of the weekly invite budget, so it goes first;
    # then fit, then a strong identification ahead of one still to confirm.
    con_rows.sort(key=lambda r: (sort_cohort(r["_cohort"]),
                                 r["Status"] != "send-ready",
                                 r["Channel"] != "email", -r["_fit"],
                                 r["Identification"] != "strong", r["Company"]))
    return app_rows, con_rows


def write_sheet(ws, headers, rows, tick_cols, link_cols, workbook_dir):
    from openpyxl.styles import Font, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    # Written cell by cell rather than appended, so an existing cell keeps its style.
    # ws.append() on a loaded sheet would also stack new rows under the old ones.
    for i, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=i)
        cell.value = h
        if not cell.font or not cell.font.bold:
            cell.font = Font(bold=True)
        cell.alignment = Alignment(vertical="center")
    for r, row in enumerate(rows, 2):
        for i, h in enumerate(headers, 1):
            ws.cell(row=r, column=i).value = row.get(h)
    # A shrunken sheet must not keep the tail of the longer one it replaces.
    for r in range(len(rows) + 2, ws.max_row + 1):
        for i in range(1, len(headers) + 1):
            ws.cell(row=r, column=i).value = None

    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = WIDTHS.get(h, 18)
        if h in link_cols:
            for r in range(2, len(rows) + 2):
                cell = ws.cell(row=r, column=i)
                target = cell.value
                if not target:
                    continue
                if str(target).startswith("http"):
                    cell.hyperlink = str(target)
                    cell.value = "open"
                else:
                    # Relative to the workbook, so the sheet keeps working if the
                    # repo moves. Bodies are never pulled into a cell; this links.
                    rel = os.path.relpath(str(target), workbook_dir)
                    cell.hyperlink = rel
                    cell.value = ("open folder" if h == "Folder"
                                  else os.path.basename(str(target)))
                cell.font = Font(color="0563C1", underline="single")

    # Boolean cells plus a TRUE/FALSE validation. See the module docstring for what
    # openpyxl can and cannot render here.
    # One validation object per rebuild, and the old ones go, or they accumulate.
    ws.data_validations.dataValidation = []
    dv = DataValidation(type="list", formula1='"TRUE,FALSE"', allow_blank=True)
    ws.add_data_validation(dv)
    for i, h in enumerate(headers, 1):
        if h not in tick_cols:
            continue
        col = get_column_letter(i)
        for r in range(2, len(rows) + 2):
            cell = ws.cell(row=r, column=i)
            cell.value = bool(cell.value) if cell.value not in (None, "") else False
            cell.alignment = Alignment(horizontal="center")
        dv.add(f"{col}2:{col}{max(len(rows) + 1, 2)}")

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"


def push_ticks_to_records(app_rows, today=None):
    """A tick is data, not decoration. applied_at and sent_at come from here, and
    followup-window is enforced against sent_at, so a box the user ticks is what makes
    that rule checkable at all."""
    today = today or datetime.date.today().isoformat()
    due = (datetime.date.fromisoformat(today) + datetime.timedelta(days=6)).isoformat()
    touched = 0
    for row in app_rows:
        job, rec = row["_job"], row["_record"]
        before = (rec.get("applied_at"), rec.get("sent_at"))
        if row.get("Applied") and not rec.get("applied_at"):
            rec["applied_at"] = today
        if (row.get("Emailed") or row.get("LinkedIn sent")) and not rec.get("sent_at"):
            rec["sent_at"] = today
            rec.setdefault("outreach", {})["followup_date"] = due
        if row.get("Followed up") and not rec.get("followed_up_at"):
            rec["followed_up_at"] = today
        if (rec.get("applied_at"), rec.get("sent_at")) != before:
            job.write_record(rec)
            touched += 1
    return touched


def build(path=QUEUE, today=None):
    """Update the workbook IN PLACE. -> (apps, contacts, carried, records touched)

    the user opens this in Numbers and formats the status columns as checkboxes
    himself. Writing a fresh workbook every run would throw that formatting away,
    because format lives on the cell and a new cell has none. So the existing file is
    loaded and its cells are written through, which leaves every style, number
    format, and conditional rule where it was. Only a genuinely new row gets a new
    cell, and only generated columns are written at all.
    """
    import openpyxl
    import application
    cfg = application.load_config()

    prior_apps, prior_cons = read_existing(path)      # FIRST, before any write
    app_rows, con_rows = collect(cfg)

    for row in app_rows:
        carried = prior_apps.get((row["Company"], row["Role"]), {})
        for col in APP_STATUS:
            row[col] = carried.get(col)
    for row in con_rows:
        carried = prior_cons.get((row["Company"], row["Reach at"]), {})
        for col in CON_STATUS:
            row[col] = carried.get(col)

    touched = push_ticks_to_records(app_rows, today=today)

    fresh = not os.path.exists(path)
    wb = openpyxl.Workbook() if fresh else openpyxl.load_workbook(path)
    if fresh:
        wb.active.title = "Applications"
        wb.create_sheet("Contacts")
    for sheet, headers, rows, ticks, links in (
        ("Applications", APP_GENERATED + APP_STATUS, app_rows, APP_TICKS,
         {"Apply URL", "Folder", "Resume PDF", "Cover letter PDF",
          "Question sheet", "Outreach draft"}),
        # "Reach at" is NOT a link column. Turning it into one replaced every
        # profile URL with the word "open", which is both unreadable and a broken
        # key: two people at one company then carried the same identity and one of
        # them lost their tick on every rebuild.
        ("Contacts", CON_GENERATED + CON_STATUS, con_rows, CON_TICKS, {"Draft"}),
    ):
        ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(sheet)
        write_sheet(ws, headers, rows, ticks, links, os.path.dirname(path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    wb.save(path)
    return len(app_rows), len(con_rows), len(prior_apps), touched


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--out", default=QUEUE)
    ap.add_argument("--today", help="override today, for the control")
    args = ap.parse_args()
    apps, cons, carried, touched = build(args.out, today=args.today)
    print(f"wrote {os.path.relpath(args.out, ROOT)}")
    print(f"  {apps} application(s), {cons} contact(s)")
    print(f"  status carried across from {carried} existing row(s), "
          f"{touched} record(s) updated from ticks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
