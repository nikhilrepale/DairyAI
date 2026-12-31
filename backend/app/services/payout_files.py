"""Bounded bank-file formatting and report parsing. No network/banking credentials."""
import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from zipfile import ZipFile, BadZipFile
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from .banking import build_payment_xlsx, ICICI_HEADERS

BANKS = {
    'ICICI': ('ICIC', 'https://nextcbi.icici.bank.in/'),
    'AXIS': ('UTIB', 'https://nfc.axis.bank.in/'),
    'SBI': ('SBIN', 'https://yonobusiness.sbi.bank.in/'),
    'HDFC': ('HDFC', 'https://corpssl.hdfc.bank.in/EnetSSL/'),
}
# Only fixed, official bank-owned HTTPS destinations; no arbitrary tenant URL,
# query parameters containing payment data, app-package guesses or credentials.
BANK_ALTERNATIVES = {'HDFC': 'https://corporatebanking.hdfc.bank.in/cbx/'}

def bank_handoff(bank):
    return {'portal': BANKS[bank][1], 'alternate_portal': BANK_ALTERNATIVES.get(bank)}

MAX_ROWS = 2500
MAX_SIZE = 2 * 1024 * 1024
FIELDS = {'debit_account','name','account','ifsc','amount','payment_mode','mobile','reference','payment_date','code','blank'}
DATE_FORMATS = {'DD-MM-YYYY':'%d-%m-%Y','DD/MM/YYYY':'%d/%m/%Y','YYYY-MM-DD':'%Y-%m-%d','DDMMYYYY':'%d%m%Y'}
REPORT_DEFAULT = {'reference':'Reference','amount':'Amount','status':'Status','utr':'UTR','reason':'Reason',
                  'paid':['PAID','SUCCESS','COMPLETED'],'failed':['FAILED','REJECTED','RETURNED']}

def default_template(bank):
    # Non-ICICI defaults are mapping EXAMPLES, not certified bank layouts.
    return {'format':'ICICI' if bank=='ICICI' else 'CSV','header':True,'delimiter':',',
            'columns':[[h,k] for h,k in zip(['Debit account','Beneficiary name','Account number','IFSC','Amount','Mode','Reference','Payment date'],
                ['debit_account','name','account','ifsc','amount','payment_mode','reference','payment_date'])],
            'filename':'{bank}_{date}_{id}.{ext}','date_format':'DD-MM-YYYY','mode':'NEFT',
            'report':dict(REPORT_DEFAULT)}

def validate_template(bank, raw):
    if bank not in BANKS or not isinstance(raw,dict): raise ValueError('Select a supported bank')
    allowed={'format','header','delimiter','columns','filename','date_format','mode','report','routing'}
    if set(raw)-allowed: raise ValueError('Unknown template option')
    t={**default_template(bank),**raw}
    if t['format'] not in ('CSV','TXT','XLSX','ICICI') or (t['format']=='ICICI' and bank!='ICICI'):
        raise ValueError('Invalid output format')
    if not isinstance(t['header'],bool) or t['delimiter'] not in (',','|','\t',';') or t['date_format'] not in DATE_FORMATS:
        raise ValueError('Invalid header, delimiter or date format')
    if t['mode'] not in ('NEFT','AS_SAVED','AUTO'):raise ValueError('Invalid payment mode')
    if 'routing' in t:
        r=t['routing']
        if t['mode']!='AUTO' or not isinstance(r,dict) or set(r)!={'same_bank','rtgs','rtgs_min'}:
            raise ValueError('Invalid automatic routing policy')
        if type(r['same_bank']) is not bool or type(r['rtgs']) is not bool or type(r['rtgs_min']) is not int or r['rtgs_min']<200000:
            raise ValueError('Invalid routing options or RTGS minimum')
    cols=t['columns']
    if not isinstance(cols,list) or not 1<=len(cols)<=40:raise ValueError('Provide 1–40 columns')
    for c in cols:
        if not isinstance(c,list) or len(c)!=2 or not all(isinstance(x,str) and len(x)<=120 for x in c) or not c[0].strip():
            raise ValueError('Column definition must be [header, field]')
        if c[1] not in FIELDS and not c[1].startswith('literal:'):raise ValueError('Unknown column field')
        if any(ord(x)<32 for x in ''.join(c)):raise ValueError('Invalid column control character')
    if t['format']!='ICICI' and not {'name','account','ifsc','amount','reference','debit_account'} <= {c[1] for c in cols}:
        raise ValueError('Template must include debit account, name, beneficiary account, IFSC, amount and unique reference')
    if len({c[0] for c in cols})!=len(cols):raise ValueError('Duplicate column header')
    name=t['filename']
    if not isinstance(name,str) or len(name)>100:raise ValueError('Invalid filename')
    try: sample=name.format(bank=bank,date='20261225',ddmmyy='251226',id='001',ext='csv')
    except (KeyError,ValueError,AttributeError,IndexError):raise ValueError('Invalid filename pattern')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,150}',sample) or '..' in sample or '{id}' not in name:
        raise ValueError('Unique filename must contain {id} and only safe characters')
    r=t['report']
    if not isinstance(r,dict) or set(r)!=set(REPORT_DEFAULT):raise ValueError('Complete report mapping is required')
    for k in ('reference','amount','status','utr','reason'):
        if not isinstance(r[k],str) or len(r[k])>100 or (k!='reason' and not r[k].strip()):raise ValueError('Invalid report column')
    if len({r[k].strip().casefold() for k in ('reference','amount','status','utr','reason') if r[k]}) != sum(bool(r[k]) for k in ('reference','amount','status','utr','reason')):raise ValueError('Duplicate report mapping')
    for k in ('paid','failed'):
        if not isinstance(r[k],list) or not r[k] or len(r[k])>30 or any(not isinstance(x,str) or not x.strip() or len(x)>60 for x in r[k]):
            raise ValueError('Map explicit final success and definitive nonpayment statuses')
    if {x.strip().casefold() for x in r['paid']} & {x.strip().casefold() for x in r['failed']}:
        raise ValueError('Conflicting status mappings')
    return t

def preview_columns(template):
    """Bank file columns in upload order, without writing/generating a file."""
    if template['format'] == 'ICICI':
        return list(zip(ICICI_HEADERS, (
            'literal:PAB_VENDOR','payment_mode','debit_account','name','account','ifsc','amount',
            'blank','blank','mobile','blank','blank','payment_date','reference',
            'blank','blank','blank','blank','blank')))
    return template['columns']


def preview_cells(template, row, day=None):
    """Read-only, masked bank-file cells. Missing draft values remain missing."""
    r = dict(row)
    if r.get('amount') is not None:
        r['amount'] = f"{Decimal(str(r['amount'])):.2f}"
    if day is not None:
        r['payment_date'] = day.strftime('%d-%m-%Y' if template['format']=='ICICI' else DATE_FORMATS[template['date_format']])
    if template['mode']=='NEFT':
        r['payment_mode']='NEFT'
    for field in ('debit_account','account','mobile'):
        value=str(r.get(field) or '')
        r[field]='•'*max(0,len(value)-4)+value[-4:] if value else ''
    return [key[8:] if key.startswith('literal:') else str(r.get(key,'') or '')
            for _,key in preview_columns(template)]


def make_file(bank,t,rows,day,batch_id):
    ext={'ICICI':'xlsx','XLSX':'xlsx','CSV':'csv','TXT':'txt'}[t['format']]
    filename=t['filename'].format(bank=bank,date=day.strftime('%Y%m%d'),ddmmyy=day.strftime('%d%m%y'),id=f'{batch_id:03d}',ext=ext)
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,150}',filename) or '..' in filename:raise ValueError('Invalid filename')
    normalized=[]
    for row in rows:
        if any(any(ord(ch)<32 for ch in str(row.get(k,''))) for k in ('name','mobile','account','debit_account','ifsc','code','reference')):
            raise ValueError('Unsafe control characters in bank details')
        r={**row,'amount':f"{Decimal(str(row['amount'])):.2f}",'payment_date':day.strftime(DATE_FORMATS[t['date_format']])}
        if t['mode']=='NEFT':r['payment_mode']='NEFT'
        normalized.append(r)
    if t['format']=='ICICI':
        data=build_payment_xlsx(normalized,day)
    else:
        def values(r):
            return [key[8:] if key.startswith('literal:') else str(r.get(key,'') or '') for _,key in t['columns']]
        headers=[c[0] for c in t['columns']]
        if t['format']=='XLSX':
            wb=Workbook(write_only=True);ws=wb.create_sheet('Payments')
            for row in ([headers] if t['header'] else [])+[values(r) for r in normalized]:
                cells=[]
                for val in row:
                    c=WriteOnlyCell(ws,value=val);c.data_type='s';cells.append(c)
                ws.append(cells)
            buffer=io.BytesIO();wb.save(buffer);data=buffer.getvalue()
        else:
            buffer=io.StringIO(newline='');writer=csv.writer(buffer,delimiter=t['delimiter'],lineterminator='\r\n')
            for row in ([headers] if t['header'] else [])+[values(r) for r in normalized]:
                # Do not alter beneficiary data to escape spreadsheet formulas; reject unsafe fields instead.
                if any(v.lstrip().startswith(('=','+','-','@')) or '\r' in v or '\n' in v for v in row):
                    raise ValueError('Unsafe text in bank file; correct beneficiary details')
                writer.writerow(row)
            data=buffer.getvalue().encode('utf-8' if t['format']=='CSV' else 'ascii')
    if len(data)>(1024*1024 if bank=='ICICI' else MAX_SIZE):raise ValueError('Bank file exceeds supported size')
    return filename,data

def report_rows(payload,filename,template):
    if not payload or len(payload)>MAX_SIZE:raise ValueError('Report must be at most 2 MB')
    suffix=filename.rsplit('.',1)[-1].lower()
    wb=None
    try:
        if suffix=='xlsx':
            with ZipFile(io.BytesIO(payload)) as z:
                if len(z.infolist())>100 or sum(x.file_size for x in z.infolist())>12*1024*1024:raise ValueError('Workbook too large')
            wb=load_workbook(io.BytesIO(payload),read_only=True,data_only=True,keep_links=False)
            ws=wb.active
            if (ws.max_column or 0)>60 or (ws.max_row or 0)>MAX_ROWS+1:raise ValueError('Report exceeds row/column limit')
            rows=ws.iter_rows(max_col=min(ws.max_column or 60,60),values_only=True)
        elif suffix=='xls':
            import xlrd
            x=xlrd.open_workbook(file_contents=payload,on_demand=True)
            sh=x.sheet_by_index(0)
            if sh.nrows>MAX_ROWS+1 or sh.ncols>60:raise ValueError('Report exceeds row/column limit')
            rows=(sh.row_values(i) for i in range(sh.nrows))
        elif suffix in ('csv','txt'):
            txt=payload.decode('utf-8-sig')
            try: dialect=csv.Sniffer().sniff(txt[:4096],delimiters=',;|\t')
            except csv.Error:raise ValueError('Cannot detect report delimiter')
            rows=csv.reader(io.StringIO(txt),dialect)
        else:raise ValueError('Upload XLSX, XLS, CSV or TXT report')
        def cell(v): return str(v if v is not None else '').strip()
        header=[cell(v).casefold() for v in next(rows,[])]
        if len(header)>60 or len(set(x for x in header if x))!=len([x for x in header if x]):raise ValueError('Invalid report header')
        r=template['report']; indexes={}
        for k in ('reference','amount','status','utr','reason'):
            if r[k].strip().casefold() in header and r[k]:indexes[k]=header.index(r[k].strip().casefold())
            elif k!='reason':raise ValueError('Missing report column: '+r[k])
        result=[]; seen=set()
        for i,row in enumerate(rows,1):
            if i>MAX_ROWS or len(row)>60:raise ValueError('Report exceeds row/column limit')
            if not any(cell(v) for v in row):continue
            d={k:cell(row[j]) if j<len(row) else '' for k,j in indexes.items()}
            if len(d['reference'])>24 or not d['reference'] or d['reference'] in seen:raise ValueError('Missing or duplicate payment reference')
            seen.add(d['reference'])
            try:amount=Decimal(d['amount'].replace(',',''))
            except InvalidOperation:raise ValueError('Invalid report amount')
            if not amount.is_finite() or amount<=0 or amount!=amount.quantize(Decimal('.01')):raise ValueError('Invalid report amount')
            status=d['status'].casefold()
            d['state']='PAID' if status in {x.strip().casefold() for x in r['paid']} else 'FAILED' if status in {x.strip().casefold() for x in r['failed']} else 'PENDING'
            d['amount']=amount
            if d['state']=='PAID' and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9/-]{3,119}',d['utr']):raise ValueError('Successful payment lacks a valid UTR/reference')
            d['reason']=d.get('reason','')[:255]
            result.append(d)
        if not result:raise ValueError('Report has no transactions')
        return result
    except (UnicodeError,BadZipFile,InvalidOperation,StopIteration,IndexError,KeyError) as exc:
        raise ValueError('Invalid bank report') from exc
    finally:
        if wb:wb.close()
