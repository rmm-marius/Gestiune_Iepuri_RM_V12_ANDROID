"""V14.9 Etapa 16: corectare montă și ștergere sigură, fără schimbarea schemei."""
from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QDateEdit, QDialogButtonBox,
    QMessageBox, QPushButton,
)
from backend.database.models import Rabbit
from backend.reproduction.reproduction_manager import ReproductionManager


def can_delete_record(db, record):
    """Conservator: doar monte fără fătare, înțărcare ori transfer."""
    if record is None:
        return False, 'Înregistrarea nu există.'
    if record.status != 'MONTATA':
        return False, 'Ștergerea este permisă numai pentru monte fără fătare înregistrată.'
    if record.birth_date or record.weaning_date or int(record.kits_born or 0) or int(record.weaned or 0):
        return False, 'Cuibul are istoric reproductiv. Nu poate fi șters.'
    if int(record.transferred_males or 0) or int(record.transferred_females or 0):
        return False, 'Există transferuri istorice. Ștergerea este blocată.'
    existing = db.query(Rabbit).filter(Rabbit.origin_litter_id == record.litter_id).count()
    if existing:
        return False, f'Există {existing} urmași legați de acest cuib.'
    return True, ''


class EditMatingDialog(QDialog):
    def __init__(self, db, record, parent=None):
        super().__init__(parent)
        self.db, self.record = db, record
        self.setWindowTitle('Corectează data montei')
        self.resize(390, 220)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.date_edit = QDateEdit()
        self.date_edit.setDisplayFormat('yyyy-MM-dd')
        self.date_edit.setCalendarPopup(True)
        selected = QDate.fromString(str(record.mating_date or '')[:10], 'yyyy-MM-dd')
        self.date_edit.setDate(selected if selected.isValid() else QDate.currentDate())
        form.addRow('Data montei', self.date_edit)
        layout.addLayout(form)
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        layout.addWidget(controls)

    def save(self):
        try:
            ReproductionManager(self.db).update_mating_date(
                self.record, self.date_edit.date().toString('yyyy-MM-dd')
            )
        except Exception as error:
            self.db.rollback()
            QMessageBox.warning(self, 'Corectare montă', str(error))
            return
        self.accept()


def install_into(module):
    """Adaugă două acțiuni în dialogul existent, fără a înlocui restul funcțiilor."""
    original_refresh = module.ReproductionDetailsDialog.refresh

    def refresh(self):
        original_refresh(self)
        record = self.manager.get_record(self.record_id)
        if record is None:
            return
        edit = QPushButton('Corectează data montei')
        edit.clicked.connect(lambda: edit_record(self))
        self.body.addWidget(edit)
        delete = QPushButton('Șterge monta')
        allowed, reason = can_delete_record(self.db, record)
        delete.setEnabled(allowed)
        if not allowed:
            delete.setToolTip(reason)
        delete.clicked.connect(lambda: delete_record(self))
        self.body.addWidget(delete)
        if not allowed:
            explanation = module.muted('Ștergere blocată: ' + reason)
            explanation.setWordWrap(True)
            self.body.addWidget(explanation)

    def edit_record(dialog):
        record = dialog.manager.get_record(dialog.record_id)
        if record is None:
            return
        editor = EditMatingDialog(dialog.db, record, dialog)
        if editor.exec() == QDialog.DialogCode.Accepted:
            dialog.refresh()
            dialog.refresh_callback()

    def delete_record(dialog):
        record = dialog.manager.get_record(dialog.record_id)
        allowed, reason = can_delete_record(dialog.db, record)
        if not allowed:
            QMessageBox.warning(dialog, 'Ștergere blocată', reason)
            return
        confirmation = QMessageBox.question(
            dialog, 'Confirmare ștergere',
            f'Ștergi definitiv monta {record.litter_id}? Această acțiune nu poate fi anulată.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return
        try:
            # Revalidare chiar înainte de operație, inclusiv în manager.
            allowed, reason = can_delete_record(dialog.db, record)
            if not allowed:
                raise ValueError(reason)
            dialog.manager.delete_mating(record)
        except Exception as error:
            dialog.db.rollback()
            QMessageBox.warning(dialog, 'Ștergere nereușită', str(error))
            return
        dialog.refresh_callback()
        dialog.accept()

    module.ReproductionDetailsDialog.refresh = refresh
