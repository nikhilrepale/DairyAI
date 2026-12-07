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
        return f'₹ {n:,.2f}'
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
    # its shaping font and English/numbers in a real Latin font, or the English
    # part silently disappears from rendered PDFs on phones.
    latin = 'Helvetica-Bold' if style.fontName == 'DairyDevaBold' else 'Helvetica'
    parts = re.findall(r'[\u0900-\u097f]+|[^\u0900-\u097f]+', str(value if value is not None else ''))
    html = ''.join(f'<font name="{style.fontName if re.search(r"[\u0900-\u097f]", p) else latin}">{escape(p)}</font>'
                   for p in parts)
    return Paragraph(html, style)


def _styles(shaping=True):
    # TrueType files are shipped with the backend so Render does not depend on
    # fonts installed on its ephemeral Linux image.
    _fonts()
    return {
        'title': ParagraphStyle('DairyTitle', fontName='DairyDevaBold', fontSize=16,
                                leading=23, textColor=_GREEN, spaceAfter=4, shaping=int(shaping)),
        'heading': ParagraphStyle('DairyHeading', fontName='DairyDevaBold', fontSize=11,
                                  leading=17, textColor=_INK, spaceBefore=6, spaceAfter=3,
                                  shaping=int(shaping)),
        'body': ParagraphStyle('DairyBody', fontName='DairyDeva', fontSize=9, leading=15,
                               textColor=_INK, shaping=int(shaping)),
        'small': ParagraphStyle('DairySmall', fontName='DairyDeva', fontSize=8, leading=12,
                                textColor=_INK, shaping=int(shaping)),
        'right': ParagraphStyle('DairyRight', fontName='DairyDeva', fontSize=9,
                                leading=15, alignment=TA_RIGHT, shaping=int(shaping)),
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
    canvas.drawString(38, 18, 'DairyAI - finalized bill / request document')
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
            _label(f"टर्म: {entry['start']} ते {entry['end']}", s['body']),
            Spacer(1, 8),
            _table([[ _label('रोल', s['body']),
                      _label(f"{b.get('code', '')} - {b.get('name', '')}" +
                             (f" | केंद्र: {b['center_name']}" if b.get('center_name') else ''), s['heading'])]],
                   [100, width - 100]),
            Spacer(1, 8),
            _label('दूध नोंदी', s['heading']),
        ])
        # Keep each recorded line, including multiple collections in one shift.
        rows = [[_label('दिनांक', s['small']), _label('सकाळ', s['center']), '', '', '', '',
                 _label('संध्याकाळ', s['center']), '', '', '', ''],
                [''] + [_label(x, s['small']) for x in ('लिटर', 'फॅट', 'एसएनएफ', 'दर', 'रक्कम') * 2]]
        grouped = {}
        for line in b.get('milk_lines') or []:
            day = str(line.get('date', ''))
            shift = str(line.get('session', '')).lower()
            if shift not in ('morning', 'evening'):
                # Unknown shifts remain visible, never silently dropped.
                day += ' ' + shift
            grouped.setdefault(day, {'morning': [], 'evening': []})['evening' if shift == 'evening' else 'morning'].append(line)
        for day, shifts in sorted(grouped.items()):
            for index in range(max(map(len, shifts.values()))):
                row = [_label(day, s['small'])]
                for shift in ('morning', 'evening'):
                    lines = shifts[shift]
                    line = lines[index] if index < len(lines) else None
                    row.extend([_label(_number(line.get(k), 3 if k == 'litres' else 2), s['small']) if line else ''
                                for k in ('litres', 'fat', 'snf', 'rate', 'amount')])
                rows.append(row)
        if not grouped:
            rows.append([_label('नोंदी नाहीत', s['small'])] + [''] * 10)
        grid = _table(rows, [width * .16] + [width * .084] * 10, header=True,
                      extra=[('SPAN', (1, 0), (5, 0)), ('SPAN', (6, 0), (10, 0)),
                             ('LEFTPADDING', (0, 0), (-1, -1), 2), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                             ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)])
        grid.repeatRows = 2
        story.append(grid)

        feeds = b.get('feed_lines') or []
        if feeds:
            story.append(_label('पशुखाद्य खरेदी', s['heading']))
            feeds_rows = [[_label(h, s['small']) for h in ('दिनांक', 'नोंद', 'रक्कम')]]
            feeds_rows += [[_label(f.get('date', ''), s['small']),
                            _label(' / '.join(f"{i.get('product', 'पशुखाद्य')} · {i.get('quantity', '')} { {'BAG':'पोते','KG':'किलो','TON':'टन','LITRE':'लिटर'}.get(i.get('unit'),i.get('unit',''))}" for i in (f.get('items') or [])) or 'पशुखाद्य खरेदी', s['small']),
                            _label(_money(f.get('amount')), s['right'])] for f in feeds]
            story.append(_table(feeds_rows, [width * x for x in (.3, .43, .27)], header=True))

        earnings = [[_label('जमा रक्कम', s['heading']), _label('रक्कम', s['right'])],
                    [_label('दूध रक्कम', s['body']), _label(_money(b.get('milk_amount')), s['right'])],
                    [_label('बचत व अनामत', s['body']), _label(_money(b.get('anamat_amount')), s['right'])],
                    [_label('फरकातून नफा', s['body']), _label(_money(max(Decimal('0'), Decimal(str(b.get('difference_amount') or 0)))), s['right'])],
                    [_label('बक्षीस / रिबेट', s['body']), _label(_money(b.get('rebate_amount', b.get('annual_rebate',0))), s['right'])]]
        earnings.append([_label('एकूण जमा', s['heading']), _label(_money(b.get('total_earnings')), s['right'])])

        deductions = [[_label('कपात', s['heading']), _label('रक्कम', s['right'])]]
        deduction_rows = [('पशुखाद्य',b.get('feed_amount',0)),
                          ('उचल हप्ता',b.get('advance_principal',0)),
                          ('उचल व्याज',b.get('advance_interest',0)),
                          ('इतर · अर्ज शुल्क',b.get('application_charges',0)),
                          ('इतर कपात',b.get('other_deductions',0))]
        for title, amount in deduction_rows:
            if Decimal(str(amount or 0)) != 0:
                deductions.append([_label(title, s['body']), _label(_money(amount), s['right'])])
        if Decimal(str(b.get('advance_outstanding_after', b.get('advance_outstanding',0)) or 0)) != Decimal('0'):
            deductions.append([_label('उचल बाकी', s['body']), _label(_money(b.get('advance_outstanding_after',0)), s['right'])])
        deductions.append([_label('एकूण कपात', s['heading']), _label(_money(b.get('total_deductions')), s['right'])])

        payable = Decimal(str(b.get('final_payable', b.get('payable',0)) or 0))
        final_label = 'शेतकऱ्याकडून येणे बाकी' if payable < 0 else 'शेतकऱ्याला देय रक्कम' if payable > 0 else 'हिशोब पूर्ण'
        final_table = [[_label(final_label, s['heading']), _label(_money(abs(payable)), s['right'])]]
        story.extend([_label('जमा रक्कम', s['heading']),
                      _table(earnings, [width * .65,width * .35], header=True,
                             extra=[('BACKGROUND',(0,-1),(-1,-1),_PALE)]),
                      _label('कपात', s['heading']),
                      _table(deductions, [width * .65,width * .35], header=True,
                             extra=[('BACKGROUND',(0,-1),(-1,-1),_PALE)]),
                      _label('अंतिम हिशोब', s['heading']),
                      _table(final_table, [width * .65,width * .35],
                             extra=[('BACKGROUND',(0,0),(-1,-1),_PALE),
                                    ('LINEABOVE',(0,0),(-1,0),1,_GREEN)]),
                      Spacer(1,24),
                      _label('शेतकरी सही: ________________________', s['small'])])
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