from datetime import date,datetime
import shutil
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QStackedWidget,QScrollArea,QFrame,QLineEdit,QComboBox,QFormLayout,QDoubleSpinBox,QDateEdit,QMessageBox,QSpinBox)
from backend.database.database import SessionLocal
from backend.database.models import Rabbit,ReproductionRecord,HealthRecord,WeightRecord,FinancialRecord,HerdEvent
from backend.services.rabbit_service import RabbitService
from backend.reproduction.reproduction_manager import ReproductionManager
from backend.health.health_manager import HealthManager
from backend.breeding.breeding_engine import BreedingEngine
from backend.platform_paths import database_path,backup_dir
from ui_mobile.design_system import title,muted,button
from ui_mobile.mobile_audit import log
from ui_mobile.android_file_access import open_document,save_document,temp_file

ACTIVE=['ACTIVE','BREEDING','YOUNG']
def clear(layout):
    while layout.count():
        i=layout.takeAt(0);w=i.widget()
        if w:w.deleteLater()
def card(head,*lines):
    f=QFrame();f.setObjectName('card');l=QVBoxLayout(f);h=QLabel(str(head));h.setStyleSheet('font-size:17px;font-weight:700');l.addWidget(h)
    for x in lines:q=muted(str(x));l.addWidget(q)
    return f
def combo_rabbits(db,c,sex=None):
    c.clear();q=db.query(Rabbit).filter(~Rabbit.status.in_(['PEDIGREE','ANCESTOR']))
    if sex:q=q.filter(Rabbit.sex==sex)
    for r in q.order_by(Rabbit.name):c.addItem(r.name,r.id)
class ListPage(QWidget):
    def __init__(self,name):
        super().__init__();self.root=QVBoxLayout(self);self.root.addWidget(title(name));self.area=QScrollArea();self.area.setWidgetResizable(True);self.box=QWidget();self.list=QVBoxLayout(self.box);self.area.setWidget(self.box);self.root.addWidget(self.area,1)
class Home(ListPage):
    def __init__(self,db):super().__init__('Crescătoria mea');self.db=db;self.refresh()
    def refresh(self):
        clear(self.list);rs=self.db.query(Rabbit).all();reps=self.db.query(ReproductionRecord).all();h=self.db.query(HealthRecord).all();f=self.db.query(FinancialRecord).all();today=date.today();ym=today.strftime('%Y-%m');cur=[x for x in rs if x.status in ACTIVE];self.list.addWidget(card('Efectiv curent',len(cur),f'Femele: {sum(x.sex=="F" for x in cur)} · Masculi: {sum(x.sex=="M" for x in cur)}'));due=sum(1 for x in reps if x.status=='MONTATA' and x.expected_birth and 0 <= (date.fromisoformat(str(x.expected_birth)[:10])-today).days <= 7);med=sum(1 for x in h if x.next_due and (date.fromisoformat(str(x.next_due)[:10])-today).days <= 30);self.list.addWidget(card('De rezolvat',f'Fătări în 7 zile: {due}',f'Scadențe medicale: {med}'));month=[x for x in f if str(x.entry_date).startswith(ym)];inc=sum(x.amount or 0 for x in month if x.direction=='VENIT');cost=sum(x.amount or 0 for x in month if x.direction=='CHELTUIALA');self.list.addWidget(card('Luna aceasta',f'Venituri {inc:.2f} lei',f'Cheltuieli {cost:.2f} lei',f'Sold {inc-cost:+.2f} lei'));self.list.addStretch()
class Herd(ListPage):
    def __init__(self,db):
        super().__init__('Efectiv');self.db=db;self.svc=RabbitService(db);b=button('+ Iepure',True);b.clicked.connect(self.add);self.root.insertWidget(1,b);self.refresh()
    def refresh(self):
        clear(self.list)
        for r in self.db.query(Rabbit).filter(~Rabbit.status.in_(['PEDIGREE','ANCESTOR'])).order_by(Rabbit.name):self.list.addWidget(card(r.name,f'{r.sex} · {r.status} · Cușcă {r.cage_code or "-"}',f'{r.breed or "-"} · {r.line or "-"}',f'{r.weight_kg or "-"} kg'))
        self.list.addStretch()
    def add(self):
        d=QWidget(self);d.setWindowTitle('Iepure nou');f=QFormLayout(d);name=QLineEdit();sex=QComboBox();sex.addItems(['F','M']);status=QComboBox();status.addItems(ACTIVE);cage=QLineEdit();breed=QLineEdit();line=QLineEdit();birth=QLineEdit();birth.setPlaceholderText('YYYY-MM-DD');f.addRow('Nume',name);f.addRow('Sex',sex);f.addRow('Status',status);f.addRow('Cușcă',cage);f.addRow('Rasă',breed);f.addRow('Linie',line);f.addRow('Naștere',birth);save=button('Salvează',True);f.addRow(save)
        def go():
            try:self.svc.add_rabbit(dict(name=name.text().strip(),sex=sex.currentText(),status=status.currentText(),cage_code=cage.text().strip() or None,breed=breed.text().strip() or None,line=line.text().strip() or None,birth_date=birth.text().strip() or None));log('RABBIT_ADD',name.text());d.close();self.refresh()
            except Exception as e:self.db.rollback();QMessageBox.warning(d,'Eroare',str(e))
        save.clicked.connect(go);d.resize(390,560);d.show();self._editor=d
class Reproduction(ListPage):
    def __init__(self,db):
        super().__init__('Reproducție');self.db=db;self.mgr=ReproductionManager(db);b=button('+ Montă',True);b.clicked.connect(self.add);self.root.insertWidget(1,b);self.refresh()
    def refresh(self):
        clear(self.list)
        for x in self.mgr.all_records():
            m=self.db.get(Rabbit,x.male_id);f=self.db.get(Rabbit,x.female_id);self.list.addWidget(card(f'{x.litter_id} · {x.status}',f'{f.name if f else x.female_id} × {m.name if m else x.male_id}',f'Montă {x.mating_date} · Fătare estimată {x.expected_birth}',f'Născuți {x.kits_born or 0} · Vii {x.kits_alive or 0} · Înțărcați {x.weaned or 0}'))
        self.list.addStretch()
    def add(self):
        males=self.db.query(Rabbit).filter(Rabbit.sex=='M',Rabbit.status.in_(ACTIVE)).all();females=self.db.query(Rabbit).filter(Rabbit.sex=='F',Rabbit.status.in_(ACTIVE)).all()
        if not males or not females:QMessageBox.information(self,'Reproducție','Ai nevoie de cel puțin un mascul și o femelă activă.');return
        try:self.mgr.register_mating(males[0],females[0],date.today().isoformat());log('MATING_ADD');self.refresh()
        except Exception as e:self.db.rollback();QMessageBox.warning(self,'Reproducție',str(e))
class Genetics(QWidget):
    def __init__(self,db):
        super().__init__();self.db=db;self.eng=BreedingEngine(db,Rabbit);r=QVBoxLayout(self);r.addWidget(title('Genetică'));f=QFormLayout();self.m=QComboBox();self.f=QComboBox();combo_rabbits(db,self.m,'M');combo_rabbits(db,self.f,'F');f.addRow('Mascul',self.m);f.addRow('Femelă',self.f);r.addLayout(f);b=button('Analizează perechea',True);b.clicked.connect(self.run);r.addWidget(b);self.out=QLabel();self.out.setWordWrap(True);r.addWidget(self.out);self.area=QScrollArea();self.area.setWidgetResizable(True);self.box=QWidget();self.list=QVBoxLayout(self.box);self.area.setWidget(self.box);r.addWidget(self.area,1);self.run()
    def run(self):
        clear(self.list);m=self.db.get(Rabbit,self.m.currentData());f=self.db.get(Rabbit,self.f.currentData())
        if not m or not f:return
        x=self.eng.compatibility(m,f);self.out.setText(f'{x["decision"]}\nConsangvinizare estimată: {x["kinship"]:.2f}%\n{x["reason"]}')
        for row in self.eng.top_females(m,20):self.list.addWidget(card(row['female'].name,f'{row["kinship"]:.2f}% · {row["decision"]}',row['reason']))
        self.list.addStretch()
class Health(ListPage):
    def __init__(self,db):
        super().__init__('Sănătate');self.db=db;self.mgr=HealthManager(db);self.refresh()
    def refresh(self):
        clear(self.list)
        for x in self.mgr.all():
            rr=self.db.get(Rabbit,x.rabbit_id);self.list.addWidget(card(f'{x.event_date} · {x.event_type}',f'{rr.name if rr else x.rabbit_id} · {x.event_status}',f'{x.product or ""} {x.dose or ""}',f'Scadență: {x.next_due or "-"}'))
        self.list.addStretch()
class Cages(ListPage):
    def __init__(self,db):super().__init__('Cuști');self.db=db;self.refresh()
    def refresh(self):
        clear(self.list);d={}
        for x in self.db.query(Rabbit).filter(Rabbit.status.in_(ACTIVE)).all():d.setdefault(x.cage_code or 'NEALOCAT',[]).append(x)
        for cage,rows in sorted(d.items()):self.list.addWidget(card(cage,', '.join(x.name for x in rows),f'Total {len(rows)} · M {sum(x.sex=="M" for x in rows)} · F {sum(x.sex=="F" for x in rows)}'))
        self.list.addStretch()
class Weight(QWidget):
    def __init__(self,db):
        super().__init__();self.db=db;r=QVBoxLayout(self);r.addWidget(title('Greutate'));self.rabbit=QComboBox();combo_rabbits(db,self.rabbit);r.addWidget(self.rabbit);self.w=QDoubleSpinBox();self.w.setRange(.001,30);self.w.setDecimals(3);self.w.setSuffix(' kg');r.addWidget(self.w);b=button('Salvează greutatea',True);b.clicked.connect(self.save);r.addWidget(b);r.addStretch()
    def save(self):
        rid=self.rabbit.currentData()
        if not rid:return
        x=WeightRecord(rabbit_id=rid,measured_on=date.today().isoformat(),weight_kg=self.w.value());self.db.add(x);rr=self.db.get(Rabbit,rid);rr.weight_kg=self.w.value();self.db.commit();log('WEIGHT_ADD',f'{rid}|{self.w.value()}');QMessageBox.information(self,'Greutate','Salvat.')
class Finance(ListPage):
    def __init__(self,db):super().__init__('Finanțe');self.db=db;self.refresh()
    def refresh(self):
        clear(self.list);rows=self.db.query(FinancialRecord).order_by(FinancialRecord.entry_date.desc()).limit(100).all()
        for x in rows:self.list.addWidget(card(f'{x.entry_date} · {x.direction}',f'{x.category} · {x.amount:.2f} lei',x.notes or ''))
        self.list.addStretch()
class DataTools(QWidget):
    def __init__(self,db):
        super().__init__();self.db=db;r=QVBoxLayout(self);r.addWidget(title('Date / Backup / Export'))
        for text,fn in [('Backup acum',self.backup),('Export bază SQLite',self.export_db),('Export Excel',self.export_excel),('Raport PDF',self.pdf)]:b=button(text);b.clicked.connect(fn);r.addWidget(b)
        self.out=muted('Excel și PDF sunt încărcate numai la utilizare, astfel nu pot opri startup-ul aplicației.');r.addWidget(self.out);r.addStretch()
    def backup(self):
        p=backup_dir()/f'rabbit_gestione_{datetime.now():%Y%m%d_%H%M%S}.db';self.db.commit();shutil.copy2(database_path(),p);self.out.setText('Backup intern: '+str(p))
    def export_db(self):
        p=temp_file('rabbit_gestione.db');self.db.commit();shutil.copy2(database_path(),p);v=save_document(self,p,'Salvează baza','SQLite DB (*.db)',p.name);self.out.setText('Salvat: '+v if v else 'Anulat')
    def export_excel(self):
        try:
            from backend.import_export.excel_manager import ExcelManager
            p=temp_file('iepuri_v12.xlsx');ExcelManager.export_rabbits(self.db.query(Rabbit).all(),p);v=save_document(self,p,'Salvează Excel','Excel (*.xlsx)',p.name);self.out.setText('Salvat: '+v if v else 'Anulat')
        except Exception as e:self.out.setText('EROARE EXCEL: '+str(e))
    def pdf(self):
        try:
            from backend.export.pdf_exporter import PDFExporter
            p=temp_file('raport_v12.pdf');PDFExporter().export_full_report(self.db,str(p));v=save_document(self,p,'Salvează PDF','PDF (*.pdf)',p.name);self.out.setText('Salvat: '+v if v else 'Anulat')
        except Exception as e:self.out.setText('EROARE PDF: '+str(e))
class MobileMainWindow(QWidget):
    def __init__(self):
        super().__init__();self.setWindowTitle('Gestiune Iepuri RM V12');self.db=SessionLocal();r=QVBoxLayout(self);self.stack=QStackedWidget();r.addWidget(self.stack,1);self.pages=[Home(self.db),Herd(self.db),Reproduction(self.db),Genetics(self.db),Health(self.db),Cages(self.db),Weight(self.db),Finance(self.db),DataTools(self.db)];[self.stack.addWidget(x) for x in self.pages];nav=QHBoxLayout()
        for i,text in [(0,'Acasă'),(1,'Efectiv'),(2,'Repro'),(3,'Genetică'),(8,'Date')]:b=QPushButton(text);b.clicked.connect(lambda _,n=i:self.stack.setCurrentIndex(n));nav.addWidget(b)
        r.addLayout(nav)
