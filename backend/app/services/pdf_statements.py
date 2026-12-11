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

_PDF_LOCK = RLock()
_LOG = logging.getLogger(__name__)

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)


_FONT_DIR = Path(__file__).resolve().parent / 'fonts'
_GREEN = colors.HexColor('#155b3c')
_PALE = colors.HexColor('#eff6ef')
_INK = colors.HexColor('#1a3024')


def _fonts():
    for name, file in [('DairyDeva', 'NotoSansDevanagari-Regular.ttf'),
                       ('DairyDevaBold', 'NotoSansDevanagari-Bold.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(_FONT_DIR / file), shapable=True))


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
    latin = 'Helvetica-Bold' if style.fontName == 'DairyDevaBold' else 'Helvetica'
    parts = re.findall(r'[\u0900-\u097f]+|[A-Za-z0-9₹]+|[^\u0900-\u097fA-Za-z0-9₹]+',
                       str(value if value is not None else ''))
    last_font = style.fontName
    rendered = []
    for index, part in enumerate(parts):
        if re.search(r'[\u0900-\u097f]', part):
            font = style.fontName
            last_font = font
        elif re.search(r'[A-Za-z0-9₹]', part):
            font = latin
            last_font = font
        else:
            font = last_font
            if index == 0:
                next_part = next((candidate for candidate in parts[1:] if candidate.strip()), '')
                if re.search(r'[A-Za-z0-9₹]', next_part):
                    font = latin
        rendered.append(f'<font name="{font}">{escape(part)}</font>')
    html = ''.join(rendered)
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
    canvas.line(36, 31, A4[0] - 36, 31)
    canvas.setFont('Helvetica', 8)
    canvas.setFillColor(colors.HexColor('#64766b'))
    canvas.drawString(38, 18, 'DairyAI | Farmer Bill')
    canvas.drawRightString(A4[0] - 38, 18, f'Page {doc.page}')
    canvas.restoreState()


def _pdf(story):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=36, rightMargin=36,
                            topMargin=38, bottomMargin=46, title='DairyAI PDF',
                            author='DairyAI')
    doc.build(story, onFirstPage=_page_footer, onLaterPages=_page_footer)
    return buffer.getvalue()


def _retry_pdf(builder):
    @wraps(builder)
    def wrapped(*args, **kwargs):
        # ReportLab font objects are shared; serialize document builds.
        with _PDF_LOCK:
            try:
                return builder(*args, **kwargs, shaping=True)
            except Exception:
                _LOG.exception("PDF shaping/rendering failed; retrying without shaping")
                return builder(*args, **kwargs, shaping=False)
    return wrapped


@_retry_pdf
def build_farmer_bills_pdf(dairy, bills, *, shaping=True):
    """One combined PDF, one farmer/term starts on a fresh page.

    ``bills`` is a sequence of {start, end, snapshot}. Use only finalized
    snapshots already loaded under a dairy-scoped permission check.
    """
    if not bills:
        raise ValueError('No finalized farmer bills to export')
    s = _styles(shaping)
    width = A4[0] - 72
    story = []
    for i, entry in enumerate(bills):
        b = entry['snapshot']
        if i:
            story.append(PageBreak())
        story.extend([
            _label(dairy, s['title']),
            _label('दूध बिल', s['heading']),
            _label(f"कालावधी: {entry['start']} ते {entry['end']}", s['body']),
            Spacer(1, 6),
            _table([[_label('शेतकरी', s['small']),
                     _label(f"{b.get('name', '')} / क्र. {b.get('code', '')}" +
                            (f" / केंद्र: {b['center_name']}" if b.get('center_name') else ''), s['body'])]],
                   [85, width - 85]),
            _label(f"एकूण दूध: {_number(b.get('litres'),3)} लिटर", s['body']),
            Spacer(1, 8),
        ])
        payable = Decimal(str(b.get('final_payable', b.get('payable',0)) or 0))
        final_label = 'डेअरीला द्यायची रक्कम' if payable < 0 else 'तुम्हाला मिळणारी रक्कम' if payable > 0 else 'हिशोब शून्य'
        final_table = [[_label(final_label, s['heading']), _label(_money(abs(payable)), s['right'])]]
        story.extend([_table(final_table, [width * .64,width * .36],
                              extra=[('BACKGROUND',(0,0),(-1,-1),_PALE),
                                     ('LINEABOVE',(0,0),(-1,0),1,_GREEN),
                                     ('TOPPADDING',(0,0),(-1,-1),9),
                                     ('BOTTOMPADDING',(0,0),(-1,-1),9)]),
                      Spacer(1, 7), _label('दूध नोंदी', s['heading'])])

        # A single readable row per collection keeps Marathi labels and values
        # from being squeezed into the former 11-column morning/evening grid.
        rows = [[_label(h, s['small']) for h in ('तारीख', 'पाळी / प्रकार', 'लिटर', 'फॅट', 'एस.एन.एफ.', 'दर', 'रक्कम')]]
        for line in b.get('milk_lines') or []:
            session = {'morning':'सकाळ', 'evening':'संध्याकाळ'}.get(str(line.get('session','')).lower(), str(line.get('session','')))
            milk_type = {'cow':'गाय', 'buffalo':'म्हैस'}.get(str(line.get('milk_type','')).lower(), '')
            shift_type = ' / '.join(part for part in (session, milk_type) if part) or '—'
            rows.append([_label(line.get('date',''),s['small']), _label(shift_type,s['small']),
                         _label(_number(line.get('litres'),3),s['right']),
                         _label(_number(line.get('fat'),2),s['right']),
                         _label(_number(line.get('snf'),2),s['right']),
                         _label(_money(line.get('rate')),s['right']),
                         _label(_money(line.get('amount')),s['right'])])
        if len(rows)==1:
            rows.append([_label('या कालावधीत दूध नोंदी नाहीत',s['small'])]+['']*6)
        story.append(_table(rows, [width*x for x in (.19,.16,.105,.095,.11,.15,.19)], header=True,
                            extra=[('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),
                                   ('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))

        feeds = b.get('feed_lines') or []
        if feeds:
            feeds_rows = [[_label(h, s['small']) for h in ('तारीख', 'खरेदी', 'रक्कम')]]
            feeds_rows += [[_label(f.get('date', ''), s['small']),
                            _label(' / '.join(f"{i.get('product', 'पशुखाद्य')} / {i.get('quantity', '')} { {'BAG':'पोते','KG':'किलो','TON':'टन','LITRE':'लिटर'}.get(i.get('unit'),i.get('unit',''))}" for i in (f.get('items') or [])) or 'पशुखाद्य खरेदी', s['small']),
                            _label(_money(f.get('amount')), s['right'])] for f in feeds]
            story.append(KeepTogether([_label('पशुखाद्य खरेदी', s['heading']),
                                       _table(feeds_rows, [width * x for x in (.3, .43, .27)], header=True)]))

        difference = Decimal(str(b.get('difference_amount') or 0))
        rebate = b.get('year_end_bonus', b.get('annual_rebate', b.get('rebate_amount',0)))
        credit_rows = [('दूधाची रक्कम', b.get('milk_amount',0)),
                       ('अनामत बचत', b.get('anamat_amount',0))]
        credit_total = Decimal(str(b.get('milk_amount') or 0)) + Decimal(str(b.get('anamat_amount') or 0))
        if difference > 0:
            credit_rows.append(('दूध दरातील फरक', difference)); credit_total += difference
        special_bonus = Decimal(str(b.get('special_bonus') or 0))
        if special_bonus:
            credit_rows.append(('विशेष बक्षीस', special_bonus)); credit_total += special_bonus
        if Decimal(str(rebate or 0)):
            credit_rows.append(('वार्षिक परतावा', rebate)); credit_total += Decimal(str(rebate))
        other_earnings = Decimal(str(b.get('other_earnings') or 0))
        if other_earnings:
            credit_rows.append(('इतर जमा', other_earnings)); credit_total += other_earnings
        earnings = [[_label('जमा', s['heading']), _label('रक्कम', s['right'])],
                    *[[_label(title, s['body']), _label(_money(amount), s['right'])]
                      for title, amount in credit_rows],
                    [_label('एकूण जमा', s['heading']), _label(_money(credit_total), s['right'])]]

        deductions = [[_label('कपात', s['heading']), _label('रक्कम', s['right'])]]
        other_deductions = Decimal(str(b.get('other_deductions', b.get('opening_carry_forward',0)) or 0))
        other_display = max(Decimal('0'), other_deductions - max(Decimal('0'), -difference))
        deduction_rows = [('पशुखाद्य',b.get('feed_amount',0)),
                          ('उचल हप्ता',b.get('advance_principal',0)),
                          ('उचलीचे व्याज',b.get('advance_interest',0)),
                          ('डेअरी शुल्क',b.get('platform_fee_collected',b.get('application_charges',0))),
                          ('मागील बाकी व इतर कपात',other_display)]
        if difference < 0:
            deduction_rows.append(('दूध दरातील फरक', abs(difference)))
        deduction_total = sum((Decimal(str(amount or 0)) for _, amount in deduction_rows), Decimal('0'))
        for title, amount in deduction_rows:
            if Decimal(str(amount or 0)) != 0:
                deductions.append([_label(title, s['body']), _label(_money(amount), s['right'])])
        deductions.append([_label('एकूण कपात', s['heading']), _label(_money(deduction_total), s['right'])])

        story.extend([_label('रकमेचा तपशील', s['heading']),
                      _table(earnings, [width * .65,width * .35], header=True,
                             extra=[('BACKGROUND',(0,-1),(-1,-1),_PALE)]),
                      _table(deductions, [width * .65,width * .35], header=True,
                             extra=[('BACKGROUND',(0,-1),(-1,-1),_PALE)])])
        outstanding = Decimal(str(b.get('advance_outstanding_after', b.get('advance_outstanding',0)) or 0))
        if outstanding:
            story.append(_label(f"पुढील हप्त्यासाठी उचल बाकी: {_money(outstanding)}", s['body']))
        story.extend([Spacer(1,10), _label('ही पावती अंतिम बिलावर आधारित आहे.', s['small']),
                      Spacer(1,20), _label('शेतकरी सही: ________________________', s['small'])])
    return _pdf(story)


@_retry_pdf
def build_advance_request_pdf(dairy, farmer_name, farmer_code, amount, requested_on: date, *, shaping=True):
    """Non-binding printable application only; never records or approves an advance."""
    s = _styles(shaping)
    story = [
        _label(dairy, s['title']),
        _label('अग्रिम रक्कम मागणी अर्ज / Advance request', s['heading']),
        Spacer(1, 15),
        _label(f'दिनांक / Date: {requested_on.isoformat()}', s['body']),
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
