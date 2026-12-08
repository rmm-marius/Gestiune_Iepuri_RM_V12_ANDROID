"""Etapa 14: administrarea evenimentelor medicale, fără schimbarea bazei de date."""
from PySide6.QtCore import QDate
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QListWidget, QPushButton,
    QDialogButtonBox, QMessageBox)
from backend.database.models import Rabbit
from backend.health.health_manager import HealthManager


def install_into(module):
    original_init = module.HealthPage.__init__

    def page_init(self, db, refresh_all_callback):
        original_init(self, db, refresh_all_callback)
        manage = QPushButton("Administrare istoric medical")
        manage.clicked.connect(lambda: open_history(self))
        self.root.insertWidget(3, manage)

    def open_history(page):
        dialog = QDialog(page)
        dialog.setWindowTitle("Istoric medical: editare / ștergere")
        dialog.resize(420, 650)
        layout = QVBoxLayout(dialog)
        items = QListWidget()
        layout.addWidget(items)
        manager = HealthManager(page.db)
        ids = []

        def reload():
            items.clear()
            ids.clear()
            for rec in manager.all():
                rabbit = page.db.get(Rabbit, rec.rabbit_id)
                name = rabbit.name if rabbit else str(rec.rabbit_id)
                items.addItem(f"{rec.event_date} | {name} | {rec.event_type} | {rec.product or '-'}")
                ids.append(rec.id)

        def selected():
            row = items.currentRow()
            if row < 0 or row >= len(ids):
                QMessageBox.information(dialog, "Istoric medical", "Selectează o înregistrare.")
                return None
            return page.db.get(module.HealthRecord, ids[row])

        def edit():
            rec = selected()
            if rec is None:
                return
            editor = module.HealthEditorDialog(page.db, dialog)
            editor.setWindowTitle("Editează eveniment medical")
            module.set_combo_by_data(editor.rabbit_combo, rec.rabbit_id)
            editor.type_combo.setCurrentText(rec.event_type or "Altul")
            module.set_combo_by_data(editor.status_combo, rec.event_status)
            editor.event_date.setDate(QDate.fromString(str(rec.event_date)[:10], "yyyy-MM-dd"))
            editor.product_input.setText(rec.product or "")
            editor.dose_input.setText(rec.dose or "")
            editor.next_due_input.setText(rec.next_due or "")
            editor.notes_input.setPlainText(rec.notes or "")

            def save_edit():
                try:
                    manager.update(
                        record_id=rec.id,
                        rabbit_id=editor.rabbit_combo.currentData(),
                        event_type=editor.type_combo.currentText(),
                        event_date=editor.event_date.date().toString("yyyy-MM-dd"),
                        product=editor.product_input.text().strip(),
                        dose=editor.dose_input.text().strip(),
                        next_due=editor.next_due_input.text().strip() or None,
                        notes=editor.notes_input.toPlainText().strip(),
                        event_status=editor.status_combo.currentData(),
                    )
                except Exception as error:
                    page.db.rollback()
                    QMessageBox.warning(editor, "Eroare la editare", str(error))
                    return
                editor.accept()
            # Deconectăm salvarea inițială (care ar crea un eveniment nou).
            controls = editor.findChild(QDialogButtonBox)
            controls.accepted.disconnect(editor.save)
            controls.accepted.connect(save_edit)
            if editor.exec() == QDialog.DialogCode.Accepted:
                reload()
                page.refresh_all_callback()

        def delete():
            rec = selected()
            if rec is None:
                return
            answer = QMessageBox.question(
                dialog, "Confirmare ștergere",
                "Ștergi definitiv acest eveniment medical? Operația nu poate fi anulată.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                manager.delete(rec.id)
            except Exception as error:
                page.db.rollback()
                QMessageBox.warning(dialog, "Eroare la ștergere", str(error))
                return
            reload()
            page.refresh_all_callback()

        edit_button = QPushButton("Editează înregistrarea selectată")
        edit_button.clicked.connect(edit)
        layout.addWidget(edit_button)
        delete_button = QPushButton("Șterge înregistrarea selectată")
        delete_button.clicked.connect(delete)
        layout.addWidget(delete_button)
        close = QPushButton("Închide")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        reload()
        dialog.exec()

    module.HealthPage.__init__ = page_init
