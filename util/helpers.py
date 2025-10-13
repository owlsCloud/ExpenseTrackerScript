from datetime import datetime, timedelta
import calendar


def parse_date_flexible(date_str):
    """parse a date in mm/dd/yyyy or yyyy-mm-dd format"""
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    raise ValueError(f"invalid date format: {date_str}")


def format_date(date_obj):
    """return date as mm/dd/yyyy string"""
    return date_obj.strftime("%m/%d/%Y")


def add_months(date_obj, months):
    """add x months to a date object"""
    month = date_obj.month - 1 + months
    year = date_obj.year + month // 12
    month = month % 12 + 1
    day = min(date_obj.day, calendar.monthrange(year, month)[1])
    return datetime(year, month, day)


def short_due(due_date):
    """return abbreviated month and day (e.g. 'Oct 16') consistently"""
    if not due_date:
        return "N/A"

    # normalize possible input formats
    if isinstance(due_date, datetime):
        return due_date.strftime("%b %d")

    if isinstance(due_date, (int, float)):
        # unlikely, but handle timestamp or numeric
        try:
            return datetime.fromtimestamp(due_date).strftime("%b %d")
        except Exception:
            return str(due_date)

    # handle string inputs
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d", "%b %d", "%B %d", "%m-%d-%Y"):
        try:
            parsed = datetime.strptime(due_date, fmt)
            return parsed.strftime("%b %d")
        except ValueError:
            continue

    # fallback: return as-is if parsing fails
    return str(due_date)


def months_between(start_str, end_str):
    """calculate months between two dates"""
    start = parse_date_flexible(start_str)
    end = parse_date_flexible(end_str)
    return (end.year - start.year) * 12 + end.month - start.month


def today_str():
    """return today's date as mm/dd/yyyy"""
    return datetime.today().strftime("%m/%d/%Y")


def is_past(date_str):
    """check if date is before today"""
    try:
        date = parse_date_flexible(date_str)
        return date.date() < datetime.today().date()
    except Exception:
        return False
