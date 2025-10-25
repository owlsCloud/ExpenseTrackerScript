# ui_app.py
from textual.app import App, ComposeResult
from textual.widgets import Header, Footer, DataTable, Button, Static, Input, Label
from textual.containers import Container, Horizontal, Vertical
from textual.reactive import reactive

from data.database import fetch_all_plans, add_plan, update_plan
from util.logic import short_due
from util.helpers import parse_date_flexible, format_date

# NOTE:
# This UI uses your existing data/database/api functions.
# It expects fetch_all_plans() -> list of tuples with columns:
# (id, description, amount, due_date, type, total, status, notes, final_date, ...)


class PlanForm(Container):
    """A small modal-like form container for add/edit operations."""

    def __init__(self, mode="add", **kwargs):
        super().__init__(**kwargs)
        self.mode = mode  # "add" or "edit"
        # expose the plan id to be set by parent for edit mode
        self.plan_id = None

    def compose(self) -> ComposeResult:
        yield Static("Plan Details", classes="form-title")

        # fields: description, amount, due_date, type, total, notes, final_date, months(optional)
        yield Label("Description")
        yield Input(placeholder="e.g. Car", id="f_description")
        yield Label("Amount (monthly or total for allocated)")
        yield Input(placeholder="e.g. 460.96", id="f_amount")
        yield Label("Due Date (m/d/yyyy or day-of-month)")
        yield Input(placeholder="e.g. 16 or 11/01/2025", id="f_due")
        yield Label("Type (recurring / financed / allocated)")
        yield Input(placeholder="recurring", id="f_type")
        yield Label("Total (only for financed/allocated, optional)")
        yield Input(placeholder="e.g. 2500", id="f_total")
        yield Label("Notes (optional)")
        yield Input(placeholder="any notes", id="f_notes")
        yield Label("Final date (financed only, optional)")
        yield Input(placeholder="m/d/yyyy", id="f_final")
        yield Label("Months (for allocated - optional; e.g. 2 or 12)")
        yield Input(placeholder="e.g. 2", id="f_months")

        # action buttons
        with Horizontal():
            yield Button("Save", id="save", variant="success")
            yield Button("Cancel", id="cancel", variant="error")
        # feedback area
        yield Static("", id="f_feedback")


class ExpenseApp(App):
    CSS_PATH = None
    BINDINGS = [
        ("a", "add_plan", "Add Plan"),
        ("e", "edit_plan", "Edit Plan"),
        ("r", "refresh", "Refresh"),
        ("q", "quit", "Quit"),
        ("escape", "close_modal", "Close modal"),
    ]

    show_form = reactive(False)

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Container(
            Static("Expense Tracker (press a=add, e=edit, r=refresh, q=quit)", id="title"),
            DataTable(id="plans_table"),
            id="main_container",
        )
        # hidden form container (modal)
        self.form = PlanForm()
        self.form.visible = False
        yield self.form
        yield Footer()

    def on_mount(self) -> None:
        self.table = self.query_one("#plans_table", DataTable)
        # columns
        self.table.clear()
        self.table.add_columns("Description", "Monthly", "Per Check", "Due Date", "Notes")
        self.load_plans()
        # keep list of plan tuples to map selection index -> plan
        self.plan_rows = []

    def load_plans(self) -> None:
        """Fetch plans and populate table. Maintains plan_rows."""
        self.plan_rows = []
        self.table.clear()
        plans = fetch_all_plans() or []
        # try sort by parsed date
        try:
            plans.sort(key=lambda p: parse_date_flexible(p[3]))
        except Exception:
            plans.sort(key=lambda p: p[3] or "")

        for plan in plans:
            # unpack safely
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
                *rest,
            ) = plan

            # ensure numeric
            try:
                amount_v = float(amount) if amount is not None else 0.0
            except Exception:
                amount_v = 0.0

            # determine monthly / per-check
            # note: if allocated and months provided in rest or total available, we could divide,
            # but here we display amount as the 'monthly' for recurring/financed; allocated should
            # store the monthly amount in amount column for the UI seed.
            # If you store total/interval differently, adapt here.
            # We'll treat 'amount' as monthly unless type == 'allocated' and total is present and months provided.
            monthly = amount_v
            if (plan_type or "").lower() == "allocated":
                months = None
                # rest may include interval months if seeded there
                if rest and isinstance(rest[0], (int, float)):
                    months = int(rest[0])
                # else try to infer months from notes
                if months is None and notes:
                    nl = (notes or "").lower()
                    if "every 2" in nl or "2 months" in nl:
                        months = 2
                    elif "12" in nl or "year" in nl:
                        months = 12
                if months and total:
                    try:
                        total_v = float(total)
                        monthly = total_v / months
                    except Exception:
                        monthly = amount_v
            per_check = monthly / 2.0

            due_short = short_due(due_date)
            note_text = notes or "-"

            # append and add row
            self.plan_rows.append(plan)
            self.table.add_row(
                description,
                f"${monthly:.2f}",
                f"${per_check:.2f}",
                due_short,
                note_text,
            )

        # place cursor on first row if present
        if self.table.row_count > 0:
            self.table.cursor_coordinate = (0, 0)

    # Actions / Bindings
    def action_add_plan(self) -> None:
        """Open add modal"""
        self.open_form(mode="add")

    def action_edit_plan(self) -> None:
        """Open edit modal for selected row"""
        if not self.plan_rows:
            return
        idx = self.table.cursor_row if hasattr(self.table, "cursor_row") else 0
        if idx is None or idx < 0 or idx >= len(self.plan_rows):
            return
        plan = self.plan_rows[idx]
        self.open_form(mode="edit", plan=plan)

    def action_refresh(self) -> None:
        self.load_plans()

    def action_close_modal(self) -> None:
        self.close_form()

    # form management
    def open_form(self, mode="add", plan=None) -> None:
        self.form.mode = mode
        self.form.plan_id = None
        # clear inputs
        for wid in ("f_description", "f_amount", "f_due", "f_type", "f_total", "f_notes", "f_final", "f_months"):
            inp = self.query_one(f"#{wid}", Input)
            inp.value = ""
        feedback = self.query_one("#f_feedback", Static)
        feedback.update("")

        if mode == "edit" and plan:
            # populate
            plan_id, description, amount, due_date, plan_type, total, status, notes, final_date, *rest = plan
            self.form.plan_id = plan_id
            self.query_one("#f_description", Input).value = str(description or "")
            self.query_one("#f_amount", Input).value = str(amount or "")
            self.query_one("#f_due", Input).value = str(due_date or "")
            self.query_one("#f_type", Input).value = str(plan_type or "")
            self.query_one("#f_total", Input).value = str(total or "")
            self.query_one("#f_notes", Input).value = str(notes or "")
            self.query_one("#f_final", Input).value = str(final_date or "")
            # months if present in rest
            if rest and isinstance(rest[0], (int, float)):
                self.query_one("#f_months", Input).value = str(int(rest[0]))

        # show form
        self.form.visible = True
        self.form.refresh(layout=True)
        self.set_focus(self.query_one("#f_description", Input))

    def close_form(self) -> None:
        self.form.visible = False
        self.refresh()
        self.set_focus(self.table)

    # button handlers
    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "save":
            self.save_form()
        elif btn_id == "cancel":
            self.close_form()

    def save_form(self) -> None:
        """Validate form and call add_plan or update_plan"""
        desc = self.query_one("#f_description", Input).value.strip()
        amt_s = self.query_one("#f_amount", Input).value.strip()
        due_in = self.query_one("#f_due", Input).value.strip()
        typ = self.query_one("#f_type", Input).value.strip() or "recurring"
        total_s = self.query_one("#f_total", Input).value.strip()
        notes = self.query_one("#f_notes", Input).value.strip() or None
        final_in = self.query_one("#f_final", Input).value.strip()
        months_s = self.query_one("#f_months", Input).value.strip()

        fb = self.query_one("#f_feedback", Static)

        if not desc:
            fb.update("Description required.")
            return

        # parse amount
        try:
            amt = float(amt_s) if amt_s else 0.0
        except Exception:
            fb.update("Invalid amount.")
            return

        # optional total
        total_v = None
        if total_s:
            try:
                total_v = float(total_s)
            except Exception:
                fb.update("Invalid total.")
                return

        # optional final date - store as yyyy-mm-dd normalized if possible
        final_fmt = None
        if final_in:
            try:
                final_fmt = format_date(parse_date_flexible(final_in))
            except Exception:
                fb.update("Invalid final date format.")
                return

        # due date: accept day-of-month or full date
        due_fmt = None
        if due_in:
            # if integer day-of-month
            if due_in.isdigit():
                day = int(due_in)
                # compute next occurrence month-year
                try:
                    parsed = parse_date_flexible(due_in)  # will error for plain day normally
                    due_fmt = format_date(parsed)
                except Exception:
                    # try to make a date using current month/year
                    try:
                        d = parse_date_flexible(f"{day}/{1}/{2000}")  # use fallback to check parsing
                        # fallback: set as MM/DD/YYYY using current year and month
                        import datetime as _dt
                        today = _dt.date.today()
                        # cap day
                        from util.helpers import add_months as _add_months  # not used; simple route:
                        try:
                            cand = _dt.date(today.year, today.month, day)
                        except Exception:
                            # cap to month end
                            import calendar
                            last = calendar.monthrange(today.year, today.month)[1]
                            cand = _dt.date(today.year, today.month, min(day, last))
                        due_fmt = format_date(cand)
                    except Exception:
                        # fallback to raw string
                        due_fmt = due_in
            else:
                try:
                    due_fmt = format_date(parse_date_flexible(due_in))
                except Exception:
                    fb.update("Invalid due date.")
                    return
        else:
            due_fmt = None

        # months integer if provided
        months_v = None
        if months_s:
            try:
                months_v = int(months_s)
            except Exception:
                fb.update("Invalid months value.")
                return

        # perform add or update
        try:
            if self.form.mode == "add":
                # add_plan(description, amount, due_date, plan_type, total=None, notes=None, final_date=None)
                add_plan(desc, amt, due_fmt, typ, total_v, notes, final_fmt)
                fb.update("Plan added.")
            else:
                pid = self.form.plan_id
                # update_plan(plan_id, **kwargs)
                updates = {
                    "description": desc,
                    "amount": amt,
                    "due_date": due_fmt,
                    "type": typ,
                    "total": total_v,
                    "notes": notes,
                    "final_date": final_fmt,
                }
                # remove None values to avoid overwriting with nulls unless intended
                updates = {k: v for k, v in updates.items() if v is not None}
                update_plan(pid, **updates)
                fb.update("Plan updated.")
        except Exception as e:
            fb.update(f"DB error: {e}")
            return

        # refresh table then close
        self.load_plans()
        self.close_form()

    # ensure keypresses inside table are handled
    def on_key(self, event):
        # let bindings handle keys
        pass


if __name__ == "__main__":
    ExpenseApp().run()
