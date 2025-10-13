from data.database import add_plan
from util.helpers import parse_date_flexible, format_date


def run_setup_wizard():
    """interactive wizard to add a new plan"""

    print("\n=== Add a New Plan ===")

    description = input("Enter plan description: ").strip()
    if not description:
        print("Description cannot be empty.")
        return

    try:
        amount = float(input("Enter payment amount: ").strip())
    except ValueError:
        print("Invalid amount.")
        return

    date_str = input("Enter due date (MM/DD/YYYY): ").strip()
    try:
        due_date = format_date(parse_date_flexible(date_str))
    except ValueError:
        print("Invalid date format.")
        return

    print("\nPlan Types:")
    print("1. Recurring (every month)")
    print("2. Allocated (every few months)")
    print("3. Financed (fixed end date)")

    type_choice = input("Select plan type (1-3): ").strip()
    if type_choice == "1":
        plan_type = "recurring"
    elif type_choice == "2":
        plan_type = "allocated"
    elif type_choice == "3":
        plan_type = "financed"
    else:
        print("Invalid choice.")
        return

    total = None
    final_date = None
    if plan_type in ("allocated", "financed"):
        try:
            total = float(input("Enter total amount: ").strip())
        except ValueError:
            print("Invalid total amount.")
            return

        if plan_type == "financed":
            final_str = input("Enter final payment date (MM/DD/YYYY): ").strip()
            try:
                final_date = format_date(parse_date_flexible(final_str))
            except ValueError:
                print("Invalid final date.")
                return

    notes = input("Optional notes: ").strip() or None

    add_plan(description, amount, due_date, plan_type, total, notes, final_date)
    print(f"\nPlan '{description}' added successfully.\n")
