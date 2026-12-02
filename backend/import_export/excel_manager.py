from datetime import date, datetime
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

class ExcelManager:
    HEADERS=['SEX','DATA NASTERE','NUME IEPURE','LINIE GENETICA','VARSTA in luni','PARINTE- 1','PARINTE- 2','BUNIC 1','BUNICA 1','BUNIC 2','BUNICA 2','Strabunic 1','STRABUNICA 1','Strabunic 12','STRABUNICA 13','STRABUNIC 21','STRABUNICA 22','STRABUNIC 23','STRABUNICA 24']
    headers=HEADERS
    @staticmethod
    def _age_months(value):
        if not value:return None
        try:
            born=value if isinstance(value,date) else datetime.fromisoformat(str(value)[:10]).date()
            today=date.today(); months=(today.year-born.year)*12+today.month-born.month
            return max(0,months-(today.day<born.day))
        except Exception:return None
    @classmethod
    def export_rabbits(cls,rabbits,path):
        rabbits=list(rabbits); by_id={r.id:r for r in rabbits}
        get=lambda rid: by_id.get(rid) if rid else None
        name=lambda obj: obj.name if obj else None
        wb=Workbook(); ws=wb.active; ws.title='Iepuri'; ws.append(cls.HEADERS)
        for cell in ws[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='1F6B50')
        for r in rabbits:
            if str(r.status or '').upper() in {'PEDIGREE','ANCESTOR'}:continue
            father,mother=get(r.father_id),get(r.mother_id)
            ff,fm=(get(father.father_id),get(father.mother_id)) if father else (None,None)
            mf,mm=(get(mother.father_id),get(mother.mother_id)) if mother else (None,None)
            ws.append(['MASCUL' if r.sex=='M' else 'FEMELA',r.birth_date,r.name,r.line,cls._age_months(r.birth_date),name(father) or getattr(r,'father_name_external',None),name(mother) or getattr(r,'mother_name_external',None),name(ff),name(fm),name(mf),name(mm),name(get(ff.father_id)) if ff else None,name(get(ff.mother_id)) if ff else None,name(get(fm.father_id)) if fm else None,name(get(fm.mother_id)) if fm else None,name(get(mf.father_id)) if mf else None,name(get(mf.mother_id)) if mf else None,name(get(mm.father_id)) if mm else None,name(get(mm.mother_id)) if mm else None])
        ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
        for i in range(1,len(cls.HEADERS)+1):ws.column_dimensions[get_column_letter(i)].width=20
        wb.save(path)
    @staticmethod
    def import_rows(path):
        wb=load_workbook(path,read_only=True,data_only=True)
        try:
            ws=wb.active; rows=list(ws.iter_rows(values_only=True))
            if not rows:return []
            headers=[str(x).strip() if x is not None else '' for x in rows[0]]
            return [{headers[i]:row[i] for i in range(min(len(headers),len(row))) if headers[i]} for row in rows[1:] if any(v not in (None,'') for v in row)]
        finally:wb.close()
