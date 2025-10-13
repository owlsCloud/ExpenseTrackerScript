#!/usr/bin/env python3
"""
expense manager - single-file CLI
stores plans in sqlite and shows per-check & monthly allocations

refactor: plan editing moved to a dedicated submenu.
features preserved:
- editable persistent notes column (auto-migrates)
- separate due date column in summary
- smart monthly rolling of due dates
- allocated plans track start_date and stop rolling once completed
- menu option to remove paid-off plans (only shown when applicable)
"""

import sqlite3
from datetime import datetime, date, timedelta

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
    return date(year, month, 1)

def months_difference(start, end):
    """number of whole months difference from start to end (end >= start assumed)"""
    return (end.year - start.year) * 12 + (end.month - start.month)

from datetime import date, datetime  # ensure these are imported at top if not already

def short_due(d):
    """return mm/dd for a stored due_date value (string or date). empty string if falsy."""
    if not d:
        return ""
    # if it's already a date/datetime
    if isinstance(d, (datetime, date)):
        dt = d if isinstance(d, datetime) else datetime(d.year, d.month, d.day)
        return dt.strftime("%m/%d")
    # otherwise try to parse the string formats we accept
    try:
        dt = parse_date_flexible(d)
        return dt.strftime("%m/%d")
    except Exception:
        # fallback: return the original string so caller still has something
        return str(d)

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
    c.execute("PRAGMA table_info(plans)")
    cols = [row[1] for row in c.fetchall()]
    if "notes" not in cols:
        try:
            c.execute("ALTER TABLE plans ADD COLUMN notes TEXT")
        except Exception:
            pass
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
    """add a plan; for allocated plans start_date tracks schedule"""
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
    # order by soonest due date first; nulls go last
    c.execute("""
        SELECT id, description, type, total_amount, due_date, months, principal, notes
        FROM plans
        ORDER BY 
            CASE 
                WHEN due_date IS NULL OR due_date = '' THEN 999999
                ELSE (
                    julianday(
                        substr(due_date, 7, 4) || '-' || 
                        substr(due_date, 1, 2) || '-' || 
                        substr(due_date, 4, 2)
                    )
                    - julianday('now')
                )
            END ASC
    """)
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
            "notes": r[7] if len(r) > 7 else ""
        })
    return plans


# ---------- business logic ----------
def compute_allocations_for_plan(plan):
    """
    returns (per_check, monthly, notes)
    per_check = dollars to set aside from each paycheck (semi-monthly)
    monthly = total monthly cost (for display)
    notes = string with context (total, months, principal, etc)
    """
    ptype = plan.get("type", "").strip().lower()
    total = plan.get("total_amount", 0.0)
    months = plan.get("months") or 1
    per_check = 0.0
    monthly = 0.0
    parts = []  # list of note segments

    if ptype == "continuous":
        monthly = round(total, 2)
        per_check = round(monthly / 2.0, 2)
        # no notes needed, recurring monthly is self-explanatory

    elif ptype == "financed":
        monthly = round(total, 2)
        per_check = round(monthly / 2.0, 2)
        if plan.get("principal"):
            parts.append(f"principal ${float(plan['principal']):,.2f}")

    elif ptype == "allocated":
        # total spread across x months
        try:
            months = int(months)
        except ValueError:
            months = 1
        months = max(1, months)
        monthly = round(total / months, 2)
        per_check = round(monthly / 2.0, 2)
        parts.append(f"{months} mo total ${total:,.2f}")

    else:
        # fallback for any unknown type
        parts.append("unknown type")

    notes = " | ".join(parts) if parts else ""
    return per_check, monthly, notes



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

    # financed: if considered paid off, do not advance
    if ptype == "financed" and plan.get("total_amount") is not None and plan["total_amount"] <= 0:
        return False

    if ptype in ("continuous", "financed"):
        if due < today:
            steps = 0
            while due < today:
                due = add_months_to_date(due, 1)
                steps += 1
                if steps > 1200:  # safety cap
                    break
            new_due_str = fmt_mmddyyyy(due)
            update_plan(plan["id"], due_date=new_due_str)
            plan["due_date"] = new_due_str
            updated = True

    elif ptype == "allocated":
        try:
            months_total = int(plan["months"]) if plan.get("months") else 0
        except Exception:
            months_total = 0

        if months_total <= 0:
            return False

        # set start_date if missing
        if not plan.get("start_date"):
            start_d = due
            update_plan(plan["id"], start_date=fmt_mmddyyyy(start_d))
            plan["start_date"] = fmt_mmddyyyy(start_d)
        else:
            try:
                start_d = parse_date_flexible(plan["start_date"])
            except Exception:
                start_d = due
                update_plan(plan["id"], start_date=fmt_mmddyyyy(start_d))
                plan["start_date"] = fmt_mmddyyyy(start_d)

        # compute last scheduled payment date
        last_scheduled = add_months_to_date(start_d, months_total - 1)

        # if today is after last_scheduled, ensure due is last_scheduled and stop
        if today > last_scheduled:
            if due < last_scheduled:
                new_due_str = fmt_mmddyyyy(last_scheduled)
                update_plan(plan["id"], due_date=new_due_str)
                plan["due_date"] = new_due_str
                updated = True
            return updated

        # otherwise advance month-by-month but not beyond last_scheduled
        while due < today:
            next_due = add_months_to_date(due, 1)
            if next_due <= last_scheduled:
                due = next_due
                updated = True
            else:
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
    print("=== add plan wizard ===")
    print("you can add recurring (continuous), financed, or allocated plans.")
    print("date input accepts m/d/yyyy or mm/dd/yyyy, or a day-of-month (e.g. 16).")
    print("type 'done' as description to finish.\n")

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
                try:
                    day = int(due_input)
                    year = date.today().year
                    month = date.today().month
                    try:
                        cand = date(year, month, day)
                    except Exception:
                        # cap to last day of month
                        cand = add_months_to_date(date(year, month, 1), 1) - timedelta(days=1)
                    if cand >= date.today():
                        due_date = fmt_mmddyyyy(cand)
                    else:
                        due_date = fmt_mmddyyyy(add_months_to_date(cand, 1))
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
            start_date = due_date
            add_plan(desc, ptype, total_amt, due_date, months, None, notes, start_date)

        print(f"added: {desc} ({ptype})\n")

# ---------- plan management submenu ----------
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

def plan_edit_submenu():
    """entry point to the plan management submenu"""
    plans = load_all_plans()
    if not plans:
        print("no plans to edit.")
        return
    list_plans()
    pid_s = input("enter plan id to edit (or blank to cancel): ").strip()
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

    # unpack current values for display
    plan = {
        "id": r[0],
        "description": r[1],
        "type": r[2],
        "total_amount": r[3],
        "due_date": r[4],
        "months": r[5],
        "principal": r[6],
        "notes": r[7],
        "start_date": r[8]
    }

    while True:
        print(f"\nediting plan {plan['id']}: {plan['description']} ({plan['type']})")
        print("1) edit description")
        print("2) edit type")
        print("3) edit total amount")
        print("4) edit due date")
        print("5) edit months")
        print("6) edit principal")
        print("7) edit notes")
        print("8) delete this plan")
        print("9) return to main menu")
        choice = input("choose: ").strip()

        if choice == "1":
            new_desc = input(f"description [{plan['description']}]: ").strip() or plan['description']
            update_plan(plan['id'], description=new_desc)
            plan['description'] = new_desc
            print("description updated.")
        elif choice == "2":
            new_type = input(f"type [{plan['type']}] (continuous/financed/allocated): ").strip() or plan['type']
            # if switching to allocated ensure months/start_date are handled
            if new_type == "allocated" and not plan.get('months'):
                months_in = input("months (required for allocated): ").strip()
                try:
                    months_val = int(months_in)
                except Exception:
                    print("invalid months; type change cancelled.")
                    continue
                # set start_date to existing due_date if available
                start_date_val = plan.get('due_date') or None
                update_plan(plan['id'], type=new_type, months=months_val, start_date=start_date_val)
                plan['type'] = new_type
                plan['months'] = months_val
                plan['start_date'] = start_date_val
                print("type changed to allocated (months and start_date set).")
            else:
                update_plan(plan['id'], type=new_type)
                plan['type'] = new_type
                print("type updated.")
        elif choice == "3":
            amt_in = input(f"total amount [{plan['total_amount']}]: ").strip()
            if not amt_in:
                print("no change.")
                continue
            try:
                new_amt = float(amt_in)
                update_plan(plan['id'], total_amount=new_amt)
                plan['total_amount'] = new_amt
                print("total amount updated.")
            except Exception:
                print("invalid amount.")
        elif choice == "4":
            due_in = input(f"due date [{plan.get('due_date') or 'n/a'}] (m/d/yyyy or day-of-month): ").strip()
            if not due_in:
                print("no change.")
                continue
            if due_in.isdigit():
                try:
                    day = int(due_in)
                    year = date.today().year
                    month = date.today().month
                    try:
                        cand = date(year, month, day)
                    except Exception:
                        cand = add_months_to_date(date(year, month, 1), 1) - timedelta(days=1)
                    if cand >= date.today():
                        new_due = fmt_mmddyyyy(cand)
                    else:
                        new_due = fmt_mmddyyyy(add_months_to_date(cand, 1))
                except Exception:
                    print("invalid day-of-month.")
                    continue
            else:
                try:
                    new_due = fmt_mmddyyyy(parse_date_flexible(due_in))
                except Exception:
                    print("invalid date format.")
                    continue
            update_plan(plan['id'], due_date=new_due)
            plan['due_date'] = new_due
            # if allocated and no start_date, set start_date to this due
            if plan['type'] == "allocated" and not plan.get('start_date'):
                update_plan(plan['id'], start_date=new_due)
                plan['start_date'] = new_due
            print("due date updated.")
        elif choice == "5":
            months_in = input(f"months [{plan.get('months') or 'n/a'}]: ").strip()
            if not months_in:
                print("no change.")
                continue
            try:
                new_months = int(months_in)
                update_plan(plan['id'], months=new_months)
                plan['months'] = new_months
                print("months updated.")
            except Exception:
                print("invalid months.")
        elif choice == "6":
            pr_in = input(f"principal [{plan.get('principal') or 'n/a'}]: ").strip()
            if not pr_in:
                print("no change.")
                continue
            try:
                new_pr = float(pr_in)
                update_plan(plan['id'], principal=new_pr)
                plan['principal'] = new_pr
                print("principal updated.")
            except Exception:
                print("invalid principal.")
        elif choice == "7":
            nt_in = input(f"notes [{plan.get('notes') or 'n/a'}]: ").strip()
            new_nt = nt_in if nt_in else plan.get('notes')
            update_plan(plan['id'], notes=new_nt)
            plan['notes'] = new_nt
            print("notes updated.")
        elif choice == "8":
            confirm = input("type 'yes' to confirm deletion of this plan: ").strip().lower()
            if confirm == "yes":
                delete_plan(plan['id'])
                print("plan deleted.")
                break  # exit to main submenu since plan no longer exists
            else:
                print("deletion cancelled.")
        elif choice == "9":
            break
        else:
            print("invalid choice.")

def find_paid_off_plans():
    """return list of plan dicts that are considered paid off"""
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
        paid_exists = len(find_paid_off_plans()) > 0

        print("\nMenu")
        print("1) Show Summary")
        print("2) Add Plan (wizard)")
        print("3) Edit Plans")
        if paid_exists:
            print("4) Remove paid-off plans")
            print("5) Quit")
        else:
            print("4) Quit")

        choice = input("Choose: ").strip()

        if choice == "1":
            display_summary()
        elif choice == "2":
            run_setup_wizard()
        elif choice == "3":
            plan_edit_submenu()
        elif choice == "4" and paid_exists:
            remove_paid_off_menu()
        elif (choice == "4" and not paid_exists) or (choice == "5" and paid_exists):
            print("Closing")
            break
        else:
            print("Invalid Choice.")

def main():
    init_db()
    preload_user_values_if_empty()
    display_summary()
    main_menu()

if __name__ == "__main__":
    main()
