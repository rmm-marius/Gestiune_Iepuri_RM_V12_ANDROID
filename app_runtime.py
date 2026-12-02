import sys

from PySide6.QtWidgets import QApplication

from backend.database.database import init_database
from ui_mobile.design_system import APP_STYLE
from ui_mobile.main_window import MobileMainWindow


APP_VERSION = "14.0"


def run_app():
    init_database()

    existing_app = QApplication.instance()

    if existing_app is None:
        app = QApplication(sys.argv)
        owns_app = True
    else:
        app = existing_app
        owns_app = False

    app.setApplicationName(
        "Gestiune Iepuri RM"
    )

    app.setOrganizationName(
        "RabbitSoft"
    )

    app.setApplicationVersion(
        APP_VERSION
    )

    app.setStyleSheet(
        APP_STYLE
    )

    window = MobileMainWindow()
    window.resize(
        430,
        820,
    )
    window.show()

    if owns_app:
        return app.exec()

    return 0
