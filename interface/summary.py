from data.database import fetch_all_plans
from util.logic import short_due
from util.helpers import parse_date_flexible


def display_summary():
    """display clean summary table of all plans with monthly + per check breakdown"""
    plans = fetch_all_plans()
    if not plans:
        print("No plans found.")
        return

    # sort by real date, not string
    try:
        plans.sort(key=lambda p: parse_date_flexible(p[3]))
    except Exception:
        plans.sort(key=lambda p: p[3])

    # header with fixed widths and consistent spacing
    print("\n=== Expense Summary (Ordered by Due Date) ===")
    header = f"{'Description':<16}{'Monthly':>10}{'Per Check':>13}{'Due Date':>12}{'Notes':>15}"
    print(header)
    print("-" * len(header))

    total_monthly = 0.0
    total_per_check = 0.0

    for plan in plans:
        (
            plan_id,
            description,
            amount,
            due_date,
            type_,
            total,
            status,
            notes,
            final_date,
            *rest
        ) = plan

        # determine interval (months)
        desc_lower = description.lower()
        if "cat" in desc_lower:
            interval = 2
        elif "phone" in desc_lower:
            interval = 12
        else:
            interval = 1

        try:
            amount = float(amount)
        except (ValueError, TypeError):
            amount = 0.0

        monthly = amount / interval
        per_check = monthly / 2
        total_monthly += monthly
        total_per_check += per_check

        note_text = notes if notes else "-"
        due = short_due(due_date)

        print(
            f"{description:<16}${monthly:>8.2f}{per_check:>13.2f}{due:>12}{note_text:>15}"
        )

    print("-" * len(header))
    print(f"{'Totals:':<16}${total_monthly:>8.2f}{total_per_check:>13.2f}")
