"""Îmbunătățiri V14.9. Se instalează după celelalte extensii UI.
Nu modifică schema SQLite și nu activează import/export Android.
"""
import re
from datetime import date
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox, QFrame)
from backend.database.models import Rabbit, HerdEvent, ReproductionRecord
from backend.services.rabbit_service import RabbitService
from ui_mobile.app_customization import get_value


def _natural(value):
    return [int(p) if p.isdigit() else p.casefold() for p in re.split(r'(\d+)', str(value))]


def _enabled(field):
    return get_value('herd_col_' + field) == 'yes'


def install_into(module):
    if getattr(module, '_improvements_v149_installed', False):
        return
    module._improvements_v149_installed = True

    # Navigare locală, compactă, fără a modifica bara de jos.
    def tabs(page, entries):
        row = QHBoxLayout()
        row.setSpacing(4)
        for label, target in entries:
            control = QPushButton(label)
            control.setMinimumWidth(0)
            control.setStyleSheet('font-size:12px;padding:3px;')
            control.clicked.connect(lambda _=False, k=target: page.window().navigate(k))
            row.addWidget(control, 1)
        layout = page.layout()
        if layout is None:
            raise RuntimeError(
                f"Pagina {type(page).__name__} nu are layout principal"
            )
        layout.insertLayout(1, row)

    orig_herd_init = module.HerdPage.__init__
    def herd_init(self, db, callback):
        orig_herd_init(self, db, callback)
        tabs(self, [('Efectiv','herd'), ('Cuști','cages'), ('Greutate','weight')])
    module.HerdPage.__init__ = herd_init

    orig_cages_init = module.CagesPage.__init__
    def cages_init(self, db):
        orig_cages_init(self, db)
        tabs(self, [('Efectiv','herd'), ('Cuști','cages'), ('Greutate','weight')])
    module.CagesPage.__init__ = cages_init

    orig_weight_init = module.WeightPage.__init__
    def weight_init(self, db, callback):
        orig_weight_init(self, db, callback)
        tabs(self, [('Efectiv','herd'), ('Cuști','cages'), ('Greutate','weight')])
    module.WeightPage.__init__ = weight_init

    orig_gen_init = module.GeneticsPage.__init__
    def gen_init(self, db):
        orig_gen_init(self, db)
        tabs(self, [('Genetică','genetics'), ('Pedigree','pedigree'), ('Urmași','descendants')])
    module.GeneticsPage.__init__ = gen_init

    orig_rep_init = module.ReproductionPage.__init__
    def rep_init(self, db, callback):
        orig_rep_init(self, db, callback)
        tabs(self, [('Reproducție','reproduction'), ('Calendar','calendar'), ('Cuiburi','litters')])
        for label in self.findChildren(QLabel):
            if 'Mai mult' in label.text() and 'Calendar' in label.text():
                label.hide()
    module.ReproductionPage.__init__ = rep_init

    # Câmpuri selectabile pentru carduri și tabel.
    orig_herd_refresh = module.HerdPage.refresh
    def herd_refresh(self):
        orig_herd_refresh(self)
        if self.view_mode.currentData() == 'TABLE':
            tables = self.content.findChildren(QTableWidget)
            if tables:
                table = tables[-1]
                fields = ['name','sex','status','birth','age','tattoo','breed','line',
                          'color','cage','weight','father','mother','litter']
                for i, field in enumerate(fields):
                    table.setColumnHidden(i, not _enabled(field))
        else:
            # Cardurile originale sunt păstrate, inclusiv acțiunea de deschidere.
            # Câmpurile se pot configura complet în modul Tabel.
            pass
    module.HerdPage.refresh = herd_refresh

    # Cuști: tabel și sortare numerică C1, C2, C11.
    def cages_refresh(self):
        module.clear_layout(self.content_layout)
        rabbits = self.db.query(Rabbit).filter(Rabbit.status.in_(module.ACTIVE_STATUSES)).all()
        grouped = {}
        for rabbit in rabbits:
            grouped.setdefault((rabbit.cage_code or 'NEALOCAT').strip(), []).append(rabbit)
        names = sorted(grouped, key=_natural)
        table = QTableWidget(len(names), 4)
        table.setHorizontalHeaderLabels(['Cușcă','Iepuri','Masculi','Femele'])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        table.setMinimumHeight(max(280, min(680, 60 + len(names)*48)))
        for i, name in enumerate(names):
            members = grouped[name]
            vals = [name, ', '.join(r.name for r in members),
                    str(sum(r.sex == 'M' for r in members)),
                    str(sum(r.sex == 'F' for r in members))]
            for j, value in enumerate(vals):
                table.setItem(i, j, QTableWidgetItem(value))
        self.content_layout.addWidget(module.muted(f'Cuști ocupate: {len(names)} · Glisează orizontal pentru detalii.'))
        self.content_layout.addWidget(table)
        self.content_layout.addStretch()
    module.CagesPage.refresh = cages_refresh

    # Ștergere protejată: backend-ul blochează părinți și reproducere.
    orig_details_refresh = module.RabbitDetailsDialog.refresh
    def details_refresh(self):
        orig_details_refresh(self)
        if self.db.get(Rabbit, self.rabbit_id) is None:
            return
        delete = module.button('Șterge iepure')
        delete.clicked.connect(lambda: delete_rabbit(self))
        self.body_layout.addWidget(delete)
    def delete_rabbit(dialog):
        rabbit = dialog.db.get(Rabbit, dialog.rabbit_id)
        if not rabbit:
            return
        if not module.ask_confirmation(dialog, 'Ștergere definitivă',
            f'Ștergi definitiv iepurele {rabbit.name}?\n\nAcțiunea nu poate fi anulată.\n'
            'Dacă există pedigree sau reproducție asociată, ștergerea este blocată.'):
            return
        try:
            RabbitService(dialog.db).permanent_delete(rabbit.id)
            dialog.changed_callback()
            dialog.accept()
        except Exception as exc:
            dialog.db.rollback()
            QMessageBox.warning(dialog, 'Ștergere blocată', str(exc))
    module.RabbitDetailsDialog.refresh = details_refresh

    # Raport unificat: HerdEvent + data decesului din fișa iepurelui.
    orig_reports_refresh = module.ReportsPage.refresh
    def reports_refresh(self):
        orig_reports_refresh(self)
        period = self.period.text().strip()
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', period):
            return
        events = self.db.query(HerdEvent).filter(HerdEvent.event_date.like(period+'%')).all()
        deaths = {(e.rabbit_id, str(e.event_date or '')[:10]) for e in events
                  if str(e.event_type or '').upper() in ('MORTALITATE','DECES','DEAD')}
        rabbits = self.db.query(Rabbit).filter(Rabbit.death_date.like(period+'%')).all()
        missing = [r for r in rabbits if (r.id, str(r.death_date)[:10]) not in deaths]
        counts = {}
        for e in events:
            kind = str(e.event_type or 'Necunoscut')
            counts[kind] = counts.get(kind, 0) + 1
        if missing:
            counts['Decese din fișele iepurilor'] = len(missing)
        for frame in self.content.findChildren(QFrame):
            labels = frame.findChildren(QLabel)
            if labels and labels[0].text() == f'Mortalitate și ieșiri {period}':
                for label in labels[1:]:
                    frame.layout().removeWidget(label)
                    label.setParent(None)
                    label.deleteLater()
                for line in ([f'Total evenimente: {len(events) + len(missing)}'] +
                             ([f'{k}: {v}' for k, v in sorted(counts.items())] if counts else ['Fără evenimente']) +
                             [f'{r.name}: {str(r.death_date)[:10]}' for r in missing]):
                    frame.layout().addWidget(module.muted(line))
                break
    module.ReportsPage.refresh = reports_refresh

    orig_gen_analyze = module.GeneticsPage.analyze
    def gen_analyze(self):
        orig_gen_analyze(self)
        limit = int(get_value('genetics_limit'))
        cards = self.body.findChildren(QFrame)
        for i, card in enumerate(cards):
            card.setVisible(i < limit)
    module.GeneticsPage.analyze = gen_analyze

    orig_litter_refresh = module.LittersPage.refresh
    def litter_refresh(self):
        orig_litter_refresh(self)
        if get_value('litter_show_closed') == 'yes':
            return
        tables = self.content.findChildren(QTableWidget)
        if not tables:
            return
        table = tables[-1]
        for row in range(table.rowCount()):
            status = table.item(row, 7)
            if status and ('Transfera' in status.text()):
                table.setRowHidden(row, True)
    module.LittersPage.refresh = litter_refresh

    # Dashboard și navigare: același interval configurat pentru numărătoare și filtru.
    def home_refresh(self):
        module.clear_layout(self.content_layout)
        rabbits = self.db.query(Rabbit).filter(Rabbit.status.in_(module.ACTIVE_STATUSES)).all()
        females = sum(r.sex == 'F' for r in rabbits)
        males = sum(r.sex == 'M' for r in rabbits)
        young = sum(r.status == 'YOUNG' for r in rabbits)
        self.content_layout.addWidget(module.create_clickable_card('Efectiv curent', [
            f'Total: {len(rabbits)}', f'Femele: {females} · Masculi: {males}',
            f'Tineret: {young}'], lambda: self.navigate_callback('herd','current')))
        self.content_layout.addWidget(module.title('De rezolvat'))
        days = int(get_value('birth_alert_days'))
        manager = module.ReproductionManager(self.db)
        due = manager.due_soon_records(days=days)
        mounted = [r for r in manager.all_records() if r.status == 'MONTATA']
        alerts = [('Fătări în următoarele '+str(days)+' zile', len(due), 'reproduction','due'),
                  ('Femele montate', len({r.female_id for r in mounted}), 'reproduction','mounted'),
                  ('Scadențe medicale', len(module.HealthManager(self.db).due(days=30)), 'health',None)]
        for label, count, target, action in alerts:
            if action in ('due','mounted') and get_value('show_birth_alerts') != 'yes':
                continue
            if target == 'health' and get_value('show_health_alerts') != 'yes':
                continue
            b = module.button(f'{label}: {count}  ›')
            b.clicked.connect(lambda _=False, k=target, a=action: self.navigate_callback(k,a))
            self.content_layout.addWidget(b)
        self.content_layout.addWidget(module.title('Acțiuni rapide'))
        row = QHBoxLayout()
        for label, target, action in [('+ Iepure','herd','add'),('+ Montă','reproduction','add')]:
            b = module.button(label, True)
            b.clicked.connect(lambda _=False,k=target,a=action:self.navigate_callback(k,a))
            row.addWidget(b)
        self.content_layout.addLayout(row)
        row2 = QHBoxLayout()
        for label,target,action in [('+ Medical','health','add'),('+ Greutate','weight',None)]:
            b=module.button(label)
            b.clicked.connect(lambda _=False,k=target,a=action:self.navigate_callback(k,a))
            row2.addWidget(b)
        self.content_layout.addLayout(row2)
        self.content_layout.addStretch()
    module.HomePage.refresh = home_refresh

    orig_repro_refresh = module.ReproductionPage.refresh
    def repro_refresh(self):
        selected = self.status_filter.currentData()
        if selected != 'DUE':
            return orig_repro_refresh(self)
        # Baza folosește 7 zile fix. Pentru intervalele personalizate,
        # refolosim afișarea originală cu filtrul ALL și ascundem cardurile în afara intervalului.
        self.status_filter.blockSignals(True)
        module.set_combo_by_data(self.status_filter, 'ALL')
        self.status_filter.blockSignals(False)
        orig_repro_refresh(self)
        self.status_filter.blockSignals(True)
        module.set_combo_by_data(self.status_filter, 'DUE')
        self.status_filter.blockSignals(False)
        ids = {r.id for r, _ in self.manager.due_soon_records(days=int(get_value('birth_alert_days')))}
        records = self.manager.all_records()
        for card in self.content.findChildren(QFrame):
            # Titlul conține ID-ul cuibului; identificăm cardul după textul primului QLabel.
            labels = card.findChildren(QLabel)
            if not labels:
                continue
            header = labels[0].text()
            record_id = next((r.id for r in records if header.startswith(r.litter_id)), None)
            if record_id is not None:
                card.setVisible(record_id in ids)
    module.ReproductionPage.refresh = repro_refresh

    orig_navigate = module.MobileMainWindow.navigate
    def navigate(self, key, action=None):
        if key == 'reproduction' and action == 'mounted':
            orig_navigate(self, key)
            page = self.pages.get('reproduction')
            if page:
                module.set_combo_by_data(page.status_filter, 'MONTATA')
                page.refresh()
            return
        return orig_navigate(self, key, action)
    module.MobileMainWindow.navigate = navigate

    # Despre: numai informațiile cerute.
    orig_more_refresh = module.MorePage.refresh
    def more_refresh(self):
        orig_more_refresh(self)
        for frame in self.content.findChildren(QFrame):
            labels = frame.findChildren(QLabel)
            if labels and labels[0].text() == 'Despre':
                for label in labels[1:]:
                    frame.layout().removeWidget(label)
                    label.setParent(None)
                    label.deleteLater()
                layout = frame.layout()
                for text in ('Gestiune Iepuri RM', 'Realizat de: Radu Marius',
                             'FB: Iepuri Californian Brăila Marius',
                             f'Versiune {module.APP_VERSION}'):
                    layout.addWidget(module.muted(text))
    module.MorePage.refresh = more_refresh
