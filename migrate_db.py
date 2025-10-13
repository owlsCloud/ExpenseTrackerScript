import sqlite3

DB_FILE = "expenses.db"

def migrate_database():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    c.execute("PRAGMA table_info(plans)")
    columns = [row[1] for row in c.fetchall()]
    print("Current columns:", columns)

    # add missing columns if necessary
    if "amount" not in columns:
        print("Adding column: amount")
        c.execute("ALTER TABLE plans ADD COLUMN amount REAL DEFAULT 0")

    if "total" not in columns:
        print("Adding column: total")
        c.execute("ALTER TABLE plans ADD COLUMN total REAL")

    if "status" not in columns:
        print("Adding column: status")
        c.execute("ALTER TABLE plans ADD COLUMN status TEXT DEFAULT 'active'")

    if "notes" not in columns:
        print("Adding column: notes")
        c.execute("ALTER TABLE plans ADD COLUMN notes TEXT")

    if "final_date" not in columns:
        print("Adding column: final_date")
        c.execute("ALTER TABLE plans ADD COLUMN final_date TEXT")

    conn.commit()
    conn.close()
    print("Migration complete. All missing columns added.")

if __name__ == "__main__":
    migrate_database()
