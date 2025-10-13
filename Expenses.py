#!/usr/bin/env python3
"""
expense manager - single-file CLI
stores plans in sqlite and shows per-check & monthly allocations

features:
- editable persistent notes column (auto-migrates for older dbs)
- separate due date column in summary
- smart monthly rolling of due dates:
    * continuous: always roll forward to next month if past
    * financed: roll forward unless total_amount <= 0
    * allocated: roll forward month-by-month until 'months' payments complete
- allocated plans store start_date to track schedule
- menu option to remove paid-off plans (shown only when applicable)
"""

import sqlite3
from datetime import datetime, date

DB_NAME = "expenses.db"

# ---------- date helpers ----------
def parse_date_flexible(s):
    """parse m/d/yyyy or mm/dd/yy"""
    for fmt in ("%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            continue
    raise ValueError("invalid date format, use m/d/yyyy (e.g. 1/5/2025)")

def fmt_mmddyyyy(d):
    """format a date as mm/dd/yyyy"""
    if not d:
        return None
    if isinstance(d, datetime):
        d = d.date()
    return d.strftime("%m/%d/%Y")

def add_months_to_date(d, months):
    """add 'months' months to a date, capping day to end of month when needed"""
    year = d.year + (d.month - 1 + months) // 12
    month = (d.month - 1 + months) % 12 + 1
    day = d.day
    # cap day to last day of target month
    for day_try in (31, 30, 29, 28):
        try:
            candidate = date(year, month, min(day, day_try))
            if candidate.month == month:
                return candidate
        except Exception:
            continue
    # fallback to first of month
    return date(year, month, 1)

def months_difference(start, end):
    """number of whole months difference from start to end (end >= start assumed)"""
    return (end.year - start.year) * 12 + (end.month - start.month)

# ---------- db / migration ----------
def init_db():
    """create table if missing and auto-add new columns if needed"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            description TEXT NOT NULL,
            type TEXT NOT NULL,
            total_amount REAL NOT NULL,
            due_date TEXT,
            months INTEGER,
            principal REAL,
            notes TEXT,
            start_date TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    ''')
    conn.commit()

    # migration: if older db missing columns, attempt to add them.
    # use pragma to detect columns.
    c.execute("PRAGMA table_info(plans)")
    cols = [row[1] for row in c.fetchall()]
    # add notes if missing
    if "notes" not in cols:
        try:
            c.execute("ALTER TABLE plans ADD COLUMN notes TEXT")
        except Exception:
            pass
    # add start_date if missing
    if "start_date" not in cols:
        try:
            c.execute("ALTER TABLE plans ADD COLUMN start_date TEXT")
        except Exception:
            pass
    conn.commit()
    conn.close()

# ---------- models / operations ----------
def plan_exists():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM plans")
    count = c.fetchone()[0]
    conn.close()
    return count > 0

def add_plan(description, ptype, total_amount, due_date=None, months=None, principal=None, notes=None, start_date=None):
    """add a plan; for allocated plans we set start_date (usually same as due_date)"""
    now = fmt_mmddyyyy(datetime.now())
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        INSERT INTO plans
        (description, type, total_amount, due_date, months, principal, notes, start_date, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (description, ptype, float(total_amount), due_date, months, principal, notes, start_date, now, now))
    conn.commit()
    conn.close()

def update_plan(plan_id, **fields):
    """update allowed fields; appends updated_at automatically"""
    if not fields:
        return
    allowed = {"description","type","total_amount","due_date","months","principal","notes","start_date"}
    sets = []
    vals = []
    for k,v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            vals.append(v)
    if not sets:
        return
    vals.append(fmt_mmddyyyy(datetime.now()))
    vals.append(plan_id)
    sql = f"UPDATE plans SET {', '.join(sets)}, updated_at=? WHERE id=?"
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute(sql, tuple(vals))
    conn.commit()
    conn.close()

def delete_plan(plan_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM plans WHERE id=?", (plan_id,))
    conn.commit()
    conn.close()

def load_all_plans():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, description, type, total_amount, due_date, months, principal, notes, start_date FROM plans ORDER BY id")
    rows = c.fetchall()
    conn.close()
    plans = []
    for r in rows:
        plans.append({
            "id": r[0],
            "description": r[1],
            "type": r[2],
            "total_amount": float(r[3]),
            "due_date": r[4],
            "months": r[5],
            "principal": r[6],
            "notes": r[7],
            "start_date": r[8]
        })
    return plans

# ---------- business logic ----------
def compute_allocations_for_plan(plan):
    """
    returns per_check, monthly, auto_notes
    per_check = dollars to set aside from each paycheck (semi-monthly)
    monthly = total monthly cost (for display)
    auto_notes = computed note fragment (e.g., principal or over X months)
    """
    ptype = plan["type"]
    total = plan["total_amount"]
    months = plan["months"]
    auto_notes = ""
    per_check = 0.0
    monthly = 0.0

    if ptype == "continuous":
        monthly = round(total, 2)
        per_check = round(monthly / 2.0, 2)
    elif ptype == "financed":
        monthly = round(total, 2)
        per_check = round(monthly / 2.0, 2)
        # show principal if present (informational)
        if plan.get("principal") is not None:
            auto_notes = f"principal: ${float(plan['principal']):,.2f}"
    elif ptype == "allocated":
        if not months or months <= 0:
            months = 1
        monthly = round(total / months, 2)
        per_check = round(monthly / 2.0, 2)
        auto_notes = f"over {months} month(s)"
    return per_check, monthly, auto_notes

def advance_due_date_if_needed(plan):
    """
    advance due_date to next month(s) if it has already passed.
    rules:
      - continuous: always roll forward monthly until due >= today
      - financed: roll forward unless total_amount <= 0 (treat total_amount as remaining balance)
      - allocated: roll forward monthly only up to `months` scheduled payments (tracked via start_date)
    returns True if updated (and persists update), False otherwise.
    """
    if not plan.get("due_date"):
        return False

    try:
        due = parse_date_flexible(plan["due_date"])
    except Exception:
        return False

    today = date.today()

    ptype = plan["type"]
    updated = False

    # financed: if treated as paid off (total_amount <= 0), do not advance
    if ptype == "financed" and plan.get("total_amount") is not None and plan["total_amount"] <= 0:
        return False

    if ptype in ("continuous", "financed"):
        # advance month-by-month until due >= today
        if due < today:
            steps = 0
            while due < today:
                due = add_months_to_date(due, 1)
                steps += 1
                # safety cap (just in case)
                if steps > 1200:
                    break
            new_due_str = fmt_mmddyyyy(due)
            update_plan(plan["id"], due_date=new_due_str)
            plan["due_date"] = new_due_str
            updated = True

    elif ptype == "allocated":
        # allocated uses start_date to determine how many months were scheduled.
        # if start_date missing, treat current due as start_date
        try:
            months_total = int(plan["months"]) if plan.get("months") else 0
        except Exception:
            months_total = 0

        # nothing to do if months_total is 0 or negative
        if months_total <= 0:
            return False

        # ensure start_date exists; if not, set it to current due (first scheduled)
        if not plan.get("start_date"):
            start_d = due
            update_plan(plan["id"], start_date=fmt_mmddyyyy(start_d))
            plan["start_date"] = fmt_mmddyyyy(start_d)
        else:
            try:
                start_d = parse_date_flexible(plan["start_date"])
            except Exception:
                # if start_date corrupted, set to current due
                start_d = due
                update_plan(plan["id"], start_date=fmt_mmddyyyy(start_d))
                plan["start_date"] = fmt_mmddyyyy(start_d)

        # compute last scheduled payment date: start + (months_total - 1)
        last_scheduled = add_months_to_date(start_d, months_total - 1)

        # if today is after last_scheduled, we should set due to last_scheduled (completed) and stop rolling
        if today > last_scheduled:
            # if stored due is before last_scheduled, move it forward to last_scheduled
            if due < last_scheduled:
                new_due_str = fmt_mmddyyyy(last_scheduled)
                update_plan(plan["id"], due_date=new_due_str)
                plan["due_date"] = new_due_str
                updated = True
            # otherwise, it's already at last_scheduled (or later) -> do nothing
            return updated

        # otherwise, advance month-by-month but do NOT advance beyond last_scheduled
        # advance if next_due <= last_scheduled
        while due < today:
            next_due = add_months_to_date(due, 1)
            # only advance if next_due <= last_scheduled
            if next_due <= last_scheduled:
                due = next_due
                updated = True
            else:
                # cannot advance further (would exceed schedule); stop here
                break

        if updated:
            new_due_str = fmt_mmddyyyy(due)
            update_plan(plan["id"], due_date=new_due_str)
            plan["due_date"] = new_due_str

    return updated

def is_plan_paid_off(plan):
    """
    returns True if the plan counts as 'paid off' per rules:
      - financed where total_amount <= 0
      - allocated where its schedule is complete (based on start_date and months)
      - any plan with total_amount <= 0 considered paid/cancelled
    """
    try:
        if plan.get("total_amount") is not None and float(plan["total_amount"]) <= 0:
            return True
    except Exception:
        pass

    if plan["type"] == "allocated":
        try:
            months_total = int(plan["months"]) if plan.get("months") else 0
            if months_total <= 0:
                return False
            if not plan.get("start_date") or not plan.get("due_date"):
                return False
            start_d = parse_date_flexible(plan["start_date"])
            last_scheduled = add_months_to_date(start_d, months_total - 1)
            today = date.today()
            # considered complete if today > last_scheduled (all months passed)
            return today > last_scheduled
        except Exception:
            return False
    return False

# ---------- display ----------
def display_summary():
    plans = load_all_plans()
    col_desc_w = 18
    col_type_w = 11
    col_due_w = 12
    col_per_w = 10
    col_month_w = 10
    col_notes_w = 30

    header = (
        f"{'Description':{col_desc_w}} | "
        f"{'Type':{col_type_w}} | "
        f"{'Due Date':{col_due_w}} | "
        f"{'Per Check':>{col_per_w}} | "
        f"{'Monthly':>{col_month_w}} | "
        f"{'Notes':{col_notes_w}}"
    )
    sep = "-" * len(header)
    print(sep)
    print("Expense Summary")
    print(sep)
    print(header)
    print(sep)

    total_per = 0.0
    total_month = 0.0

    for p in plans:
        # roll forward due date if appropriate and persist change
        advance_due_date_if_needed(p)

        per_check, monthly, auto_notes = compute_allocations_for_plan(p)
        total_per += per_check
        total_month += monthly
        user_notes = p.get("notes") or ""
        combined_notes = auto_notes
        if user_notes:
            combined_notes += (" | " if combined_notes else "") + user_notes
        desc = (p["description"][:col_desc_w-1]) if len(p["description"]) > col_desc_w-1 else p["description"]
        due_display = p.get("due_date") or "n/a"
        print(
            f"{desc:{col_desc_w}} | "
            f"{p['type']:{col_type_w}} | "
            f"{due_display:{col_due_w}} | "
            f"${per_check:>{col_per_w-1}.2f} | "
            f"${monthly:>{col_month_w-1}.2f} | "
            f"{combined_notes:{col_notes_w}}"
        )

    print(sep)
    left_pad = col_desc_w + 3 + col_type_w + 3 + col_due_w + 3
    print(" " * left_pad + f"${total_per:>{col_per_w-1}.2f}   ${total_month:>{col_month_w-1}.2f}")
    print(sep)

# ---------- setup wizard & menu ----------
def run_setup_wizard():
    print("=== initial setup wizard ===")
    print("you can add recurring (continuous), financed, or allocated plans.")
    print("date input accepts m/d/yyyy or mm/dd/yyyy, or a day-of-month (e.g. 16).")
    print("type 'done' as description to finish setup.\n")

    while True:
        desc = input("description (or 'done'): ").strip()
        if desc.lower() == "done":
            break
        if not desc:
            print("description required.")
            continue

        t = input("type (1=continuous, 2=financed, 3=allocated): ").strip()
        if t not in ("1","2","3"):
            print("invalid type choice.")
            continue
        ptype = {"1":"continuous","2":"financed","3":"allocated"}[t]

        due_input = input("due date (m/d/yyyy) or day-of-month (e.g. 16) or blank: ").strip()
        due_date = None
        if due_input:
            if due_input.isdigit() and 1 <= int(due_input) <= 31:
                due_date = add_months_to_date(date.today(), 0).replace(day=1)  # placeholder; safe_replace logic below
                # compute next occurrence of that day
                try:
                    day = int(due_input)
                    # create candidate this month
                    year = date.today().year
                    month = date.today().month
                    # cap day to month
                    try:
                        cand = date(year, month, day)
                    except Exception:
                        # if too large, cap to last day of month
                        cand = add_months_to_date(date(year, month, 1), 1) - timedelta_days(1)
                    if cand >= date.today():
                        due_date = fmt_mmddyyyy(cand)
                    else:
                        next_month = add_months_to_date(cand, 1)
                        due_date = fmt_mmddyyyy(next_month)
                except Exception:
                    due_date = None
            else:
                try:
                    d = parse_date_flexible(due_input)
                    due_date = fmt_mmddyyyy(d)
                except Exception:
                    print("invalid date - skipping due date.")
                    due_date = None

        if ptype in ("continuous","financed"):
            amt_s = input("monthly total $: ").strip()
            try:
                amt = float(amt_s)
            except Exception:
                print("invalid amount.")
                continue

            principal = None
            if ptype == "financed":
                pr = input("outstanding principal (optional): ").strip()
                if pr:
                    try:
                        principal = float(pr)
                    except:
                        principal = None

            notes = input("any notes (optional): ").strip() or None
            add_plan(desc, ptype, amt, due_date, None, principal, notes, None)
        else:
            total_s = input("total amount to allocate $: ").strip()
            months_s = input("how many months to divide over?: ").strip()
            try:
                total_amt = float(total_s)
                months = int(months_s)
            except Exception:
                print("invalid input for allocated.")
                continue
            notes = input("any notes (optional): ").strip() or None
            # for allocated, set start_date equal to due_date (first scheduled occurrence)
            start_date = due_date
            add_plan(desc, ptype, total_amt, due_date, months, None, notes, start_date)

        print(f"added: {desc} ({ptype})\n")

def timedelta_days(n):
    """small helper to avoid importing timedelta at top for one use"""
    from datetime import timedelta
    return timedelta(days=n)

def list_plans():
    plans = load_all_plans()
    if not plans:
        print("no plans found.")
        return
    print("\nid | description (type) - amount - due - months - principal - notes - start_date")
    print("-" * 110)
    for p in plans:
        print(f"{p['id']:2d} | {p['description']} ({p['type']}) - ${p['total_amount']:.2f} - "
              f"{p.get('due_date') or 'n/a'} - {p.get('months') or '-'} - {p.get('principal') or '-'} - {p.get('notes') or ''} - {p.get('start_date') or '-'}")
    print("-" * 110)

def modify_plan_menu():
    list_plans()
    pid_s = input("enter plan id to modify (or blank to cancel): ").strip()
    if not pid_s:
        return
    try:
        pid = int(pid_s)
    except:
        print("invalid id.")
        return

    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, description, type, total_amount, due_date, months, principal, notes, start_date FROM plans WHERE id=?", (pid,))
    r = c.fetchone()
    conn.close()
    if not r:
        print("plan not found.")
        return

    print(f"editing plan {r[0]}: {r[1]} ({r[2]})")
    new_desc = input(f"description [{r[1]}]: ").strip() or r[1]
    new_type = input(f"type [{r[2]}] (continuous/financed/allocated): ").strip() or r[2]
    amt_in = input(f"total amount [{r[3]}]: ").strip()
    new_amt = float(amt_in) if amt_in else float(r[3])
    due_in = input(f"due date [{r[4] or 'n/a'}] (m/d/yyyy or day-of-month): ").strip()
    new_due = None
    if due_in:
        if due_in.isdigit():
            # compute next occurrence of that day
            try:
                day = int(due_in)
                # candidate this month
                year = date.today().year
                month = date.today().month
                try:
                    cand = date(year, month, day)
                except Exception:
                    cand = add_months_to_date(date(year, month, 1), 1) - timedelta_days(1)
                if cand >= date.today():
                    new_due = fmt_mmddyyyy(cand)
                else:
                    new_due = fmt_mmddyyyy(add_months_to_date(cand, 1))
            except Exception:
                new_due = r[4]
        else:
            try:
                new_due = fmt_mmddyyyy(parse_date_flexible(due_in))
            except:
                new_due = r[4]
    else:
        new_due = r[4]

    months_in = input(f"months [{r[5] or 'n/a'}]: ").strip()
    new_months = int(months_in) if months_in else r[5]
    pr_in = input(f"principal [{r[6] or 'n/a'}]: ").strip()
    new_pr = float(pr_in) if pr_in else r[6]
    nt_in = input(f"notes [{r[7] or 'n/a'}]: ").strip()
    new_nt = nt_in if nt_in else r[7]
    sd_in = input(f"start_date [{r[8] or 'n/a'}] (m/d/yyyy or blank to keep): ").strip()
    new_sd = r[8]
    if sd_in:
        try:
            new_sd = fmt_mmddyyyy(parse_date_flexible(sd_in))
        except:
            new_sd = r[8]

    update_plan(pid,
                description=new_desc,
                type=new_type,
                total_amount=new_amt,
                due_date=new_due,
                months=new_months,
                principal=new_pr,
                notes=new_nt,
                start_date=new_sd)
    print("plan updated.")

def remove_plan_menu():
    list_plans()
    pid_s = input("enter plan id to delete (or blank to cancel): ").strip()
    if not pid_s:
        return
    try:
        pid = int(pid_s)
    except:
        print("invalid id.")
        return
    confirm = input("type 'yes' to confirm deletion: ").strip().lower()
    if confirm == "yes":
        delete_plan(pid)
        print("deleted.")
    else:
        print("cancelled.")

def find_paid_off_plans():
    """return list of plan ids that are considered paid off"""
    plans = load_all_plans()
    paid = [p for p in plans if is_plan_paid_off(p)]
    return paid

def remove_paid_off_menu():
    paid = find_paid_off_plans()
    if not paid:
        print("no paid-off plans found.")
        return
    print("the following plans are considered paid-off (will be deleted):")
    for p in paid:
        print(f"{p['id']:2d} | {p['description']} ({p['type']}) - ${p['total_amount']:.2f} - start: {p.get('start_date') or '-'}")
    confirm = input("type 'yes' to delete all listed plans: ").strip().lower()
    if confirm == "yes":
        for p in paid:
            delete_plan(p["id"])
        print(f"deleted {len(paid)} plan(s).")
    else:
        print("cancelled.")

# ---------- preload & main ----------
def preload_user_values_if_empty():
    if plan_exists():
        return

def main_menu():
    while True:
        # check for paid-off plans to decide whether to show option
        paid_exists = len(find_paid_off_plans()) > 0

        print("\nmain menu")
        print("1) show summary")
        print("2) add plan (wizard)")
        print("3) list plans")
        print("4) modify plan")
        print("5) delete plan")
        if paid_exists:
            print("7) remove paid-off plans")
        print("6) quit")
        choice = input("choose: ").strip()

        if choice == "1":
            display_summary()
        elif choice == "2":
            run_setup_wizard()
        elif choice == "3":
            list_plans()
        elif choice == "4":
            modify_plan_menu()
        elif choice == "5":
            remove_plan_menu()
        elif choice == "7" and paid_exists:
            remove_paid_off_menu()
        elif choice == "6":
            print("goodbye.")
            break
        else:
            print("invalid choice.")

def main():
    init_db()
    preload_user_values_if_empty()
    display_summary()
    print("startup complete. (setup wizard available from menu)")
    main_menu()

if __name__ == "__main__":
    main()
