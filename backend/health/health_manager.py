from datetime import datetime
from backend.database.health_model import HealthRecord
from backend.database.models import Rabbit
class HealthValidationError(ValueError): pass
class DuplicateHealthEventError(HealthValidationError): pass
class HealthManager:
    def __init__(self,session): self.session=session
    def _date(self,s,field='Data'):
        try:return datetime.strptime(s,'%Y-%m-%d').date()
        except (TypeError,ValueError):raise HealthValidationError(f'{field}: folosește AAAA-LL-ZZ.')
    def _validate(self,rabbit_id,event_type,event_date,next_due,event_status):
        rabbit=self.session.get(Rabbit,rabbit_id)
        if not rabbit: raise HealthValidationError('Iepurele selectat nu există.')
        event=self._date(event_date,'Data evenimentului')
        status=event_status or 'EFECTUAT'
        if status=='EFECTUAT' and event>datetime.now().date(): raise HealthValidationError('Data unui eveniment efectuat nu poate fi în viitor.')
        if next_due:
            due=self._date(next_due,'Următoarea dată')
            if due<event: raise HealthValidationError('Următoarea dată nu poate fi înaintea evenimentului.')
        return event
    def add(self,rabbit_id,event_type,event_date,product='',dose='',next_due=None,notes='',event_status='EFECTUAT',allow_duplicate=False):
        self._validate(rabbit_id,event_type,event_date,next_due,event_status)
        q=self.session.query(HealthRecord).filter_by(rabbit_id=rabbit_id,event_type=event_type,event_date=event_date,product=product or '')
        if q.first() and not allow_duplicate: raise DuplicateHealthEventError('Există deja un eveniment de același tip pentru acest iepure, în aceeași zi și cu același produs.')
        r=HealthRecord(rabbit_id=rabbit_id,event_type=event_type,event_date=event_date,product=product,dose=dose,next_due=next_due,notes=notes,event_status=event_status or 'EFECTUAT')
        self.session.add(r); self.session.commit(); return r
    def all(self):return self.session.query(HealthRecord).order_by(HealthRecord.event_date.desc(),HealthRecord.id.desc()).all()
    def due(self,days=30):
        if days<0: raise HealthValidationError('Intervalul de alertare nu poate fi negativ.')
        today=datetime.now().date();out=[]
        for r in self.all():
            # Următoarea dată este termenul principal pentru rapel/tratament,
            # indiferent dacă evenimentul inițial este EFECTUAT sau PLANIFICAT.
            # Pentru o programare fără next_due, event_date este chiar data planificată.
            target=getattr(r,'next_due',None)
            if not target and getattr(r,'event_status','EFECTUAT')=='PLANIFICAT':
                target=r.event_date
            if target:
                try:
                    d=target if hasattr(target,'year') and hasattr(target,'month') and hasattr(target,'day') else self._date(str(target),'Data scadentă')
                except (HealthValidationError,TypeError,ValueError):
                    continue
                diff=(d-today).days
                # Include termenele restante și toate cele care urmează în interval.
                if diff<=days:out.append((r,diff))
        return out
    def delete(self,record_id):
        r=self.session.get(HealthRecord,record_id)
        if not r: raise HealthValidationError('Evenimentul medical nu există.')
        self.session.delete(r); self.session.commit(); return True
    def update(self,record_id,rabbit_id,event_type,event_date,product='',dose='',next_due=None,notes='',event_status='EFECTUAT',allow_duplicate=False):
        r=self.session.get(HealthRecord,record_id)
        if not r: raise HealthValidationError('Evenimentul medical nu există.')
        self._validate(rabbit_id,event_type,event_date,next_due,event_status)
        q=self.session.query(HealthRecord).filter(HealthRecord.id!=record_id,HealthRecord.rabbit_id==rabbit_id,HealthRecord.event_type==event_type,HealthRecord.event_date==event_date,HealthRecord.product==(product or ''))
        if q.first() and not allow_duplicate: raise DuplicateHealthEventError('Există deja un eveniment de același tip pentru acest iepure, în aceeași zi și cu același produs.')
        r.rabbit_id=rabbit_id;r.event_type=event_type;r.event_date=event_date;r.product=product;r.dose=dose;r.next_due=next_due;r.notes=notes;r.event_status=event_status or 'EFECTUAT';self.session.commit();return r
