"""Printable, tenant-scoped PDF documents built from finalized billing snapshots.

Do not recalculate amounts or expose bank account details here. The caller must
enforce owner/farmer permissions before passing finalized snapshots.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
import re
import logging
from functools import wraps
from threading import RLock
from fastapi import HTTPException

_PDF_LOCK = RLock()
_LOG = logging.getLogger(__name__)

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)
from .amount_words import marathi_rupees


_FONT_DIR = Path(__file__).resolve().parent / 'fonts'
_GREEN = colors.HexColor('#155b3c')
_PALE = colors.HexColor('#eff6ef')
_INK = colors.HexColor('#1a3024')


def _fonts():
    for name, file in [('DairyDeva', 'NotoSansDevanagari-Regular.ttf'),
                       ('DairyDevaBold', 'NotoSansDevanagari-Bold.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(_FONT_DIR / file), shapable=True))
    # ReportLab ships Vera with its wheel. Both faces must be TrueType so
    # HarfBuzz can shape mixed-script paragraphs, including ₹ and numbers.
    for name, file in [('DairyLatin', 'Vera.ttf'), ('DairyLatinBold', 'VeraBd.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(Path(reportlab.__file__).parent / 'fonts' / file), shapable=True))


def _money(value):
    try:
        n = Decimal(str(value if value is not None else '0'))
        if not n.is_finite():
            raise ValueError('Non-finite bill amount')
        return f'रु. {n:,.2f}'
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Invalid finalized bill amount') from exc


def _number(value, places=2):
    try:
        n = Decimal(str(value if value is not None else '0'))
        if not n.is_finite():
            raise ValueError('Non-finite bill number')
        return f'{n:,.{places}f}'
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Invalid finalized bill number') from exc


def _label(value, style):
    from xml.sax.saxutils import escape
    # Noto Sans Devanagari does not cover the Latin alphabet. Keep Marathi in
    # its shaping font and English/numbers in a real Latin font. Keep nearby
    # punctuation with the preceding run: ReportLab/HarfBuzz cannot shape a
    # single word that switches between a TTF face and a built-in Type1 face.
    latin = 'DairyLatinBold' if style.fontName == 'DairyDevaBold' else 'DairyLatin'
    text = str(value if value is not None else '')
    rendered_lines = []
    for line in text.splitlines() or ['']:
        parts = re.findall(r'[\u0900-\u097f₹0-9]+|[A-Za-z]+|[^\u0900-\u097f₹A-Za-z0-9]+', line)
        last_font = style.fontName
        rendered = []
        for index, part in enumerate(parts):
            if re.search(r'[\u0900-\u097f₹0-9]', part):
                font = style.fontName
                last_font = font
            elif re.search(r'[A-Za-z]', part):
                font = latin
                last_font = font
            else:
                font = last_font
                if index == 0:
                    next_part = next((candidate for candidate in parts[1:] if candidate.strip()), '')
                    if re.search(r'[A-Za-z]', next_part):
                        font = latin
            rendered.append(f'<font name="{font}">{escape(part)}</font>')
        rendered_lines.append(''.join(rendered))
    html = '<br/>'.join(rendered_lines)
    return Paragraph(html, style)


def _styles(shaping=True):
    # TrueType files are shipped with the backend so Render does not depend on
    # fonts installed on its ephemeral Linux image.
    _fonts()
    return {
        'title': ParagraphStyle('DairyTitle', fontName='DairyDevaBold', fontSize=16,
                                leading=23, textColor=_GREEN, spaceAfter=4, shaping=int(shaping)),
        'heading': ParagraphStyle('DairyHeading', fontName='DairyDevaBold', fontSize=12,
                                  leading=17, textColor=_INK, spaceBefore=6, spaceAfter=3,
                                  shaping=int(shaping)),
        'body': ParagraphStyle('DairyBody', fontName='DairyDeva', fontSize=10, leading=16,
                               textColor=_INK, shaping=int(shaping)),
        'small': ParagraphStyle('DairySmall', fontName='DairyDeva', fontSize=9, leading=13,
                                textColor=_INK, shaping=int(shaping)),
        'right': ParagraphStyle('DairyRight', fontName='DairyDeva', fontSize=10,
                                leading=16, alignment=TA_RIGHT, shaping=int(shaping)),
        'center': ParagraphStyle('DairyCenter', fontName='DairyDevaBold', fontSize=9,
                                 leading=14, alignment=TA_CENTER, shaping=int(shaping)),
        'compact': ParagraphStyle('DairyCompact', fontName='DairyDeva', fontSize=8.3,
                                  leading=10, textColor=_INK, shaping=int(shaping)),
        'compact_bold': ParagraphStyle('DairyCompactBold', fontName='DairyDevaBold', fontSize=8.6,
                                       leading=11, textColor=_INK, shaping=int(shaping)),
        'milk_cell': ParagraphStyle('DairyMilkCell', fontName='DairyDeva', fontSize=7.1,
                                    leading=8.2, textColor=_INK, alignment=TA_CENTER, shaping=int(shaping)),
        'milk_head': ParagraphStyle('DairyMilkHead', fontName='DairyDevaBold', fontSize=7.2,
                                    leading=8.3, textColor=_GREEN, alignment=TA_CENTER, shaping=int(shaping)),
    }


def _table(rows, widths, *, header=False, extra=None):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0, hAlign='LEFT')
    commands = [
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LINEBELOW', (0, -1), (-1, -1), 0.6, colors.HexColor('#dce8de')),
    ]
    if header:
        commands += [('BACKGROUND', (0, 0), (-1, 0), _PALE),
                     ('LINEBELOW', (0, 0), (-1, 0), 0.8, _GREEN)]
    if extra:
        commands.extend(extra)
    table.setStyle(TableStyle(commands))
    return table


def _page_footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor('#cedfcf'))
    page_width = doc.pagesize[0]
    canvas.line(36, 31, page_width - 36, 31)
    canvas.setFont('Helvetica', 8)
    canvas.setFillColor(colors.HexColor('#64766b'))
    canvas.drawString(38, 18, 'DairyAI | Farmer Bill')
    canvas.drawRightString(page_width - 38, 18, f'Page {doc.page}')
    canvas.restoreState()


def _pdf(story, pagesize=A4):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=pagesize, leftMargin=36, rightMargin=36,
                            topMargin=38, bottomMargin=46, title='DairyAI PDF',
                            author='DairyAI')
    doc.build(story, onFirstPage=_page_footer, onLaterPages=_page_footer)
    return buffer.getvalue()


def _retry_pdf(builder):
    @wraps(builder)
    def wrapped(*args, **kwargs):
        # ReportLab font objects are shared; serialize document builds.
        if not _PDF_LOCK.acquire(blocking=False):
            raise HTTPException(503, "PDF generation busy; retry shortly", headers={"Retry-After": "5"})
        try:
            try:
                return builder(*args, **kwargs, shaping=True)
            except Exception:
                _LOG.exception("PDF shaping/rendering failed; retrying without shaping")
                return builder(*args, **kwargs, shaping=False)
        finally:
            _PDF_LOCK.release()
    return wrapped


def _bill_slip(dairy, entry, s, width, compact):
    from .bill_presentation import bill_breakdown, calendar_days, display_date, dec, period_label
    from reportlab.lib.styles import ParagraphStyle
    b = entry['snapshot']
    # Monochrome, even in color printers. Preserve thousandths when meaningful.
    styles = {k: ParagraphStyle('Print'+k, parent=v, textColor=colors.black)
              for k, v in s.items()}
    cell, head = styles['milk_cell'], styles['milk_head']
    cell.fontSize = 9 if compact else 10
    cell.leading = 11.5 if compact else 13
    head.fontSize = 9 if compact else 10
    head.leading = cell.leading
    cell.alignment = TA_RIGHT
    heading = styles['compact_bold']
    heading.fontSize, heading.leading = (11, 14) if compact else (13, 17)
    body = styles['compact']
    body.fontSize, body.leading = (9, 12) if compact else (10, 14)
    def val(value, places=3):
        if value is None or value == '':
            return '—'
        n = dec(value)
        if places == 2:
            return _number(n, 2)
        # Trailing zeros are presentation only; never round a historic measurement.
        out=f'{n:.3f}'.rstrip('0').rstrip('.')
        return out if '.' in out else out+'.0'
    def line_table(rows, widths, extra=None):
        return _table(rows, widths, extra=[
            ('LEFTPADDING',(0,0),(-1,-1),2),('RIGHTPADDING',(0,0),(-1,-1),2),
            ('TOPPADDING',(0,0),(-1,-1),1),('BOTTOMPADDING',(0,0),(-1,-1),1),
            ('LINEBELOW',(0,-1),(-1,-1),.35,colors.grey), *(extra or [])])
    if compact:
        story = [line_table([[_label(dairy, heading), _label('दूध बिल', heading)]],
                            [width*.79, width*.21]),
                 _label(f"{b.get('name','')} / रोल {b.get('code','')}" +
                        (f" / केंद्र: {b['center_name']}" if b.get('center_name') else ''), body),
                 _label(period_label(entry['start'],entry['end']), body)]
    else:
        center = ParagraphStyle('ReceiptTitle',parent=styles['title'],alignment=TA_CENTER)
        center_body = ParagraphStyle('ReceiptIdentity',parent=body,alignment=TA_CENTER)
        story = [_label(dairy,center_body), _label('दूध बिल',center),
                 _label(b.get('name',''),center_body),
                 _label(period_label(entry['start'],entry['end']),center_body),Spacer(1,4)]
    days = calendar_days(entry['start'],entry['end'],b.get('milk_lines'))
    multiline = str(entry['start'])[:7] != str(entry['end'])[:7]
    day_label = lambda day: display_date(day)[:5] if multiline else day[-2:]
    metrics = ('लि.', 'FAT', 'SNF', 'दर ₹', 'रक्कम ₹')
    def cells(item):
        return [_label(val(item.get(field), 3 if field in ('litres','fat','snf') else 2), cell)
                for field in ('litres','fat','snf','rate','amount')] if item else [_label('—',cell)]*5
    # Milk type is retained whenever multiple entries/shift or buffalo milk.
    def type_label(item):
        return 'म्हैस' if item.get('milk_type') == 'buffalo' else 'गाय' if item.get('milk_type') == 'cow' else ''
    def typed_cells(item, indicate):
        result = cells(item)
        if item and indicate and type_label(item):
            result[0] = _label(type_label(item)+' '+val(item.get('litres')),cell)
        return result
    commands = []
    if compact:
        rows = [[_label('दि.',head),_label('सकाळ',head),'','','','',
                 _label('संध्याकाळ',head),'','','',''],
                ['']+[_label(v,head) for v in metrics*2]]
        commands += [('SPAN',(0,0),(0,1)),('SPAN',(1,0),(5,0)),('SPAN',(6,0),(10,0))]
        for day, shifts in days.items():
            morning, evening = shifts['morning'], shifts['evening']
            for i in range(max(1,len(morning),len(evening))):
                m = morning[i] if i<len(morning) else None
                e = evening[i] if i<len(evening) else None
                if i==0: commands.append(('LINEABOVE',(0,len(rows)),(-1,len(rows)),.35,colors.HexColor('#cfdcd2')))
                rows.append([_label(day_label(day) if i==0 else '',head)]+
                    typed_cells(m,len(morning)>1 or bool(m and m.get('milk_type')=='buffalo'))+
                    typed_cells(e,len(evening)>1 or bool(e and e.get('milk_type')=='buffalo')))
        day_width = 35 if multiline else 27
        weights = [1.15,.82,.82,.88,1.40]*2
        widths = [day_width]+[(width-day_width)*w/sum(weights) for w in weights]
        repeat = 2
    else:
        rows = [[_label(v,head) for v in ('दिवस','वेळ',*metrics)]]
        for index,(day, shifts) in enumerate(days.items()):
            first = True
            start_row = len(rows)
            for shift, label in [('morning','सकाळ'),('evening','संध्या.')]:
                for item in shifts[shift] or [None]:
                    indicate = item and (len(shifts[shift])>1 or item.get('milk_type')=='buffalo')
                    rows.append([_label(day_label(day) if first else '',head),
                                 _label(label+(' / '+type_label(item) if indicate and type_label(item) else ''),head)]+cells(item))
                    first = False
            commands.append(('LINEABOVE',(0,start_row),(-1,start_row),.4,colors.HexColor('#cfdcd2')))
            if index%2: commands.append(('BACKGROUND',(0,start_row),(-1,len(rows)-1),colors.HexColor('#f5f8f5')))
        widths = [width*w for w in (.10,.23,.12,.11,.11,.13,.20)]
        repeat=1
    table=Table(rows,colWidths=widths,repeatRows=repeat,hAlign='LEFT')
    table.setStyle(TableStyle(commands+[
        ('BACKGROUND',(0,0),(-1,repeat-1),_PALE),
        ('LINEBELOW',(0,repeat-1),(-1,repeat-1),.65,_GREEN),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
        *([('LINEAFTER',(5,0),(5,-1),.45,colors.grey)] if compact else []),
        ('LEFTPADDING',(0,0),(-1,-1),2),('RIGHTPADDING',(0,0),(-1,-1),2),
        ('TOPPADDING',(0,0),(-1,-1),1.5),('BOTTOMPADDING',(0,0),(-1,-1),1.5)]))
    if compact:
        story.extend([Spacer(1,3),table,Spacer(1,3),
                      _label(f"एकूण दूध: {val(b.get('litres'))} लि.",heading)])
    breakdown=bill_breakdown(b)
    if not compact:
        def receipt_money(value):
            # Same Indian grouping and decimal convention as the farmer view.
            n=dec(value)
            whole, fraction=f'{abs(n):.2f}'.split('.')
            tail=whole[-3:]
            lead=whole[:-3]
            groups=[]
            while lead:
                groups.insert(0,lead[-2:])
                lead=lead[:-2]
            return ('−' if n<0 else '')+'₹'+','.join(groups+[tail])+'.'+fraction
        data=[[_label('एकूण दूध',heading),_label(val(b.get('litres'))+' लि.',cell)]]
        commands=[('BACKGROUND',(0,0),(-1,0),_PALE)]
        for row in breakdown['receipt_rows']:
            important=row['kind'] in ('payable','owed','total')
            data.append([_label(row['label'],heading if important else body),
                         _label(receipt_money(row['value']),cell)])
            i=len(data)-1
            if row['kind'] in ('payable','owed'):
                commands.append(('BACKGROUND',(0,i),(-1,i),
                                 colors.HexColor('#fcf0de') if row['kind']=='owed' else _PALE))
        story.append(line_table(data,[width*.68,width*.32],commands))
        if any(dec(breakdown[k]) for k in ('credit_detail_difference','deduction_detail_difference','net_difference')):
            story.append(_label('बिलातील रकमेचा तपशील जुळत नाही; डेअरीकडे पडताळा.',body))
        if dec(breakdown['net_difference']):
            story.append(_label('निव्वळ फरक: '+receipt_money(breakdown['net_difference']),body))
        outstanding=dec(b.get('advance_outstanding_after',b.get('advance_outstanding')))
        if outstanding:
            story.append(_label('उचल बाकी: '+receipt_money(outstanding),body))
        story.extend([Spacer(1,5),_label('दैनंदिन दूध तपशील',heading),Spacer(1,2),table])
        return story
    credits, deductions=breakdown['credits'],breakdown['deductions']
    # Display all nonzero line items. Keep unexplained legacy gaps explicit.
    for items,key,label in [(credits,'credit_detail_difference','जमा तपशीलातील फरक'),
                            (deductions,'deduction_detail_difference','कपात तपशीलातील फरक')]:
        if dec(breakdown[key]):
            items.append([label,breakdown[key]])
    data=[[_label('जमा',heading),_label('रक्कम (रु.)',head),
           _label('कपात',heading),_label('रक्कम (रु.)',head)]]
    for i in range(max(len(credits),len(deductions))):
        row=[]
        for items in (credits,deductions):
            row+=([_label(items[i][0],body),_label(_number(items[i][1]),cell)] if i<len(items) else ['',''])
        data.append(row)
    data.append([_label('एकूण जमा',heading),_label(_number(breakdown['total_earnings']),cell),
                 _label('एकूण कपात',heading),_label(_number(breakdown['total_deductions']),cell)])
    story.append(line_table(data,[width*.31,width*.19,width*.31,width*.19]))
    payable=dec(breakdown['payable'])
    final_label='डेअरीला द्यायची रक्कम' if payable<0 else 'शेतकऱ्याला मिळणारी रक्कम' if payable>0 else 'हिशोब शून्य'
    story.append(line_table([[_label(final_label,heading),_label(_money(abs(payable)),heading)]],
                            [width*.68,width*.32]))
    if any(dec(breakdown[k]) for k in ('credit_detail_difference','deduction_detail_difference','net_difference')):
        story.append(_label('बिलातील रकमेचा तपशील जुळत नाही; डेअरीकडे पडताळा.',body))
    if dec(breakdown['net_difference']):
        story.append(_label('निव्वळ रकमेतील फरक: '+_money(breakdown['net_difference']),body))
    outstanding=dec(b.get('advance_outstanding_after',b.get('advance_outstanding')))
    if outstanding:
        story.append(_label('उचल बाकी: '+_money(outstanding),body))
    story.append(_label('शेतकरी सही: __________________',body))
    return story


@_retry_pdf
def build_farmer_bills_pdf(dairy, bills, *, compact=True, shaping=True):
    """A4 portrait: paired owner slips, or detailed one-term farmer statements.
    Exceptional long slips get their own page(s), never clipped or shrunk.
    """
    if not bills:
        raise ValueError('No finalized farmer bills to export')
    styles=_styles(shaping)
    margin=22
    width=A4[0]-2*margin-12
    height=A4[1]-2*margin-12
    half=height/2
    gap=12
    story=[]
    pending=None
    def extent(items):
        return sum(item.wrap(width,height)[1]+item.getSpaceBefore()+item.getSpaceAfter() for item in items)
    def page(items):
        if story:
            story.append(PageBreak())
        story.extend(items)
    for entry in bills:
        slip=_bill_slip(dairy,entry,styles,width,compact)
        used=extent(slip)
        if not compact or used > half-gap:
            if pending:
                page(pending[0])
                pending=None
            page(slip)
        elif pending is None:
            pending=(slip,used)
        else:
            first,first_height=pending
            cut=Table([['']],colWidths=[width],rowHeights=[1],hAlign='LEFT')
            cut.setStyle(TableStyle([('LINEABOVE',(0,0),(-1,0),.5,colors.grey,1,(3,3))]))
            page([KeepTogether(first),Spacer(1,max(1,half-first_height-1)),cut,
                  Spacer(1,gap),KeepTogether(slip)])
            pending=None
    if pending:
        page(pending[0])
    buffer=BytesIO()
    doc=SimpleDocTemplate(buffer,pagesize=A4,leftMargin=margin,rightMargin=margin,
                          topMargin=margin,bottomMargin=margin,title='DairyAI Bill',author='DairyAI')
    doc.build(story)
    return buffer.getvalue()


@_retry_pdf
def build_advance_request_pdf(dairy, farmer_name, farmer_code, amount, requested_on: date, *, shaping=True):
    """Non-binding printable application only; never records or approves an advance."""
    s = _styles(shaping)
    story = [
        _label(dairy, s['title']),
        _label('अग्रिम रक्कम मागणी अर्ज / Advance request', s['heading']),
        Spacer(1, 15),
        _label(f"दिनांक / Date: {requested_on.strftime('%d-%m-%Y')}", s['body']),
        Spacer(1, 16),
        _label('प्रति, व्यवस्थापक / अध्यक्ष, दुग्ध संस्था', s['body']),
        Spacer(1, 14),
        _label('विषय: अग्रिम रक्कम मिळणेबाबत विनंती.', s['heading']),
        Spacer(1, 13),
        _label(f'मी, {farmer_name} (रोल क्रमांक {farmer_code}), '
               f'आपल्या संस्थेकडे {_money(amount)} इतक्या अग्रिम रकमेची विनंती करीत आहे.',
               s['body']),
        Spacer(1, 18),
        _label('हा अर्ज केवळ विनंती आहे. डेअरी मालकाची मंजुरी नाही.', s['small']),
        Spacer(1, 70),
        _label('अर्जदाराची सही: _________________________', s['body']),
        Spacer(1, 23),
        _label('कार्यालयीन वापरासाठी: _________________________', s['body']),
    ]
    return _pdf(story)
