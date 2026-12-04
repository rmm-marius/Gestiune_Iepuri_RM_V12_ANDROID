"""Editor pedigree manual pentru Gestiune Iepuri RM.

Se conecteaza la formularul existent fara modificarea main_window.py.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)
from sqlalchemy.exc import IntegrityError
from backend.database.models import Rabbit
from backend.services.rabbit_service import RabbitService

# Cheile sunt traseele father/mother de la iepurele curent.
BRANCHES = (
    ('father', 'Tată (M)', 'M', 0),
    ('father.father', 'Tatăl tatălui (M) · bunic patern', 'M', 1),
    ('father.father.father', 'Tatăl bunicului patern (M)', 'M', 2),
    ('father.father.mother', 'Mama bunicului patern (F)', 'F', 2),
    ('father.mother', 'Mama tatălui (F) · bunică paternă', 'F', 1),
    ('father.mother.father', 'Tatăl bunicii paterne (M)', 'M', 2),
    ('father.mother.mother', 'Mama bunicii paterne (F)', 'F', 2),
    ('mother', 'Mamă (F)', 'F', 0),
    ('mother.father', 'Tatăl mamei (M) · bunic matern', 'M', 1),
    ('mother.father.father', 'Tatăl bunicului matern (M)', 'M', 2),
    ('mother.father.mother', 'Mama bunicului matern (F)', 'F', 2),
    ('mother.mother', 'Mama mamei (F) · bunică maternă', 'F', 1),
    ('mother.mother.father', 'Tatăl bunicii materne (M)', 'M', 2),
    ('mother.mother.mother', 'Mama bunicii materne (F)', 'F', 2),
)


def ancestor_at(db, rabbit, key):
    node = rabbit
    for part in key.split('.'):
        if node is None:
            return None
        parent_id = getattr(node, part + '_id', None)
        node = db.get(Rabbit, parent_id) if parent_id else None
    return node


class AncestorField(QWidget):
    def __init__(self, db, label, sex, current=None, parent=None):
        super().__init__(parent)
        self.sex = sex
        self.current_id = current.id if current else None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 6)
        heading = QLabel(label)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.combo = QComboBox()
        self.combo.addItem('Necunoscut / necompletat', None)
        self.combo.addItem('+ Introdu nume nou', 'NEW')
        for rabbit in db.query(Rabbit).filter(Rabbit.sex == sex).order_by(Rabbit.name).all():
            self.combo.addItem(rabbit.name, rabbit.id)
        self.name = QLineEdit()
        self.name.setPlaceholderText('Numele exact al strămoșului nou')
        layout.addWidget(self.combo)
        layout.addWidget(self.name)
        self.combo.currentIndexChanged.connect(self._sync)
        if current:
            index = self.combo.findData(current.id)
            if index >= 0:
                self.combo.setCurrentIndex(index)
        self._sync()

    def _sync(self):
        self.name.setVisible(self.combo.currentData() == 'NEW')

    def selection(self):
        value = self.combo.currentData()
        if value == 'NEW':
            return ('NEW', self.name.text().strip())
        if value is None:
            return (None, '')
        return ('EXISTING', int(value))


class PedigreeDialog(QDialog):
    def __init__(self, db, rabbit=None, parent=None):
        super().__init__(parent)
        self.db = db
        self.rabbit = rabbit
        self.setWindowTitle('Pedigree · părinți, bunici, străbunici')
        self.resize(420, 760)
        root = QVBoxLayout(self)
        info = QLabel('Completează pe ramuri. M = mascul, F = femelă. '
                      'Poți selecta un iepure existent sau introduce un nume nou. '
                      'Câmpurile necunoscute rămân goale.')
        info.setWordWrap(True)
        root.addWidget(info)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        self.fields = {}
        self.sections = {}
        for side, caption in [('father', 'RAMURA TATĂLUI'), ('mother', 'RAMURA MAMEI')]:
            toggle = QPushButton(caption + '  ▼')
            toggle.setCheckable(True)
            toggle.setChecked(True)
            body_layout.addWidget(toggle)
            section = QWidget()
            section_layout = QVBoxLayout(section)
            body_layout.addWidget(section)
            toggle.toggled.connect(section.setVisible)
            self.sections[side] = section
            for key, label, sex, depth in BRANCHES:
                if not (key == side or key.startswith(side + '.')):
                    continue
                field = AncestorField(db, label, sex, ancestor_at(db, rabbit, key) if rabbit else None)
                if depth:
                    field.setStyleSheet('margin-left: %dpx;' % (depth * 8))
                section_layout.addWidget(field)
                self.fields[key] = field
        body_layout.addStretch()
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        controls.button(QDialogButtonBox.StandardButton.Ok).setText('Aplică pedigree')
        controls.accepted.connect(self.validate_and_accept)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

    def values(self):
        return {key: field.selection() for key, field in self.fields.items()}

    def validate_and_accept(self):
        values = self.values()
        for key, (kind, value) in values.items():
            if kind == 'NEW' and not value:
                QMessageBox.warning(self, 'Nume lipsă', 'Completează numele nou sau selectează Necunoscut.')
                return
            if kind is not None and '.' in key:
                parent_key = key.rsplit('.', 1)[0]
                if values[parent_key][0] is None:
                    QMessageBox.warning(self, 'Legătură incompletă',
                                        'Completează mai întâi ' + parent_key.replace('.', ' → ') + '.')
                    return
        self.accept()


def apply_pedigree(db, rabbit, values):
    """Folosește sesiunea apelantului. Nu face commit."""
    resolved = {'': rabbit}
    for key, label, sex, depth in sorted(BRANCHES, key=lambda item: item[0].count('.')):
        kind, value = values.get(key, (None, ''))
        if kind is None:
            # Nu ștergem automat relațiile vechi la editare dacă nu au fost completate.
            continue
        if kind == 'EXISTING':
            node = db.get(Rabbit, value)
            if not node or node.sex != sex:
                raise ValueError('Sex sau înregistrare invalidă: ' + label)
        else:
            name = value.strip()
            if not name:
                raise ValueError('Nume lipsă: ' + label)
            node = db.query(Rabbit).filter(Rabbit.name == name).first()
            if node:
                if node.sex != sex:
                    raise ValueError('Numele există deja cu alt sex: ' + name)
            else:
                node = Rabbit(name=name, sex=sex, status='PEDIGREE',
                              notes='Creat manual din editorul pedigree')
                db.add(node)
                db.flush()
        if node.id == rabbit.id:
            raise ValueError('Un iepure nu poate fi propriul strămoș.')
        resolved[key] = node
        parent_key, relation = key.rsplit('.', 1) if '.' in key else ('', key)
        parent = resolved.get(parent_key)
        if parent is None:
            raise ValueError('Lipsește strămoșul intermediar: ' + parent_key)
        attr = relation + '_id'
        existing = getattr(parent, attr)
        if existing and existing != node.id:
            raise ValueError('Conflict: ' + parent.name + ' are deja alt ' + relation + '. '
                             'Corectează separat pedigree-ul existent înainte de salvare.')
        setattr(parent, attr, node.id)
    db.flush()
    # Detectează cicluri în întregul arbore pornind de la iepurele editat.
    def visit(node, stack, seen):
        if node.id in stack:
            raise ValueError('Pedigree invalid: legătură circulară detectată.')
        if node.id in seen:
            return
        stack.add(node.id)
        for pid in (node.father_id, node.mother_id):
            if pid:
                parent = db.get(Rabbit, pid)
                if parent:
                    visit(parent, stack, seen)
        stack.remove(node.id)
        seen.add(node.id)
    visit(rabbit, set(), set())


def install_into(main_window_module):
    """Extinde dialogul original; restul paginilor rămân neschimbate."""
    Original = main_window_module.RabbitEditorDialog

    class RabbitEditorWithPedigree(Original):
        def __init__(self, db, rabbit=None, parent=None):
            super().__init__(db, rabbit=rabbit, parent=parent)
            self.pedigree_values = None
            self.pedigree_button = QPushButton('🌳 Completează pedigree (14 strămoși)')
            self.pedigree_button.setMinimumHeight(48)
            self.pedigree_button.clicked.connect(self.open_pedigree)
            self.layout().insertWidget(self.layout().count() - 1, self.pedigree_button)

        def open_pedigree(self):
            dlg = PedigreeDialog(self.db, self.rabbit, self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.pedigree_values = dlg.values()
                self.pedigree_button.setText('🌳 Pedigree completat · modifică')

        def save(self):
            if self.pedigree_values is None:
                return super().save()
            try:
                payload = self.payload()
                # Părinții din editorul pedigree au prioritate față de combo-urile vechi.
                for side in ('father', 'mother'):
                    if self.pedigree_values.get(side, (None, ''))[0] is not None:
                        payload[side + '_id'] = None
                service = RabbitService(self.db)
                if self.rabbit:
                    current = self.db.get(Rabbit, self.rabbit.id)
                    clean = {key: getattr(current, key) for key in (
                        'name', 'sex', 'status', 'birth_date', 'acquired_date',
                        'retired_date', 'death_date', 'weight_kg', 'father_id', 'mother_id')}
                    clean.update(payload)
                    service._validate(clean, current.id)
                    for key, value in payload.items():
                        if hasattr(current, key):
                            setattr(current, key, value)
                else:
                    service._validate(payload)
                    current = Rabbit(**payload)
                    self.db.add(current)
                self.db.flush()
                apply_pedigree(self.db, current, self.pedigree_values)
                self.db.commit()
                self.accept()
            except Exception as error:
                self.db.rollback()
                QMessageBox.warning(self, 'Eroare la salvarea pedigree-ului', str(error))

    main_window_module.RabbitEditorDialog = RabbitEditorWithPedigree
