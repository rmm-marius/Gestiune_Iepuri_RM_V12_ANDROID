"""V14.7: Arbore genealogic lizibil si selector limitat la efectiv.

Instalare: install_into(main_window) inainte de MobileMainWindow().
Nu modifica structura bazei de date sau algoritmul genetic.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPushButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout,
)
from backend.database.models import Rabbit

# Include efectivul curent si istoricul cerut, dar exclude pedigree-only.
HERD_STATUSES = ('ACTIVE', 'BREEDING', 'YOUNG', 'ARCHIVED', 'DEAD', 'SOLD')


def _name(node, fallback='Necunoscut'):
    return (node.name or fallback) if node is not None else fallback


class VisualPedigreeDialog(QDialog):
    def __init__(self, db, rabbit, parent=None):
        super().__init__(parent)
        self.db = db
        self.rabbit = rabbit
        self.setWindowTitle(f'Pedigree · {rabbit.name}')
        self.resize(430, 720)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        heading = QLabel(f'🌳 Arbore genealogic · {rabbit.name}')
        heading.setWordWrap(True)
        heading.setStyleSheet('font-size:20px;font-weight:700;color:#173F32;')
        layout.addWidget(heading)
        description = QLabel('Deschide ramurile pentru a vedea bunicii și străbunicii. '
                             'M = mascul, F = femelă.')
        description.setWordWrap(True)
        layout.addWidget(description)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(22)
        self.tree.setRootIsDecorated(True)
        self.tree.setAnimated(False)
        self.tree.setUniformRowHeights(False)
        self.tree.setStyleSheet('''
            QTreeWidget { background: #FFFFFF; border: 1px solid #D5E2DB;
                border-radius: 12px; font-size: 16px; }
            QTreeWidget::item { min-height: 51px; padding: 8px 5px; }
            QTreeWidget::item:selected { background: #DDEFE5; color: #183D2D; }
        ''')
        layout.addWidget(self.tree, 1)

        root = QTreeWidgetItem([f'🐰 {rabbit.name}  ·  Iepure selectat'])
        root.setForeground(0, QBrush(QColor('#153F30')))
        root.setBackground(0, QBrush(QColor('#E5F3E9')))
        self.tree.addTopLevelItem(root)
        self._branch(root, rabbit, 'father', 'Tată', 'M', '#E5F0FF', set(), 1)
        self._branch(root, rabbit, 'mother', 'Mamă', 'F', '#F4E9FA', set(), 1)
        root.setExpanded(True)
        for index in range(root.childCount()):
            root.child(index).setExpanded(True)

        controls = QHBoxLayout()
        expand = QPushButton('Extinde tot')
        collapse = QPushButton('Restrânge')
        expand.clicked.connect(self.tree.expandAll)
        collapse.clicked.connect(self._collapse)
        controls.addWidget(expand)
        controls.addWidget(collapse)
        layout.addLayout(controls)

        close_button = QPushButton('Închide')
        close_button.setMinimumHeight(52)
        close_button.setStyleSheet('background:#E1F1E8;border-radius:12px;font-weight:700;')
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)

    def _collapse(self):
        self.tree.collapseAll()
        root = self.tree.topLevelItem(0)
        if root:
            root.setExpanded(True)

    def _branch(self, parent_item, child, relation, label, sex, color, path, depth):
        parent_id = getattr(child, relation + '_id', None) if child is not None else None
        ancestor = self.db.get(Rabbit, parent_id) if parent_id else None
        if ancestor is None and depth == 1 and child is not None:
            external = getattr(child, relation + '_name_external', None)
            display = external or 'Necunoscut'
        else:
            display = _name(ancestor)
        if depth == 1:
            relationship = label
        elif depth == 2:
            relationship = ('Bunic' if sex == 'M' else 'Bunică') + (' patern' if color == '#E5F0FF' else ' matern')
        else:
            relationship = 'Străbunic' if sex == 'M' else 'Străbunică'
        item = QTreeWidgetItem([f'{relationship} ({sex})  ·  {display}'])
        item.setBackground(0, QBrush(QColor(color)))
        item.setForeground(0, QBrush(QColor('#243C33')))
        parent_item.addChild(item)
        if depth >= 3 or ancestor is None:
            return
        if ancestor.id in path:
            QTreeWidgetItem(item, ['⚠ Legătură circulară în date'])
            return
        next_path = set(path)
        next_path.add(ancestor.id)
        self._branch(item, ancestor, 'father', 'Tată', 'M', color, next_path, depth + 1)
        self._branch(item, ancestor, 'mother', 'Mamă', 'F', color, next_path, depth + 1)


def install_into(main_window_module):
    """Înlocuiește doar vizualizarea pedigree și filtrul selectorului genetic."""
    main_window_module.PedigreeDialog = VisualPedigreeDialog

    def fill_pedigree_combo(self, selected_id=None):
        combo = self.pedigree_rabbit_combo
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem('Selectează iepurele din efectiv', None)
            rabbits = (
                self.db.query(Rabbit)
                .filter(Rabbit.status.in_(HERD_STATUSES))
                .order_by(Rabbit.name)
                .all()
            )
            for rabbit in rabbits:
                sex = 'Femelă' if rabbit.sex == 'F' else 'Mascul' if rabbit.sex == 'M' else '?'
                status = main_window_module.status_text(rabbit.status)
                tattoo = f' · {rabbit.tattoo}' if rabbit.tattoo else ''
                combo.addItem(f'{rabbit.name}{tattoo} · {status} · {sex}', rabbit.id)
            if selected_id is not None:
                main_window_module.set_combo_by_data(combo, selected_id)
        finally:
            combo.blockSignals(False)

    main_window_module.GeneticsPage.fill_pedigree_combo = fill_pedigree_combo
