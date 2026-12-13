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

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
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
    text = str(value if value is not None else '')
    rendered_lines = []
    for line in text.splitlines() or ['']:
        parts = re.findall(r'[\u0900-\u097f]+|[A-Za-z0-9₹]+|[^\u0900-\u097fA-Za-z0-9₹]+', line)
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


@_retry_pdf
def build_farmer_bills_pdf(dairy, bills, *, shaping=True):
    """Compact landscape statements; each farmer/term starts on its own page."""
    if not bills:
        raise ValueError('No finalized farmer bills to export')
    s = _styles(shaping)
    width = A4[1] - 72
    story = []
    for i, entry in enumerate(bills):
        b = entry['snapshot']
        if i:
            story.append(PageBreak())
        story.extend([
            _label(dairy, s['title']),
            _table([[_label('दूध बिल', s['heading']),
                     _label(f"कालावधी: {entry['start']} ते {entry['end']}", s['compact_bold'])]],
                   [width * .5, width * .5], extra=[('BACKGROUND',(0,0),(-1,-1),_PALE)]),
            _table([[_label('शेतकरी', s['compact_bold']),
                     _label(f"{b.get('name', '')} · रोल क्र. {b.get('code', '')}" +
                            (f" · केंद्र: {b['center_name']}" if b.get('center_name') else ''), s['compact']),
                     _label(f"एकूण दूध: {_number(b.get('litres'),3)} लिटर", s['compact_bold'])]],
                   [70, width - 200, 130]),
            Spacer(1, 4), _label('सकाळ आणि संध्याकाळचे दूध', s['heading']),
        ])

        # One row per calendar day. Morning and evening each get dedicated
        # FAT/SNF/litres/rate/amount columns so the PDF can be checked at a glance.
        by_date = {}
        for line in b.get('milk_lines') or []:
            day = str(line.get('date') or '')
            by_date.setdefault(day, {'morning': [], 'evening': []})
            shift = str(line.get('session') or line.get('shift') or '').lower()
            shift = 'evening' if shift in ('evening', 'pm', 'संध्याकाळ') else 'morning'
            by_date[day][shift].append(line)

        header = [
            _label('तारीख', s['milk_head']),
            _label('सकाळ', s['milk_head']), '', '', '', '',
            _label('संध्याकाळ', s['milk_head']), '', '', '', '',
        ]
        subheader = [_label('दिवस', s['milk_head'])] + [
            _label(label, s['milk_head'])
            for label in ('फॅट', 'SNF', 'लिटर', 'दर रु.', 'रक्कम',
                          'फॅट', 'SNF', 'लिटर', 'दर रु.', 'रक्कम')
        ]
        rows = [header, subheader]
        for day, shifts in sorted(by_date.items()):
            cells = [_label(day or '—', s['milk_cell'])]
            for shift in ('morning', 'evening'):
                entries = shifts[shift]
                for field, places in (('fat', 2), ('snf', 2), ('litres', 3), ('rate', 2), ('amount', 2)):
                    if not entries:
                        cells.append(_label('—', s['milk_cell']))
                    else:
                        rendered = '\n'.join(
                            (_number(item.get(field), places) if field in ('fat', 'snf', 'litres')
                             else _money(item.get(field))) for item in entries
                        )
                        cells.append(_label(rendered, s['milk_cell']))
            rows.append(cells)
        if len(rows) == 2:
            rows.append([_label('या कालावधीत दूध नोंदी नाहीत', s['milk_cell'])] +
                        [_label('—', s['milk_cell']) for _ in range(10)])

        day_width = 48
        metric_widths = [40, 40, 52, 72, 157] * 2
        milk_table = Table(rows, colWidths=[day_width] + metric_widths,
                           repeatRows=2, hAlign='LEFT')
        milk_table.setStyle(TableStyle([
            ('SPAN', (1, 0), (5, 0)), ('SPAN', (6, 0), (10, 0)),
            ('BACKGROUND', (0, 0), (-1, 0), _PALE),
            ('BACKGROUND', (0, 1), (-1, 1), colors.HexColor('#f7faf7')),
            ('TEXTCOLOR', (0, 0), (-1, 1), _GREEN),
            ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#dce8de')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(milk_table)

        difference = Decimal(str(b.get('difference_amount') or 0))
        year_end = b.get('year_end_bonus')
        special = Decimal(str(b.get('special_bonus') or 0))
        rebate = Decimal(str(b.get('annual_rebate', b.get('rebate_amount', 0)) or 0))
        if year_end is None:
            year_end = rebate - special if special else rebate
        credits = [('दूधाची रक्कम', b.get('milk_amount', 0)),
                   (f"दूध दरातील वाढ ({_number(b.get('difference_rate'),2)} रु. / लिटर)", max(Decimal('0'), difference)),
                   ('वार्षिक परतावा', year_end), ('विशेष बक्षीस', special),
                   ('अनामत वितरण', b.get('anamat_distribution', 0)), ('इतर जमा', b.get('other_earnings', 0))]
        other_deductions = Decimal(str(b.get('other_deductions', b.get('opening_carry_forward', 0)) or 0))
        previous_carry = max(Decimal('0'), other_deductions - max(Decimal('0'), -difference))
        deductions = [('अनामत बचत', b.get('anamat_amount', 0)),
                      ('डिजिटल सेवा शुल्क', b.get('platform_fee_collected', b.get('application_charges', 0))),
                      ('व्यवस्थापन / इंधन खर्च', b.get('management_deduction', 0)),
                      ('पशुखाद्य', b.get('feed_amount', 0)),
                      ('उचल हप्ता', b.get('advance_principal', 0)),
                      ('उचलीचे व्याज', b.get('advance_interest', 0)),
                      ('दूध दरातील कपात', max(Decimal('0'), -difference)),
                      ('मागील बाकी', previous_carry)]
        credit_total = sum((Decimal(str(amount or 0)) for _, amount in credits), Decimal('0'))
        deduction_total = sum((Decimal(str(amount or 0)) for _, amount in deductions), Decimal('0'))

        def amount_table(title, items, total):
            data = [[_label(title, s['compact_bold']), _label('रक्कम', s['compact_bold'])]]
            data.extend([[_label(label, s['compact']), _label(_money(value), s['compact'])]
                         for label, value in items if Decimal(str(value or 0)) != 0])
            data.append([_label('एकूण', s['compact_bold']), _label(_money(total), s['compact_bold'])])
            return _table(data, [width * .38, width * .12], header=True,
                          extra=[('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),
                                 ('TOPPADDING',(0,0),(-1,-1),3),('BOTTOMPADDING',(0,0),(-1,-1),3),
                                 ('BACKGROUND',(0,-1),(-1,-1),_PALE)])
        story.extend([Spacer(1, 5),
                      _table([[amount_table('एकूण जमा', credits, credit_total),
                               amount_table('कपात', deductions, deduction_total)]],
                             [width / 2, width / 2],
                             extra=[('VALIGN',(0,0),(-1,-1),'TOP'),
                                    ('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),8)] )])
        payable = Decimal(str(b.get('final_payable', b.get('payable', 0)) or 0))
        final_label = ('डेअरीला द्यायची रक्कम' if payable < 0 else
                       'तुम्हाला मिळणारी रक्कम' if payable > 0 else 'हिशोब शून्य')
        story.extend([
            _table([[_label(final_label, s['heading']),
                     _label(_money(abs(payable)), s['right'])]], [width * .58, width * .42],
                   extra=[('BACKGROUND',(0,0),(-1,-1),_PALE),
                          ('LINEABOVE',(0,0),(-1,0),1,_GREEN),
                          ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]),
            _label(f"अक्षरी: {b.get('payable_in_words') or marathi_rupees(payable)} मात्र", s['compact_bold']),
        ])
        outstanding = Decimal(str(b.get('advance_outstanding_after', b.get('advance_outstanding', 0)) or 0))
        if outstanding:
            story.append(_label(f"पुढील हप्त्यासाठी उचल बाकी: {_money(outstanding)}", s['compact']))
        story.extend([Spacer(1, 6), _label('शेतकरी सही: ________________________', s['compact'])])
    return _pdf(story, pagesize=landscape(A4))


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
