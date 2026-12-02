import sys
from PySide6.QtWidgets import QApplication
from backend.database.database import init_database
from ui_mobile.design_system import APP_STYLE
from ui_mobile.main_window import MobileMainWindow
def run_app():
    init_database();app=QApplication(sys.argv);app.setApplicationName('Gestiune Iepuri RM');app.setOrganizationName('RabbitSoft');app.setApplicationVersion('12.0');app.setStyleSheet(APP_STYLE);w=MobileMainWindow();w.resize(430,820);w.show();raise SystemExit(app.exec())
run_app()
