from datetime import datetime,timedelta
from backend.reproduction.reproduction_model import ReproductionRecord
class ReproductionValidationError(ValueError):pass

class ReproductionManager:
    def __init__(self,session):self.session=session
    def _date(self,s):
        try:return datetime.strptime(s,'%Y-%m-%d')
        except (TypeError,ValueError):raise ReproductionValidationError('Data invalidă. Folosește YYYY-MM-DD.')
    def register_mating(self,male,female,mating_date):
        if not male or male.sex!='M':raise ReproductionValidationError('Masculul selectat nu este valid.')
        if not female or female.sex!='F':raise ReproductionValidationError('Femela selectată nu este validă.')
        if male.id==female.id:raise ReproductionValidationError('Masculul și femela trebuie să fie diferiți.')
        if male.status in {'DEAD','SOLD','ARCHIVED','CULLED'} or female.status in {'DEAD','SOLD','ARCHIVED','CULLED'}:raise ReproductionValidationError('Iepurele nu este disponibil pentru reproducție.')
        d=self._date(mating_date)
        if d.date()>datetime.now().date():raise ReproductionValidationError('Data montei nu poate fi în viitor.')
        for rabbit,label in ((male,'Masculul'),(female,'Femela')):
            if rabbit.birth_date:
                age_days=(d.date()-self._date(rabbit.birth_date).date()).days
                if age_days<120: raise ReproductionValidationError(f'{label} este prea tânăr pentru reproducție (sub 120 zile).')
        if self.session.query(ReproductionRecord).filter(ReproductionRecord.female_id==female.id,ReproductionRecord.status=='MONTATA').first():raise ReproductionValidationError('Femela are deja o montă activă.')
        count=self.session.query(ReproductionRecord).count()+1;litter_id=f'L{d.year}-{count:04d}'
        while self.session.query(ReproductionRecord).filter_by(litter_id=litter_id).first():count+=1;litter_id=f'L{d.year}-{count:04d}'
        r=ReproductionRecord(litter_id=litter_id,male_id=male.id,female_id=female.id,mating_date=mating_date,expected_birth=(d+timedelta(days=31)).strftime('%Y-%m-%d'),status='MONTATA',kits_born=0,kits_alive=0,weaned=0,mortality=0,transferred_males=0,transferred_females=0)
        self.session.add(r);self.session.commit();return r
    def update_mating_date(self, record, mating_date):
        """Modifică data montei și recalculează data estimată a fătării."""
        if not record:
            raise ReproductionValidationError('Selectează o montă.')
        d = self._date(mating_date)
        if d.date() > datetime.now().date():
            raise ReproductionValidationError('Data montei nu poate fi în viitor.')
        if record.birth_date and d.date() > self._date(record.birth_date).date():
            raise ReproductionValidationError('Data montei nu poate fi după data fătării deja înregistrate.')
        male = self.session.get(self._rabbit_model(), record.male_id)
        female = self.session.get(self._rabbit_model(), record.female_id)
        for rabbit, label in ((male, 'Masculul'), (female, 'Femela')):
            if not rabbit:
                raise ReproductionValidationError(f'{label} asociat montei nu mai există.')
            if rabbit.birth_date:
                age_days = (d.date() - self._date(rabbit.birth_date).date()).days
                if age_days < 120:
                    raise ReproductionValidationError(f'{label} este prea tânăr pentru reproducție (sub 120 zile).')
        if record.status == 'MONTATA':
            active = self.session.query(ReproductionRecord).filter(
                ReproductionRecord.female_id == record.female_id,
                ReproductionRecord.status == 'MONTATA',
                ReproductionRecord.id != record.id,
            ).first()
            if active:
                raise ReproductionValidationError('Femela are deja o altă montă activă.')
        record.mating_date = mating_date
        record.expected_birth = (d + timedelta(days=31)).strftime('%Y-%m-%d')
        self.session.commit()
        return record

    def delete_mating(self, record):
        """Șterge monta dacă nu mai există pui în efectiv proveniți din cuib.

        Contoarele de transfer pot rămâne nenule după ștergerea manuală a puilor.
        În acest caz verificăm efectivul după origin_litter_id, nu ne bazăm doar
        pe contoarele istorice. Dacă mai există pui, ștergerea rămâne blocată.
        """
        if not record:
            raise ReproductionValidationError('Selectează o montă.')
        transferred = int(record.transferred_males or 0) + int(record.transferred_females or 0)
        rabbit_model = self._rabbit_model()
        survivors = self.session.query(rabbit_model).filter(
            rabbit_model.origin_litter_id == record.litter_id
        ).count()
        if survivors:
            raise ReproductionValidationError(
                f'Nu poți șterge această montă: mai există {survivors} pui în efectiv '
                'legați de acest cuib. Șterge-i sau corectează transferul înainte.'
            )
        # Puii au fost deja eliminați din efectiv: contoarele sunt doar date
        # istorice rămase și nu trebuie să blocheze operația.
        if transferred:
            record.transferred_males = 0
            record.transferred_females = 0
        self.session.delete(record)
        self.session.commit()

    def register_birth(self,record,born,alive,birth_date,notes=''):
        d=self._date(birth_date);born=int(born);alive=int(alive)
        if born<=0:raise ReproductionValidationError('Trebuie să existe cel puțin un pui fătat.')
        if alive<0 or alive>born:raise ReproductionValidationError('Puii vii trebuie să fie între 0 și puii fătați.')
        if d.date()>datetime.now().date():raise ReproductionValidationError('Fătarea nu poate fi în viitor.')
        if record.status not in {'MONTATA','FATATA'}: raise ReproductionValidationError('Acest cuib nu poate fi înregistrat ca fătat în starea curentă.')
        transferred=int(record.transferred_males or 0)+int(record.transferred_females or 0)
        if transferred and (born < transferred or alive < transferred): raise ReproductionValidationError('Nu poți reduce puii sub numărul deja transferat în efectiv.')
        if record.mating_date and d.date()<self._date(record.mating_date).date():raise ReproductionValidationError('Fătarea nu poate fi înaintea montei.')
        record.birth_date=birth_date;record.kits_born=born;record.kits_alive=alive;record.mortality=born-alive;record.notes=notes or record.notes;record.status='FATATA';self.session.commit();return record
    def register_weaning(self,record,weaned,weaning_date):
        if not record.birth_date:raise ReproductionValidationError('Înregistrează mai întâi fătarea.')
        if record.status not in {'FATATA','INTARCATA'}: raise ReproductionValidationError('Înțărcarea este disponibilă după înregistrarea fătării.')
        weaned=int(weaned);d=self._date(weaning_date)
        if d.date()>datetime.now().date():raise ReproductionValidationError('Înțărcarea nu poate fi în viitor.')
        if d.date()<self._date(record.birth_date).date():raise ReproductionValidationError('Înțărcarea nu poate fi înaintea fătării.')
        already=int(record.transferred_males or 0)+int(record.transferred_females or 0)
        if weaned<0 or weaned>int(record.kits_alive or 0):raise ReproductionValidationError('Înțărcații trebuie să fie între 0 și puii vii.')
        if weaned<already:raise ReproductionValidationError('Numărul înțărcaților nu poate fi mai mic decât puii deja transferați.')
        record.weaned=weaned;record.weaning_date=weaning_date;record.status='INTARCATA';self.session.commit();return record
    def transfer_to_herd(self,record,males,females,rabbit_model,cage_code=None,tattoo_prefix=None,line=None):
        males=int(males);females=int(females); total=males+females
        if males<0 or females<0 or total==0:raise ReproductionValidationError('Introdu cel puțin un pui pentru transfer.')
        if record.status!='INTARCATA':raise ReproductionValidationError('Transferul în efectiv se face după înțărcare.')
        transferred=int(record.transferred_males or 0)+int(record.transferred_females or 0)
        remaining=int(record.weaned or 0)-transferred
        if total>remaining:raise ReproductionValidationError(f'Transferul depășește puii disponibili. Disponibili: {remaining}.')
        created=[]
        for sex,count in [('M',males),('F',females)]:
            for _ in range(count):
                n=self._next_name(sex,rabbit_model); tattoo=self._next_tattoo(tattoo_prefix) if tattoo_prefix else None
                r=rabbit_model(name=n,sex=sex,line=line or 'YOUNG',status='YOUNG',birth_date=record.birth_date,father_id=record.male_id,mother_id=record.female_id,cage_code=cage_code,tattoo=tattoo,origin_litter_id=record.litter_id,notes=f'Transferat din cuib {record.litter_id}')
                self.session.add(r);created.append(r)
        record.transferred_males=int(record.transferred_males or 0)+males;record.transferred_females=int(record.transferred_females or 0)+females
        if record.transferred_males+record.transferred_females>=record.weaned:record.status='TRANSFERATI'
        self.session.commit();return created
    def _next_name(self,sex,model):
        vals=[r.name for r in self.session.query(model).all() if (r.name or '').upper().startswith(sex) and (r.name or '')[1:].isdigit()]
        for obj in self.session.new:
            if isinstance(obj,model) and (obj.name or '').upper().startswith(sex) and (obj.name or '')[1:].isdigit(): vals.append(obj.name)
        return f'{sex}{max([int(v[1:]) for v in vals] or [0])+1:04d}'
    def _next_tattoo(self,prefix):
        p=prefix.strip()
        if not p:return None
        model=self._rabbit_model(); rows=self.session.query(model).filter(model.tattoo.ilike(f'{p}%')).all()
        nums=[]
        for r in rows:
            tail=(r.tattoo or '')[len(p):]
            if tail.isdigit():nums.append(int(tail))
        for obj in self.session.new:
            if isinstance(obj,model):
                tail=(obj.tattoo or '')[len(p):] if (obj.tattoo or '').startswith(p) else ''
                if tail.isdigit():nums.append(int(tail))
        return f'{p}{max(nums or [0])+1:03d}'
    def _rabbit_model(self):
        from backend.database.models import Rabbit
        return Rabbit
    def all_records(self):return self.session.query(ReproductionRecord).order_by(ReproductionRecord.id.desc()).all()
    def get_record(self,rid):return self.session.query(ReproductionRecord).filter_by(id=rid).first()
    def due_soon_records(self,days=7):
        today=datetime.now().date();out=[]
        for r in self.all_records():
            if r.status=='MONTATA' and r.expected_birth:
                diff=(self._date(r.expected_birth).date()-today).days
                if 0<=diff<=days:out.append((r,diff))
        return out
    def overdue_records(self):
        today=datetime.now().date();out=[]
        for r in self.all_records():
            if r.status=='MONTATA' and r.expected_birth:
                diff=(today-self._date(r.expected_birth).date()).days
                if diff>0:out.append((r,diff))
        return out
