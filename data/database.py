import sqlite3
from datetime import datetime


DB_FILE = "expenses.db"


def get_connection():
    """get sqlite connection"""
    return sqlite3.connect(DB_FILE)


def init_db():
    """initialize database tables if they don't exist"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                amount REAL NOT NULL,
                due_date TEXT NOT NULL,
                type TEXT NOT NULL,
                total REAL,
                status TEXT DEFAULT 'active',
                notes TEXT,
                final_date TEXT
            )
        """)
        conn.commit()


def add_plan(description, amount, due_date, plan_type, total=None, notes=None, final_date=None):
    """insert a new plan into database"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO plans (description, amount, due_date, type, total, notes, final_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (description, amount, due_date, plan_type, total, notes, final_date))
        conn.commit()


def update_plan(plan_id, **kwargs):
    """update existing plan fields"""
    fields = ", ".join(f"{k}=?" for k in kwargs)
    values = list(kwargs.values())
    values.append(plan_id)
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(f"UPDATE plans SET {fields} WHERE id=?", values)
        conn.commit()


def delete_plan(plan_id):
    """remove a plan from database"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM plans WHERE id=?", (plan_id,))
        conn.commit()

def normalize_date(due_date):
    """convert any stored date to YYYY-MM-DD string"""
    if not due_date:
        return None
    if isinstance(due_date, datetime):
        return due_date.strftime("%Y-%m-%d")
    if isinstance(due_date, (int, float)):
        try:
            return datetime.fromtimestamp(due_date).strftime("%Y-%m-%d")
        except Exception:
            return str(due_date)
    # try common string formats
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(due_date, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return str(due_date)

def fetch_all_plans(order_by="due_date ASC"):
    """retrieve all plans sorted by given order"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(f"""
    SELECT id, description, amount, due_date, type, total, status, notes, final_date
    FROM plans
    ORDER BY {order_by}
""")

        rows= c.fetchall()
        normalized = []
    for row in rows:
        row = list(row)
        row[3] = normalize_date(row[3])  # assuming due_date is index 3
        normalized.append(tuple(row))
    return normalized


def fetch_plan_by_id(plan_id):
    """get a single plan by id"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM plans WHERE id=?", (plan_id,))
        return c.fetchone()


def fetch_paid_off_plans():
    """return all plans marked as finished or cancelled"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM plans WHERE status IN ('finished', 'cancelled')")
        return c.fetchall()


def plan_exists(plan_id):
    """check if plan id exists"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("SELECT 1 FROM plans WHERE id=?", (plan_id,))
        return c.fetchone() is not None

def mark_plan_finished(plan_id):
    """mark a plan as finished"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("UPDATE plans SET status = 'finished' WHERE id=?", (plan_id,))
        conn.commit()

# backward compatibility
load_all_plans = fetch_all_plans