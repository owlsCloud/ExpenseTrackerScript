from data.database import (
    load_all_plans,
    update_plan,
    mark_plan_finished,
)
from interface.setup import run_setup_wizard
from interface.summary import display_summary
from util.helpers import parse_date_flexible, format_date


def main_menu():
    """main user menu"""
    while True:
        print("\nMain Menu")
        print("1) Show Summary")
        print("2) Add Plan")
        print("3) Edit Plans")
        print("4) Quit")
        choice = input("Choose: ").strip()

        if choice == "1":
            display_summary()
        elif choice == "2":
            run_setup_wizard()
        elif choice == "3":
            edit_plan_menu()
        elif choice == "4":
            print("Goodbye.")
            break
        else:
            print("Invalid choice.")


def edit_plan_menu():
    plans = load_all_plans()
    if not plans:
        print("\nNo plans found.")
        return

    print("\nAvailable Plans:")
    print("-" * 70)

    for p in plans:
        plan_id, description, amount, due_date, type_, total, status, notes, final_date = p
        print(f"{plan_id:2d} | {description:<20} | {type_:<10} | Due {due_date or 'n/a'}")

    print("-" * 70)

    pid = input("Enter Plan ID to modify (or blank to cancel): ").strip()
    if not pid:
        return

    try:
        pid = int(pid)
    except ValueError:
        print("Invalid ID.")
        return

    # since plans are tuples, find by index 0 (plan_id)
    plan = next((p for p in plans if p[0] == pid), None)
    if not plan:
        print("Plan not found.")
        return

    plan_id, description, amount, due_date, type_, total, status, notes, final_date = plan

    while True:
        print(f"\nEditing '{description}' ({type_})")
        print("1) Edit Description")
        print("2) Edit Amount")
        print("3) Edit Due Date")
        print("4) Edit Notes")
        print("5) Edit Final Payment Date (if applicable)")
        print("6) Mark as Finished Early")
        print("7) Back to Main Menu")
        choice = input("Choose: ").strip()

        if choice == "1":
            new_desc = input("New description: ").strip()
            if new_desc:
                update_plan(plan_id, description=new_desc)
                print("Description updated.")
        elif choice == "2":
            try:
                new_amt = float(input("New amount: ").strip())
                update_plan(plan_id, amount=new_amt)
                print("Amount updated.")
            except ValueError:
                print("Invalid amount.")
        elif choice == "3":
            new_date_str = input("New due date (MM/DD/YYYY): ").strip()
            try:
                new_due = format_date(parse_date_flexible(new_date_str))
                update_plan(plan_id, due_date=new_due)
                print("Due date updated.")
            except ValueError:
                print("Invalid date.")
        elif choice == "4":
            new_notes = input("New notes: ").strip()
            update_plan(plan_id, notes=new_notes)
            print("Notes updated.")
        elif choice == "5" and type_ == "financed":
            new_final = input("New final payment date (MM/DD/YYYY): ").strip()
            try:
                new_final_fmt = format_date(parse_date_flexible(new_final))
                update_plan(plan_id, final_payment_date=new_final_fmt)
                print("Final payment date updated.")
            except ValueError:
                print("Invalid date.")
        elif choice == "6":
            mark_plan_finished(plan_id)
            print("Plan marked as Finished.")
        elif choice == "7":
            break
        else:
            print("Invalid choice.")
