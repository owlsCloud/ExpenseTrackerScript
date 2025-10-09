#!/usr/bin/env python3
"""
expense manager - single-file CLI
stores plans in sqlite and shows per-check & monthly allocations
"""

import sqlite3
from datetime import datetime, timedelta

DB_NAME = "expenses.db"

# ---------- date helpers ----------
def parse_date_flexible(s):
    """parse m/d/yyyy or mm/dd/yyyy; raise ValueError on bad format"""
    for fmt in ("%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt)
        except Exception:
            continue
    raise ValueError("invalid date format, use m/d/yyyy (e.g. 1/5/2025)")

def fmt_mmddyyyy(dt):
    """format a datetime as mm/dd/yyyy"""
    return dt.strftime("%m/%d/%Y")

def next_occurrence_of_day(day):
    """return mm/dd/yyyy for the next calendar date that has the given day of month
    if today is day or earlier in month, use this month; otherwise next month
    handle months with fewer days by capping to month end (e.g., 31 -> 30 or 28)"""
    today = datetime.now()
    year = today.year
    month = today.month

    # try this month first
    try_date = safe_replace_day(year, month, day)
    if try_date >= today.replace(hour=0, minute=0, second=0, microsecond=0):
        return fmt_mmddyyyy(try_date)

    # move to next month
    month += 1
    if month > 12:
        month = 1
        year += 1
    try_date = safe_replace_day(year, month, day)
    return fmt_mmddyyyy(try_date)

def safe_replace_day(year, month, day):
    """return a datetime with year/month/day adjusted; if day is too large for month, set to last day"""
    # find last day of month
    for last_day in (31, 30, 29, 28):
        try:
            candidate = datetime(year, month, min(day, last_day))
            # if candidate.month == month -> valid
            if candidate.month == month:
                return candidate
        except Exception:
            continue
    # fallback
    return datetime(year, month, 1)

# ---------- db ----------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # plans table: each row represents an expense plan
    c.execute('''
        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            description TEXT NOT NULL,
            type TEXT NOT NULL,               -- continuous|financed|allocated
            total_amount REAL NOT NULL,      -- total (monthly total for continuous/financed; total to save for allocated)
            due_date TEXT,                   -- mm/dd/yyyy string (next occurrence or specific date)
            months INTEGER,                  -- only for allocated: over how many months to spread total
            principal REAL,                  -- optional for financed: outstanding principal
            created_at TEXT,
            updated_at TEXT
        )
    ''')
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

def add_plan(description, ptype, total_amount, due_date=None, months=None, principal=None):
    now = fmt_mmddyyyy(datetime.now())
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        INSERT INTO plans
        (description, type, total_amount, due_date, months, principal, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (description, ptype, float(total_amount), due_date, months, principal, now, now))
    conn.commit()
    conn.close()

def update_plan(plan_id, **fields):
    if not fields:
        return
    allowed = {"description","type","total_amount","due_date","months","principal"}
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
    c.execute("SELECT id, description, type, total_amount, due_date, months, principal FROM plans ORDER BY id")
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
            "principal": r[6]
        })
    return plans

# ---------- business logic ----------
def compute_allocations_for_plan(plan):
    """
    returns per_check, monthly, notes
    per_check = dollars to set aside from each paycheck (semi-monthly)
    monthly = total monthly cost (for display)
    notes = string
    """
    ptype = plan["type"]
    total = plan["total_amount"]
    months = plan["months"]
    notes = ""
    per_check = 0.0
    monthly = 0.0

    if ptype == "continuous":
        # user enters total (monthly amount) -> monthly = total, per_check = total/2
        monthly = round(total, 2)
        per_check = round(monthly / 2.0, 2)
        notes = f"due {short_due(plan.get('due_date'))}" if plan.get('due_date') else ""
    elif ptype == "financed":
        # user enters monthly total -> split by 2 for per-check
        monthly = round(total, 2)
        per_check = round(monthly / 2.0, 2)
        if plan.get("principal"):
            notes = f"principal: ${float(plan['principal']):,.2f}"
            if plan.get('due_date'):
                notes += f" | due {short_due(plan.get('due_date'))}"
            else:
                notes += ""
        else:
            notes = f"due {short_due(plan.get('due_date'))}" if plan.get('due_date') else ""
    elif ptype == "allocated":
        # total to save; months indicates how many months to spread; monthly = total / months; per_check = monthly/2
        if not months or months <= 0:
            # default to 1 month if invalid
            months = 1
        monthly = round(total / months, 2)
        per_check = round(monthly / 2.0, 2)
        notes = f"over {months} month(s)"
        if plan.get('due_date'):
            notes += f" | due {short_due(plan.get('due_date'))}"
    else:
        monthly = 0.0
        per_check = 0.0

    return per_check, monthly, notes

def short_due(d):
    """turn mm/dd/yyyy into mm/dd or return empty if None"""
    if not d:
        return ""
    try:
        dt = parse_date_flexible(d)
        return dt.strftime("%m/%d")
    except Exception:
        return d

# ---------- display ----------
def display_summary():
    plans = load_all_plans()
    col_desc_w = 20
    col_type_w = 11
    col_per_w = 10
    col_month_w = 10
    col_notes_w = 30

    header = (
        f"{'Description':{col_desc_w}} | "
        f"{'Type':{col_type_w}} | "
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
        per_check, monthly, notes = compute_allocations_for_plan(p)
        total_per += per_check
        total_month += monthly

        desc = (p["description"][:col_desc_w-1]) if len(p["description"]) > col_desc_w-1 else p["description"]
        typ = p["type"]
        print(
            f"{desc:{col_desc_w}} | "
            f"{typ:{col_type_w}} | "
            f"${per_check:>{col_per_w-1}.2f} | "
            f"${monthly:>{col_month_w-1}.2f} | "
            f"{notes:{col_notes_w}}"
        )

    print(sep)
    # totals line aligned under per_check and monthly columns
    totals_label = "TOTALS:"
    left_pad = col_desc_w + 3 + col_type_w + 3  # up to before per_check col
    print(" " * left_pad + f"${total_per:>{col_per_w-1}.2f}   ${total_month:>{col_month_w-1}.2f}")
    print(sep)

# ---------- setup wizard & menu ----------
def run_setup_wizard():
    print("=== initial setup wizard ===")
    print("you can add recurring (continuous), financed, or allocated plans.")
    print("date input accepts m/d/yyyy or mm/dd/yyyy.")
    print("type 'done' as description to finish setup.\n")

    while True:
        desc = input("description (or 'done'): ").strip()
        if desc.lower() == "done":
            break
        if not desc:
            print("description required.")
            continue

        # choose type
        t = input("type (1=continuous, 2=financed, 3=allocated): ").strip()
        if t not in ("1","2","3"):
            print("invalid type choice.")
            continue
        ptype = {"1":"continuous","2":"financed","3":"allocated"}[t]

        # due date (optional) - for recurring items we will ask a day and compute next occurrence
        due_input = input("due date (m/d/yyyy) or day-of-month (e.g. 16) or blank: ").strip()
        due_date = None
        if due_input:
            # if user gave a single integer day, compute next occurrence
            if due_input.isdigit() and 1 <= int(due_input) <= 31:
                due_date = next_occurrence_of_day(int(due_input))
            else:
                try:
                    d = parse_date_flexible(due_input)
                    due_date = fmt_mmddyyyy(d)
                except Exception as e:
                    print("invalid date - skipping due date.")
                    due_date = None

        if ptype in ("continuous","financed"):
            amt_s = input("total amount (enter monthly total for continuous/financed) $: ").strip()
            try:
                amt = float(amt_s)
            except Exception:
                print("invalid amount.")
                continue

            principal = None
            if ptype == "financed":
                pr = input("outstanding principal (optional, press enter to skip): ").strip()
                if pr:
                    try:
                        principal = float(pr)
                    except:
                        principal = None

            add_plan(desc, ptype, amt, due_date, None, principal)
        else:  # allocated
            total_s = input("total amount to allocate $: ").strip()
            months_s = input("how many months to divide over?: ").strip()
            try:
                total_amt = float(total_s)
                months = int(months_s)
            except Exception:
                print("invalid input for allocated.")
                continue
            add_plan(desc, ptype, total_amt, due_date, months, None)

        print(f"added: {desc} ({ptype})\n")

def list_plans():
    plans = load_all_plans()
    if not plans:
        print("no plans found.")
        return
    print("\nid | description (type) - amount - due - months - principal")
    print("-" * 70)
    for p in plans:
        print(f"{p['id']:2d} | {p['description']} ({p['type']}) - ${p['total_amount']:.2f} - {p.get('due_date') or 'n/a'} - {p.get('months') or '-'} - {p.get('principal') or '-'}")
    print("-" * 70)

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

    # fetch plan to show current values
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, description, type, total_amount, due_date, months, principal FROM plans WHERE id=?", (pid,))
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
            new_due = next_occurrence_of_day(int(due_in))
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

    update_plan(pid,
                description=new_desc,
                type=new_type,
                total_amount=new_amt,
                due_date=new_due,
                months=new_months,
                principal=new_pr)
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

# ---------- preloads ----------
def preload_user_values_if_empty():
    if plan_exists():
        return

    # preload using user's provided data; use next occurrence helper for month-day items
    # car payment: 460.96 monthly on 16th -> financed
    # example call
    # add_plan("Car payment", "financed", 460.96, next_occurrence_of_day(16), None, None)

# ---------- main menu ----------
def main_menu():
    while True:
        print("\nmain menu")
        print("1) show summary")
        print("2) add plan (wizard)")
        print("3) list plans")
        print("4) modify plan")
        print("5) delete plan")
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
        elif choice == "6":
            print("goodbye.")
            break
        else:
            print("invalid choice.")

# ---------- entry ----------
def main():
    init_db()
    preload_user_values_if_empty()
    print("startup complete. (setup wizard available from menu)")
    main_menu()

if __name__ == "__main__":
    main()
