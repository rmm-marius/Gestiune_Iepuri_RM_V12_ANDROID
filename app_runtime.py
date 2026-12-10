import sys
from PySide6.QtWidgets import QApplication
from backend.database.database import init_database
from ui_mobile.design_system import APP_STYLE
from ui_mobile import main_window
from ui_mobile.pedigree_editor import install_into as install_pedigree_editor
from ui_mobile.pedigree_view import install_into as install_pedigree_view
from ui_mobile.app_customization import install_into as install_customization
from ui_mobile.health_history_admin import install_into as install_health_history
from ui_mobile.finance_admin import install_into as install_finance_admin
from ui_mobile.reproduction_admin import install_into as install_reproduction_admin
from ui_mobile.genetics_pedigree_pages import install_into as install_genetics_pedigree_pages

from ui_mobile.improvements_v149 import install_into as install_improvements
APP_VERSION = '14.9'

def run_app():
    init_database()
    existing_app = QApplication.instance()
    if existing_app is None:
        app = QApplication(sys.argv)
        owns_app = True
    else:
        app = existing_app
        owns_app = False
    app.setApplicationName('Gestiune Iepuri RM')
    app.setOrganizationName('RabbitSoft')
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(APP_STYLE)
    install_pedigree_editor(main_window)
    install_pedigree_view(main_window)
    install_customization(main_window, APP_STYLE)
    install_health_history(main_window)
    install_finance_admin(main_window)
    install_reproduction_admin(main_window)
    install_genetics_pedigree_pages(main_window)
    install_improvements(main_window)
    window = main_window.MobileMainWindow()
    window.resize(430, 820)
    window.show()
    if owns_app:
        return app.exec()
    return 0
