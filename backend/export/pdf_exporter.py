from html import escape
from collections import defaultdict
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pathlib import Path
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether

from backend.database.models import Rabbit, ReproductionRecord, HealthRecord, WeightRecord, HerdEvent

# Unicode font with Romanian diacritics (avoids black squares in exported PDFs).
_FONT_DIRS = [Path(__file__).resolve().parents[2] / 'assets' / 'fonts', Path('/usr/share/fonts/truetype/dejavu')]
for _family, _filename in [('RabbitUnicode', 'DejaVuSans.ttf'), ('RabbitUnicode-Bold', 'DejaVuSans-Bold.ttf')]:
    if _family not in pdfmetrics.getRegisteredFontNames():
        for _directory in _FONT_DIRS:
            _font_path = _directory / _filename
            if _font_path.exists():
                pdfmetrics.registerFont(TTFont(_family, str(_font_path)))
                break
PDF_FONT = 'RabbitUnicode' if 'RabbitUnicode' in pdfmetrics.getRegisteredFontNames() else 'Helvetica'
PDF_FONT_BOLD = 'RabbitUnicode-Bold' if 'RabbitUnicode-Bold' in pdfmetrics.getRegisteredFontNames() else 'Helvetica-Bold'


def _s(value):
    if value is None or str(value).strip() == '':
        return '—'
    return escape(str(value)).replace('\n', '<br/>')


def _date_sort(value):
    return str(value or '')


class PDFExporter:
    """Generates a complete, readable PDF snapshot of the current rabbit herd."""

    def export_rabbits(self, rabbits, output_path):
        # Backwards-compatible simple export API.
        rabbits = list(rabbits)
        doc = SimpleDocTemplate(str(output_path), pagesize=landscape(A4), rightMargin=10*mm, leftMargin=10*mm)
        styles = getSampleStyleSheet()
        elems = [Paragraph('Efectiv iepuri', styles['Title']), Spacer(1, 8)]
        data = [['ID', 'Nume', 'Tatuaj', 'Cușcă', 'Rasă', 'Sex', 'Status', 'Naștere', 'Greutate', 'Linie']]
        for r in rabbits:
            data.append([_s(r.id), _s(r.name), _s(r.tattoo), _s(r.cage_code), _s(r.breed), _s(r.sex), _s(r.status), _s(r.birth_date), _s(r.weight_kg), _s(r.line)])
        elems.append(self._table(data, [12*mm, 30*mm, 24*mm, 20*mm, 25*mm, 15*mm, 20*mm, 22*mm, 20*mm, 25*mm], 7))
        doc.build(elems)

    def export_full_report(self, db, output_path):
        rabbits = db.query(Rabbit).order_by(Rabbit.name).all()
        by_id = {r.id: r for r in rabbits}
        active_statuses = {'ACTIVE', 'ACTIVE', 'YOUNG', 'BREEDING', 'ACTIV', 'ACTIVĂ', 'ACTIVA', 'TINER', 'TINERI', 'REPRODUCȚIE', 'REPRODUCTIE'}
        active = [r for r in rabbits if str(r.status or '').strip().upper() in active_statuses]
        litters = db.query(ReproductionRecord).order_by(ReproductionRecord.mating_date.desc()).all()
        health = db.query(HealthRecord).order_by(HealthRecord.event_date.desc()).all()
        weights = db.query(WeightRecord).order_by(WeightRecord.measured_on.desc()).all()
        exits = db.query(HerdEvent).order_by(HerdEvent.event_date.desc()).all()

        health_by_rabbit = defaultdict(list)
        for e in health: health_by_rabbit[e.rabbit_id].append(e)
        weights_by_rabbit = defaultdict(list)
        for e in weights: weights_by_rabbit[e.rabbit_id].append(e)
        litters_by_parent = defaultdict(list)
        for litter in litters:
            litters_by_parent[litter.male_id].append(litter)
            litters_by_parent[litter.female_id].append(litter)
        exits_by_rabbit = defaultdict(list)
        for e in exits:
            if e.rabbit_id is not None: exits_by_rabbit[e.rabbit_id].append(e)

        doc = SimpleDocTemplate(str(output_path), pagesize=landscape(A4), rightMargin=12*mm, leftMargin=12*mm, topMargin=15*mm, bottomMargin=15*mm, title='Raport complet crescătorie de iepuri')
        styles = getSampleStyleSheet()
        for _style in styles.byName.values():
            _style.fontName = PDF_FONT
        styles['Title'].fontName = PDF_FONT_BOLD
        styles['Heading1'].fontName = PDF_FONT_BOLD
        styles['Heading2'].fontName = PDF_FONT_BOLD
        styles.add(ParagraphStyle(name='SectionHeading', parent=styles['Heading1'], spaceBefore=8, spaceAfter=7, keepWithNext=True))
        styles.add(ParagraphStyle(name='SubHeading', parent=styles['Heading2'], spaceBefore=6, spaceAfter=4, keepWithNext=True))
        styles.add(ParagraphStyle(name='SmallCell', parent=styles['BodyText'], fontName=PDF_FONT, fontSize=7, leading=8.5))
        styles.add(ParagraphStyle(name='RabbitTitle', parent=styles['Heading1'], fontName=PDF_FONT_BOLD, fontSize=15, leading=18, textColor=colors.HexColor('#234c35'), spaceAfter=8))
        elems = [Paragraph('RAPORT COMPLET — GESTIUNE CRESCĂTORIE IEPURI', styles['Title']),
                 Paragraph('Situația efectivului, cuiburilor, cuștilor, sănătății și fișele individuale ale iepurilor activi', styles['BodyText']),
                 Spacer(1, 5*mm), Paragraph(f'Generat la: {_s(__import__("datetime").datetime.now().strftime("%d.%m.%Y %H:%M"))}', styles['BodyText']),
                 Paragraph(f'Iepuri activi: {len(active)} · Total în baza de date: {len(rabbits)} · Cuiburi/împerecheri: {len(litters)} · Evenimente medicale: {len(health)}', styles['BodyText']), Spacer(1, 4*mm)]

        # 1. Active herd list
        elems.append(Paragraph('1. EFECTIV ACTIV', styles['SectionHeading']))
        data = [['ID', 'Nume', 'Tatuaj', 'Sex', 'Rasă / culoare', 'Cușcă', 'Naștere', 'Greutate kg', 'Status']]
        for r in active:
            data.append([_s(r.id), _s(r.name), _s(r.tattoo), _s(r.sex), _s((r.breed or '') + ((' / ' + r.color) if r.color else '')), _s(r.cage_code), _s(r.birth_date), _s(r.weight_kg), _s(r.status)])
        elems.append(self._table(data, [9*mm, 25*mm, 20*mm, 12*mm, 29*mm, 17*mm, 20*mm, 18*mm, 22*mm], 6.5))

        # 2. Litters / breeding
        elems += [Spacer(1, 4*mm), Paragraph('2. CUIBURI ȘI REPRODUCȚIE', styles['SectionHeading'])]
        data = [['Cuib', 'Mascul', 'Femelă', 'Montă', 'Fătare estimată', 'Fătare reală', 'Născuți', 'Vii', 'Morți', 'Înțărcați', 'Transfer M/F', 'Status']]
        for x in litters:
            male, female = by_id.get(x.male_id), by_id.get(x.female_id)
            data.append([_s(x.litter_id), _s(male.name if male else f'ID {x.male_id}'), _s(female.name if female else f'ID {x.female_id}'), _s(x.mating_date), _s(x.expected_birth), _s(x.birth_date), _s(x.kits_born), _s(x.kits_alive), _s(x.mortality), _s(x.weaned), _s(f'{x.transferred_males or 0}/{x.transferred_females or 0}'), _s(x.status)])
        elems.append(self._table(data, [20*mm, 19*mm, 19*mm, 17*mm, 19*mm, 17*mm, 11*mm, 9*mm, 9*mm, 13*mm, 17*mm, 15*mm], 5.7, pagesize=landscape(A4)))

        # 3. Cages summarized from active animals and cage movements
        elems += [PageBreak(), Paragraph('3. CUȘTI ȘI OCUPARE', styles['SectionHeading'])]
        cage_members = defaultdict(list)
        for r in active:
            cage_members[(r.cage_code or '').strip() or 'Fără cușcă alocată'].append(r)
        data = [['Cușcă', 'Nr. iepuri activi', 'Iepuri']]
        for cage, members in sorted(cage_members.items(), key=lambda item: item[0].casefold()):
            data.append([_s(cage), str(len(members)), _s(', '.join(f'{r.name} ({r.sex or "?"})' for r in members))])
        if len(data) == 1: data.append(['—', '0', 'Nu există iepuri activi'])
        elems.append(self._table(data, [40*mm, 25*mm, 110*mm], 7))

        # 4. All health events
        elems += [Spacer(1, 4*mm), Paragraph('4. EVENIMENTE DE SĂNĂTATE', styles['SectionHeading'])]
        data = [['Data', 'Iepure', 'Tip eveniment', 'Status', 'Produs', 'Doză', 'Următorul termen', 'Note']]
        for h in health:
            r = by_id.get(h.rabbit_id)
            data.append([_s(h.event_date), _s(r.name if r else f'ID {h.rabbit_id}'), _s(h.event_type), _s(getattr(h, 'event_status', None)), _s(h.product), _s(h.dose), _s(h.next_due), _s(h.notes)])
        if len(data) == 1: data.append(['—', 'Nu există evenimente medicale', '—', '—', '—', '—', '—', '—'])
        elems.append(self._table(data, [18*mm, 24*mm, 23*mm, 18*mm, 22*mm, 15*mm, 24*mm, 55*mm], 6, pagesize=landscape(A4)))

        # 5. Full individual pages for active rabbits
        for index, r in enumerate(active):
            elems.append(PageBreak())
            elems.append(Paragraph(f'FIȘĂ INDIVIDUALĂ — {_s(r.name)}', styles['RabbitTitle']))
            elems.append(Paragraph('A. Identificare și date generale', styles['SubHeading']))
            details = [
                ['ID', _s(r.id), 'Nume', _s(r.name)], ['Tatuaj / identificator', _s(r.tattoo), 'Status', _s(r.status)],
                ['Sex', _s(r.sex), 'Rasă', _s(r.breed)], ['Culoare', _s(r.color), 'Linie', _s(r.line)],
                ['Cușcă actuală', _s(r.cage_code), 'Greutate actuală (kg)', _s(r.weight_kg)],
                ['Data nașterii', _s(r.birth_date), 'Data achiziției', _s(r.acquired_date)],
                ['Cuib de origine', _s(r.origin_litter_id), 'Data ieșirii/decesului', _s(r.retired_date or r.death_date)],
                ['Observații', _s(r.notes), '', '']]
            elems.append(self._table(details, [34*mm, 48*mm, 34*mm, 48*mm], 7, header=False))

            elems.append(Paragraph('B. Arbore genealogic', styles['SubHeading']))
            father = by_id.get(r.father_id) if r.father_id else None
            mother = by_id.get(r.mother_id) if r.mother_id else None
            pedigree = [
                ['Relație', 'Înregistrare', 'ID', 'Tatuaj', 'Sex', 'Naștere', 'Rasă / linie'],
                ['Tată', _s(father.name if father else (r.father_name_external or ('Necunoscut' if not r.father_id else f'ID {r.father_id}'))), _s(father.id if father else r.father_id), _s(father.tattoo if father else ''), _s(father.sex if father else 'Mascul'), _s(father.birth_date if father else ''), _s(((father.breed or '') + ' / ' + (father.line or '')).strip(' /') if father else '')],
                ['Mamă', _s(mother.name if mother else (r.mother_name_external or ('Necunoscut' if not r.mother_id else f'ID {r.mother_id}'))), _s(mother.id if mother else r.mother_id), _s(mother.tattoo if mother else ''), _s(mother.sex if mother else 'Femelă'), _s(mother.birth_date if mother else ''), _s(((mother.breed or '') + ' / ' + (mother.line or '')).strip(' /') if mother else '')],
            ]
            elems.append(self._table(pedigree, [15*mm, 35*mm, 12*mm, 20*mm, 15*mm, 20*mm, 47*mm], 6.5))
            # Include grandparents where parents are registered.
            grandparents = [['Bunic/bunică', 'Nume', 'ID', 'Tatuaj', 'Părinte înregistrat']]
            for label, parent in [('Bunici paterni', father), ('Bunici materni', mother)]:
                if parent:
                    for rel, pid in [('Tată', parent.father_id), ('Mamă', parent.mother_id)]:
                        gp = by_id.get(pid) if pid else None
                        grandparents.append([_s(label + ' — ' + rel), _s(gp.name if gp else (f'ID {pid}' if pid else 'Necunoscut')), _s(gp.id if gp else pid), _s(gp.tattoo if gp else ''), _s(parent.name)])
            if len(grandparents) > 1:
                elems.append(self._table(grandparents, [34*mm, 38*mm, 14*mm, 24*mm, 54*mm], 6.5))

            elems.append(Paragraph('C. Istoric greutate', styles['SubHeading']))
            data = [['Data măsurării', 'Greutate (kg)', 'Observații']]
            for w in weights_by_rabbit.get(r.id, []): data.append([_s(w.measured_on), _s(w.weight_kg), _s(w.notes)])
            if len(data) == 1: data.append(['—', 'Nu există măsurători înregistrate', '—'])
            elems.append(self._table(data, [35*mm, 35*mm, 94*mm], 6.5))

            elems.append(Paragraph('D. Istoric sănătate', styles['SubHeading']))
            data = [['Data', 'Eveniment', 'Status', 'Produs / tratament', 'Doză', 'Următorul termen', 'Note']]
            for h in health_by_rabbit.get(r.id, []): data.append([_s(h.event_date), _s(h.event_type), _s(getattr(h, 'event_status', None)), _s(h.product), _s(h.dose), _s(h.next_due), _s(h.notes)])
            if len(data) == 1: data.append(['—', 'Nu există evenimente medicale', '—', '—', '—', '—', '—'])
            elems.append(self._table(data, [17*mm, 21*mm, 17*mm, 30*mm, 15*mm, 24*mm, 40*mm], 6))

            elems.append(Paragraph('E. Istoric reproducție și cuiburi asociate', styles['SubHeading']))
            data = [['Cuib', 'Rol', 'Data montei', 'Fătare', 'Născuți', 'Vii', 'Morți', 'Înțărcați', 'Status']]
            for x in litters_by_parent.get(r.id, []):
                role = 'Mascul' if x.male_id == r.id else 'Femelă'
                data.append([_s(x.litter_id), role, _s(x.mating_date), _s(x.birth_date or x.expected_birth), _s(x.kits_born), _s(x.kits_alive), _s(x.mortality), _s(x.weaned), _s(x.status)])
            if len(data) == 1: data.append(['—', 'Fără înregistrări de reproducție', '—', '—', '—', '—', '—', '—', '—'])
            elems.append(self._table(data, [23*mm, 14*mm, 20*mm, 20*mm, 13*mm, 10*mm, 10*mm, 15*mm, 20*mm], 5.8))

            elems.append(Paragraph('F. Ieșiri din efectiv', styles['SubHeading']))
            data = [['Data', 'Tip', 'Detalii']]
            for e in exits_by_rabbit.get(r.id, []): data.append([_s(e.event_date), _s(e.event_type), _s(f'{e.reason or ""}; valoare: {e.amount if e.amount is not None else "—"}; {e.notes or ""}')])
            if len(data) == 1: data.append(['—', 'Nu există înregistrări', '—'])
            elems.append(self._table(data, [25*mm, 30*mm, 95*mm], 6.5))

        doc.build(elems, onFirstPage=self._footer, onLaterPages=self._footer)

    @staticmethod
    def _table(data, widths, font_size=7, header=True, pagesize=None):
        wrapped = []
        max_width = landscape(A4)[0] - 24*mm
        if widths and sum(widths) > max_width:
            factor = max_width / sum(widths)
            widths = [w * factor for w in widths]
        for ri, row in enumerate(data):
            wrapped.append([Paragraph(str(cell), ParagraphStyle(name='TableHeaderUnicode', fontName=PDF_FONT_BOLD, fontSize=font_size, leading=font_size+1.3, wordWrap='CJK') if ri == 0 and header else ParagraphStyle(name=f'cell_{ri}_{len(wrapped)}', fontName=PDF_FONT, fontSize=font_size, leading=font_size+1.3, wordWrap='CJK')) for cell in row])
        t = Table(wrapped, colWidths=widths, repeatRows=1 if header else 0, hAlign='LEFT', splitByRow=1)
        commands = [('GRID', (0,0), (-1,-1), .35, colors.HexColor('#9aa4ad')), ('VALIGN',(0,0),(-1,-1),'TOP'), ('LEFTPADDING',(0,0),(-1,-1),3), ('RIGHTPADDING',(0,0),(-1,-1),3), ('TOPPADDING',(0,0),(-1,-1),3), ('BOTTOMPADDING',(0,0),(-1,-1),3), ('FONTSIZE',(0,0),(-1,-1),font_size)]
        if header:
            commands += [('BACKGROUND',(0,0),(-1,0),colors.HexColor('#dce5e8')), ('TEXTCOLOR',(0,0),(-1,0),colors.HexColor('#20343d')), ('FONTNAME',(0,0),(-1,0),PDF_FONT_BOLD)]
            for row_i in range(1, len(data)):
                if row_i % 2 == 0: commands.append(('BACKGROUND',(0,row_i),(-1,row_i),colors.HexColor('#f5f7f8')))
        t.setStyle(TableStyle(commands))
        return t

    @staticmethod
    def _footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(PDF_FONT, 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(14*mm, 8*mm, 'Gestiune Crescătorie Iepuri — raport generat din baza de date')
        canvas.drawRightString(landscape(A4)[0]-12*mm, 8*mm, f'Pagina {doc.page}')
        canvas.restoreState()
