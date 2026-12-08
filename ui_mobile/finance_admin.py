"""V14.9 Etapa 15: administrare finanțe, fără modificarea schemei SQLite."""
from datetime import date
from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QComboBox,
    QDateEdit, QDoubleSpinBox, QTextEdit, QPushButton, QListWidget,
    QMessageBox, QLabel, QDialogButtonBox,
)
from backend.database.models import FinancialRecord, Rabbit


def select_combo(combo, value):
    index = combo.findData(value)
    if index >= 0:
        combo.setCurrentIndex(index)


class FinanceRecordEditor(QDialog):
    def __init__(self, db, record=None, parent=None):
        super().__init__(parent)
        self.db, self.record = db, record
        self.setWindowTitle('Editează tranzacția' if record else 'Tranzacție nouă')
        self.resize(410, 520)
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.direction = QComboBox()
        self.direction.addItem('Venit', 'VENIT')
        self.direction.addItem('Cheltuială', 'CHELTUIALA')
        self.entry_date = QDateEdit()
        self.entry_date.setDisplayFormat('yyyy-MM-dd')
        self.entry_date.setCalendarPopup(True)
        self.entry_date.setDate(QDate.currentDate())
        self.category = QLineEdit()
        self.amount = QDoubleSpinBox()
        self.amount.setRange(0.01, 100000000)
        self.amount.setDecimals(2)
        self.amount.setSuffix(' lei')
        self.rabbit = QComboBox()
        self.rabbit.addItem('Fără iepure asociat', None)
        for animal in db.query(Rabbit).order_by(Rabbit.name).all():
            self.rabbit.addItem(animal.name, animal.id)
        self.notes = QTextEdit()
        self.notes.setMinimumHeight(80)
        for label, widget in (
            ('Tip', self.direction), ('Data', self.entry_date),
            ('Categorie', self.category), ('Valoare', self.amount),
            ('Iepure asociat', self.rabbit), ('Observații', self.notes),
        ):
            form.addRow(label, widget)
        root.addLayout(form)
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)
        if record:
            select_combo(self.direction, record.direction)
            day = QDate.fromString(str(record.entry_date or '')[:10], 'yyyy-MM-dd')
            if day.isValid():
                self.entry_date.setDate(day)
            self.category.setText(record.category or '')
            self.amount.setValue(float(record.amount or 0))
            select_combo(self.rabbit, record.rabbit_id)
            self.notes.setPlainText(record.notes or '')

    def save(self):
        category = self.category.text().strip()
        if not category:
            QMessageBox.information(self, 'Finanțe', 'Categoria este obligatorie.')
            return
        try:
            record = self.record or FinancialRecord()
            record.entry_date = self.entry_date.date().toString('yyyy-MM-dd')
            record.category = category
            record.direction = self.direction.currentData()
            record.amount = float(self.amount.value())
            record.rabbit_id = self.rabbit.currentData()
            record.notes = self.notes.toPlainText().strip() or None
            if self.record is None:
                self.db.add(record)
            self.db.commit()
            self.accept()
        except Exception as error:
            self.db.rollback()
            QMessageBox.warning(self, 'Eroare salvare', str(error))


class FinanceManagementDialog(QDialog):
    def __init__(self, db, refresh_callback, parent=None):
        super().__init__(parent)
        self.db = db
        self.refresh_callback = refresh_callback
        self.ids = []
        self.setWindowTitle('Administrare finanțe')
        self.resize(430, 720)
        root = QVBoxLayout(self)
        filters = QFormLayout()
        self.period = QLineEdit(date.today().strftime('%Y-%m'))
        self.period.setPlaceholderText('AAAA-LL sau gol pentru toate')
        self.direction = QComboBox()
        self.direction.addItem('Toate', None)
        self.direction.addItem('Venituri', 'VENIT')
        self.direction.addItem('Cheltuieli', 'CHELTUIALA')
        self.category = QLineEdit()
        self.category.setPlaceholderText('Categorie (opțional)')
        filters.addRow('Luna', self.period)
        filters.addRow('Tip', self.direction)
        filters.addRow('Categorie', self.category)
        root.addLayout(filters)
        refresh = QPushButton('Aplică filtrele')
        refresh.clicked.connect(self.reload)
        root.addWidget(refresh)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        self.items = QListWidget()
        root.addWidget(self.items, 1)
        add = QPushButton('+ Tranzacție')
        add.clicked.connect(self.add_record)
        edit = QPushButton('Editează tranzacția selectată')
        edit.clicked.connect(self.edit_record)
        delete = QPushButton('Șterge tranzacția selectată')
        delete.clicked.connect(self.delete_record)
        close = QPushButton('Închide')
        close.clicked.connect(self.accept)
        for control in (add, edit, delete, close):
            root.addWidget(control)
        self.reload()

    def reload(self):
        period = self.period.text().strip()
        if period:
            try:
                year, month = map(int, period.split('-'))
                if period != f'{year:04d}-{month:02d}' or not 1 <= month <= 12:
                    raise ValueError()
            except ValueError:
                QMessageBox.warning(self, 'Perioadă invalidă', 'Folosește AAAA-LL sau lasă gol.')
                return
        query = self.db.query(FinancialRecord)
        if period:
            query = query.filter(FinancialRecord.entry_date.like(period + '%'))
        direction = self.direction.currentData()
        if direction:
            query = query.filter(FinancialRecord.direction == direction)
        category = self.category.text().strip()
        if category:
            query = query.filter(FinancialRecord.category.ilike('%' + category + '%'))
        rows = query.order_by(FinancialRecord.entry_date.desc(), FinancialRecord.id.desc()).all()
        self.ids = [row.id for row in rows]
        self.items.clear()
        for row in rows:
            self.items.addItem(
                f'{row.entry_date} | {row.direction} | {row.category} | {float(row.amount):.2f} lei'
            )
        income = sum(float(r.amount or 0) for r in rows if r.direction == 'VENIT')
        costs = sum(float(r.amount or 0) for r in rows if r.direction == 'CHELTUIALA')
        self.summary.setText(
            f'{len(rows)} tranzacții | Venituri: {income:.2f} lei | '
            f'Cheltuieli: {costs:.2f} lei | Sold: {income-costs:+.2f} lei'
        )

    def selected(self):
        index = self.items.currentRow()
        if index < 0 or index >= len(self.ids):
            QMessageBox.information(self, 'Finanțe', 'Selectează o tranzacție.')
            return None
        return self.db.get(FinancialRecord, self.ids[index])

    def changed(self):
        self.reload()
        self.refresh_callback()

    def add_record(self):
        if FinanceRecordEditor(self.db, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.changed()

    def edit_record(self):
        record = self.selected()
        if record and FinanceRecordEditor(self.db, record, self).exec() == QDialog.DialogCode.Accepted:
            self.changed()

    def delete_record(self):
        record = self.selected()
        if record is None:
            return
        result = QMessageBox.question(
            self, 'Confirmare ștergere',
            'Ștergi definitiv tranzacția selectată? Operația nu poate fi anulată.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        try:
            self.db.delete(record)
            self.db.commit()
            self.changed()
        except Exception as error:
            self.db.rollback()
            QMessageBox.warning(self, 'Eroare ștergere', str(error))


def install_into(module):
    original_init = module.FinancePage.__init__

    def page_init(self, db, refresh_all_callback):
        original_init(self, db, refresh_all_callback)
        control = QPushButton('Administrare finanțe / filtre / editare')
        control.clicked.connect(lambda: FinanceManagementDialog(
            self.db, self.refresh_all_callback, self
        ).exec())
        self.root.insertWidget(2, control)

    module.FinancePage.__init__ = page_init
