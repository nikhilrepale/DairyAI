"""Compact Excel export of finalized farmer bill snapshots, without bank accounts.

Uses the standard library to avoid loading large spreadsheet dependencies into
an always-on low-RAM FastAPI process. Never uses live (mutable) term previews.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

HEADERS = (
    'Roll No','Farmer Name','Centre','Term Start','Term End','Litres','Milk Amount',
    'Anamat Savings','Anamat Rate / L','Difference Profit','Rebate / Bonus',
    'Cattle Feed','Advance Installment','Advance Interest','Application Charges','Management Deduction','Other Deductions',
    'Total Earnings','Total Deductions','Final Payable','Amount to Pay','Unpaid Deductions','Remaining Advance','Opening Overdue','Ghasara Litres','Ghasara Deduction',
    'Feed Purchases','Feed Outstanding','Interest Outstanding','Anamat Outstanding','Ghasara Outstanding',
    'App Fee Outstanding','Management Outstanding','Rate Difference Outstanding','Other Outstanding','Legacy Outstanding',
    'Total Outstanding','Rate Difference Recovered','Legacy Recovered','Deferred Bakshis Deduction','Legacy Bakshis Release'
)
FIELDS = (
    'code','name','center_name',None,None,'litres','milk_amount','anamat_amount','anamat_rate',
    'difference_amount','rebate_amount','feed_amount','advance_principal','advance_interest',
    'application_charges','management_deduction','other_deductions','total_earnings','total_deductions','payable','payout',
    'carry_forward','advance_outstanding_after','opening_carry_forward','ghasara_litres','ghasara_amount',
    'feed_purchase_amount','due:feed','due:advance_interest','due:anamat','due:ghasara','due:platform_fee',
    'due:management','due:rate_difference','due:other','due:legacy','outstanding_total','rate_difference_recovered','legacy_recovered','bakshis_withheld','bakshis_release'
)


def _column(index: int) -> str:
    result = ''
    while index:
        index, digit = divmod(index-1, 26)
        result = chr(65+digit)+result
    return result


def _cell(col: int, row: int, value, *, numeric=False, header=False, litres=False) -> str:
    ref=f'{_column(col)}{row}'
    if numeric:
        if value is None:
            return f'<c r="{ref}"/>'
        try:
            dec=Decimal(str(value if value not in (None, '') else '0'))
        except InvalidOperation as exc:
            raise ValueError(f'Invalid amount in finalized snapshot at {ref}') from exc
        if not dec.is_finite():
            raise ValueError(f'Non-finite amount in finalized snapshot at {ref}')
        return f'<c r="{ref}" s="{3 if litres else 2}"><v>{dec}</v></c>'
    # Prevent spreadsheet formula injection by always writing text as inlineStr.
    safe=''.join(ch for ch in str(value if value is not None else '')
                 if ch in '\t\n\r' or ord(ch)>=32)
    style=' s="1"' if header else ''
    return f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{escape(safe, {"\"": "&quot;", "'": "&apos;"})}</t></is></c>'


def build_settlement_xlsx(bills: list[dict], start: str, end: str, *, trial=False) -> bytes:
    """Excel-only report of immutable snapshots; includes cash/unbanked farmers."""
    if not bills:
        raise ValueError('No finalized farmer bills available to export')
    headers=('TRIAL - NOT FOR PAYMENT',)+HEADERS+('Original Milk Amount','Trial Milk Price Change') if trial else HEADERS
    fields=('trial_marker',)+FIELDS+('trial_original_milk_amount','trial_milk_price_change') if trial else FIELDS
    custom=any('billable_litres' in b for b in bills)
    if custom:
        headers+=('Billable Litres','Configured Credits','Configured Deductions','Configured Outstanding','Rule Rate Adjustment','Deferred Rule Reserve')
        fields+=('billable_litres','custom_rule_credit_total','custom_rule_recovered','custom_rule_outstanding','custom_rate_delta','rule_reserve')
    rows=['<row r="1" ht="26" customHeight="1">'+''.join(
        _cell(index,1,title,header=True) for index,title in enumerate(headers,1))+'</row>']
    for row_index,bill in enumerate(bills,2):
        values=[]
        period_date_index=0
        for field in fields:
            if field=='trial_marker':
                values.append('SAMPLE ONLY - NOT FOR PAYMENT')
            elif field is None:
                values.append(start if period_date_index == 0 else end)
                period_date_index += 1
            elif field=='payout' and 'payout' not in bill:
                values.append(max(Decimal('0'),Decimal(str(bill.get('payable') or '0'))))
            elif field=='other_deductions':
                from .bill_presentation import deduction_parts
                values.append(deduction_parts(bill)[1])
            elif field.startswith('due:'):
                # Historical snapshots have no category breakdown. Leave them blank.
                values.append(bill.get('recovery',{}).get('categories',{}).get(field[4:],{}).get('outstanding'))
            elif field=='legacy_recovered':
                values.append(bill.get('recovery',{}).get('categories',{}).get('legacy',{}).get('recovered'))
            elif field=='feed_purchase_amount':
                values.append(bill.get(field, bill.get('feed_amount')))
            elif field=='rule_reserve':
                values.append(sum((Decimal(str(r['amount'])) for r in bill.get('custom_rule_deferred',[])),Decimal('0')))
            elif field=='billable_litres':
                values.append(bill.get(field,bill.get('litres')))
            elif field=='outstanding_total':
                values.append(bill.get(field))
            else: values.append(bill.get(field) or '0')
        rows.append(f'<row r="{row_index}">'+''.join(
            _cell(i,row_index,val,numeric=(i>=(7 if trial else 6)),litres=fields[i-1] in ('litres','ghasara_litres','billable_litres')) for i,val in enumerate(values,1))+'</row>')
    widths=[15,32,22,16,16,12,18,18,16,18,17,16,18,17,18,20,18,18,18,18,18,18,18,18,16,20]+[22]*(len(HEADERS)-26)
    if trial:widths=[34]+widths+[22,22]
    if custom:widths+=[22]*6
    cols=''.join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                 for i,w in enumerate(widths,1))
    worksheet=('<?xml version="1.0" encoding="UTF-8"?>'
      '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
      '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
      '<cols>'+cols+'</cols><sheetData>'+''.join(rows)+'</sheetData>'
      f'<autoFilter ref="A1:{_column(len(headers))}{len(bills)+1}"/></worksheet>')
    types=('<?xml version="1.0" encoding="UTF-8"?>'
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="application/xml"/>'
      '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
      '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
      '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
    rels=('<?xml version="1.0" encoding="UTF-8"?>'
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    book=('<?xml version="1.0" encoding="UTF-8"?>'
      '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
      '<sheets><sheet name="' + ('TRIAL - Not for payment' if trial else 'Farmer Settlements') + '" sheetId="1" r:id="rId1"/></sheets></workbook>')
    bookrels=('<?xml version="1.0" encoding="UTF-8"?>'
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
      '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    styles=('<?xml version="1.0" encoding="UTF-8"?>'
      '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
      '<numFmts count="2"><numFmt numFmtId="165" formatCode="#,##0.00;[Red](#,##0.00)"/><numFmt numFmtId="166" formatCode="#,##0.0##"/></numFmts>'
      '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>'
      '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
      '<fill><patternFill patternType="solid"><fgColor rgb="FF176D48"/><bgColor indexed="64"/></patternFill></fill></fills>'
      '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
      '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
      '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
      '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
      '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>')
    contents={'[Content_Types].xml':types,'_rels/.rels':rels,'xl/workbook.xml':book,
      'xl/_rels/workbook.xml.rels':bookrels,'xl/styles.xml':styles,'xl/worksheets/sheet1.xml':worksheet}
    blob=BytesIO()
    with ZipFile(blob,'w',compression=ZIP_DEFLATED,compresslevel=6) as archive:
        for path,xml in contents.items():archive.writestr(path,xml.encode('utf-8'))
    return blob.getvalue()
