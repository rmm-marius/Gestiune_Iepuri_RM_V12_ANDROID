from datetime import date, datetime
import re
import unicodedata
from collections import OrderedDict
from openpyxl import load_workbook
from backend.database.models import Rabbit
from backend.services.rabbit_service import RabbitService, RabbitValidationError

class ExcelImportError(ValueError):
    pass

class ExcelImportResult:
    def __init__(self):
        self.processed = 0
        self.created = 0
        self.updated = 0
        self.pedigree_created = 0
        self.pedigree_linked = 0
        self.errors = []
        self.warnings = []
        self.name_map = {}

    @property
    def success(self):
        return not self.errors

class RabbitExcelImporter:
    """Importer for real breeder spreadsheets.

    Supports a main rabbit list plus a four-generation pedigree layout:
      NUME -> P1/P2 -> grandparents -> great-grandparents.

    In the supplied breeder format only NUME IEPURE represents owned rabbits.
    Ancestors appearing only in pedigree columns are created as PEDIGREE records,
    so they are available for genealogy without inflating the active herd.
    """
    ALIASES = {
        'name': {'name','nume','nume iepure','iepure','rabbit','rabbit name','denumire','nume_iepure'},
        'tattoo': {'tattoo','tatuaj','cod','cod iepure','id iepure','id','numar','nr','ear tag','ear_tag'},
        'cage_code': {'cage_code','cage','cusca','cușcă','cod cusca','cod cușcă','boxa','box'},
        'breed': {'breed','rasa','rasă'}, 'color': {'color','culoare'},
        'line': {'line','linie','linie genetica','linie genetică','linie genetica'},
        'sex': {'sex','gen'}, 'status': {'status','stare','situatie','situație'},
        'birth_date': {'birth_date','birth date','data n','data nașterii','data nasterii','data nastere','data naștere','data nastere','data nastere'},
        'acquired_date': {'acquired_date','data achizitiei','data achiziției','achizitie','achiziție'},
        'retired_date': {'retired_date','data retragerii','retragere'},
        'death_date': {'death_date','data decesului','deces'},
        'weight_kg': {'weight_kg','weight','greutate','greutate kg','kg'},
        'father_name': {'father_name','father','tata','tată','parinte 1','părinte 1','parinte- 1','părinte- 1','parinte1','parinte 1 nume','p1'},
        'mother_name': {'mother_name','mother','mama','mamă','parinte 2','părinte 2','parinte- 2','părinte- 2','parinte2','parinte 2 nume','p2'},
        'father_id': {'father_id','id tata','id tată','tata id'}, 'mother_id': {'mother_id','id mama','id mamă','mama id'},
        'origin_litter_id': {'origin_litter_id','litter_id','cuib','id cuib','cuib origine'},
        'notes': {'notes','observatii','observații','obs','note'},
        'age_months': {'varsta in luni','vârsta in luni','varsta luni','vârsta luni','age in months','age months'},
    }

    # Exact roles used by the user's spreadsheet.
    PEDIGREE_ALIASES = {
        'father_name': {'parinte 1','părinte 1','parinte- 1','părinte- 1','parinte1','p1'},
        'mother_name': {'parinte 2','părinte 2','parinte- 2','părinte- 2','parinte2','p2'},
        'father_father_name': {'bunic 1'},
        'father_mother_name': {'bunica 1'},
        'mother_father_name': {'bunic 2'},
        'mother_mother_name': {'bunica 2'},
        'father_father_father_name': {'strabunic 1','strabunic 01'},
        'father_father_mother_name': {'strabunica 1','strabunica 01'},
        'father_mother_father_name': {'strabunic 12'},
        'father_mother_mother_name': {'strabunica 13'},
        'mother_father_father_name': {'strabunic 21'},
        'mother_father_mother_name': {'strabunica 22'},
        'mother_mother_father_name': {'strabunic 23'},
        'mother_mother_mother_name': {'strabunica 24'},
    }

    ROLE_SEX = {
        'father_name':'M','mother_name':'F',
        'father_father_name':'M','father_mother_name':'F','mother_father_name':'M','mother_mother_name':'F',
        'father_father_father_name':'M','father_father_mother_name':'F','father_mother_father_name':'M','father_mother_mother_name':'F',
        'mother_father_father_name':'M','mother_father_mother_name':'F','mother_mother_father_name':'M','mother_mother_mother_name':'F',
    }

    def __init__(self, session):
        self.session = session
        self.service = RabbitService(session)

    @staticmethod
    def normalize_header(value):
        if value is None: return ''
        text = unicodedata.normalize('NFKD', str(value)).encode('ascii','ignore').decode('ascii')
        text = text.strip().lower().replace('_',' ').replace('-',' ')
        text = re.sub(r'\s+',' ',text)
        return text

    @classmethod
    def canonical_header(cls, value):
        n=cls.normalize_header(value)
        for canonical, aliases in cls.ALIASES.items():
            if n in {cls.normalize_header(a) for a in aliases}: return canonical
        for canonical, aliases in cls.PEDIGREE_ALIASES.items():
            if n in {cls.normalize_header(a) for a in aliases}: return canonical
        return n.replace(' ','_') if n else ''

    @staticmethod
    def clean(value):
        if value is None: return None
        if isinstance(value,str):
            value=value.strip()
            return value or None
        return value

    @staticmethod
    def normalize_date(value):
        if value in (None,''): return None
        if isinstance(value,datetime): return value.date().isoformat()
        if isinstance(value,date): return value.isoformat()
        text=str(value).strip()
        for fmt in ('%Y-%m-%d','%d.%m.%Y','%m/%d/%Y','%m-%d-%Y','%d/%m/%Y','%d-%m-%Y'):
            try: return datetime.strptime(text[:10],fmt).date().isoformat()
            except ValueError: pass
        try: return datetime.fromisoformat(text).date().isoformat()
        except ValueError: raise ExcelImportError(f'Data invalidă: {value!r}.')

    @staticmethod
    def normalize_sex(value):
        if value is None:return None
        s=str(value).strip().upper()
        return {'M':'M','MALE':'M','MASCUL':'M','MASCULIN':'M','F':'F','FEMALE':'F','FEMELA':'F','FEMELĂ':'F'}.get(s)

    @staticmethod
    def normalize_status(value):
        if value is None:return 'ACTIVE'
        s=str(value).strip().upper()
        return {'ACTIV':'ACTIVE','ACTIVE':'ACTIVE','REPRODUCERE':'BREEDING','BREEDING':'BREEDING','TINERET':'YOUNG','YOUNG':'YOUNG','VANDUT':'SOLD','VNDUT':'SOLD','MORT':'DEAD','DEAD':'DEAD','SACRIFICAT':'CULLED','CULLED':'CULLED','RETRAS':'ARCHIVED','RETIRED':'ARCHIVED','ARHIVAT':'ARCHIVED','ARCHIVED':'ARCHIVED','PEDIGREE':'PEDIGREE'}.get(s,s)

    @classmethod
    def load_rows(cls,path,sheet_name=None):
        wb=load_workbook(path,read_only=True,data_only=True)
        ws=wb[sheet_name] if sheet_name else wb.active
        first=next(ws.iter_rows(min_row=1,max_row=1,values_only=False),None)
        if first is None: wb.close(); return [],[]
        raw_headers=[c.value for c in first]; headers=[cls.canonical_header(v) for v in raw_headers]
        duplicates={h for h in headers if h and headers.count(h)>1}
        if duplicates: raise ExcelImportError('Coloane duplicate după normalizare: '+', '.join(sorted(duplicates)))
        rows=[]
        for line,values in enumerate(ws.iter_rows(min_row=2,values_only=True),start=2):
            if not any(v not in (None,'') for v in values):continue
            row={'_excel_line':line}
            for i,v in enumerate(values):
                if i<len(headers) and headers[i]:row[headers[i]]=cls.clean(v)
            rows.append(row)
        wb.close();return headers,rows

    def normalize_row(self,raw):
        d=dict(raw)
        d['name']=self.clean(d.get('name')); d['tattoo']=self.clean(d.get('tattoo'))
        d['sex']=self.normalize_sex(d.get('sex')); d['status']=self.normalize_status(d.get('status'))
        for k in ('birth_date','acquired_date','retired_date','death_date'):
            if d.get(k) is not None:d[k]=self.normalize_date(d[k])
        if d.get('weight_kg') not in (None,''):
            try:d['weight_kg']=float(d['weight_kg'])
            except:raise ExcelImportError(f'Greutate invalidă: {d["weight_kg"]!r}')
        for k in list(self.ROLE_SEX): d[k]=self.clean(d.get(k))
        return d

    def _find(self,value):
        if value in (None,''):return None
        s=str(value).strip()
        return self.session.query(Rabbit).filter(Rabbit.name==s).first() or self.session.query(Rabbit).filter(Rabbit.tattoo==s).first()

    def _get_or_create_ancestor(self,name,sex,result,cache):
        name=self.clean(name)
        if not name:return None
        key=(name,sex)
        if key in cache:return cache[key]
        r=self._find(name)
        if r and r.sex == sex:
            cache[key]=r; return r
        if r and r.sex and r.sex != sex:
            # Some breeder sheets reuse a label for two pedigree roles (e.g. the
            # same short code appears once in a male slot and once in a female
            # slot). Keep both identities instead of rejecting the whole file.
            alt_name=f'{name} [{sex}]'
            alt=self._find(alt_name)
            if alt:
                cache[key]=alt; return alt
            result.warnings.append(f'Înaintașul {name!r} apare cu sexe diferite; a fost separat ca {alt_name!r}.')
            name=alt_name
            key=(name,sex)
            r=None
        # Ancestors are pedigree-only records; they are not counted as active herd.
        r=Rabbit(name=name,sex=sex,status='PEDIGREE',notes='Creat automat din pedigree importat')
        self.session.add(r); self.session.flush(); result.pedigree_created+=1; cache[key]=r
        return r

    def _upsert_owned(self,d,result):
        if not d.get('name'):raise ExcelImportError('Numele iepurelui este obligatoriu pentru rândurile din efectiv.')
        if not d.get('sex'):raise ExcelImportError('Sexul este obligatoriu pentru rândurile din efectiv.')
        existing=self._find(d.get('tattoo')) if d.get('tattoo') else None
        existing=existing or self._find(d.get('name'))
        generated_name=bool(d.get('_generated_name'))
        allowed={'name','tattoo','cage_code','breed','color','line','sex','status','birth_date','acquired_date','retired_date','death_date','weight_kg','origin_litter_id','notes'}
        payload={k:v for k,v in d.items() if k in allowed}
        if existing:
            if generated_name: payload.pop('name',None)
            # Never overwrite an existing name with an artificial value and do not
            # erase existing values with blanks.
            payload={k:v for k,v in payload.items() if v not in (None,'') or k in {'sex','status'}}
            self.service.update_rabbit(existing.id,payload); result.updated+=1; return existing
        r=self.service.add_rabbit(payload); result.created+=1; return r

    def import_file(self,path):
        _,raw_rows=self.load_rows(path); result=ExcelImportResult(); normalized=[]
        # Validate the file's intended structure first.
        has_names=any(r.get('name') for r in raw_rows)
        has_tattoos=any(r.get('tattoo') for r in raw_rows)
        legacy_code_only=(not has_names and has_tattoos)
        if not has_names and not legacy_code_only:
            raise ExcelImportError('Nu există coloana/rânduri NUME IEPURE. Pentru importul de efectiv, NUME este identificatorul principal.')
        for raw in raw_rows:
            line=raw['_excel_line']
            try:
                d=self.normalize_row(raw)
                if legacy_code_only and not d.get('name') and d.get('tattoo'):
                    d['name']=f'Import-{d["tattoo"]}'; d['_generated_name']=True
                # In this breeder format only NUME rows are owned rabbits. Ancestors are pedigree references.
                if not d.get('name'): raise ExcelImportError('Numele iepurelui este obligatoriu.')
                if not d.get('sex'): raise ExcelImportError('Sexul este obligatoriu (M/F).')
                normalized.append(d)
            except Exception as exc: result.errors.append((line,str(exc)))
        if result.errors: return result

        # One transaction for the complete file. If a structural problem occurs,
        # no half-imported genealogy is left behind.
        cache={}
        try:
            for d in normalized:
                rabbit=self._upsert_owned(d,result); cache[('owned',d['name'])]=rabbit
                result.name_map[d['name']]=rabbit.id; result.processed+=1

            # Build all ancestor records and links, four generations deep.
            for d in normalized:
                rabbit=cache[('owned',d['name'])]
                role_to_child={
                    'father_name':rabbit,'mother_name':rabbit,
                    'father_father_name':None,'father_mother_name':None,'mother_father_name':None,'mother_mother_name':None,
                }
                father=self._get_or_create_ancestor(d.get('father_name'),'M',result,cache) if d.get('father_name') else None
                mother=self._get_or_create_ancestor(d.get('mother_name'),'F',result,cache) if d.get('mother_name') else None
                if father and mother and father.id==mother.id: raise ExcelImportError(f'{rabbit.name}: părinții sunt identici.')
                if father: rabbit.father_id=father.id
                if mother: rabbit.mother_id=mother.id
                # Parents' parents.
                ff=self._get_or_create_ancestor(d.get('father_father_name'),'M',result,cache) if d.get('father_father_name') else None
                fm=self._get_or_create_ancestor(d.get('father_mother_name'),'F',result,cache) if d.get('father_mother_name') else None
                mf=self._get_or_create_ancestor(d.get('mother_father_name'),'M',result,cache) if d.get('mother_father_name') else None
                mm=self._get_or_create_ancestor(d.get('mother_mother_name'),'F',result,cache) if d.get('mother_mother_name') else None
                if father:
                    if ff: father.father_id=ff.id
                    if fm: father.mother_id=fm.id
                if mother:
                    if mf: mother.father_id=mf.id
                    if mm: mother.mother_id=mm.id
                # Great-grandparents.
                gg={
                    'father_father_father_name':(ff,'M'),'father_father_mother_name':(ff,'F'),
                    'father_mother_father_name':(fm,'M'),'father_mother_mother_name':(fm,'F'),
                    'mother_father_father_name':(mf,'M'),'mother_father_mother_name':(mf,'F'),
                    'mother_mother_father_name':(mm,'M'),'mother_mother_mother_name':(mm,'F'),
                }
                for role,(child,sex) in gg.items():
                    if child and d.get(role):
                        anc=self._get_or_create_ancestor(d.get(role),sex,result,cache)
                        if sex=='M': child.father_id=anc.id
                        else: child.mother_id=anc.id
                result.pedigree_linked += sum(1 for x in [father,mother,ff,fm,mf,mm] if x)
            self.session.commit()
        except Exception as exc:
            self.session.rollback(); raise ExcelImportError(str(exc))
        return result
