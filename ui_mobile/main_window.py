from datetime import date, datetime
from pathlib import Path
import shutil
import sqlite3

from PySide6.QtCore import Qt, QDate, QObject, QThread, Signal
from PySide6.QtGui import QTextCharFormat, QColor, QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QCalendarWidget,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from backend.database.database import (
    SessionLocal,
    engine,
    init_database,
)
from backend.database.models import (
    FinancialRecord,
    HealthRecord,
    HerdEvent,
    Rabbit,
    ReproductionRecord,
    WeightRecord,
)
from backend.services.rabbit_service import RabbitService
from backend.reproduction.reproduction_manager import (
    ReproductionManager,
)
from backend.health.health_manager import HealthManager
from backend.breeding.breeding_engine import BreedingEngine
from backend.genetics.pedigree_engine import PedigreeEngine
from backend.platform_paths import (
    backup_dir,
    database_path,
)
from ui_mobile.design_system import (
    button,
    muted,
    title,
)
from ui_mobile.mobile_audit import log
from ui_mobile.android_file_access import (
    materialize_document,
    open_document,
    save_document,
    temp_file,
)


APP_VERSION = "14.9"



def age_in_days(birth_date):
    """Vârsta calculată din data nașterii, fără a modifica datele salvate."""
    if not birth_date:
        return None
    try:
        born = date.fromisoformat(str(birth_date)[:10])
    except (ValueError, TypeError):
        return None
    delta = (date.today() - born).days
    return delta if delta >= 0 else None


def age_in_months(birth_date):
    days = age_in_days(birth_date)
    return None if days is None else round(days / 30.4375, 1)


def age_label(birth_date):
    months = age_in_months(birth_date)
    return '-' if months is None else f'{months:.1f} luni'.replace('.', ',')

ACTIVE_STATUSES = [
    "ACTIVE",
    "BREEDING",
    "YOUNG",
]

VISIBLE_STATUSES = [
    "ACTIVE",
    "BREEDING",
    "YOUNG",
    "ARCHIVED",
    "SOLD",
    "DEAD",
    "CULLED",
]

BLOCKED_STATUSES = {
    "PEDIGREE",
    "ANCESTOR",
}

STATUS_LABELS = {
    "ACTIVE": "Activ",
    "BREEDING": "Reproducție",
    "YOUNG": "Tineret",
    "ARCHIVED": "Arhivat",
    "SOLD": "Vândut",
    "DEAD": "Decedat",
    "CULLED": "Sacrificat",
    "PEDIGREE": "Pedigree",
    "ANCESTOR": "Strămoș",
}

REPRODUCTION_STATUS_LABELS = {
    "MONTATA": "Montată",
    "FATATA": "Fătată",
    "INTARCATA": "Înțărcată",
    "TRANSFERATI": "Transferați",
}


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        child_layout = item.layout()

        if widget is not None:
            widget.deleteLater()

        if child_layout is not None:
            clear_layout(child_layout)


def safe_date_text(value):
    if not value:
        return "-"

    return str(value)[:10]


def status_text(value):
    return STATUS_LABELS.get(
        str(value or "").upper(),
        str(value or "-"),
    )


def reproduction_status_text(value):
    return REPRODUCTION_STATUS_LABELS.get(
        str(value or "").upper(),
        str(value or "-"),
    )


def rabbit_name(db, rabbit_id):
    if not rabbit_id:
        return "-"

    rabbit = db.get(Rabbit, rabbit_id)
    return rabbit.name if rabbit else f"ID {rabbit_id}"


def set_combo_by_data(combo, value):
    for index in range(combo.count()):
        if combo.itemData(index) == value:
            combo.setCurrentIndex(index)
            return True

    return False


def fill_rabbit_combo(
    db,
    combo,
    sex=None,
    active_only=False,
    include_empty=False,
    selected_id=None,
):
    combo.clear()

    if include_empty:
        combo.addItem("Neselectat", None)

    query = db.query(Rabbit).filter(
        ~Rabbit.status.in_(list(BLOCKED_STATUSES))
    )

    if sex:
        query = query.filter(Rabbit.sex == sex)

    if active_only:
        query = query.filter(
            Rabbit.status.in_(ACTIVE_STATUSES)
        )

    for rabbit in query.order_by(Rabbit.name).all():
        label = rabbit.name

        details = []

        if rabbit.tattoo:
            details.append(rabbit.tattoo)

        if rabbit.cage_code:
            details.append(f"Cușcă {rabbit.cage_code}")

        if details:
            label += " · " + " · ".join(details)

        combo.addItem(label, rabbit.id)

    if selected_id is not None:
        set_combo_by_data(combo, selected_id)


def create_card(header, *lines):
    frame = QFrame()
    frame.setObjectName("card")

    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(4)

    heading = QLabel(str(header))
    heading.setWordWrap(True)
    heading.setStyleSheet(
        "font-size:17px;"
        "font-weight:700;"
        "color:#17221D;"
    )
    layout.addWidget(heading)

    for line in lines:
        if line is None:
            continue

        label = muted(str(line))
        layout.addWidget(label)

    return frame


def create_clickable_card(header, lines, callback):
    frame = create_card(header, *lines)
    frame.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouse_press(_event):
        callback()

    frame.mousePressEvent = mouse_press
    return frame


def message_error(parent, title_text, error):
    QMessageBox.warning(
        parent,
        title_text,
        str(error),
    )


def ask_confirmation(parent, title_text, text):
    result = QMessageBox.question(
        parent,
        title_text,
        text,
        QMessageBox.StandardButton.Yes
        | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )

    return result == QMessageBox.StandardButton.Yes


class BaseScrollPage(QWidget):
    def __init__(self, page_title):
        super().__init__()

        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(12, 12, 12, 8)
        self.root.setSpacing(10)

        self.header = title(page_title)
        self.root.addWidget(self.header)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(2, 2, 2, 2)
        self.content_layout.setSpacing(8)

        self.area.setWidget(self.content)
        self.root.addWidget(self.area, 1)

    def refresh(self):
        pass


class HomePage(BaseScrollPage):
    def __init__(self, db, navigate_callback):
        super().__init__("Crescătoria mea")

        self.db = db
        self.navigate_callback = navigate_callback
        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)

        rabbits = self.db.query(Rabbit).all()
        current = [
            rabbit
            for rabbit in rabbits
            if rabbit.status in ACTIVE_STATUSES
        ]

        female_count = sum(
            rabbit.sex == "F"
            for rabbit in current
        )
        male_count = sum(
            rabbit.sex == "M"
            for rabbit in current
        )

        self.content_layout.addWidget(
            create_clickable_card(
                "Efectiv curent",
                [
                    f"{len(current)} animale",
                    (
                        f"Femele: {female_count}"
                        f" · Masculi: {male_count}"
                    ),
                ],
                lambda: self.navigate_callback("herd", "current"),
            )
        )

        reproduction_manager = ReproductionManager(self.db)
        due_births = reproduction_manager.due_soon_records(
            days=7
        )
        overdue_births = reproduction_manager.overdue_records()

        health_manager = HealthManager(self.db)
        due_health = health_manager.due(days=30)

        self.content_layout.addWidget(title("De rezolvat"))
        for label, count, target, action in (
            ("Fătări în următoarele 7 zile", len(due_births), "reproduction", "due"),
            ("Fătări întârziate", len(overdue_births), "reproduction", "overdue"),
            ("Scadențe medicale", len(due_health), "health", None),
        ):
            alert = button(f"{label}: {count}  ›")
            alert.clicked.connect(lambda checked=False, k=target, act=action: self.navigate_callback(k, act))
            self.content_layout.addWidget(alert)

        today = date.today()
        year_month = today.strftime("%Y-%m")

        month_records = (
            self.db.query(FinancialRecord)
            .filter(
                FinancialRecord.entry_date.like(
                    f"{year_month}%"
                )
            )
            .all()
        )

        income = sum(
            float(record.amount or 0)
            for record in month_records
            if record.direction == "VENIT"
        )

        costs = sum(
            float(record.amount or 0)
            for record in month_records
            if record.direction == "CHELTUIALA"
        )

        self.content_layout.addWidget(
            create_clickable_card(
                "Luna aceasta",
                [
                    f"Venituri: {income:.2f} lei",
                    f"Cheltuieli: {costs:.2f} lei",
                    f"Sold: {income - costs:+.2f} lei",
                ],
                lambda: self.navigate_callback("finance"),
            )
        )

        actions_title = QLabel("Acțiuni rapide")
        actions_title.setStyleSheet(
            "font-size:17px;"
            "font-weight:700;"
            "margin-top:8px;"
        )
        self.content_layout.addWidget(actions_title)

        actions = QGridLayout()
        actions.setSpacing(8)

        action_items = [
            (
                "+ Iepure",
                lambda: self.navigate_callback(
                    "herd",
                    "add",
                ),
            ),
            (
                "+ Montă",
                lambda: self.navigate_callback(
                    "reproduction",
                    "add",
                ),
            ),
            (
                "+ Medical",
                lambda: self.navigate_callback(
                    "health",
                    "add",
                ),
            ),
            (
                "+ Greutate",
                lambda: self.navigate_callback(
                    "weight",
                ),
            ),
        ]

        for index, (text_value, callback) in enumerate(
            action_items
        ):
            action_button = button(
                text_value,
                primary=index < 2,
            )
            action_button.clicked.connect(callback)
            actions.addWidget(
                action_button,
                index // 2,
                index % 2,
            )

        self.content_layout.addLayout(actions)
        self.content_layout.addStretch()


class RabbitEditorDialog(QDialog):
    def __init__(
        self,
        db,
        rabbit=None,
        parent=None,
    ):
        super().__init__(parent)

        self.db = db
        self.service = RabbitService(db)
        self.rabbit = rabbit

        self.setWindowTitle(
            "Editează iepure"
            if rabbit
            else "Iepure nou"
        )
        self.resize(410, 720)

        root = QVBoxLayout(self)

        area = QScrollArea()
        area.setWidgetResizable(True)

        body = QWidget()
        form = QFormLayout(body)
        form.setSpacing(8)

        self.name_input = QLineEdit()
        self.tattoo_input = QLineEdit()

        self.sex_combo = QComboBox()
        self.sex_combo.addItem("Femelă", "F")
        self.sex_combo.addItem("Mascul", "M")

        self.status_combo = QComboBox()

        for value in VISIBLE_STATUSES:
            self.status_combo.addItem(
                status_text(value),
                value,
            )

        self.cage_input = QLineEdit()
        self.breed_input = QLineEdit()
        self.color_input = QLineEdit()
        self.line_input = QLineEdit()

        self.birth_input = QLineEdit()
        self.birth_input.setPlaceholderText(
            "AAAA-LL-ZZ"
        )

        self.acquired_input = QLineEdit()
        self.acquired_input.setPlaceholderText(
            "AAAA-LL-ZZ"
        )

        self.retired_input = QLineEdit()
        self.retired_input.setPlaceholderText(
            "AAAA-LL-ZZ"
        )

        self.death_input = QLineEdit()
        self.death_input.setPlaceholderText(
            "AAAA-LL-ZZ"
        )

        self.weight_input = QDoubleSpinBox()
        self.weight_input.setRange(0, 30)
        self.weight_input.setDecimals(3)
        self.weight_input.setSuffix(" kg")
        self.weight_input.setSpecialValueText(
            "Nespecificat"
        )

        self.father_combo = QComboBox()
        fill_rabbit_combo(
            db,
            self.father_combo,
            sex="M",
            include_empty=True,
        )

        self.mother_combo = QComboBox()
        fill_rabbit_combo(
            db,
            self.mother_combo,
            sex="F",
            include_empty=True,
        )

        self.external_father_input = QLineEdit()
        self.external_mother_input = QLineEdit()
        self.origin_litter_input = QLineEdit()

        self.notes_input = QTextEdit()
        self.notes_input.setMinimumHeight(100)

        form.addRow("Nume *", self.name_input)
        form.addRow("Tatuaj / cod", self.tattoo_input)
        form.addRow("Sex *", self.sex_combo)
        form.addRow("Status *", self.status_combo)
        form.addRow("Cușcă", self.cage_input)
        form.addRow("Rasă", self.breed_input)
        form.addRow("Culoare", self.color_input)
        form.addRow("Linie genetică", self.line_input)
        form.addRow("Data nașterii", self.birth_input)
        form.addRow(
            "Data achiziției",
            self.acquired_input,
        )
        form.addRow(
            "Data retragerii",
            self.retired_input,
        )
        form.addRow("Data decesului", self.death_input)
        form.addRow("Greutate", self.weight_input)
        form.addRow("Tată", self.father_combo)
        form.addRow("Mamă", self.mother_combo)
        form.addRow(
            "Tată extern",
            self.external_father_input,
        )
        form.addRow(
            "Mamă externă",
            self.external_mother_input,
        )
        form.addRow(
            "Cuib de origine",
            self.origin_litter_input,
        )
        form.addRow("Observații", self.notes_input)

        area.setWidget(body)
        root.addWidget(area, 1)

        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

        if rabbit:
            self.load_rabbit()

    def load_rabbit(self):
        rabbit = self.rabbit

        self.name_input.setText(rabbit.name or "")
        self.tattoo_input.setText(rabbit.tattoo or "")

        set_combo_by_data(
            self.sex_combo,
            rabbit.sex,
        )
        set_combo_by_data(
            self.status_combo,
            rabbit.status,
        )

        self.cage_input.setText(
            rabbit.cage_code or ""
        )
        self.breed_input.setText(rabbit.breed or "")
        self.color_input.setText(rabbit.color or "")
        self.line_input.setText(rabbit.line or "")
        self.birth_input.setText(
            rabbit.birth_date or ""
        )
        self.acquired_input.setText(
            rabbit.acquired_date or ""
        )
        self.retired_input.setText(
            rabbit.retired_date or ""
        )
        self.death_input.setText(
            rabbit.death_date or ""
        )

        if rabbit.weight_kg is not None:
            self.weight_input.setValue(
                float(rabbit.weight_kg)
            )

        set_combo_by_data(
            self.father_combo,
            rabbit.father_id,
        )
        set_combo_by_data(
            self.mother_combo,
            rabbit.mother_id,
        )

        self.external_father_input.setText(
            rabbit.father_name_external or ""
        )
        self.external_mother_input.setText(
            rabbit.mother_name_external or ""
        )
        self.origin_litter_input.setText(
            rabbit.origin_litter_id or ""
        )
        self.notes_input.setPlainText(
            rabbit.notes or ""
        )

    def payload(self):
        weight = self.weight_input.value()

        return {
            "name": self.name_input.text().strip(),
            "tattoo": (
                self.tattoo_input.text().strip()
                or None
            ),
            "sex": self.sex_combo.currentData(),
            "status": self.status_combo.currentData(),
            "cage_code": (
                self.cage_input.text().strip()
                or None
            ),
            "breed": (
                self.breed_input.text().strip()
                or None
            ),
            "color": (
                self.color_input.text().strip()
                or None
            ),
            "line": (
                self.line_input.text().strip()
                or None
            ),
            "birth_date": (
                self.birth_input.text().strip()
                or None
            ),
            "acquired_date": (
                self.acquired_input.text().strip()
                or None
            ),
            "retired_date": (
                self.retired_input.text().strip()
                or None
            ),
            "death_date": (
                self.death_input.text().strip()
                or None
            ),
            "weight_kg": (
                weight
                if weight > 0
                else None
            ),
            "father_id": (
                self.father_combo.currentData()
            ),
            "mother_id": (
                self.mother_combo.currentData()
            ),
            "father_name_external": (
                self.external_father_input
                .text()
                .strip()
                or None
            ),
            "mother_name_external": (
                self.external_mother_input
                .text()
                .strip()
                or None
            ),
            "origin_litter_id": (
                self.origin_litter_input
                .text()
                .strip()
                or None
            ),
            "notes": (
                self.notes_input.toPlainText().strip()
                or None
            ),
        }

    def save(self):
        try:
            values = self.payload()

            if self.rabbit:
                self.service.update_rabbit(
                    self.rabbit.id,
                    values,
                )
                log(
                    "RABBIT_UPDATE",
                    f"{self.rabbit.id}|{values['name']}",
                )
            else:
                created = self.service.add_rabbit(
                    values
                )
                log(
                    "RABBIT_ADD",
                    f"{created.id}|{created.name}",
                )

            self.accept()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Eroare efectiv",
                error,
            )


class RabbitDetailsDialog(QDialog):
    def __init__(
        self,
        db,
        rabbit_id,
        changed_callback,
        parent=None,
    ):
        super().__init__(parent)

        self.db = db
        self.rabbit_id = rabbit_id
        self.changed_callback = changed_callback

        self.setWindowTitle("Fișă iepure")
        self.resize(420, 760)

        self.root = QVBoxLayout(self)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)

        self.area.setWidget(self.body)
        self.root.addWidget(self.area, 1)

        self.close_button = button("Închide")
        self.close_button.clicked.connect(self.accept)
        self.root.addWidget(self.close_button)

        self.refresh()

    def refresh(self):
        clear_layout(self.body_layout)

        rabbit = self.db.get(
            Rabbit,
            self.rabbit_id,
        )

        if not rabbit:
            self.body_layout.addWidget(
                muted("Iepurele nu mai există.")
            )
            return

        heading = title(rabbit.name)
        self.body_layout.addWidget(heading)

        summary = (
            f"{'Femelă' if rabbit.sex == 'F' else 'Mascul'}"
            f" · {status_text(rabbit.status)}"
        )
        self.body_layout.addWidget(muted(summary))

        self.body_layout.addWidget(
            create_card(
                "Identificare",
                f"Tatuaj / cod: {rabbit.tattoo or '-'}",
                f"Rasă: {rabbit.breed or '-'}",
                f"Culoare: {rabbit.color or '-'}",
                f"Linie: {rabbit.line or '-'}",
                f"Cușcă: {rabbit.cage_code or '-'}",
                (
                    "Greutate: "
                    f"{rabbit.weight_kg:.3f} kg"
                    if rabbit.weight_kg is not None
                    else "Greutate: -"
                ),
            )
        )

        self.body_layout.addWidget(
            create_card(
                "Date",
                f"Vârstă: {age_label(rabbit.birth_date)}",
                (
                    "Naștere: "
                    f"{safe_date_text(rabbit.birth_date)}"
                ),
                (
                    "Achiziție: "
                    f"{safe_date_text(rabbit.acquired_date)}"
                ),
                (
                    "Retragere: "
                    f"{safe_date_text(rabbit.retired_date)}"
                ),
                (
                    "Deces: "
                    f"{safe_date_text(rabbit.death_date)}"
                ),
                (
                    "Cuib origine: "
                    f"{rabbit.origin_litter_id or '-'}"
                ),
            )
        )

        father = (
            self.db.get(Rabbit, rabbit.father_id)
            if rabbit.father_id
            else None
        )
        mother = (
            self.db.get(Rabbit, rabbit.mother_id)
            if rabbit.mother_id
            else None
        )

        self.body_layout.addWidget(
            create_card(
                "Pedigree",
                (
                    "Tată: "
                    f"{father.name if father else rabbit.father_name_external or '-'}"
                ),
                (
                    "Mamă: "
                    f"{mother.name if mother else rabbit.mother_name_external or '-'}"
                ),
            )
        )

        weights = (
            self.db.query(WeightRecord)
            .filter(
                WeightRecord.rabbit_id == rabbit.id
            )
            .order_by(
                WeightRecord.measured_on.desc()
            )
            .limit(5)
            .all()
        )

        weight_lines = [
            (
                f"{record.measured_on}: "
                f"{record.weight_kg:.3f} kg"
            )
            for record in weights
        ]

        self.body_layout.addWidget(
            create_card(
                "Ultimele greutăți",
                *(weight_lines or ["Fără înregistrări"]),
            )
        )

        health_records = (
            self.db.query(HealthRecord)
            .filter(
                HealthRecord.rabbit_id == rabbit.id
            )
            .order_by(
                HealthRecord.event_date.desc()
            )
            .limit(5)
            .all()
        )

        health_lines = [
            (
                f"{record.event_date} · "
                f"{record.event_type}"
                f" · {record.product or '-'}"
            )
            for record in health_records
        ]

        self.body_layout.addWidget(
            create_card(
                "Ultimele evenimente medicale",
                *(health_lines or ["Fără înregistrări"]),
            )
        )

        if rabbit.notes:
            self.body_layout.addWidget(
                create_card(
                    "Observații",
                    rabbit.notes,
                )
            )

        edit_button = button(
            "Editează iepure",
            True,
        )
        edit_button.clicked.connect(
            self.edit_rabbit
        )
        self.body_layout.addWidget(edit_button)

        pedigree_button = button(
            "Vezi pedigree"
        )
        pedigree_button.clicked.connect(
            self.show_pedigree
        )
        self.body_layout.addWidget(pedigree_button)

        descendants_button = button("Vezi urmașii")
        descendants_button.clicked.connect(self.show_descendants)
        self.body_layout.addWidget(descendants_button)

        archive_button = button("Arhivează")
        archive_button.clicked.connect(
            self.archive_rabbit
        )
        self.body_layout.addWidget(archive_button)

        self.body_layout.addStretch()

    def edit_rabbit(self):
        rabbit = self.db.get(
            Rabbit,
            self.rabbit_id,
        )

        if not rabbit:
            return

        dialog = RabbitEditorDialog(
            self.db,
            rabbit=rabbit,
            parent=self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.changed_callback()

    def show_pedigree(self):
        rabbit = self.db.get(
            Rabbit,
            self.rabbit_id,
        )

        if not rabbit:
            return

        dialog = PedigreeDialog(
            self.db,
            rabbit,
            self,
        )
        dialog.exec()

    def show_descendants(self):
        parent = self.parentWidget()
        while parent is not None and not hasattr(parent, "navigate"):
            parent = parent.parentWidget()
        if parent is not None and "descendants" in getattr(parent, "pages", {}):
            self.accept()
            parent.navigate("descendants")
            parent.pages["descendants"].select_rabbit(self.rabbit_id)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Urmași")
        layout = QVBoxLayout(dialog)
        page = DescendantsPage(self.db)
        page.select_rabbit(self.rabbit_id)
        layout.addWidget(page)
        dialog.resize(420, 720)
        dialog.exec()

    def archive_rabbit(self):
        rabbit = self.db.get(
            Rabbit,
            self.rabbit_id,
        )

        if not rabbit:
            return

        confirmed = ask_confirmation(
            self,
            "Arhivează iepure",
            (
                f"Arhivezi iepurele {rabbit.name}?\n\n"
                "Istoricul și pedigree-ul vor fi păstrate."
            ),
        )

        if not confirmed:
            return

        try:
            service = RabbitService(self.db)
            service.archive_rabbit(
                rabbit.id,
                status="ARCHIVED",
            )
            log(
                "RABBIT_ARCHIVE",
                f"{rabbit.id}|{rabbit.name}",
            )
            self.changed_callback()
            self.accept()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Arhivare",
                error,
            )


class HerdPage(BaseScrollPage):
    def __init__(self, db, refresh_all_callback):
        super().__init__("Efectiv")

        self.db = db
        self.refresh_all_callback = refresh_all_callback
        self.service = RabbitService(db)

        add_button = button("+ Iepure", True)
        add_button.clicked.connect(self.add_rabbit)
        self.root.insertWidget(1, add_button)

        filters = QVBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Caută nume, tatuaj, cușcă, rasă..."
        )
        self.search_input.textChanged.connect(
            self.refresh
        )

        self.status_filter = QComboBox()
        self.status_filter.addItem(
            "Toate - efectiv curent",
            "CURRENT",
        )
        self.status_filter.addItem("Activ", "ACTIVE")
        self.status_filter.addItem(
            "Reproducție",
            "BREEDING",
        )
        self.status_filter.addItem("Tineret", "YOUNG")
        self.status_filter.addItem("Istoric", "HISTORY")
        self.status_filter.currentIndexChanged.connect(
            self.refresh
        )

        self.sex_filter = QComboBox()
        self.sex_filter.addItem("Toate sexele", "ALL")
        self.sex_filter.addItem("Femele", "F")
        self.sex_filter.addItem("Masculi", "M")
        self.sex_filter.currentIndexChanged.connect(
            self.refresh
        )

        filter_row = QHBoxLayout()
        filter_row.addWidget(self.status_filter, 2)
        filter_row.addWidget(self.sex_filter, 1)

        filters.addWidget(self.search_input)
        filters.addLayout(filter_row)

        self.filter_info = muted(
            "Toate = Activ + Reproducție + Tineret"
        )
        filters.addWidget(self.filter_info)

        self.root.insertLayout(2, filters)
        self.view_mode = QComboBox()
        self.view_mode.addItem("Fișe pentru telefon", "CARDS")
        self.view_mode.addItem("Tabel detaliat (derulare orizontală)", "TABLE")
        self.view_mode.currentIndexChanged.connect(self.refresh)
        self.root.insertWidget(3, self.view_mode)
        self.refresh()

    def current_statuses(self):
        status_value = self.status_filter.currentData()

        if status_value == "CURRENT":
            return [
                "ACTIVE",
                "BREEDING",
                "YOUNG",
            ]

        if status_value == "HISTORY":
            return [
                "ARCHIVED",
                "SOLD",
                "DEAD",
                "CULLED",
            ]

        return [status_value]

    def refresh(self):
        clear_layout(self.content_layout)

        statuses = self.current_statuses()
        sex_value = self.sex_filter.currentData()

        rows = self.service.search(
            term=self.search_input.text().strip(),
            statuses=statuses,
            sex=sex_value,
            include_pedigree=False,
        )

        status_value = self.status_filter.currentData()
        labels = {
            "CURRENT": "Efectiv curent",
            "ACTIVE": "Activ",
            "BREEDING": "Reproducție",
            "YOUNG": "Tineret",
            "HISTORY": "Istoric",
        }
        selected_label = labels.get(
            status_value,
            "Efectiv",
        )

        sex_label = {
            "ALL": "Toate sexele",
            "F": "Femele",
            "M": "Masculi",
        }.get(sex_value, "Toate sexele")

        self.content_layout.addWidget(
            create_card(
                selected_label,
                f"{len(rows)} animale · {sex_label}",
            )
        )

        if not rows:
            self.content_layout.addWidget(
                muted("Nu există rezultate pentru filtrele selectate.")
            )

        if self.view_mode.currentData() == "TABLE":
            columns = ["Cod", "Sex", "Status", "Naștere", "Luni", "Tatuaj", "Rasă", "Linie", "Culoare", "Cușcă", "Greutate kg", "Tată", "Mamă", "Cuib origine"]
            table = QTableWidget(len(rows), len(columns))
            table.setHorizontalHeaderLabels(columns)
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            table.setMinimumHeight(360)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            table.verticalHeader().setVisible(False)
            table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
            for row_index, rabbit in enumerate(rows):
                father = self.db.get(Rabbit, rabbit.father_id) if rabbit.father_id else None
                mother = self.db.get(Rabbit, rabbit.mother_id) if rabbit.mother_id else None
                values = [rabbit.name, rabbit.sex, status_text(rabbit.status), safe_date_text(rabbit.birth_date),
                          age_label(rabbit.birth_date), rabbit.tattoo, rabbit.breed, rabbit.line,
                          rabbit.color, rabbit.cage_code,
                          f"{rabbit.weight_kg:.3f}" if rabbit.weight_kg is not None else "",
                          father.name if father else rabbit.father_name_external,
                          mother.name if mother else rabbit.mother_name_external, rabbit.origin_litter_id]
                for column_index, value in enumerate(values):
                    item = QTableWidgetItem(str(value) if value is not None else "")
                    item.setData(Qt.ItemDataRole.UserRole, rabbit.id)
                    table.setItem(row_index, column_index, item)
            table.cellDoubleClicked.connect(lambda r, c, widget=table: self.open_details(widget.item(r, 0).data(Qt.ItemDataRole.UserRole)))
            self.content_layout.addWidget(muted("Atinge de două ori un rând pentru fișa completă. Glisează orizontal pentru cele 14 coloane."))
            self.content_layout.addWidget(table)
            self.content_layout.addStretch()
            return

        for rabbit in rows:
            lines = [
                f"Vârstă: {age_label(rabbit.birth_date)}",
                (
                    f"{'Femelă' if rabbit.sex == 'F' else 'Mascul'}"
                    f" · {status_text(rabbit.status)}"
                    f" · Cușcă {rabbit.cage_code or '-'}"
                ),
                (
                    f"{rabbit.breed or '-'}"
                    f" · Linie {rabbit.line or '-'}"
                ),
                (
                    f"{rabbit.weight_kg:.3f} kg"
                    if rabbit.weight_kg is not None
                    else "Greutate nespecificată"
                ),
            ]

            if rabbit.tattoo:
                lines.insert(
                    0,
                    f"Tatuaj: {rabbit.tattoo}",
                )

            card_widget = create_clickable_card(
                rabbit.name,
                lines,
                lambda rid=rabbit.id: (
                    self.open_details(rid)
                ),
            )
            self.content_layout.addWidget(card_widget)

        self.content_layout.addStretch()

    def show_current_herd(self):
        set_combo_by_data(
            self.status_filter,
            "CURRENT",
        )
        set_combo_by_data(
            self.sex_filter,
            "ALL",
        )
        self.search_input.clear()
        self.refresh()

    def open_details(self, rabbit_id):
        dialog = RabbitDetailsDialog(
            self.db,
            rabbit_id,
            self.refresh_all_callback,
            self,
        )
        dialog.exec()
        self.refresh()

    def add_rabbit(self):
        dialog = RabbitEditorDialog(
            self.db,
            parent=self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all_callback()


class MatingDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)

        self.db = db
        self.manager = ReproductionManager(db)
        self.genetics = BreedingEngine(db, Rabbit)

        self.setWindowTitle("Montă nouă")
        self.resize(410, 600)

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.male_combo = QComboBox()
        fill_rabbit_combo(
            db,
            self.male_combo,
            sex="M",
            active_only=True,
        )

        self.female_combo = QComboBox()
        fill_rabbit_combo(
            db,
            self.female_combo,
            sex="F",
            active_only=True,
        )

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )
        self.date_edit.setDate(
            QDate.currentDate()
        )

        form.addRow("Mascul", self.male_combo)
        form.addRow("Femelă", self.female_combo)
        form.addRow("Data montei", self.date_edit)

        root.addLayout(form)

        analyze_button = button(
            "Analizează perechea"
        )
        analyze_button.clicked.connect(
            self.analyze
        )
        root.addWidget(analyze_button)

        self.analysis_output = muted(
            "Selectează perechea și rulează analiza."
        )
        root.addWidget(self.analysis_output)

        root.addStretch()

        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

        self.male_combo.currentIndexChanged.connect(
            self.analyze
        )
        self.female_combo.currentIndexChanged.connect(
            self.analyze
        )

        self.analyze()

    def selected_pair(self):
        male_id = self.male_combo.currentData()
        female_id = self.female_combo.currentData()

        male = (
            self.db.get(Rabbit, male_id)
            if male_id is not None
            else None
        )

        female = (
            self.db.get(Rabbit, female_id)
            if female_id is not None
            else None
        )

        return male, female

    def analyze(self):
        male, female = self.selected_pair()

        if not male or not female:
            self.analysis_output.setText(
                "Ai nevoie de un mascul și o femelă activă."
            )
            return

        analysis = self.genetics.compatibility(
            male,
            female,
        )

        self.analysis_output.setText(
            f"{analysis['decision']}\n"
            f"Consangvinizare estimată: "
            f"{analysis['kinship']:.2f}%\n"
            f"Scor: {analysis['score']}\n"
            f"{analysis['reason']}"
        )

    def save(self):
        male, female = self.selected_pair()

        if not male or not female:
            QMessageBox.information(
                self,
                "Montă",
                (
                    "Ai nevoie de cel puțin un mascul "
                    "și o femelă activă."
                ),
            )
            return

        try:
            analysis = self.genetics.compatibility(
                male,
                female,
            )

            if analysis["decision"] == "MONTA NU ESTE PERMISĂ":
                QMessageBox.warning(
                    self,
                    "Montă blocată",
                    (
                        f"{analysis['decision']}\n\n"
                        f"{analysis['reason']}"
                    ),
                )
                return

            if analysis["decision"] == "MONTA NERECOMANDATĂ":
                confirmed = ask_confirmation(
                    self,
                    "Montă nerecomandată",
                    (
                        f"{analysis['reason']}\n\n"
                        "Continui înregistrarea?"
                    ),
                )

                if not confirmed:
                    return

            mating_date = self.date_edit.date().toString(
                "yyyy-MM-dd"
            )

            record = self.manager.register_mating(
                male,
                female,
                mating_date,
            )

            log(
                "MATING_ADD",
                (
                    f"{record.id}|"
                    f"{male.id}|{female.id}|"
                    f"{mating_date}"
                ),
            )
            self.accept()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Reproducție",
                error,
            )


class BirthDialog(QDialog):
    def __init__(self, db, record, parent=None):
        super().__init__(parent)

        self.db = db
        self.record = record
        self.manager = ReproductionManager(db)

        self.setWindowTitle("Înregistrează fătarea")
        self.resize(390, 430)

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )
        self.date_edit.setDate(
            QDate.currentDate()
        )

        self.born_spin = QSpinBox()
        self.born_spin.setRange(1, 50)
        self.born_spin.setValue(
            max(1, int(record.kits_born or 1))
        )

        self.alive_spin = QSpinBox()
        self.alive_spin.setRange(0, 50)
        self.alive_spin.setValue(
            int(record.kits_alive or 0)
        )

        self.notes_input = QTextEdit()
        self.notes_input.setMinimumHeight(90)
        self.notes_input.setPlainText(
            record.notes or ""
        )

        form.addRow("Data fătării", self.date_edit)
        form.addRow("Pui fătați", self.born_spin)
        form.addRow("Pui vii", self.alive_spin)
        form.addRow("Observații", self.notes_input)

        root.addLayout(form)

        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

    def save(self):
        try:
            self.manager.register_birth(
                self.record,
                self.born_spin.value(),
                self.alive_spin.value(),
                self.date_edit.date().toString(
                    "yyyy-MM-dd"
                ),
                self.notes_input.toPlainText().strip(),
            )
            log(
                "BIRTH_REGISTER",
                str(self.record.id),
            )
            self.accept()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Fătare",
                error,
            )


class WeaningDialog(QDialog):
    def __init__(self, db, record, parent=None):
        super().__init__(parent)

        self.db = db
        self.record = record
        self.manager = ReproductionManager(db)

        self.setWindowTitle("Înregistrează înțărcarea")
        self.resize(390, 300)

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )
        self.date_edit.setDate(
            QDate.currentDate()
        )

        self.weaned_spin = QSpinBox()
        self.weaned_spin.setRange(
            0,
            int(record.kits_alive or 0),
        )
        self.weaned_spin.setValue(
            int(
                record.weaned
                if record.weaned is not None
                else record.kits_alive or 0
            )
        )

        form.addRow("Data înțărcării", self.date_edit)
        form.addRow("Pui înțărcați", self.weaned_spin)

        root.addLayout(form)

        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

    def save(self):
        try:
            self.manager.register_weaning(
                self.record,
                self.weaned_spin.value(),
                self.date_edit.date().toString(
                    "yyyy-MM-dd"
                ),
            )
            log(
                "WEANING_REGISTER",
                str(self.record.id),
            )
            self.accept()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Înțărcare",
                error,
            )


class TransferToHerdDialog(QDialog):
    def __init__(self, db, record, parent=None):
        super().__init__(parent)

        self.db = db
        self.record = record
        self.manager = ReproductionManager(db)

        transferred = (
            int(record.transferred_males or 0)
            + int(record.transferred_females or 0)
        )
        self.remaining = max(
            0,
            int(record.weaned or 0) - transferred,
        )

        self.setWindowTitle("Transferă puii în efectiv")
        self.resize(410, 520)

        root = QVBoxLayout(self)

        root.addWidget(
            create_card(
                record.litter_id,
                f"Înțărcați: {int(record.weaned or 0)}",
                f"Transferați deja: {transferred}",
                f"Disponibili pentru transfer: {self.remaining}",
            )
        )

        form = QFormLayout()

        self.males_spin = QSpinBox()
        self.males_spin.setRange(0, self.remaining)
        self.males_spin.valueChanged.connect(
            self.update_limits
        )

        self.females_spin = QSpinBox()
        self.females_spin.setRange(0, self.remaining)
        self.females_spin.valueChanged.connect(
            self.update_limits
        )

        self.cage_input = QLineEdit()
        self.cage_input.setPlaceholderText(
            "Exemplu: TINERET-01"
        )

        self.tattoo_prefix_input = QLineEdit()
        self.tattoo_prefix_input.setPlaceholderText(
            "Exemplu: L26-"
        )

        self.line_input = QLineEdit()
        self.line_input.setPlaceholderText(
            "Implicit: YOUNG"
        )

        form.addRow(
            "Masculi de transferat",
            self.males_spin,
        )
        form.addRow(
            "Femele de transferat",
            self.females_spin,
        )
        form.addRow("Cușcă", self.cage_input)
        form.addRow(
            "Prefix tatuaj",
            self.tattoo_prefix_input,
        )
        form.addRow("Linie", self.line_input)

        root.addLayout(form)

        self.total_label = muted(
            "Total selectat: 0"
        )
        root.addWidget(self.total_label)

        information = muted(
            "Puii vor fi creați cu status TINERET, "
            "data nașterii din fătare, tatăl, mama și "
            "cuibul de origine completate automat."
        )
        information.setWordWrap(True)
        root.addWidget(information)

        root.addStretch()

        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        controls.button(
            QDialogButtonBox.StandardButton.Save
        ).setText("Transferă")
        controls.accepted.connect(self.transfer)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

        if self.remaining <= 0:
            controls.button(
                QDialogButtonBox.StandardButton.Save
            ).setEnabled(False)

    def update_limits(self):
        males = self.males_spin.value()
        females = self.females_spin.value()

        self.males_spin.setMaximum(
            max(0, self.remaining - females)
        )
        self.females_spin.setMaximum(
            max(0, self.remaining - males)
        )

        total = (
            self.males_spin.value()
            + self.females_spin.value()
        )
        self.total_label.setText(
            f"Total selectat: {total} din {self.remaining} disponibili"
        )

    def transfer(self):
        males = self.males_spin.value()
        females = self.females_spin.value()
        total = males + females

        if total <= 0:
            QMessageBox.information(
                self,
                "Transfer pui",
                "Introdu cel puțin un pui pentru transfer.",
            )
            return

        confirmed = ask_confirmation(
            self,
            "Confirmare transfer",
            (
                f"Transferi {total} pui în efectiv?\n\n"
                f"Masculi: {males}\n"
                f"Femele: {females}\n"
                f"Cușcă: {self.cage_input.text().strip() or '-'}"
            ),
        )

        if not confirmed:
            return

        try:
            created = self.manager.transfer_to_herd(
                self.record,
                males,
                females,
                Rabbit,
                cage_code=(
                    self.cage_input.text().strip()
                    or None
                ),
                tattoo_prefix=(
                    self.tattoo_prefix_input.text().strip()
                    or None
                ),
                line=(
                    self.line_input.text().strip()
                    or None
                ),
            )

            created_names = ", ".join(
                rabbit.name for rabbit in created
            )

            log(
                "LITTER_TRANSFER_TO_HERD",
                (
                    f"litter={self.record.litter_id}|"
                    f"males={males}|females={females}|"
                    f"created={created_names}"
                ),
            )

            QMessageBox.information(
                self,
                "Transfer finalizat",
                (
                    f"Au fost creați {len(created)} pui în efectiv.\n\n"
                    f"{created_names}"
                ),
            )
            self.accept()

        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Transfer pui",
                error,
            )


class ReproductionDetailsDialog(QDialog):
    def __init__(
        self,
        db,
        record_id,
        refresh_callback,
        parent=None,
    ):
        super().__init__(parent)

        self.db = db
        self.record_id = record_id
        self.refresh_callback = refresh_callback
        self.manager = ReproductionManager(db)

        self.setWindowTitle("Detalii reproducție")
        self.resize(410, 650)

        self.root = QVBoxLayout(self)
        self.body = QVBoxLayout()
        self.root.addLayout(self.body)
        self.root.addStretch()

        close_button = button("Închide")
        close_button.clicked.connect(self.accept)
        self.root.addWidget(close_button)

        self.refresh()

    def refresh(self):
        clear_layout(self.body)

        record = self.manager.get_record(
            self.record_id
        )

        if not record:
            self.body.addWidget(
                muted("Înregistrarea nu mai există.")
            )
            return

        male = self.db.get(Rabbit, record.male_id)
        female = self.db.get(Rabbit, record.female_id)

        self.body.addWidget(
            title(record.litter_id)
        )

        self.body.addWidget(
            create_card(
                reproduction_status_text(
                    record.status
                ),
                (
                    f"Femelă: "
                    f"{female.name if female else record.female_id}"
                ),
                (
                    f"Mascul: "
                    f"{male.name if male else record.male_id}"
                ),
                f"Montă: {record.mating_date}",
                (
                    "Fătare estimată: "
                    f"{record.expected_birth}"
                ),
                (
                    "Fătare reală: "
                    f"{record.birth_date or '-'}"
                ),
                (
                    f"Născuți: {record.kits_born or 0}"
                    f" · Vii: {record.kits_alive or 0}"
                ),
                (
                    f"Înțărcați: {record.weaned or 0}"
                    f" · Mortalitate: {record.mortality or 0}"
                ),
                (
                    "Transferați: "
                    f"M {record.transferred_males or 0}"
                    f" · F {record.transferred_females or 0}"
                ),
            )
        )

        if record.status in {
            "MONTATA",
            "FATATA",
        }:
            birth_button = button(
                "Înregistrează / corectează fătarea",
                True,
            )
            birth_button.clicked.connect(
                self.register_birth
            )
            self.body.addWidget(birth_button)

        if record.status in {
            "FATATA",
            "INTARCATA",
        }:
            weaning_button = button(
                "Înregistrează / corectează înțărcarea",
                True,
            )
            weaning_button.clicked.connect(
                self.register_weaning
            )
            self.body.addWidget(weaning_button)

        transferred_total = (
            int(record.transferred_males or 0)
            + int(record.transferred_females or 0)
        )
        remaining = max(
            0,
            int(record.weaned or 0) - transferred_total,
        )

        if record.status in {
            "INTARCATA",
            "TRANSFERATI",
        }:
            self.body.addWidget(
                create_card(
                    "Transfer pui în efectiv",
                    f"Înțărcați: {int(record.weaned or 0)}",
                    f"Transferați: {transferred_total}",
                    f"Disponibili: {remaining}",
                )
            )

        if record.status == "INTARCATA" and remaining > 0:
            transfer_button = button(
                "Transferă puii în efectiv",
                True,
            )
            transfer_button.clicked.connect(
                self.transfer_to_herd
            )
            self.body.addWidget(transfer_button)

        if record.status == "TRANSFERATI":
            self.body.addWidget(
                muted(
                    "Toți puii înțărcați au fost transferați în efectiv."
                )
            )

    def register_birth(self):
        record = self.manager.get_record(
            self.record_id
        )

        if not record:
            return

        dialog = BirthDialog(
            self.db,
            record,
            self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.refresh_callback()

    def register_weaning(self):
        record = self.manager.get_record(
            self.record_id
        )

        if not record:
            return

        dialog = WeaningDialog(
            self.db,
            record,
            self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.refresh_callback()

    def transfer_to_herd(self):
        record = self.manager.get_record(
            self.record_id
        )

        if not record:
            QMessageBox.warning(
                self,
                "Transfer pui",
                "Înregistrarea de reproducție nu mai există.",
            )
            return

        dialog = TransferToHerdDialog(
            self.db,
            record,
            self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.db.expire_all()
            self.refresh()
            self.refresh_callback()


class ReproductionPage(BaseScrollPage):
    def __init__(self, db, refresh_all_callback):
        super().__init__("Reproducție")

        self.db = db
        self.refresh_all_callback = refresh_all_callback
        self.manager = ReproductionManager(db)

        add_button = button("+ Montă", True)
        add_button.clicked.connect(self.add_mating)
        self.root.insertWidget(1, add_button)

        self.status_filter = QComboBox()
        self.status_filter.addItem("Toate", "ALL")
        self.status_filter.addItem("Fătări în 7 zile", "DUE")
        self.status_filter.addItem("Fătări întârziate", "OVERDUE")
        self.status_filter.addItem("Montate", "MONTATA")
        self.status_filter.addItem("Fătate", "FATATA")
        self.status_filter.addItem(
            "Înțărcate",
            "INTARCATA",
        )
        self.status_filter.addItem(
            "Transferate",
            "TRANSFERATI",
        )
        self.status_filter.currentIndexChanged.connect(
            self.refresh
        )

        self.root.insertWidget(
            2,
            self.status_filter,
        )
        self.root.insertWidget(3, muted(
            "Calendarul zilnic este disponibil în Mai mult > Calendar reproducție."
        ))

        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)

        selected_status = (
            self.status_filter.currentData()
        )

        rows = self.manager.all_records()

        if selected_status in ("DUE", "OVERDUE"):
            subset = (self.manager.due_soon_records(days=7) if selected_status == "DUE"
                      else self.manager.overdue_records())
            ids = {r.id for r in subset}
            rows = [r for r in rows if r.id in ids]
        elif selected_status != "ALL":
            rows = [r for r in rows if r.status == selected_status]

        if not rows:
            self.content_layout.addWidget(
                muted("Nu există înregistrări.")
            )

        today = date.today()

        for record in rows:
            male = self.db.get(
                Rabbit,
                record.male_id,
            )
            female = self.db.get(
                Rabbit,
                record.female_id,
            )

            due_text = (
                f"Fătare estimată: "
                f"{record.expected_birth}"
            )

            if (
                record.status == "MONTATA"
                and record.expected_birth
            ):
                try:
                    difference = (
                        date.fromisoformat(
                            str(record.expected_birth)[:10]
                        )
                        - today
                    ).days

                    if difference < 0:
                        due_text += (
                            f" · Întârziere "
                            f"{abs(difference)} zile"
                        )
                    elif difference == 0:
                        due_text += " · Astăzi"
                    else:
                        due_text += (
                            f" · În {difference} zile"
                        )
                except ValueError:
                    pass

            card_widget = create_clickable_card(
                (
                    f"{record.litter_id}"
                    f" · "
                    f"{reproduction_status_text(record.status)}"
                ),
                [
                    (
                        f"{female.name if female else record.female_id}"
                        f" × "
                        f"{male.name if male else record.male_id}"
                    ),
                    f"Montă: {record.mating_date}",
                    due_text,
                    (f"Zile puii: {age_in_days(record.birth_date)}"
                     if age_in_days(record.birth_date) is not None
                     else "Zile puii: -"),
                    f"Luni puii: {age_label(record.birth_date)}",
                    (
                        f"Născuți: {record.kits_born or 0}"
                        f" · Vii: {record.kits_alive or 0}"
                        f" · Înțărcați: {record.weaned or 0}"
                    ),
                ],
                lambda rid=record.id: (
                    self.open_details(rid)
                ),
            )

            self.content_layout.addWidget(card_widget)

        self.content_layout.addStretch()

    def add_mating(self):
        dialog = MatingDialog(
            self.db,
            self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all_callback()

    def open_details(self, record_id):
        dialog = ReproductionDetailsDialog(
            self.db,
            record_id,
            self.refresh_all_callback,
            self,
        )
        dialog.exec()
        self.refresh()


class ReproductionCalendarPage(BaseScrollPage):
    """Calendar de reproducție, exclusiv informativ, din datele deja salvate."""
    def __init__(self, db):
        super().__init__("Calendar reproducție")
        self.db = db
        self.manager = ReproductionManager(db)
        self.calendar = QCalendarWidget()
        self.calendar.setGridVisible(True)
        self.calendar.setMinimumHeight(300)
        self.calendar.selectionChanged.connect(self.refresh)
        self.calendar.currentPageChanged.connect(self.mark_days)
        self.root.insertWidget(1, self.calendar)
        self.refresh()

    def mark_days(self, *_):
        year, month = self.calendar.yearShown(), self.calendar.monthShown()
        for day in range(1, 32):
            d = QDate(year, month, day)
            if d.isValid():
                self.calendar.setDateTextFormat(d, QTextCharFormat())
        colors = {"mating_date": "#2469bb", "expected_birth": "#cc8013", "birth_date": "#168451"}
        for record in self.manager.all_records():
            for field, color in colors.items():
                value = getattr(record, field, None)
                d = QDate.fromString(str(value)[:10], "yyyy-MM-dd") if value else QDate()
                if d.isValid() and d.year() == year and d.month() == month:
                    fmt = QTextCharFormat()
                    fmt.setBackground(QColor(color))
                    fmt.setForeground(QColor("#ffffff"))
                    fmt.setFontWeight(QFont.Weight.Bold)
                    self.calendar.setDateTextFormat(d, fmt)

    def refresh(self):
        self.mark_days()
        clear_layout(self.content_layout)
        selected = self.calendar.selectedDate().toString("yyyy-MM-dd")
        records = self.manager.all_records()
        events = []
        for record in records:
            for field, label in (
                ("mating_date", "Montă"),
                ("expected_birth", "Fătare estimată"),
                ("birth_date", "Fătare reală"),
            ):
                value = getattr(record, field, None)
                if value and str(value)[:10] == selected:
                    events.append((record, label))
        self.content_layout.addWidget(create_card(
            "Ziua selectată", selected, f"Evenimente: {len(events)}"
        ))
        if not events:
            self.content_layout.addWidget(muted("Nu există evenimente în această zi."))
        for record, label in events:
            female = self.db.get(Rabbit, record.female_id) if record.female_id else None
            male = self.db.get(Rabbit, record.male_id) if record.male_id else None
            self.content_layout.addWidget(create_clickable_card(
                f"{label}: {record.litter_id}",
                [f"Mamă: {female.name if female else record.female_id}",
                 f"Tată: {male.name if male else record.male_id}",
                 f"Status: {reproduction_status_text(record.status)}"],
                lambda rid=record.id: self.open_record(rid),
            ))
        self.content_layout.addStretch()

    def open_record(self, record_id):
        dialog = ReproductionDetailsDialog(self.db, record_id, self.refresh, self)
        dialog.exec()
        self.refresh()


class LittersPage(BaseScrollPage):
    """Listă separată de cuiburi, cu vârsta puilor calculată automat."""
    def __init__(self, db):
        super().__init__("Cuiburi")
        self.db = db
        self.manager = ReproductionManager(db)
        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)
        records = [r for r in self.manager.all_records() if r.birth_date]
        self.content_layout.addWidget(muted(f"Cuiburi cu fătare înregistrată: {len(records)}"))
        columns = ["Cuib", "Mamă", "Tată", "Data fătării", "Pui vii", "Zile puii", "Luni puii", "Status"]
        table = QTableWidget(len(records), len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setMinimumHeight(380)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        table.verticalHeader().setVisible(False)
        for row, record in enumerate(records):
            male = self.db.get(Rabbit, record.male_id)
            female = self.db.get(Rabbit, record.female_id)
            values = [record.litter_id, female.name if female else record.female_id,
                      male.name if male else record.male_id, safe_date_text(record.birth_date),
                      record.kits_alive or 0,
                      age_in_days(record.birth_date), age_label(record.birth_date),
                      reproduction_status_text(record.status)]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value) if value is not None else "-")
                item.setData(Qt.ItemDataRole.UserRole, record.id)
                table.setItem(row, col, item)
        table.cellDoubleClicked.connect(lambda row, col, widget=table: self.open_record(widget.item(row, 0).data(Qt.ItemDataRole.UserRole)))
        self.content_layout.addWidget(muted("Glisează orizontal pentru toate coloanele; atinge de două ori pentru administrarea cuibului."))
        self.content_layout.addWidget(table)
        self.content_layout.addStretch()

    def open_record(self, record_id):
        dialog = ReproductionDetailsDialog(self.db, record_id, self.refresh, self)
        dialog.exec()
        self.refresh()


class PedigreeDialog(QDialog):
    def __init__(
        self,
        db,
        rabbit,
        parent=None,
    ):
        super().__init__(parent)

        self.db = db
        self.rabbit = rabbit
        self.engine = PedigreeEngine(db, Rabbit)

        self.setWindowTitle(
            f"Pedigree · {rabbit.name}"
        )
        self.resize(410, 700)

        root = QVBoxLayout(self)
        root.addWidget(
            title(f"Pedigree · {rabbit.name}")
        )

        area = QScrollArea()
        area.setWidgetResizable(True)

        body = QWidget()
        self.body_layout = QVBoxLayout(body)

        tree = self.engine.build_tree(
            rabbit.id,
            generations=4,
        )
        self.add_tree_node(
            tree,
            "Iepure",
            0,
        )
        self.body_layout.addStretch()

        area.setWidget(body)
        root.addWidget(area, 1)

        close_button = button("Închide")
        close_button.clicked.connect(self.accept)
        root.addWidget(close_button)

    def add_tree_node(
        self,
        node,
        relationship,
        depth,
    ):
        if not node:
            return

        name = node.get("name") or "-"
        prefix = "   " * depth

        self.body_layout.addWidget(
            create_card(
                f"{prefix}{relationship}",
                name,
            )
        )

        self.add_tree_node(
            node.get("father"),
            "Tată",
            depth + 1,
        )
        self.add_tree_node(
            node.get("mother"),
            "Mamă",
            depth + 1,
        )


class GeneticsPage(QWidget):
    def __init__(self, db):
        super().__init__()

        self.db = db
        self.engine = BreedingEngine(db, Rabbit)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 8)
        root.setSpacing(10)

        root.addWidget(title("Genetică"))

        pair_title = QLabel("Analiză pereche")
        pair_title.setStyleSheet(
            "font-size:18px;"
            "font-weight:700;"
        )
        root.addWidget(pair_title)

        form = QFormLayout()

        self.male_combo = QComboBox()
        self.female_combo = QComboBox()

        form.addRow("Mascul", self.male_combo)
        form.addRow("Femelă", self.female_combo)

        root.addLayout(form)

        analyze_button = button(
            "Analizează perechea",
            True,
        )
        analyze_button.clicked.connect(self.analyze)
        root.addWidget(analyze_button)

        self.result = muted(
            "Selectează o pereche."
        )
        root.addWidget(self.result)

        recommendations_title = QLabel(
            "Recomandări"
        )
        recommendations_title.setStyleSheet(
            "font-size:18px;"
            "font-weight:700;"
        )
        root.addWidget(recommendations_title)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.area.setMinimumHeight(280)

        self.body = QWidget()
        self.recommendations_layout = QVBoxLayout(
            self.body
        )
        self.area.setWidget(self.body)

        root.addWidget(self.area, 1)

        pedigree_title = QLabel(
            "Arbore genealogic"
        )
        pedigree_title.setStyleSheet(
            "font-size:18px;"
            "font-weight:700;"
            "margin-top:8px;"
        )
        root.addWidget(pedigree_title)

        pedigree_form = QFormLayout()
        self.pedigree_rabbit_combo = QComboBox()
        pedigree_form.addRow(
            "Iepure",
            self.pedigree_rabbit_combo,
        )
        root.addLayout(pedigree_form)

        pedigree_button = button("Vezi pedigree")
        pedigree_button.clicked.connect(
            self.show_pedigree
        )
        root.addWidget(pedigree_button)

        wright_button = button("Coeficient Wright individual")
        wright_button.clicked.connect(self.analyze_individual_wright)
        root.addWidget(wright_button)
        self.wright_result = muted("Selectează un iepure și calculează coeficientul Wright.")
        self.wright_result.setWordWrap(True)
        root.addWidget(self.wright_result)

        self.refresh()

    def fill_pedigree_combo(self, selected_id=None):
        self.pedigree_rabbit_combo.blockSignals(True)
        self.pedigree_rabbit_combo.clear()
        self.pedigree_rabbit_combo.addItem(
            "Selectează iepurele",
            None,
        )

        rabbits = (
            self.db.query(Rabbit)
            .order_by(Rabbit.name)
            .all()
        )

        for rabbit in rabbits:
            label = rabbit.name
            details = []

            if rabbit.tattoo:
                details.append(rabbit.tattoo)

            details.append(status_text(rabbit.status))

            if rabbit.sex == "F":
                details.append("Femelă")
            elif rabbit.sex == "M":
                details.append("Mascul")

            if details:
                label += " · " + " · ".join(details)

            self.pedigree_rabbit_combo.addItem(
                label,
                rabbit.id,
            )

        if selected_id is not None:
            set_combo_by_data(
                self.pedigree_rabbit_combo,
                selected_id,
            )

        self.pedigree_rabbit_combo.blockSignals(False)

    def refresh(self):
        selected_male = self.male_combo.currentData()
        selected_female = self.female_combo.currentData()
        selected_pedigree = (
            self.pedigree_rabbit_combo.currentData()
        )

        fill_rabbit_combo(
            self.db,
            self.male_combo,
            sex="M",
            active_only=True,
            selected_id=selected_male,
        )

        fill_rabbit_combo(
            self.db,
            self.female_combo,
            sex="F",
            active_only=True,
            selected_id=selected_female,
        )

        self.fill_pedigree_combo(
            selected_id=selected_pedigree,
        )

        self.analyze()

    def analyze(self):
        clear_layout(self.recommendations_layout)

        male_id = self.male_combo.currentData()
        female_id = self.female_combo.currentData()

        male = (
            self.db.get(Rabbit, male_id)
            if male_id is not None
            else None
        )

        female = (
            self.db.get(Rabbit, female_id)
            if female_id is not None
            else None
        )

        if not male:
            self.result.setText(
                "Nu există mascul activ disponibil."
            )
            self.recommendations_layout.addStretch()
            return

        if female:
            analysis = self.engine.compatibility(
                male,
                female,
            )

            warnings = analysis.get("warnings") or []
            common = analysis.get("common") or []

            details = [
                analysis["decision"],
                (
                    "Consangvinizare estimată: "
                    f"{analysis['kinship']:.2f}%"
                ),
                f"Scor: {analysis['score']}",
                analysis["reason"],
            ]

            if warnings:
                details.append(
                    "Avertizări: "
                    + ", ".join(
                        str(item)
                        for item in warnings
                    )
                )

            if common:
                details.append(
                    "Strămoși comuni: "
                    + ", ".join(
                        item.name
                        for item in common[:8]
                    )
                )

            self.result.setText(
                "\n".join(details)
            )
        else:
            self.result.setText(
                "Selectează o femelă pentru analiza perechii."
            )

        recommendations = self.engine.top_females(
            male,
            limit=10,
        )

        for index, row in enumerate(
            recommendations,
            start=1,
        ):
            female_item = row["female"]

            card_widget = create_clickable_card(
                f"{index}. {female_item.name}",
                [
                    (
                        f"{row['kinship']:.2f}%"
                        f" · {row['decision']}"
                    ),
                    row["reason"],
                    "Apasă pentru selectare",
                ],
                lambda rid=female_item.id: (
                    self.select_female(rid)
                ),
            )

            self.recommendations_layout.addWidget(
                card_widget
            )

        if not recommendations:
            self.recommendations_layout.addWidget(
                muted(
                    "Nu există femele disponibile "
                    "pentru recomandări."
                )
            )

        self.recommendations_layout.addStretch()

    def select_female(self, rabbit_id):
        set_combo_by_data(
            self.female_combo,
            rabbit_id,
        )
        self.analyze()

    def analyze_individual_wright(self):
        rabbit_id = self.pedigree_rabbit_combo.currentData()
        if rabbit_id is None:
            self.wright_result.setText("Selectează mai întâi un iepure.")
            return
        rabbit = self.db.get(Rabbit, rabbit_id)
        if rabbit is None:
            self.wright_result.setText("Iepurele nu mai există în baza de date.")
            return
        try:
            from backend.genetics.pedigree_engine import PedigreeEngine
            coefficient = PedigreeEngine(self.db, Rabbit).calculate_wright(rabbit)
            self.wright_result.setText(
                f"{rabbit.name}: coeficient Wright = {coefficient:.2f}% "
                "(calculat din relațiile genealogice înregistrate). "
                "Strămoșii necunoscuți pot limita interpretarea."
            )
        except Exception as error:
            message_error(self, "Analiză Wright", error)

    def show_pedigree(self):
        rabbit_id = (
            self.pedigree_rabbit_combo.currentData()
        )

        if rabbit_id is None:
            QMessageBox.information(
                self,
                "Pedigree",
                "Selectează iepurele pentru care vrei să vezi arborele genealogic.",
            )
            return

        rabbit = self.db.get(
            Rabbit,
            rabbit_id,
        )

        if not rabbit:
            QMessageBox.warning(
                self,
                "Pedigree",
                "Iepurele selectat nu mai există în baza de date.",
            )
            self.fill_pedigree_combo()
            return

        dialog = PedigreeDialog(
            self.db,
            rabbit,
            self,
        )
        dialog.exec()


class HealthEditorDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)

        self.db = db
        self.manager = HealthManager(db)

        self.setWindowTitle(
            "Eveniment medical nou"
        )
        self.resize(410, 600)

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.rabbit_combo = QComboBox()
        fill_rabbit_combo(
            db,
            self.rabbit_combo,
            active_only=False,
        )

        self.type_combo = QComboBox()
        self.type_combo.addItems(
            [
                "Vaccin",
                "Tratament",
                "Control",
                "Deparazitare",
                "Intervenție",
                "Altul",
            ]
        )

        self.status_combo = QComboBox()
        self.status_combo.addItem(
            "Efectuat",
            "EFECTUAT",
        )
        self.status_combo.addItem(
            "Planificat",
            "PLANIFICAT",
        )

        self.event_date = QDateEdit()
        self.event_date.setCalendarPopup(True)
        self.event_date.setDisplayFormat(
            "yyyy-MM-dd"
        )
        self.event_date.setDate(
            QDate.currentDate()
        )

        self.product_input = QLineEdit()
        self.dose_input = QLineEdit()

        self.next_due_input = QLineEdit()
        self.next_due_input.setPlaceholderText(
            "AAAA-LL-ZZ sau gol"
        )

        self.notes_input = QTextEdit()
        self.notes_input.setMinimumHeight(100)

        form.addRow("Iepure", self.rabbit_combo)
        form.addRow("Tip", self.type_combo)
        form.addRow("Status", self.status_combo)
        form.addRow("Data", self.event_date)
        form.addRow("Produs", self.product_input)
        form.addRow("Doză", self.dose_input)
        form.addRow(
            "Următoarea dată",
            self.next_due_input,
        )
        form.addRow("Observații", self.notes_input)

        root.addLayout(form)

        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

    def save(self):
        rabbit_id = self.rabbit_combo.currentData()

        if not rabbit_id:
            QMessageBox.information(
                self,
                "Sănătate",
                "Selectează un iepure.",
            )
            return

        try:
            record = self.manager.add(
                rabbit_id=rabbit_id,
                event_type=self.type_combo.currentText(),
                event_date=(
                    self.event_date.date().toString(
                        "yyyy-MM-dd"
                    )
                ),
                product=(
                    self.product_input.text().strip()
                ),
                dose=self.dose_input.text().strip(),
                next_due=(
                    self.next_due_input.text().strip()
                    or None
                ),
                notes=(
                    self.notes_input
                    .toPlainText()
                    .strip()
                ),
                event_status=(
                    self.status_combo.currentData()
                ),
            )

            log(
                "HEALTH_ADD",
                f"{record.id}|{rabbit_id}",
            )
            self.accept()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Sănătate",
                error,
            )


class HealthPage(BaseScrollPage):
    def __init__(self, db, refresh_all_callback):
        super().__init__("Sănătate")

        self.db = db
        self.refresh_all_callback = refresh_all_callback
        self.manager = HealthManager(db)

        add_button = button(
            "+ Eveniment medical",
            True,
        )
        add_button.clicked.connect(
            self.add_event
        )
        self.root.insertWidget(1, add_button)
        self.health_search = QLineEdit()
        self.health_search.setPlaceholderText("Caută iepure, tratament, vaccin, produs...")
        self.health_search.textChanged.connect(self.refresh)
        self.root.insertWidget(2, self.health_search)
        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)

        due_rows = self.manager.due(days=30)

        if due_rows:
            self.content_layout.addWidget(
                QLabel("De rezolvat")
            )

            for record, difference in due_rows:
                rabbit = self.db.get(
                    Rabbit,
                    record.rabbit_id,
                )

                if difference < 0:
                    due_text = (
                        f"Restant {abs(difference)} zile"
                    )
                elif difference == 0:
                    due_text = "Scadent astăzi"
                else:
                    due_text = (
                        f"Scadent în {difference} zile"
                    )

                self.content_layout.addWidget(
                    create_card(
                        (
                            rabbit.name
                            if rabbit
                            else record.rabbit_id
                        ),
                        record.event_type,
                        due_text,
                        (
                            f"{record.product or ''}"
                            f" {record.dose or ''}"
                        ).strip(),
                    )
                )

        self.content_layout.addWidget(
            QLabel("Istoric")
        )

        rows = self.manager.all()
        term = self.health_search.text().strip().casefold()
        if term:
            rows = [record for record in rows if term in " ".join([
                str(getattr(record, "event_type", "") or ""),
                str(getattr(record, "product", "") or ""),
                str(getattr(record, "notes", "") or ""),
                str(getattr(self.db.get(Rabbit, record.rabbit_id), "name", "") or ""),
            ]).casefold()]

        if not rows:
            self.content_layout.addWidget(
                muted(
                    "Nu există evenimente medicale."
                )
            )

        for record in rows:
            rabbit = self.db.get(
                Rabbit,
                record.rabbit_id,
            )

            self.content_layout.addWidget(
                create_card(
                    (
                        f"{record.event_date}"
                        f" · {record.event_type}"
                    ),
                    (
                        f"{rabbit.name if rabbit else record.rabbit_id}"
                        f" · {record.event_status}"
                    ),
                    (
                        f"{record.product or '-'}"
                        f" · {record.dose or '-'}"
                    ),
                    (
                        "Scadență: "
                        f"{record.next_due or '-'}"
                    ),
                )
            )

        self.content_layout.addStretch()

    def add_event(self):
        dialog = HealthEditorDialog(
            self.db,
            self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all_callback()


class CagesPage(BaseScrollPage):
    def __init__(self, db):
        super().__init__("Cuști")

        self.db = db
        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)

        grouped = {}

        rows = (
            self.db.query(Rabbit)
            .filter(
                Rabbit.status.in_(ACTIVE_STATUSES)
            )
            .all()
        )

        for rabbit in rows:
            grouped.setdefault(
                rabbit.cage_code or "NEALOCAT",
                [],
            ).append(rabbit)

        if not grouped:
            self.content_layout.addWidget(
                muted("Nu există cuști ocupate.")
            )

        for cage_code, rabbits in sorted(
            grouped.items()
        ):
            self.content_layout.addWidget(
                create_card(
                    cage_code,
                    ", ".join(
                        rabbit.name
                        for rabbit in rabbits
                    ),
                    (
                        f"Total: {len(rabbits)}"
                        f" · Masculi: "
                        f"{sum(r.sex == 'M' for r in rabbits)}"
                        f" · Femele: "
                        f"{sum(r.sex == 'F' for r in rabbits)}"
                    ),
                )
            )

        self.content_layout.addStretch()


class WeightPage(BaseScrollPage):
    def __init__(self, db, refresh_all_callback):
        super().__init__("Greutate")

        self.db = db
        self.refresh_all_callback = refresh_all_callback

        form = QFormLayout()

        self.rabbit_combo = QComboBox()
        fill_rabbit_combo(
            db,
            self.rabbit_combo,
            active_only=False,
        )

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )
        self.date_edit.setDate(
            QDate.currentDate()
        )

        self.weight_input = QDoubleSpinBox()
        self.weight_input.setRange(0.001, 30)
        self.weight_input.setDecimals(3)
        self.weight_input.setSuffix(" kg")

        self.notes_input = QLineEdit()

        form.addRow("Iepure", self.rabbit_combo)
        form.addRow("Data", self.date_edit)
        form.addRow("Greutate", self.weight_input)
        form.addRow("Observații", self.notes_input)

        self.root.insertLayout(1, form)

        save_button = button(
            "Salvează greutatea",
            True,
        )
        save_button.clicked.connect(self.save)
        self.root.insertWidget(2, save_button)

        self.refresh()

    def refresh(self):
        selected_id = self.rabbit_combo.currentData()

        fill_rabbit_combo(
            self.db,
            self.rabbit_combo,
            active_only=False,
            selected_id=selected_id,
        )

        clear_layout(self.content_layout)

        rabbit_id = self.rabbit_combo.currentData()

        if rabbit_id:
            records = (
                self.db.query(WeightRecord)
                .filter(
                    WeightRecord.rabbit_id
                    == rabbit_id
                )
                .order_by(
                    WeightRecord.measured_on.desc()
                )
                .limit(20)
                .all()
            )

            for record in records:
                self.content_layout.addWidget(
                    create_card(
                        record.measured_on,
                        f"{record.weight_kg:.3f} kg",
                        record.notes or "",
                    )
                )

        self.content_layout.addStretch()

    def save(self):
        rabbit_id = self.rabbit_combo.currentData()

        if not rabbit_id:
            return

        try:
            value = self.weight_input.value()

            record = WeightRecord(
                rabbit_id=rabbit_id,
                measured_on=(
                    self.date_edit.date().toString(
                        "yyyy-MM-dd"
                    )
                ),
                weight_kg=value,
                notes=(
                    self.notes_input.text().strip()
                    or None
                ),
            )

            rabbit = self.db.get(
                Rabbit,
                rabbit_id,
            )

            self.db.add(record)
            rabbit.weight_kg = value
            self.db.commit()

            log(
                "WEIGHT_ADD",
                f"{rabbit_id}|{value}",
            )

            QMessageBox.information(
                self,
                "Greutate",
                "Greutatea a fost salvată.",
            )

            self.refresh_all_callback()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Greutate",
                error,
            )


class FinanceEditorDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)

        self.db = db

        self.setWindowTitle(
            "Operațiune financiară"
        )
        self.resize(400, 520)

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.direction_combo = QComboBox()
        self.direction_combo.addItem(
            "Venit",
            "VENIT",
        )
        self.direction_combo.addItem(
            "Cheltuială",
            "CHELTUIALA",
        )

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )
        self.date_edit.setDate(
            QDate.currentDate()
        )

        self.category_input = QLineEdit()

        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0.01, 100000000)
        self.amount_input.setDecimals(2)
        self.amount_input.setSuffix(" lei")

        self.rabbit_combo = QComboBox()
        fill_rabbit_combo(
            db,
            self.rabbit_combo,
            include_empty=True,
        )

        self.notes_input = QTextEdit()
        self.notes_input.setMinimumHeight(100)

        form.addRow(
            "Tip",
            self.direction_combo,
        )
        form.addRow("Data", self.date_edit)
        form.addRow(
            "Categorie",
            self.category_input,
        )
        form.addRow("Valoare", self.amount_input)
        form.addRow(
            "Iepure asociat",
            self.rabbit_combo,
        )
        form.addRow("Observații", self.notes_input)

        root.addLayout(form)

        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

    def save(self):
        category = self.category_input.text().strip()

        if not category:
            QMessageBox.information(
                self,
                "Finanțe",
                "Categoria este obligatorie.",
            )
            return

        try:
            record = FinancialRecord(
                entry_date=(
                    self.date_edit.date().toString(
                        "yyyy-MM-dd"
                    )
                ),
                category=category,
                direction=(
                    self.direction_combo.currentData()
                ),
                amount=self.amount_input.value(),
                rabbit_id=(
                    self.rabbit_combo.currentData()
                ),
                notes=(
                    self.notes_input
                    .toPlainText()
                    .strip()
                    or None
                ),
            )

            self.db.add(record)
            self.db.commit()

            log(
                "FINANCE_ADD",
                (
                    f"{record.direction}|"
                    f"{record.amount}"
                ),
            )
            self.accept()
        except Exception as error:
            self.db.rollback()
            message_error(
                self,
                "Finanțe",
                error,
            )


class FinancePage(BaseScrollPage):
    def __init__(self, db, refresh_all_callback):
        super().__init__("Finanțe")

        self.db = db
        self.refresh_all_callback = refresh_all_callback

        add_button = button(
            "+ Operațiune",
            True,
        )
        add_button.clicked.connect(
            self.add_record
        )
        self.root.insertWidget(1, add_button)

        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)

        rows = (
            self.db.query(FinancialRecord)
            .order_by(
                FinancialRecord.entry_date.desc(),
                FinancialRecord.id.desc(),
            )
            .limit(100)
            .all()
        )

        income = sum(
            float(row.amount or 0)
            for row in rows
            if row.direction == "VENIT"
        )
        costs = sum(
            float(row.amount or 0)
            for row in rows
            if row.direction == "CHELTUIALA"
        )

        self.content_layout.addWidget(
            create_card(
                "Sumar înregistrări afișate",
                f"Venituri: {income:.2f} lei",
                f"Cheltuieli: {costs:.2f} lei",
                f"Sold: {income - costs:+.2f} lei",
            )
        )

        for record in rows:
            rabbit = (
                self.db.get(
                    Rabbit,
                    record.rabbit_id,
                )
                if record.rabbit_id
                else None
            )

            self.content_layout.addWidget(
                create_card(
                    (
                        f"{record.entry_date}"
                        f" · {record.direction}"
                    ),
                    (
                        f"{record.category}"
                        f" · {record.amount:.2f} lei"
                    ),
                    (
                        f"Iepure: {rabbit.name}"
                        if rabbit
                        else None
                    ),
                    record.notes or "",
                )
            )

        self.content_layout.addStretch()

    def add_record(self):
        dialog = FinanceEditorDialog(
            self.db,
            self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all_callback()


class ExcelImportWorker(QObject):
    finished = Signal(dict)
    failed = Signal(str)

    def __init__(self, path_value):
        super().__init__()
        self.path_value = str(path_value)

    def run(self):
        db = SessionLocal()
        try:
            from backend.import_export.excel_importer import RabbitExcelImporter
            local_path = materialize_document(
                self.path_value,
                ".xlsx",
            )
            result = RabbitExcelImporter(db).import_file(local_path)
            self.finished.emit({
                "processed": int(result.processed or 0),
                "created": int(result.created or 0),
                "updated": int(result.updated or 0),
                "pedigree_created": int(result.pedigree_created or 0),
                "pedigree_linked": int(result.pedigree_linked or 0),
                "errors": [(int(line), str(message)) for line, message in (result.errors or [])],
                "warnings": [str(item) for item in (result.warnings or [])],
            })
        except Exception as error:
            try:
                db.rollback()
            except Exception:
                pass
            self.failed.emit(f"{type(error).__name__}: {error}")
        finally:
            db.close()


class DataToolsPage(BaseScrollPage):
    def __init__(
        self,
        db,
        prepare_restore_callback,
        refresh_all_callback,
    ):
        super().__init__("Date / Backup / Import / Export")

        self.db = db
        self.prepare_restore_callback = (
            prepare_restore_callback
        )
        self.refresh_all_callback = refresh_all_callback
        self.excel_import_thread = None
        self.excel_import_worker = None
        self.import_excel_button = None

        self.status_output = muted(
            "Baza de date este disponibilă."
        )
        self.root.insertWidget(
            1,
            self.status_output,
        )

        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)

        self.content_layout.addWidget(
            QLabel("Baza de date")
        )

        actions = [
            (
                "Backup intern acum",
                self.backup_database,
                True,
            ),
            (
                "Importă / restaurează baza SQLite",
                self.restore_database,
                False,
            ),
            (
                "Exportă baza SQLite",
                self.export_database,
                False,
            ),
        ]

        for text_value, callback, primary in actions:
            action_button = button(
                text_value,
                primary,
            )
            action_button.clicked.connect(callback)
            self.content_layout.addWidget(action_button)

        self.content_layout.addWidget(
            QLabel("Excel")
        )

        self.import_excel_button = button(
            "Importă efectiv + pedigree Excel"
        )
        self.import_excel_button.clicked.connect(
            self.import_excel
        )
        self.import_excel_button.setEnabled(
            self.excel_import_thread is None
        )
        self.content_layout.addWidget(
            self.import_excel_button
        )

        export_excel_button = button(
            "Exportă efectiv + pedigree Excel"
        )
        export_excel_button.clicked.connect(
            self.export_excel
        )
        self.content_layout.addWidget(
            export_excel_button
        )

        self.content_layout.addWidget(
            QLabel("Rapoarte")
        )

        pdf_button = button(
            "Generează raport PDF"
        )
        pdf_button.clicked.connect(
            self.export_pdf
        )
        self.content_layout.addWidget(pdf_button)

        self.content_layout.addWidget(
            create_card(
                "Diagnostic",
                f"Versiune aplicație: {APP_VERSION}",
                "Bază de date: disponibilă",
                (
                    "Excel și PDF sunt încărcate "
                    "numai când sunt utilizate."
                ),
            )
        )

        self.content_layout.addStretch()

    def set_status(self, text_value):
        self.status_output.setText(text_value)

    def backup_database(self):
        try:
            self.db.commit()

            destination = (
                backup_dir()
                / (
                    "rabbit_gestione_"
                    f"{datetime.now():%Y%m%d_%H%M%S}.db"
                )
            )

            shutil.copy2(
                database_path(),
                destination,
            )

            log(
                "DATABASE_BACKUP",
                str(destination),
            )

            self.set_status(
                f"Backup intern creat:\n{destination}"
            )
        except Exception as error:
            self.db.rollback()
            self.set_status(
                f"EROARE BACKUP: {error}"
            )

    def export_database(self):
        try:
            self.db.commit()

            source = temp_file(
                "rabbit_gestione_v14.db"
            )

            shutil.copy2(
                database_path(),
                source,
            )

            destination = save_document(
                self,
                source,
                "Salvează baza de date",
                "SQLite DB (*.db)",
                source.name,
            )

            if destination:
                log(
                    "DATABASE_EXPORT",
                    destination,
                )
                self.set_status(
                    f"Baza a fost exportată:\n{destination}"
                )
            else:
                self.set_status(
                    "Exportul bazei a fost anulat."
                )
        except Exception as error:
            self.set_status(
                f"EROARE EXPORT DB: {error}"
            )

    def validate_database_file(self, path_value):
        path = Path(path_value)

        if not path.is_file():
            raise ValueError(
                "Fișierul selectat nu există."
            )

        connection = sqlite3.connect(
            str(path)
        )

        try:
            integrity = connection.execute(
                "PRAGMA integrity_check"
            ).fetchone()

            if (
                not integrity
                or str(integrity[0]).lower() != "ok"
            ):
                raise ValueError(
                    "Fișierul nu trece verificarea "
                    "SQLite integrity_check."
                )

            tables = {
                row[0]
                for row in connection.execute(
                    (
                        "SELECT name "
                        "FROM sqlite_master "
                        "WHERE type='table'"
                    )
                ).fetchall()
            }

            required_tables = {
                "rabbits",
                "reproduction_records",
            }

            missing = required_tables - tables

            if missing:
                raise ValueError(
                    "Baza selectată nu este compatibilă. "
                    "Lipsesc tabelele: "
                    + ", ".join(sorted(missing))
                )
        finally:
            connection.close()

    def restore_database(self):
        selected = open_document(
            self,
            "Selectează baza SQLite",
            "SQLite DB (*.db);;Toate fișierele (*)",
            ".db",
        )

        if not selected:
            self.set_status(
                "Importul bazei a fost anulat."
            )
            return

        try:
            self.validate_database_file(selected)

            confirmed = ask_confirmation(
                self,
                "Restaurare bază de date",
                (
                    "Baza curentă va fi salvată automat "
                    "în backup înainte de restaurare.\n\n"
                    "După restaurare, aplicația se va închide. "
                    "Redeschide aplicația pentru a încărca "
                    "noua bază.\n\n"
                    "Continui?"
                ),
            )

            if not confirmed:
                self.set_status(
                    "Restaurarea bazei a fost anulată."
                )
                return

            current_path = database_path()

            backup_path = (
                backup_dir()
                / (
                    "rabbit_gestione_"
                    "before_restore_"
                    f"{datetime.now():%Y%m%d_%H%M%S}.db"
                )
            )

            self.db.commit()
            shutil.copy2(
                current_path,
                backup_path,
            )

            restore_copy = temp_file(
                "validated_restore_v14.db"
            )
            shutil.copy2(
                selected,
                restore_copy,
            )

            self.prepare_restore_callback()

            shutil.copy2(
                restore_copy,
                current_path,
            )

            log(
                "DATABASE_RESTORE",
                (
                    f"source={selected}|"
                    f"backup={backup_path}"
                ),
            )

            QMessageBox.information(
                self,
                "Restaurare finalizată",
                (
                    "Baza a fost restaurată cu succes.\n\n"
                    "Aplicația se închide acum. "
                    "Redeschide aplicația pentru a încărca "
                    "toate datele restaurate."
                ),
            )

            QApplication.quit()
        except Exception as error:
            try:
                self.db.rollback()
            except Exception:
                pass

            self.set_status(
                f"EROARE RESTAURARE DB: {error}"
            )
            message_error(
                self,
                "Restaurare bază",
                error,
            )

    def import_excel(self):
        if self.excel_import_thread is not None:
            self.set_status("Importul Excel este deja în desfășurare.")
            return

        selected = open_document(
            self,
            "Selectează fișierul Excel",
            "Excel (*.xlsx)",
            ".xlsx",
            defer_content_copy=True,
        )
        if not selected:
            self.set_status("Importul Excel a fost anulat.")
            return

        selected_path = str(selected)
        if (
            not selected_path.startswith("content://")
            and not Path(selected_path).is_file()
        ):
            message = "Fișierul Excel selectat nu este disponibil pentru citire."
            self.set_status(f"EROARE IMPORT EXCEL: {message}")
            QMessageBox.warning(self, "Import Excel", message)
            return

        if self.import_excel_button is not None:
            self.import_excel_button.setEnabled(False)
            self.import_excel_button.setText("Import Excel în desfășurare...")

        self.set_status(
            "Se importă fișierul Excel...\n"
            "Operația poate dura pe telefon."
        )
        QApplication.processEvents()

        self.excel_import_thread = QThread(self)
        self.excel_import_worker = ExcelImportWorker(selected_path)
        self.excel_import_worker.moveToThread(self.excel_import_thread)
        self.excel_import_thread.started.connect(self.excel_import_worker.run)
        self.excel_import_worker.finished.connect(self.handle_excel_import_finished)
        self.excel_import_worker.failed.connect(self.handle_excel_import_failed)
        self.excel_import_worker.finished.connect(self.excel_import_thread.quit)
        self.excel_import_worker.failed.connect(self.excel_import_thread.quit)
        self.excel_import_thread.finished.connect(self.excel_import_worker.deleteLater)
        self.excel_import_thread.finished.connect(self.handle_excel_thread_finished)
        self.excel_import_thread.finished.connect(self.excel_import_thread.deleteLater)
        self.excel_import_thread.start()

    def handle_excel_import_finished(self, payload):
        errors = payload.get("errors") or []
        if errors:
            summary = "Importul Excel s-a încheiat cu erori:\n" + "\n".join(
                f"Linia {line}: {message}" for line, message in errors[:20]
            )
            self.set_status(summary)
            QMessageBox.warning(self, "Import Excel", summary)
            return

        warnings = payload.get("warnings") or []
        warning_text = ""
        if warnings:
            warning_text = "\n\nAvertizări:\n" + "\n".join(warnings[:10])

        summary = (
            "Import Excel finalizat.\n"
            f"Procesate: {payload.get('processed', 0)}\n"
            f"Create: {payload.get('created', 0)}\n"
            f"Actualizate: {payload.get('updated', 0)}\n"
            f"Strămoși pedigree creați: {payload.get('pedigree_created', 0)}\n"
            f"Legături pedigree: {payload.get('pedigree_linked', 0)}"
            f"{warning_text}"
        )
        log(
            "EXCEL_IMPORT",
            f"processed={payload.get('processed', 0)}|"
            f"created={payload.get('created', 0)}|"
            f"updated={payload.get('updated', 0)}",
        )
        try:
            self.db.expire_all()
        except Exception:
            pass
        self.refresh_all_callback()
        self.set_status(summary)
        QMessageBox.information(self, "Import Excel", summary)

    def handle_excel_import_failed(self, error_text):
        try:
            self.db.rollback()
        except Exception:
            pass
        self.set_status(f"EROARE IMPORT EXCEL: {error_text}")
        QMessageBox.warning(self, "Import Excel", error_text)

    def handle_excel_thread_finished(self):
        self.excel_import_worker = None
        self.excel_import_thread = None
        if self.import_excel_button is not None:
            self.import_excel_button.setEnabled(True)
            self.import_excel_button.setText("Importă efectiv + pedigree Excel")

    def export_excel(self):
        try:
            from backend.import_export.excel_manager import (
                ExcelManager,
            )

            output = temp_file(
                "iepuri_v14.xlsx"
            )

            ExcelManager.export_rabbits(
                self.db.query(Rabbit).all(),
                output,
            )

            destination = save_document(
                self,
                output,
                "Salvează Excel",
                "Excel (*.xlsx)",
                output.name,
            )

            if destination:
                log(
                    "EXCEL_EXPORT",
                    destination,
                )
                self.set_status(
                    f"Excel salvat:\n{destination}"
                )
            else:
                self.set_status(
                    "Exportul Excel a fost anulat."
                )
        except Exception as error:
            self.set_status(
                f"EROARE EXCEL: {error}"
            )
            message_error(
                self,
                "Export Excel",
                error,
            )

    def export_pdf(self):
        try:
            from backend.export.pdf_exporter import (
                PDFExporter,
            )

            output = temp_file(
                "raport_gestiune_iepuri_v14.pdf"
            )

            PDFExporter().export_full_report(
                self.db,
                str(output),
            )

            if not output.is_file():
                raise OSError("Raportul PDF nu a fost creat.")

            pdf_size = output.stat().st_size
            if pdf_size <= 5:
                raise OSError(
                    f"Raportul PDF generat este invalid: {pdf_size} bytes."
                )

            with output.open("rb") as pdf_stream:
                if pdf_stream.read(5) != b"%PDF-":
                    raise OSError(
                        "Raportul generat nu are un antet PDF valid."
                    )

            destination = save_document(
                self,
                output,
                "Salvează raportul PDF",
                "PDF (*.pdf)",
                output.name,
            )

            if destination:
                log(
                    "PDF_EXPORT",
                    destination,
                )
                self.set_status(
                    f"Raport PDF salvat:\n{destination}"
                )
            else:
                self.set_status(
                    "Exportul PDF a fost anulat."
                )
        except Exception as error:
            self.set_status(
                f"EROARE PDF: {error}"
            )
            message_error(
                self,
                "Raport PDF",
                error,
            )


class ReportsPage(BaseScrollPage):
    """Rapoarte lunare din înregistrările SQLite existente, fără export."""
    def __init__(self, db):
        super().__init__("Rapoarte")
        self.db = db
        self.period = QLineEdit(date.today().strftime("%Y-%m"))
        self.period.setPlaceholderText("AAAA-LL")
        self.period.returnPressed.connect(self.refresh)
        self.root.insertWidget(1, self.period)
        refresh_button = button("Actualizează raportul", True)
        refresh_button.clicked.connect(self.refresh)
        self.root.insertWidget(2, refresh_button)
        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)
        period = self.period.text().strip()
        try:
            year, month = map(int, period.split("-"))
            if not (1900 <= year <= 2100 and 1 <= month <= 12):
                raise ValueError("Perioadă în afara intervalului")
            if period != f"{year:04d}-{month:02d}":
                raise ValueError("Format invalid")
        except (ValueError, AssertionError):
            self.content_layout.addWidget(muted("Perioadă invalidă. Folosește AAAA-LL."))
            return
        finances = self.db.query(FinancialRecord).filter(
            FinancialRecord.entry_date.like(period + "%")
        ).all()
        income = sum(float(r.amount or 0) for r in finances if r.direction == "VENIT")
        costs = sum(float(r.amount or 0) for r in finances if r.direction == "CHELTUIALA")
        self.content_layout.addWidget(create_card(
            f"Finanțe {period}",
            f"Înregistrări: {len(finances)}",
            f"Venituri: {income:.2f} lei",
            f"Cheltuieli: {costs:.2f} lei",
            f"Sold: {income-costs:+.2f} lei",
        ))
        events = self.db.query(HerdEvent).filter(
            HerdEvent.event_date.like(period + "%")
        ).all()
        counts = {}
        for event in events:
            key = str(event.event_type or "Necunoscut")
            counts[key] = counts.get(key, 0) + 1
        self.content_layout.addWidget(create_card(
            f"Mortalitate și ieșiri {period}",
            f"Total evenimente: {len(events)}",
            *([f"{key}: {value}" for key, value in sorted(counts.items())] or ["Fără evenimente"]),
        ))
        records = self.db.query(ReproductionRecord).all()
        matings = sum(1 for r in records if str(r.mating_date or "").startswith(period))
        births = [r for r in records if str(r.birth_date or "").startswith(period)]
        self.content_layout.addWidget(create_card(
            f"Performanță reproducție {period}",
            f"Monte: {matings}",
            f"Fătări: {len(births)}",
            f"Pui născuți: {sum(int(r.kits_born or 0) for r in births)}",
            f"Pui vii înregistrați: {sum(int(r.kits_alive or 0) for r in births)}",
        ))
        self.content_layout.addStretch()


class MorePage(BaseScrollPage):
    def __init__(self, navigate_callback):
        super().__init__("Mai mult")

        self.navigate_callback = navigate_callback
        self.refresh()

    def refresh(self):
        clear_layout(self.content_layout)

        sections = [
            (
                "Efectiv și genealogie",
                [
                    ("Cuști", "cages"),
                    ("Greutate", "weight"),
                    ("Urmași", "descendants"),
                    ("Cuiburi", "litters"),
                    ("Calendar reproducție", "calendar"),
                ],
            ),
            (
                "Sănătate și rapoarte",
                [
                    ("Sănătate", "health"),
                    ("Finanțe", "finance"),
                    ("Rapoarte lunare", "reports"),
                ],
            ),
        ]

        for section_name, actions in sections:
            heading = QLabel(section_name)
            heading.setStyleSheet(
                "font-size:18px;"
                "font-weight:700;"
                "margin-top:8px;"
            )
            self.content_layout.addWidget(heading)

            for text_value, page_key in actions:
                action_button = button(text_value)
                action_button.clicked.connect(
                    lambda _checked=False, key=page_key: (
                        self.navigate_callback(key)
                    )
                )
                self.content_layout.addWidget(
                    action_button
                )

        self.content_layout.addWidget(
            create_card(
                "Despre",
                "Gestiune Iepuri RM",
                f"Versiune {APP_VERSION}",
                "Android arm64 · PySide6",
            )
        )

        self.content_layout.addStretch()




class DescendantsPage(BaseScrollPage):
    """Descendenți identificați în efectiv și pui încă netransferați din cuiburi."""
    def __init__(self, db, open_rabbit_callback=None):
        super().__init__("Urmași")
        self.db = db
        self.selected_id = None
        self.open_rabbit_callback = open_rabbit_callback
        self.selector = QComboBox()
        self.selector.currentIndexChanged.connect(self._selection_changed)
        self.root.insertWidget(1, self.selector)
        self.refresh()

    def select_rabbit(self, rabbit_id):
        self.selected_id = rabbit_id
        self.refresh()

    def _selection_changed(self, _index=0):
        self.selected_id = self.selector.currentData()
        self._render()

    def refresh(self):
        rabbits = self.db.query(Rabbit).filter(
            ~Rabbit.status.in_(list(BLOCKED_STATUSES))
        ).order_by(Rabbit.name).all()
        self.selector.blockSignals(True)
        self.selector.clear()
        for rabbit in rabbits:
            self.selector.addItem(rabbit.name, rabbit.id)
        if self.selected_id is not None:
            index = self.selector.findData(self.selected_id)
            if index >= 0:
                self.selector.setCurrentIndex(index)
        self.selected_id = self.selector.currentData()
        self.selector.blockSignals(False)
        self._render()

    def _render(self):
        clear_layout(self.content_layout)
        if self.selected_id is None:
            self.content_layout.addWidget(muted("Selectează un iepure."))
            return
        rabbits = self.db.query(Rabbit).all()
        children_by_parent = {}
        for rabbit in rabbits:
            for parent_id in {rabbit.father_id, rabbit.mother_id} - {None, rabbit.id}:
                children_by_parent.setdefault(parent_id, []).append(rabbit)
        litters = self.db.query(ReproductionRecord).all()
        litters_by_parent = {}
        for litter in litters:
            for parent_id in {litter.male_id, litter.female_id} - {None}:
                litters_by_parent.setdefault(parent_id, []).append(litter)
        transferred_by_litter = {}
        for rabbit in rabbits:
            if rabbit.origin_litter_id:
                transferred_by_litter[rabbit.origin_litter_id] = (
                    transferred_by_litter.get(rabbit.origin_litter_id, 0) + 1
                )
        queue = [(self.selected_id, 0)]
        visited = {self.selected_id}
        seen_litters = set()
        named_count = 0
        group_count = 0
        while queue:
            parent_id, depth = queue.pop(0)
            for child in children_by_parent.get(parent_id, []):
                if child.id in visited:
                    continue
                visited.add(child.id)
                queue.append((child.id, depth + 1))
                named_count += 1
                generation = depth + 1
                label = {1: "Copil", 2: "Nepot", 3: "Strănepot"}.get(
                    generation, f"Generația {generation}"
                )
                card = create_clickable_card(
                    f"{label}: {child.name}",
                    [f"Sex: {child.sex or '-'} · Status: {status_text(child.status)}",
                     f"Naștere: {safe_date_text(child.birth_date)}",
                     f"Vârstă: {age_label(child.birth_date)}",
                     f"Cuib origine: {child.origin_litter_id or '-'}"],
                    lambda rid=child.id: self._open_rabbit(rid),
                )
                self.content_layout.addWidget(card)
            for litter in litters_by_parent.get(parent_id, []):
                if litter.litter_id in seen_litters or not litter.birth_date:
                    continue
                seen_litters.add(litter.litter_id)
                transferred = max(
                    int(litter.transferred_males or 0) + int(litter.transferred_females or 0),
                    transferred_by_litter.get(litter.litter_id, 0),
                )
                # kits_alive is the latest documented count; transferred kits
                # are already represented as individual rabbits.
                remaining = max(0, int(litter.kits_alive or 0) - transferred)
                if remaining <= 0:
                    continue
                group_count += remaining
                self.content_layout.addWidget(create_card(
                    f"Cuib {litter.litter_id} · generația {depth + 1}",
                    f"Pui netransferați: {remaining} (grup, fără identificatori individuali)",
                    f"Naștere: {safe_date_text(litter.birth_date)}",
                    f"Zile puii: {age_in_days(litter.birth_date)}",
                    f"Luni puii: {age_label(litter.birth_date)}",
                ))
        self.content_layout.insertWidget(0, create_card(
            "Rezumat urmași",
            f"Urmași identificați individual: {named_count}",
            f"Pui rămași în cuiburi (număr estimat din evidențe): {group_count}",
        ))
        if not (named_count or group_count):
            self.content_layout.addWidget(muted("Nu există urmași documentați."))
        self.content_layout.addStretch()

    def _open_rabbit(self, rabbit_id):
        dialog = RabbitDetailsDialog(self.db, rabbit_id, self.refresh, self)
        dialog.exec()

class MobileMainWindow(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle(
            f"Gestiune Iepuri RM V{APP_VERSION}"
        )
        self.resize(430, 820)

        self.db = SessionLocal()

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 6)
        root.setSpacing(4)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self.pages = {}
        self.page_order = []

        self.add_page(
            "home",
            HomePage(
                self.db,
                self.navigate,
            ),
        )
        self.add_page(
            "herd",
            HerdPage(
                self.db,
                self.refresh_all,
            ),
        )
        self.add_page("descendants", DescendantsPage(self.db))
        self.add_page("litters", LittersPage(self.db))
        self.add_page("calendar", ReproductionCalendarPage(self.db))
        self.add_page(
            "reproduction",
            ReproductionPage(
                self.db,
                self.refresh_all,
            ),
        )
        self.add_page(
            "genetics",
            GeneticsPage(self.db),
        )
        self.add_page(
            "health",
            HealthPage(
                self.db,
                self.refresh_all,
            ),
        )
        self.add_page(
            "cages",
            CagesPage(self.db),
        )
        self.add_page(
            "weight",
            WeightPage(
                self.db,
                self.refresh_all,
            ),
        )
        self.add_page("reports", ReportsPage(self.db))
        self.add_page(
            "finance",
            FinancePage(
                self.db,
                self.refresh_all,
            ),
        )
        self.add_page(
            "more",
            MorePage(self.navigate),
        )

        navigation = QHBoxLayout()
        navigation.setSpacing(4)

        navigation_items = [
            ("Acasă", "home"),
            ("Efectiv", "herd"),
            ("Repro", "reproduction"),
            ("Genetică", "genetics"),
            ("Mai mult", "more"),
        ]

        self.nav_buttons = {}
        for text_value, page_key in navigation_items:
            navigation_button = QPushButton(text_value)
            navigation_button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            navigation_button.setMinimumWidth(0)
            navigation_button.setFixedHeight(48)
            navigation_button.setStyleSheet("font-size: 11px; padding: 2px 0px;")
            self.nav_buttons[page_key] = navigation_button
            navigation_button.clicked.connect(
                lambda _checked=False, key=page_key: (
                    self.navigate(key)
                )
            )
            navigation.addWidget(
                navigation_button,
                1,
            )

        root.addLayout(navigation)

        self.navigate("home")

    def add_page(self, key, page):
        self.pages[key] = page
        self.page_order.append(key)
        self.stack.addWidget(page)

    def navigate(self, key, action=None):
        if key == "data":
            return  # Import/export/restore are intentionally unavailable on Android.
        page = self.pages.get(key)

        if page is None:
            return

        self.stack.setCurrentWidget(page)
        for nav_key, nav_button in getattr(self, "nav_buttons", {}).items():
            nav_button.setStyleSheet(
                "font-size: 11px; padding: 2px 0px; font-weight: bold;"
                if nav_key == key else "font-size: 11px; padding: 2px 0px;"
            )

        refresh_method = getattr(
            page,
            "refresh",
            None,
        )

        if callable(refresh_method):
            refresh_method()

        if key == "reproduction" and action in ("due", "overdue"):
            set_combo_by_data(page.status_filter, "DUE" if action == "due" else "OVERDUE")
            page.refresh()

        if action == "current" and key == "herd":
            page.show_current_herd()

        if action == "add":
            if key == "herd":
                page.add_rabbit()
            elif key == "reproduction":
                page.add_mating()
            elif key == "health":
                page.add_event()

    def refresh_all(self):
        try:
            self.db.expire_all()
        except Exception:
            pass

        for page in self.pages.values():
            refresh_method = getattr(
                page,
                "refresh",
                None,
            )

            if callable(refresh_method):
                try:
                    refresh_method()
                except Exception as error:
                    print(
                        "Refresh page failed:",
                        type(page).__name__,
                        error,
                    )

    def prepare_database_restore(self):
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()

        self.db.close()
        engine.dispose()

    def closeEvent(self, event):
        data_page = self.pages.get("data")
        import_thread = getattr(data_page, "excel_import_thread", None)
        if import_thread is not None and import_thread.isRunning():
            QMessageBox.information(
                self,
                "Import Excel în desfășurare",
                "Așteaptă finalizarea importului Excel înainte de a închide aplicația.",
            )
            event.ignore()
            return

        try:
            self.db.commit()
        except Exception:
            self.db.rollback()

        try:
            self.db.close()
        finally:
            engine.dispose()

        event.accept()
