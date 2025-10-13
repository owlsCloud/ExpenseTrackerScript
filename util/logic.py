from datetime import datetime
from util.helpers import (
    parse_date_flexible,
    add_months,
    format_date,
    is_past,
    months_between,
)
from data.database import fetch_all_plans, update_plan


def auto_update_recurring_plans():
    """auto-advance recurring and allocated plans to next due date if past"""
    plans = fetch_all_plans()
    today = datetime.today().date()

    for plan in plans:
        (
            plan_id,
            description,
            amount,
            due_date,
            plan_type,
            total,
            status,
            notes,
            final_date,
            *_
        ) = plan

        if status in ("cancelled", "finished"):
            continue

        try:
            due = parse_date_flexible(due_date).date()
        except Exception:
            continue

        # monthly recurring expenses
        if plan_type == "recurring" and due < today:
            new_due = add_months(parse_date_flexible(due_date), 1)
            update_plan(plan_id, due_date=format_date(new_due))

        # allocated expenses (every X months)
        elif plan_type == "allocated" and due < today:
            new_due = add_months(parse_date_flexible(due_date), 1)
            update_plan(plan_id, due_date=format_date(new_due))

        # financed plans should only advance if active and not past final date
        elif plan_type == "financed" and status == "active":
            if final_date:
                final = parse_date_flexible(final_date).date()
                if today > final:
                    # mark finished if past last payment
                    update_plan(plan_id, status="finished")
                elif due < today:
                    # roll to next month if still ongoing
                    new_due = add_months(parse_date_flexible(due_date), 1)
                    update_plan(plan_id, due_date=format_date(new_due))
            else:
                if due < today:
                    new_due = add_months(parse_date_flexible(due_date), 1)
                    update_plan(plan_id, due_date=format_date(new_due))


def payments_remaining(plan):
    """return the number of payments left for financed plan"""
    _, _, _, due_date, _, _, status, _, final_date = plan

    if not final_date or status in ("cancelled", "finished"):
        return 0

    months_left = months_between(format_date(datetime.today()), final_date)
    return max(0, months_left)


def plan_is_terminal(plan):
    """check if a plan is finished or cancelled"""
    return plan[6] in ("cancelled", "finished")

from datetime import datetime

def calculate_remaining_payments(due_date_str, final_date_str):
    """calculate remaining monthly payments based on due date and final date"""
    if not due_date_str or not final_date_str:
        return None
    try:
        due_date = datetime.strptime(due_date_str, "%Y-%m-%d")
        final_date = datetime.strptime(final_date_str, "%Y-%m-%d")

        # count how many months are left
        months = (final_date.year - due_date.year) * 12 + (final_date.month - due_date.month)
        # if already past due date, don't show negative
        return max(0, months)
    except ValueError:
        return None

def short_due(date_str):
    """return short formatted due date like 'Oct 23'"""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%b %d")
    except Exception:
        return date_str  # fallback if format unexpected
