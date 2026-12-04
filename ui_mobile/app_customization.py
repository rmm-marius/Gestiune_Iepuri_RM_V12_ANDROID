"""V14.8: setari locale, scroll confortabil si ascundere actiuni nefunctionale.
Nu modifica baza de date si nu atinge fluxurile de import/export.
"""
from PySide6.QtCore import Qt, QSettings
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout, QFormLayout, QComboBox,
    QPushButton, QScrollArea, QFrame,
)

KEYS = {
    'theme': ('Temă', [('Deschisă', 'light'), ('Întunecată', 'dark')], 'light'),
    'accent': ('Culoare principală', [('Verde', 'green'), ('Albastru', 'blue'), ('Mov', 'purple')], 'green'),
    'text': ('Dimensiune text', [('Normal', 'normal'), ('Mare', 'large'), ('Foarte mare', 'xl')], 'normal'),
    'buttons': ('Dimensiune butoane', [('Normală', 'normal'), ('Mare', 'large')], 'large'),
    'scroll': ('Bară de derulare', [('Normală', 'normal'), ('Mare', 'large'), ('Extra mare', 'xl')], 'large'),
}


def _prefs():
    return QSettings('RabbitSoft', 'Gestiune Iepuri RM')


def get_value(key):
    return str(_prefs().value('ui/' + key, KEYS[key][2]))


def apply_preferences(app, base_style):
    theme = get_value('theme')
    accent = get_value('accent')
    text = get_value('text')
    buttons = get_value('buttons')
    scroll = get_value('scroll')
    colors = {'green': '#166B50', 'blue': '#215FAD', 'purple': '#7043A4'}
    primary = colors.get(accent, colors['green'])
    dark = theme == 'dark'
    background = '#20272B' if dark else '#FFFFFF'
    foreground = '#F2F5F5' if dark else '#182722'
    field = '#303A40' if dark else '#F6F9F7'
    border = '#63716D' if dark else '#A5B8AE'
    bar_width = {'normal': 12, 'large': 22, 'xl': 28}.get(scroll, 22)
    font_size = {'normal': 14, 'large': 16, 'xl': 18}.get(text, 14)
    button_height = 54 if buttons == 'large' else 42

    font = QFont(app.font())
    font.setPointSize(font_size)
    app.setFont(font)
    extra = f'''
    QScrollBar:vertical {{
        background: {field}; width: {bar_width}px;
        margin: 5px 3px 5px 3px; border-radius: 8px;
    }}
    QScrollBar::handle:vertical {{
        background: {primary}; min-height: 68px;
        border-radius: 8px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px; background: transparent;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{height: {bar_width}px; background: {field};}}
    QScrollBar::handle:horizontal {{background: {primary}; border-radius: 7px;}}
    QPushButton {{min-height: {button_height}px;}}
    QComboBox {{min-height: 38px;}}
    '''
    if dark:
        extra += f'''
        QWidget {{ background-color: {background}; color: {foreground}; }}
        QFrame#card {{ background-color: {field}; border: 1px solid {border}; border-radius: 10px; }}
        QLineEdit, QComboBox, QTextEdit, QPlainTextEdit, QDateEdit, QSpinBox,
        QDoubleSpinBox, QTreeWidget, QScrollArea {{
            background-color: {field}; color: {foreground};
            border: 1px solid {border};
        }}
        QPushButton {{background-color: {field}; color: {foreground}; border: 1px solid {border}; border-radius: 9px;}}
        '''
    # Base style stays first; targeted scrollbar rules override it.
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
        note = QLabel('Preferințele sunt salvate automat pe telefon. Nu modifică iepurii sau pedigree-ul.')
        note.setWordWrap(True)
        root.addWidget(note)
        area = QScrollArea()
        area.setWidgetResizable(True)
        body = QWidget()
        form = QFormLayout(body)
        form.setSpacing(16)
        self.combos = {}
        for key, (label, options, _) in KEYS.items():
            combo = QComboBox()
            for name, value in options:
                combo.addItem(name, value)
            selected = combo.findData(get_value(key))
            if selected >= 0:
                combo.setCurrentIndex(selected)
            combo.currentIndexChanged.connect(lambda _index, k=key, c=combo: self.changed(k, c))
            form.addRow(label, combo)
            self.combos[key] = combo
        area.setWidget(body)
        root.addWidget(area, 1)
        self.status = QLabel('Setările sunt aplicate imediat.')
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        reset = QPushButton('Restabilește aspectul implicit')
        reset.clicked.connect(self.reset)
        root.addWidget(reset)

    def changed(self, key, combo):
        _prefs().setValue('ui/' + key, combo.currentData())
        _prefs().sync()
        app = QApplication.instance()
        if app:
            apply_preferences(app, self.base_style)
        self.status.setText('Setări salvate.')

    def reset(self):
        settings = _prefs()
        for key, (_, _, default) in KEYS.items():
            settings.setValue('ui/' + key, default)
            combo = self.combos[key]
            combo.blockSignals(True)
            combo.setCurrentIndex(combo.findData(default))
            combo.blockSignals(False)
        settings.sync()
        app = QApplication.instance()
        if app:
            apply_preferences(app, self.base_style)
        self.status.setText('Aspectul implicit a fost restabilit.')


def install_into(module, base_style):
    """Patch UI izolat. Păstrează metodele și funcțiile existente."""
    original_data_refresh = module.DataToolsPage.refresh
    original_more_refresh = module.MorePage.refresh
    original_main_init = module.MobileMainWindow.__init__
    original_navigate = module.MobileMainWindow.navigate

    hidden_actions = {
        'Exportă baza SQLite',
        'Importă efectiv + pedigree Excel',
        'Generează raport PDF',
    }

    def data_refresh(self):
        original_data_refresh(self)
        for child in self.content.findChildren(QPushButton):
            if child.text() in hidden_actions:
                child.hide()
        # Elimină eticheta veche care promite funcții indisponibile.
        for child in self.content.findChildren(QLabel):
            if 'Excel și PDF sunt încărcate' in child.text():
                child.hide()

    def more_refresh(self):
        original_more_refresh(self)
        settings_button = QPushButton('⚙️ Setări aplicație')
        settings_button.clicked.connect(lambda: self.navigate_callback('settings'))
        self.content_layout.insertWidget(0, settings_button)

    def main_init(self):
        original_main_init(self)
        self.add_page('settings', SettingsPage(base_style))
        apply_preferences(QApplication.instance(), base_style)

    def navigate(self, key, action=None):
        result = original_navigate(self, key, action)
        return result

    module.DataToolsPage.refresh = data_refresh
    module.MorePage.refresh = more_refresh
    module.MobileMainWindow.__init__ = main_init
    module.MobileMainWindow.navigate = navigate
