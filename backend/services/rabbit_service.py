from datetime import datetime
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from backend.database.database import SessionLocal
from backend.database.models import Rabbit, ReproductionRecord
from backend.audit.audit_manager import AuditManager

VALID_SEX={'M','F'}
VALID_STATUS={'ACTIVE','BREEDING','YOUNG','CULLED','DEAD','SOLD','ARCHIVED','PEDIGREE'}
class RabbitValidationError(ValueError): pass

class RabbitService:
    def __init__(self,db=None): self.db=db or SessionLocal(); self.audit=AuditManager()
    def close(self): self.db.close()
    def get_all(self,include_archived=True,include_pedigree=False):
        q=self.db.query(Rabbit)
        if not include_pedigree:
            q=q.filter(Rabbit.status.notin_(['PEDIGREE','ANCESTOR']))
        if not include_archived:
            q=q.filter(Rabbit.status.notin_(['ARCHIVED','DEAD','SOLD']))
        return q.order_by(Rabbit.id).all()
    def get_by_id(self,rabbit_id): return self.db.query(Rabbit).filter_by(id=rabbit_id).first()
    def search(self,term='',statuses=None,sex='ALL',include_pedigree=False):
        q=self.db.query(Rabbit)
        if not include_pedigree:
            q=q.filter(Rabbit.status.notin_(['PEDIGREE','ANCESTOR']))
        if term:
            p=f'%{term.strip()}%'
            q=q.filter(or_(Rabbit.name.ilike(p),Rabbit.tattoo.ilike(p),Rabbit.cage_code.ilike(p),Rabbit.breed.ilike(p),Rabbit.line.ilike(p),Rabbit.color.ilike(p)))
        if isinstance(statuses,str):
            statuses=[] if statuses in ('ALL','') else [statuses]
        statuses=[s for s in (statuses or []) if s and s!='ALL']
        if statuses:
            q=q.filter(Rabbit.status.in_(statuses))
        if sex!='ALL':
            q=q.filter(Rabbit.sex==sex)
        return q.order_by(Rabbit.name).all()
    def _parse_date(self,v,field):
        if v:
            try: return datetime.strptime(v,'%Y-%m-%d').date()
            except ValueError: raise RabbitValidationError(f'{field}: folosește YYYY-MM-DD.')
        return None
    def _validate(self,data,rabbit_id=None):
        name=(data.get('name') or '').strip(); sex=(data.get('sex') or '').upper(); status=(data.get('status') or 'ACTIVE').upper()
        if not name: raise RabbitValidationError('Numele este obligatoriu.')
        if sex not in VALID_SEX: raise RabbitValidationError('Sexul trebuie să fie M sau F.')
        if status not in VALID_STATUS: raise RabbitValidationError('Status invalid.')
        dates={k:self._parse_date(data.get(k),k) for k in ('birth_date','acquired_date','retired_date','death_date')}
        if dates['birth_date'] and dates['birth_date']>datetime.now().date(): raise RabbitValidationError('Data nașterii nu poate fi în viitor.')
        if dates['acquired_date'] and dates['acquired_date']>datetime.now().date(): raise RabbitValidationError('Data achiziției nu poate fi în viitor.')
        if dates['acquired_date'] and dates['birth_date'] and dates['acquired_date']<dates['birth_date']: raise RabbitValidationError('Data achiziției nu poate fi înaintea nașterii.')
        if dates['retired_date'] and dates['birth_date'] and dates['retired_date']<dates['birth_date']: raise RabbitValidationError('Data retragerii nu poate fi înaintea nașterii.')
        if dates['death_date'] and dates['birth_date'] and dates['death_date']<dates['birth_date']: raise RabbitValidationError('Decesul nu poate fi înaintea nașterii.')
        if dates['death_date'] and dates['death_date']>datetime.now().date(): raise RabbitValidationError('Data decesului nu poate fi în viitor.')
        if dates['retired_date'] and dates['retired_date']>datetime.now().date(): raise RabbitValidationError('Data retragerii nu poate fi în viitor.')
        if status in {'DEAD','CULLED'} and not dates['death_date']: raise RabbitValidationError('Pentru status DEATH/CULLED este necesară data decesului.')
        w=data.get('weight_kg')
        if w not in (None,''):
            try: w=float(w)
            except (TypeError,ValueError): raise RabbitValidationError('Greutatea trebuie să fie numerică.')
            if w<0 or w>30: raise RabbitValidationError('Greutatea trebuie să fie între 0 și 30 kg.')
        parent_ids=set()
        for pf,expected in [('father_id','M'),('mother_id','F')]:
            pid=data.get(pf)
            if pid is not None:
                if pid in parent_ids: raise RabbitValidationError('Tatăl și mama trebuie să fie iepuri diferiți.')
                parent_ids.add(pid)
                p=self.get_by_id(pid)
                if not p: raise RabbitValidationError(f'{pf}: părintele nu există.')
                if p.sex!=expected: raise RabbitValidationError(f'{pf}: sexul părintelui este invalid.')
                if rabbit_id and pid==rabbit_id: raise RabbitValidationError('Un iepure nu poate fi propriul părinte.')
                # Prevent pedigree cycles: a parent may not be a descendant of the edited rabbit.
                if rabbit_id:
                    seen=set(); stack=[pid]
                    while stack:
                        current=stack.pop()
                        if current in seen: continue
                        seen.add(current)
                        if current==rabbit_id: raise RabbitValidationError('Pedigree invalid: alegerea părintelui creează un ciclu.')
                        parent=self.get_by_id(current)
                        if parent:
                            stack.extend([x for x in (parent.father_id,parent.mother_id) if x])
        existing=self.db.query(Rabbit).filter(Rabbit.name==name)
        if rabbit_id: existing=existing.filter(Rabbit.id!=rabbit_id)
        if existing.first(): raise RabbitValidationError('Există deja un iepure cu acest nume.')
        tattoo=(data.get('tattoo') or '').strip()
        if tattoo:
            q=self.db.query(Rabbit).filter(Rabbit.tattoo==tattoo)
            if rabbit_id:q=q.filter(Rabbit.id!=rabbit_id)
            if q.first():raise RabbitValidationError('Tatuajul/codul există deja.')
    def add_rabbit(self,data):
        data=dict(data); self._validate(data); data['sex']=data['sex'].upper(); data['status']=data.get('status','ACTIVE').upper()
        if data.get('weight_kg') not in (None,''):data['weight_kg']=float(data['weight_kg'])
        r=Rabbit(**data); self.db.add(r)
        try:self.db.commit()
        except IntegrityError as e:self.db.rollback(); raise RabbitValidationError('Numele sau tatuajul există deja.') from e
        self.db.refresh(r); self.audit.log(f'ADD RABBIT id={r.id} name={r.name}'); return r
    def update_rabbit(self,rabbit_id,data):
        r=self.get_by_id(rabbit_id)
        if not r:raise RabbitValidationError('Iepurele nu există.')
        tracked=('name','tattoo','sex','status','birth_date','acquired_date','retired_date','death_date','father_id','mother_id','father_name_external','mother_name_external')
        before={k:getattr(r,k,None) for k in tracked}
        clean={k:getattr(r,k) for k in ('name','sex','status','birth_date','acquired_date','retired_date','death_date','weight_kg','father_id','mother_id')}
        clean.update(data)
        self._validate(clean,rabbit_id)
        for k,v in data.items():
            if hasattr(r,k):setattr(r,k,v)
        if r.weight_kg not in (None,''):r.weight_kg=float(r.weight_kg)
        self.db.commit(); self.db.refresh(r); changes=[f'{k}: {before[k]!r} -> {getattr(r,k,None)!r}' for k in tracked if before[k]!=getattr(r,k,None)]; self.audit.log(f'UPDATE RABBIT id={r.id} name={r.name}; '+('; '.join(changes))) if changes else None; return r
    def archive_rabbit(self,rabbit_id,status='ARCHIVED'):
        r=self.get_by_id(rabbit_id)
        if not r:return False
        if status not in VALID_STATUS:raise RabbitValidationError('Status de arhivare invalid.')
        r.status=status; self.db.commit(); self.audit.log(f'ARCHIVE RABBIT id={r.id} status={status}'); return True
    def permanent_delete(self, rabbit_id):
        """Ștergere doar pentru fișe fără istoric sau legături asociate."""
        from backend.database.models import HealthRecord, WeightRecord, HerdEvent, FinancialRecord
        r = self.get_by_id(rabbit_id)
        if not r:
            return False
        refs = self.db.query(ReproductionRecord).filter(
            (ReproductionRecord.male_id == rabbit_id) |
            (ReproductionRecord.female_id == rabbit_id)).count()
        descendants = self.db.query(Rabbit).filter(
            (Rabbit.father_id == rabbit_id) |
            (Rabbit.mother_id == rabbit_id)).count()
        other = sum((
            self.db.query(HealthRecord).filter_by(rabbit_id=rabbit_id).count(),
            self.db.query(WeightRecord).filter_by(rabbit_id=rabbit_id).count(),
            self.db.query(HerdEvent).filter_by(rabbit_id=rabbit_id).count(),
            self.db.query(FinancialRecord).filter_by(rabbit_id=rabbit_id).count(),
        ))
        if refs or descendants or other:
            raise RabbitValidationError(
                'Nu se poate șterge definitiv: există pedigree, reproducție '
                'sau istoric asociat. Folosește Arhivează.')
        self.db.delete(r)
        self.db.commit()
        self.audit.log(f'PERMANENT DELETE RABBIT id={rabbit_id}')
        return True
    def by_status(self,*statuses):return self.db.query(Rabbit).filter(Rabbit.status.in_(statuses)).order_by(Rabbit.name).all()
    def active(self):return self.by_status('ACTIVE')
    def breeding(self):return self.by_status('BREEDING')
    def young(self):return self.by_status('YOUNG')
    def herd(self):return self.by_status('ACTIVE','BREEDING','YOUNG')
    def pedigree(self):return self.by_status('PEDIGREE')
