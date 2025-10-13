from data.database import init_db
from util.logic import auto_update_recurring_plans
from interface.summary import display_summary
from interface.menu import main_menu


def main():
    init_db()
    auto_update_recurring_plans()
    display_summary()
    main_menu()


if __name__ == "__main__":
    main()
