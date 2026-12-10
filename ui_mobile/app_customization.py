"""V14.9 Etapa 12: setari grupate, cu efecte reale si fara modificarea barei de navigare."""
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout, QFormLayout,
    QComboBox, QPushButton, QScrollArea, QFrame, QStackedWidget,
)

# Doar optiunile integrate efectiv in aplicatie sunt expuse.
GROUPS = [
    ('Aspect', [
        ('theme', 'Temă', [('Deschisă', 'light'), ('Întunecată', 'dark')], 'light'),
        ('accent', 'Culoare principală', [('Verde', 'green'), ('Albastru', 'blue'), ('Mov', 'purple')], 'green'),
        ('text', 'Dimensiune text', [('Normal', 'normal'), ('Mare', 'large'), ('Foarte mare', 'xl')], 'normal'),
        ('buttons', 'Dimensiune butoane', [('Normală', 'normal'), ('Mare', 'large')], 'large'),
        ('scroll', 'Bară de derulare', [('Normală', 'normal'), ('Mare', 'large'), ('Extra mare', 'xl')], 'large'),
        ('contrast', 'Contrast', [('Normal', 'normal'), ('Ridicat', 'high')], 'normal'),
        ('spacing', 'Spațiere setări', [('Compactă', 'compact'), ('Normală', 'normal'), ('Confortabilă', 'comfortable')], 'normal'),
    ]),
    ('Navigare', [
        ('start_page', 'Pagina de pornire', [('Acasă', 'home'), ('Efectiv', 'herd'), ('Reproducție', 'reproduction')], 'home'),
        ('remember_page', 'Reține ultima pagină', [('Nu', 'no'), ('Da', 'yes')], 'no'),
    ]),
    ('Efectiv', [
        ('herd_view', 'Afișare implicită', [('Carduri', 'CARDS'), ('Tabel', 'TABLE')], 'CARDS'),
        ('herd_col_name', 'Coloană Nume', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_sex', 'Coloană Sex', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_status', 'Coloană Status', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_birth', 'Coloană Naștere', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_age', 'Coloană Vârstă', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_tattoo', 'Coloană Tatuaj', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_breed', 'Coloană Rasă', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_line', 'Coloană Linie', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_color', 'Coloană Culoare', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_cage', 'Coloană Cușcă', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_weight', 'Coloană Greutate', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_father', 'Coloană Tată', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_mother', 'Coloană Mamă', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('herd_col_litter', 'Coloană Cuib origine', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
    ]),
    ('Cuiburi', [
        ('litter_sort', 'Ordine cuiburi', [('Cele mai recente', 'newest'), ('Cele mai vechi', 'oldest')], 'newest'),
        ('litter_show_closed', 'Cuiburi închise', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
    ]),
    ('Genetică', [
        ('genetics_height', 'Spațiu recomandări', [('Normal', 'normal'), ('Extins', 'large')], 'normal'),
        ('genetics_limit', 'Număr recomandări', [(str(n), str(n)) for n in (3, 5, 10)], '10'),
    ]),
    ('Alerte și Dashboard', [
        ('show_birth_alerts', 'Afișează alerte fătări', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
        ('birth_alert_days', 'Interval alerte fătări', [(str(n) + ' zile', str(n)) for n in (3, 4, 5, 7, 10, 14)], '7'),
        ('show_health_alerts', 'Afișează scadențe medicale', [('Da', 'yes'), ('Nu', 'no')], 'yes'),
    ]),
]
KEYS = {key: (label, options, default) for _, rows in GROUPS for key, label, options, default in rows}


def _prefs():
    return QSettings('RabbitSoft', 'Gestiune Iepuri RM')


def get_value(key):
    return str(_prefs().value('ui/' + key, KEYS[key][2]))


def apply_preferences(app, base_style):
    if app is None:
        return
    theme, accent = get_value('theme'), get_value('accent')
    text, buttons, scroll = get_value('text'), get_value('buttons'), get_value('scroll')
    contrast = get_value('contrast')
    colors = {'green': '#166B50', 'blue': '#215FAD', 'purple': '#7043A4'}
    primary = colors.get(accent, colors['green'])
    dark = theme == 'dark'
    background = '#20272B' if dark else '#FFFFFF'
    foreground = '#FFFFFF' if dark else '#101A16'
    field = '#303A40' if dark else '#F6F9F7'
    border = ('#C8E2D4' if dark else '#415B4E') if contrast == 'high' else ('#63716D' if dark else '#A5B8AE')
    bar_width = {'normal': 12, 'large': 22, 'xl': 28}.get(scroll, 22)
    font_size = {'normal': 14, 'large': 16, 'xl': 18}.get(text, 14)
    button_height = 54 if buttons == 'large' else 42
    font = QFont(app.font())
    font.setPointSize(font_size)
    app.setFont(font)
    extra = f'''
    QScrollBar:vertical {{background: {field}; width: {bar_width}px; margin: 5px 3px 5px 3px; border-radius: 8px;}}
    QScrollBar::handle:vertical {{background: {primary}; min-height: 68px; border-radius: 8px;}}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height: 0px; background: transparent;}}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{background: transparent;}}
    QScrollBar:horizontal {{height: {bar_width}px; background: {field};}}
    QScrollBar::handle:horizontal {{background: {primary}; border-radius: 7px;}}
    QPushButton {{min-height: {button_height}px;}}
    QComboBox {{min-height: 38px;}}
    '''
    if dark:
        extra += f'''
        QWidget {{background-color: {background}; color: {foreground};}}
        QFrame#card {{background-color: {field}; border: 1px solid {border}; border-radius: 10px;}}
        QLineEdit, QComboBox, QTextEdit, QPlainTextEdit, QDateEdit, QSpinBox,
        QDoubleSpinBox, QTreeWidget, QScrollArea {{background-color: {field}; color: {foreground}; border: 1px solid {border};}}
        QPushButton {{background-color: {field}; color: {foreground}; border: 1px solid {border}; border-radius: 9px;}}
        '''
    elif contrast == 'high':
        extra += f'QFrame#card {{border: 1px solid {border};}}'
    # Nu se modifica layout-ul sau geometria navigarii.
    app.setStyleSheet(base_style + '\n' + extra)


class SettingsPage(QWidget):
    def __init__(self, base_style):
        super().__init__()
        self.base_style = base_style
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 8)
        heading = QLabel('⚙️ Setări aplicație')
        heading.setStyleSheet('font-size: 21px; font-weight: 700;')
        root.addWidget(heading)
        note = QLabel('Preferințele se salvează automat. Nu modifică datele iepurilor sau pedigree-ul.')
        note.setWordWrap(True)
        root.addWidget(note)
        self.category = QComboBox()
        self.category.addItems([name for name, _ in GROUPS])
        root.addWidget(self.category)
        self.stack = QStackedWidget()
        self.combos = {}
        self.forms = []
        for group_name, rows in GROUPS:
            area = QScrollArea()
            area.setWidgetResizable(True)
            body = QWidget()
            form = QFormLayout(body)
            form.setSpacing(12)
            self.forms.append(form)
            for key, label, options, _ in rows:
                combo = QComboBox()
                for text, value in options:
                    combo.addItem(text, value)
                index = combo.findData(get_value(key))
                if index >= 0:
                    combo.setCurrentIndex(index)
                combo.currentIndexChanged.connect(lambda _i, k=key, c=combo: self.changed(k, c))
                form.addRow(label, combo)
                self.combos[key] = combo
            area.setWidget(body)
            self.stack.addWidget(area)
        self.category.currentIndexChanged.connect(self.stack.setCurrentIndex)
        root.addWidget(self.stack, 1)
        self.status = QLabel('Alege o categorie pentru personalizare.')
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        reset = QPushButton('Restabilește aspectul implicit')
        reset.clicked.connect(self.reset)
        root.addWidget(reset)
        self._spacing()

    def _spacing(self):
        spacing = {'compact': 6, 'normal': 12, 'comfortable': 20}.get(get_value('spacing'), 12)
        for form in self.forms:
            form.setSpacing(spacing)

    def changed(self, key, combo):
        prefs = _prefs()
        prefs.setValue('ui/' + key, combo.currentData())
        prefs.sync()
        self._spacing()
        if key in ('theme', 'accent', 'text', 'buttons', 'scroll', 'contrast'):
            apply_preferences(QApplication.instance(), self.base_style)
        self.status.setText('Setare salvată. Preferințele de pornire se aplică la următoarea deschidere.')

    def reset(self):
        prefs = _prefs()
        for key, (_, _, default) in KEYS.items():
            prefs.setValue('ui/' + key, default)
            combo = self.combos[key]
            combo.blockSignals(True)
            combo.setCurrentIndex(combo.findData(default))
            combo.blockSignals(False)
        prefs.sync()
        self._spacing()
        apply_preferences(QApplication.instance(), self.base_style)
        self.status.setText('Preferințele implicite au fost restabilite.')


def install_into(module, base_style):
    """Integrare izolata; nu modifica layout-ul barei de navigare."""
    original_data_refresh = module.DataToolsPage.refresh
    original_more_refresh = module.MorePage.refresh
    original_main_init = module.MobileMainWindow.__init__
    original_navigate = module.MobileMainWindow.navigate
    original_herd_init = module.HerdPage.__init__
    original_litters_init = module.LittersPage.__init__
    original_home_refresh = module.HomePage.refresh
    original_genetics_init = module.GeneticsPage.__init__
    hidden_actions = {'Exportă baza SQLite', 'Importă efectiv + pedigree Excel', 'Generează raport PDF'}

    def data_refresh(self):
        original_data_refresh(self)
        for child in self.content.findChildren(QPushButton):
            if child.text() in hidden_actions:
                child.hide()
        for child in self.content.findChildren(QLabel):
            if 'Excel și PDF sunt încărcate' in child.text():
                child.hide()

    def more_refresh(self):
        original_more_refresh(self)
        settings_button = QPushButton('⚙️ Setări aplicație')
        settings_button.clicked.connect(lambda: self.navigate_callback('settings'))
        self.content_layout.insertWidget(0, settings_button)

    def herd_init(self, db, refresh_all_callback):
        original_herd_init(self, db, refresh_all_callback)
        mode = get_value('herd_view')
        index = self.view_mode.findData(mode)
        if index >= 0:
            self.view_mode.setCurrentIndex(index)

    def litters_init(self, db):
        original_litters_init(self, db)
        original_all_records = self.manager.all_records
        def sorted_records(*args, **kwargs):
            rows = original_all_records(*args, **kwargs)
            reverse = get_value('litter_sort') == 'newest'
            return sorted(rows, key=lambda row: str(row.birth_date or ''), reverse=reverse)
        self.manager.all_records = sorted_records
        self.refresh()

    def home_refresh(self):
        original_home_refresh(self)
        for child in self.content.findChildren(QPushButton):
            label = child.text()
            if 'Fătări în următoarele 7 zile' in label or 'Fătări întârziate' in label:
                child.setVisible(get_value('show_birth_alerts') == 'yes')
            if 'Scadențe medicale' in label:
                child.setVisible(get_value('show_health_alerts') == 'yes')

    def genetics_init(self, db):
        original_genetics_init(self, db)
        # Extinde zona de recomandări fără să modifice algoritmul genetic.
        if get_value('genetics_height') == 'large':
            for area in self.findChildren(QScrollArea):
                if area.minimumHeight() >= 200:
                    area.setMinimumHeight(max(area.minimumHeight(), 380))

    def navigate(self, key, action=None):
        result = original_navigate(self, key, action)
        if key in getattr(self, 'pages', {}) and key != 'settings':
            prefs = _prefs()
            prefs.setValue('ui/last_page', key)
            prefs.sync()
        return result

    def main_init(self):
        # Capture the previous page before the base constructor navigates to Home.
        start = get_value('start_page')
        if get_value('remember_page') == 'yes':
            start = str(_prefs().value('ui/last_page', start))
        original_main_init(self)
        self.add_page('settings', SettingsPage(base_style))
        apply_preferences(QApplication.instance(), base_style)
        if start not in self.pages or start == 'settings':
            start = 'home'
        if start != 'home':
            QTimer.singleShot(0, lambda: self.navigate(start))

    module.DataToolsPage.refresh = data_refresh
    module.MorePage.refresh = more_refresh
    module.HerdPage.__init__ = herd_init
    module.LittersPage.__init__ = litters_init
    module.HomePage.refresh = home_refresh
    module.GeneticsPage.__init__ = genetics_init
    module.MobileMainWindow.__init__ = main_init
    module.MobileMainWindow.navigate = navigate
