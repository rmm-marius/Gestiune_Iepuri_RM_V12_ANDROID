"""V14.9 Etapa 18 - separare UI Genetica/Pedigree, fara schimbari in algoritmi sau SQLite."""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QComboBox, QPushButton, QScrollArea, QMessageBox,
)
from backend.database.models import Rabbit
from backend.genetics.pedigree_engine import PedigreeEngine


def install_into(module):
    """Install before MobileMainWindow construction, after pedigree_view.install_into."""
    if getattr(module, '_genetics_pedigree_split_installed', False):
        return
    module._genetics_pedigree_split_installed = True
    original_genetics_init = module.GeneticsPage.__init__
    original_genetics_refresh = module.GeneticsPage.refresh
    original_main_init = module.MobileMainWindow.__init__

    class PedigreePage(module.BaseScrollPage):
        def __init__(self, db, navigate_callback):
            super().__init__('Vezi Pedigree')
            self.db = db
            self.navigate_callback = navigate_callback
            back = module.button('← Înapoi la Genetică')
            back.clicked.connect(lambda: self.navigate_callback('genetics'))
            self.root.insertWidget(1, back)
            form = QFormLayout()
            self.pedigree_rabbit_combo = QComboBox()
            form.addRow('Iepure', self.pedigree_rabbit_combo)
            self.root.insertLayout(2, form)
            show = module.button('🌳 Vezi arborele genealogic', True)
            show.clicked.connect(self.show_pedigree)
            self.root.insertWidget(3, show)
            wright = module.button('Coeficient Wright individual')
            wright.clicked.connect(self.analyze_individual_wright)
            self.root.insertWidget(4, wright)
            self.wright_result = module.muted('Selectează un iepure pentru analiza individuală.')
            self.wright_result.setWordWrap(True)
            self.root.insertWidget(5, self.wright_result)
            self.refresh()

        def refresh(self):
            previous = self.pedigree_rabbit_combo.currentData()
            self.pedigree_rabbit_combo.blockSignals(True)
            self.pedigree_rabbit_combo.clear()
            self.pedigree_rabbit_combo.addItem('Selectează iepurele din efectiv', None)
            rabbits = (self.db.query(Rabbit)
                       .filter(Rabbit.status.in_(['ACTIVE', 'BREEDING', 'YOUNG',
                                                  'ARCHIVED', 'SOLD', 'DEAD', 'CULLED']))
                       .order_by(Rabbit.name).all())
            for rabbit in rabbits:
                self.pedigree_rabbit_combo.addItem(
                    f'{rabbit.name} · {module.status_text(rabbit.status)}', rabbit.id)
            if previous is not None:
                module.set_combo_by_data(self.pedigree_rabbit_combo, previous)
            self.pedigree_rabbit_combo.blockSignals(False)

        def selected_rabbit(self):
            rabbit_id = self.pedigree_rabbit_combo.currentData()
            if rabbit_id is None:
                QMessageBox.information(self, 'Pedigree', 'Selectează mai întâi un iepure.')
                return None
            rabbit = self.db.get(Rabbit, rabbit_id)
            if rabbit is None:
                QMessageBox.warning(self, 'Pedigree', 'Iepurele nu mai există.')
            return rabbit

        def show_pedigree(self):
            rabbit = self.selected_rabbit()
            if rabbit is None:
                return
            dialog = module.PedigreeDialog(self.db, rabbit, self)
            dialog.exec()

        def analyze_individual_wright(self):
            rabbit = self.selected_rabbit()
            if rabbit is None:
                return
            try:
                coefficient = PedigreeEngine(self.db, Rabbit).calculate_wright(rabbit)
                self.wright_result.setText(
                    f'{rabbit.name}: coeficient Wright = {coefficient:.2f}%\n'
                    'Calcul bazat pe genealogia înregistrată; strămoșii necunoscuți '
                    'pot limita interpretarea.')
            except Exception as error:
                module.message_error(self, 'Coeficient Wright', error)

    module.PedigreePage = PedigreePage

    def genetics_init(self, db):
        original_genetics_init(self, db)
        # The original genetic page contains the pedigree controls at its end.
        # Move these existing widgets out of the page instead of recreating
        # or altering the breeding engine and recommendations.
        root = self.layout()
        title_widget = root.itemAt(0).widget()
        heading_row = QHBoxLayout()
        root.removeWidget(title_widget)
        heading_row.addWidget(title_widget, 1)
        open_button = QPushButton('🌳 Vezi Pedigree')
        open_button.setMinimumWidth(0)
        open_button.clicked.connect(self.open_pedigree_page)
        heading_row.addWidget(open_button)
        root.insertLayout(0, heading_row)
        # Never remove layout items while iterating: PySide may delete their wrappers.
        for index in range(root.count()):
            item = root.itemAt(index)
            if item is None:
                continue
            widget = item.widget()
            if isinstance(widget, (QLabel, QPushButton)):
                if widget.text() in ('Arbore genealogic', 'Vezi pedigree',
                                     'Coeficient Wright individual'):
                    widget.hide()
            sublayout = item.layout()
            if isinstance(sublayout, QFormLayout):
                widgets = []
                for j in range(sublayout.count()):
                    child = sublayout.itemAt(j)
                    if child is not None and child.widget() is not None:
                        widgets.append(child.widget())
                if self.pedigree_rabbit_combo in widgets:
                    for child_widget in widgets:
                        child_widget.hide()
        self.wright_result.hide()
        self.area.setMinimumHeight(300)

    def open_pedigree_page(self):
        window = self.window()
        if hasattr(window, 'navigate') and 'pedigree' in window.pages:
            window.navigate('pedigree')
        else:
            QMessageBox.warning(self, 'Pedigree', 'Pagina Pedigree nu este disponibilă.')

    def main_init(self):
        original_main_init(self)
        self.add_page('pedigree', PedigreePage(self.db, self.navigate))

    module.GeneticsPage.__init__ = genetics_init
    module.GeneticsPage.open_pedigree_page = open_pedigree_page
    module.MobileMainWindow.__init__ = main_init
