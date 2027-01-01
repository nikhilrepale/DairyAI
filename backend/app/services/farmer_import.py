"""Bounded admin migration. The workbook is never persisted or logged."""
from __future__ import annotations
import csv
import hashlib
import io
import re
import unicodedata
from collections import Counter
from zipfile import ZipFile

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from ..models import AuditLog, Customer, Dairy, DairyCenter, CenterFarmer, FarmerMasterProfile
from .audit import record_audit
from .banking import validate_details, encrypt_details, BankConfigurationError
from .bank_branches import remember_branch
from .legacy_marathi import decode_shivaji
from .master_codes import center_code
from .roll_numbers import lock_center

MAX_BYTES=2_000_000
MAX_ROWS=1000
PHONE=re.compile(r"[6-9][0-9]{9}")
PAN=re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
AADHAAR=re.compile(r"[2-9][0-9]{11}")
ALIASES={
    'center':{'center','centre','centercode','centrecode','centerid','centreid'},
    'roll':{'code','roll','rollnumber','farmercode'},
    'name':{'naava','name','marathiname','farmername'},
    'english':{'englishname','nameenglish','accountholder','accountholdername','beneficiaryname'},
    'phone':{'phoneno','phone','mobile','mobileno'},
    'whatsapp':{'whatsappno','whatsapp','whatsappphone'},
    'aadhaar':{'adhar','aadhaar','aadhar','aadhaarnumber'},
    'pan':{'pan','panno'},
    'account':{'acno','accountno','accountnumber'},
    'bank':{'baknaava','bankname','bank'},
    'ifsc':{'isfccode','ifsccode','ifsc'},
    'village':{'village','gaon'},
}
def text(value):
    if value is None:return ''
    if isinstance(value,float) and value.is_integer():return str(int(value))
    return str(value).strip()

def canonical_roll(value):
    v=text(value).upper()
    return str(int(v)) if v.isascii() and v.isdigit() and len(v)<=30 and int(v)>0 else v

# Marathi headers are opt-in for the flexible migration parser. The legacy
# workbook and bank-import contracts retain their existing required columns.
MARATHI_HEADERS={
    'केंद्र':'center','संकलनकेंद्र':'center','सेंटर':'center','केंद्रकोड':'center',
    'रोलनंबर':'roll','रोलनं':'roll','रोल':'roll','क्रमांक':'roll','उत्पादकक्रमांक':'roll','उत्पादक':'roll',
    'नाव':'name','शेतकरी':'name','शेतकऱ्याचेनाव':'name','शेतकरीनाव':'name','उत्पादकनाव':'name',
    'मोबाईल':'phone','मोबाइल':'phone','फोन':'phone','मोबाईलनंबर':'phone',
    'गाव':'village','आधार':'aadhaar','आधारक्रमांक':'aadhaar','आधारनंबर':'aadhaar',
    'व्हॉट्सअॅप':'whatsapp','व्हाट्सअॅपफोन':'whatsapp','व्हॉट्सअॅपफोन':'whatsapp','पॅन':'pan','आयएफएससी':'ifsc','आयएफएससीकोड':'ifsc',
    'खातेक्रमांक':'account','बँकखातेनंबर':'account','बँकअकाउंटनंबर':'account','बँकनाव':'bank','बँकअकाउंट':'bank','बँक':'bank',
}
FLEX_HEADERS={'customername':'name','customer':'name','farmer':'name','rollno':'roll','mobilenumber':'phone','producername':'name','producerid':'roll'}

def read_workbook(payload, filename, *, require_roll=True):
    if not payload or len(payload)>MAX_BYTES:raise HTTPException(413,'Choose a workbook up to 2 MB')
    suffix=filename.lower().rsplit('.',1)[-1]
    try:
        if suffix=='xls':
            import xlrd
            book=xlrd.open_workbook(file_contents=payload,formatting_info=True,on_demand=True)
            sheet=book.sheet_by_index(0)
            if sheet.nrows>MAX_ROWS+1 or sheet.ncols>64:raise ValueError('Maximum 1000 rows and 64 columns')
            raw=[]
            for i in range(sheet.nrows):
                row=[]
                for j in range(sheet.ncols):
                    cell=sheet.cell(i,j)
                    font=book.font_list[book.xf_list[sheet.cell_xf_index(i,j)].font_index].name
                    row.append((text(cell.value), 'shivaji' in font.lower(), cell.ctype==xlrd.XL_CELL_NUMBER and (not float(cell.value).is_integer() or abs(cell.value)>=10**15)))
                raw.append(row)
            book.release_resources()
        elif suffix=='xlsx':
            # Reject compression bombs and limit the parser's workload.
            with ZipFile(io.BytesIO(payload)) as z:
                if len(z.infolist())>200 or sum(x.file_size for x in z.infolist())>12_000_000:raise ValueError('Workbook too large when expanded')
            from openpyxl import load_workbook
            book=load_workbook(io.BytesIO(payload),read_only=True,data_only=True,keep_links=False)
            sheet=book.worksheets[0]
            if (sheet.max_row or 0)>MAX_ROWS+1 or (sheet.max_column or 0)>64:raise ValueError('Maximum 1000 rows and 64 columns')
            raw=[]
            for i,row in enumerate(sheet.iter_rows()):
                if i>MAX_ROWS or len(row)>64:raise ValueError('Too many rows or columns')
                raw.append([(text(c.value), 'shivaji' in str(getattr(getattr(c,'font',None),'name','')).lower(), isinstance(c.value,(int,float)) and (abs(c.value)>=10**15 or not float(c.value).is_integer())) for c in row])
            book.close()
        elif suffix=='csv':
            raw=[[(text(c),False) for c in row] for row in csv.reader(io.StringIO(payload.decode('utf-8-sig')))]
        else:raise ValueError('Use XLS, XLSX or UTF-8 CSV')
    except Exception as exc:
        # Parser exceptions can include confidential cell values, never expose them.
        raise HTTPException(422,'Unable to read workbook; use a valid XLS, XLSX or UTF-8 CSV with at most 1000 rows') from exc
    if not raw or len(raw)>MAX_ROWS+1 or any(len(r)>64 for r in raw):raise HTTPException(422,'Invalid workbook dimensions')
    headers={}
    for j,header in enumerate(raw[0]):
        value=header[0]
        key=re.sub(r'[^a-z0-9]','',value.lower())
        marathi_key=re.sub(r'\s+','',unicodedata.normalize('NFC',value))
        for field,aliases in ALIASES.items():
            if key in aliases or (not require_roll and (MARATHI_HEADERS.get(marathi_key)==field or FLEX_HEADERS.get(key)==field)):
                if field in headers:raise HTTPException(422,'Duplicate workbook column')
                headers[field]=j
    if require_roll and not {'roll','name'}<=headers.keys():raise HTTPException(422,'Workbook must contain roll/code and name columns')
    if not require_roll and not ({'name','english'} & headers.keys()):raise HTTPException(422,'Workbook must contain a farmer name column')
    rows=[]
    for i,line in enumerate(raw[1:],2):
        if not any(c[0] for c in line):continue
        def cell(field):
            j=headers.get(field,-1)
            return line[j] if 0<=j<len(line) else ('',False)
        row={k:cell(k)[0] for k in ALIASES}
        row['line']=i
        account_cell=cell('account')
        row['unsafe_account']=len(account_cell)>2 and bool(account_cell[2])
        row['legacy']=cell('name')[1]
        row['name'],row['name_ok']=decode_shivaji(row['name']) if row['legacy'] else (row['name'],True)
        if cell('bank')[1]:
            row['bank'],row['bank_ok']=decode_shivaji(row['bank'])
        else:row['bank_ok']=True
        if not row['name'] and row['english']:row['name']=row['english']
        if not require_roll:
            # Devanagari digits are exact equivalents, not OCR guesses.
            digits=str.maketrans('०१२३४५६७८९','0123456789')
            for k in ('roll','phone','whatsapp','aadhaar','account','ifsc'):
                row[k]=row[k].translate(digits)
        rows.append(row)
    if not rows:raise HTTPException(422,'Workbook has no farmer rows')
    return rows

def _mapping(db,dairy_id,rows,mapping,row_centers):
    """Resolve source defaults and explicit per-row destinations, tenant scoped."""
    centers=db.query(DairyCenter).filter_by(dairy_id=dairy_id,active=True).all()
    by_id={c.id:c for c in centers}
    planned={}
    def resolve(v):
        if not isinstance(v,dict):raise HTTPException(422,'Invalid collection centre mapping')
        if 'id' in v:
            if type(v['id']) is not int or v['id'] not in by_id:raise HTTPException(422,'Select a centre in the current dairy')
            return v['id']
        name=v.get('name','')
        if not isinstance(name,str) or not 2<=len(name.strip())<=120:raise HTTPException(422,'Enter a valid new centre name')
        name=name.strip()
        matches=[c for c in centers if c.name.strip().casefold()==name.casefold()]
        if len(matches)>1:raise HTTPException(422,'Ambiguous centre name; select an existing centre')
        return matches[0].id if matches else planned.setdefault(name.casefold(),name)
    source_codes={r['center'] for r in rows}
    lines={str(r['line']) for r in rows}
    if set(row_centers)-lines:
        raise HTTPException(422,'Unknown workbook centre or row; review again')
    targets={source:resolve(v) for source,v in mapping.items() if source in source_codes}
    individual={line:resolve(v) for line,v in row_centers.items()}
    return targets,individual

def _already_imported(db,dairy_id,digest):
    return any((a.details or {}).get('digest')==digest for a in db.query(AuditLog).filter_by(
        dairy_id=dairy_id,action='platform_farmer_workbook_import').all())

def inspect_import(db,dairy_id,rows,mapping,overrides,skip_blank,digest,row_centers=None,include_bank=False):
    targets,individual=_mapping(db,dairy_id,rows,mapping,row_centers or {})
    existing=db.query(Customer).filter_by(dairy_id=dairy_id,active=True).all()
    known={(c.center_id,canonical_roll(c.code)):c for c in existing}
    from .farmer_contacts import normalized_phone
    occupied_phones={normalized_phone(c.phone) for c in existing if c.phone}
    counts=Counter(r['phone'] for r in rows if PHONE.fullmatch(r['phone']))
    if set(overrides)-{str(r['line']) for r in rows} or any(not isinstance(v,str) or len(v)>120 for v in overrides.values()):
        raise HTTPException(422,'Invalid name corrections; review again')
    # Count ALL named rows in the destination, not merely the second duplicate.
    # This also surfaces a roll conflict on a row with a separate name error.
    prepared=[]
    for r in rows:
        row=dict(r)
        line=str(row['line'])
        if line in overrides:
            row['name']=overrides[line].strip()
            row['name_ok']=True
        row['target']=individual.get(line,targets.get(row['center']))
        prepared.append(row)
    rolls=Counter((r['target'],canonical_roll(r['roll'])) for r in prepared
                  if r['name'] and r['target'] is not None and r['roll'] and len(r['roll'])<=30)
    result=[]
    for row in prepared:
        center=row['target']
        key=(center,canonical_roll(row['roll']))
        errors=[];warnings=[];issues=[]
        empty_identity=not any(row[k] for k in ('english','phone','whatsapp','aadhaar','pan','account','ifsc'))
        if not row['name'] and skip_blank and empty_identity:
            status='skip_blank'
        else:
            if not row['name']:
                issues.append('name');errors.append('Farmer name is missing; review identifying details')
            elif not row['name_ok'] or not 2<=len(row['name'])<=120:
                issues.append('name');errors.append('Review converted farmer name')
            if not row['roll'] or len(row['roll'])>30:
                issues.append('roll');errors.append('Original roll is required')
            if center is None:
                issues.append('unmapped')
            if rolls[key]>1:
                issues.append('roll_conflict');errors.append('Duplicate roll within destination centre')
            old=known.get(key)
            if old and old.name.strip().casefold()!=row['name'].casefold():
                issues.append('existing_roll_conflict');errors.append('Existing roll belongs to a different farmer')
            if errors:status='blocked'
            elif center is None:status='unmapped'
            elif old:status='existing'
            else:status='ready'
        if row['legacy']:warnings.append('Legacy Marathi; verify spelling')
        if not PHONE.fullmatch(row['phone']) or counts[row['phone']]>1 or row['phone'] in occupied_phones:
            if row['phone']:warnings.append('Invalid or shared phone; omitted')
            row['phone']=''
        if not PHONE.fullmatch(row['whatsapp']):
            if row['whatsapp']:warnings.append('Invalid WhatsApp; omitted')
            row['whatsapp']=''
        if row['aadhaar'] and not AADHAAR.fullmatch(row['aadhaar']):warnings.append('Invalid Aadhaar; omitted');row['aadhaar']=''
        row['pan']=row['pan'].upper()
        if row['pan'] and not PAN.fullmatch(row['pan']):warnings.append('Invalid PAN; omitted');row['pan']=''
        bank=None
        if row['account'] and row['ifsc']:
            try:
                if row['unsafe_account']:raise BankConfigurationError('Unsafe numeric account; use a text cell')
                if not row['bank_ok']:raise BankConfigurationError('Review bank name')
                # English beneficiary name is required before activating a bank record.
                bank=validate_details({'account_number':row['account'],'confirm_account_number':row['account'],
                    'ifsc':row['ifsc'],'bank_name':row['bank'],'beneficiary_name':row['english']})
            except BankConfigurationError:warnings.append('Bank details incomplete or invalid; omitted')
        elif row['account'] or row['ifsc']:warnings.append('Incomplete bank details; omitted')
        # Existing rows are matched by exact centre + canonical roll + verified
        # name. Only a missing account may be filled, never redirect a saved bank.
        existing_id=None
        if status=='existing' and include_bank and bank:
            existing_farmer=known.get(key)
            if not existing_farmer.bank_details_encrypted:
                status='bank_update';existing_id=existing_farmer.id
            else:warnings.append('Existing bank account kept unchanged')
        row.update(status=status,errors=errors,issues=issues,warnings=warnings,bank_details=bank,target=center,existing_id=existing_id)
        result.append(row)
    return result,targets,_already_imported(db,dairy_id,digest) and not any(r['status']=='bank_update' for r in result)

def public_preview(rows,targets,already,digest):
    counts=Counter(r['status'] for r in rows)
    conflicts=[r for r in rows if 'roll_conflict' in r['issues'] or 'existing_roll_conflict' in r['issues']]
    return {'digest':digest,'already_imported':already,'counts':dict(counts),
            'conflicts':{'groups':len({(r['target'],canonical_roll(r['roll'])) for r in conflicts}),
                         'rows':len(conflicts),'names':sum('name' in r['issues'] for r in rows)},
            'centers':[{'code':k,'count':n} for k,n in sorted(Counter(r['center'] for r in rows).items())],
            'rows':[{'line':r['line'],'center':r['center'],'roll':r['roll'],'name':r['name'],
                    'status':r['status'],'issues':r['issues'],'target':r['target'],'errors':r['errors'],'warnings':r['warnings'],
                    'has_bank':bool(r['bank_details']),'has_phone':bool(r['phone'])} for r in rows]}

def run_import(db,ctx,payload,filename,mapping,overrides,skip_blank,
               commit=False,expected_digest='',milk_category='COW1',include_bank=False,include_identity=False,row_centers=None):
    digest=hashlib.sha256(payload).hexdigest()
    rows=read_workbook(payload,filename)
    dairy_id=ctx.dairy.id
    if commit:
        if digest!=expected_digest:raise HTTPException(409,'File changed; review again')
        # Serialize imports and centre allocation; same lock order as master creation.
        db.query(Dairy.id).filter_by(id=dairy_id).with_for_update().one()
        for c in db.query(DairyCenter.id).filter_by(dairy_id=dairy_id,active=True).order_by(DairyCenter.id):
            lock_center(db,dairy_id,c.id)
    checked,targets,already=inspect_import(db,dairy_id,rows,mapping,overrides,skip_blank,digest,row_centers,include_bank)
    if not commit:return public_preview(checked,targets,already,digest)
    if already:return {'imported':0,'existing':len(rows),'already_imported':True}
    if any(r['status'] in ('blocked','unmapped') for r in checked):raise HTTPException(409,'Resolve blocked or unmapped rows and preview again')
    ready=[r for r in checked if r['status']=='ready']
    try:
        new={}
        for r in ready:
            target=r['target']
            if isinstance(target,str) and target not in new:
                center=DairyCenter(dairy_id=dairy_id,code=center_code(db,dairy_id),name=target,active=True)
                db.add(center);db.flush();new[target]=center.id
        # The existing unique active roll index + held centre locks enforce the
        # same manual roll allocation rules without 320 redundant queries.
        bank_count=0;bank_updated=0
        for r in checked:
            if r['status']!='bank_update':continue
            farmer=db.query(Customer).filter_by(dairy_id=dairy_id,id=r['existing_id'],active=True).with_for_update().one()
            if farmer.bank_details_encrypted:
                raise HTTPException(409,'Farmer bank account changed; preview again')
            farmer.bank_details_encrypted=encrypt_details(r['bank_details'])
            remember_branch(db,dairy_id,r['bank_details']);bank_updated+=1
            record_audit(db,dairy_id,ctx.user.id,'platform_farmer_bank_imported','customer',farmer.id,{'source':'verified workbook'})
        for r in ready:
            cid=new[r['target']] if isinstance(r['target'],str) else r['target']
            bank=r['bank_details'] if include_bank else None
            bank_enc=encrypt_details(bank) if bank else None
            pan_enc=encrypt_details({'pan':r['pan']}) if include_identity and r['pan'] else None
            aadhaar_enc=encrypt_details({'aadhaar':r['aadhaar']}) if include_identity and r['aadhaar'] else None
            c=Customer(dairy_id=dairy_id,center_id=cid,code=r['roll'].strip().upper(),
                       name=r['name'],phone=r['phone'],whatsapp_phone=r['whatsapp'] or None,
                       village=r['village'][:100],bank_details_encrypted=bank_enc,active=True)
            db.add(c);db.flush()
            db.add(CenterFarmer(dairy_id=dairy_id,center_id=cid,farmer_id=c.id))
            db.add(FarmerMasterProfile(dairy_id=dairy_id,farmer_id=c.id,milk_category=milk_category,
                bachat_per_litre=0,verified=False,pan_encrypted=pan_enc,aadhaar_encrypted=aadhaar_enc,
                aadhaar_last4=r['aadhaar'][-4:] if aadhaar_enc else None))
            if bank:
                remember_branch(db,dairy_id,bank);bank_count+=1
        record_audit(db,dairy_id,ctx.user.id,'platform_farmer_workbook_import','dairy',dairy_id,
                     {'digest':digest,'imported':len(ready),'skipped':len(rows)-len(ready),'bank_count':bank_count,'bank_updated':bank_updated,'include_identity':include_identity,'include_bank':include_bank})
        db.commit()
    except (IntegrityError,BankConfigurationError) as exc:
        db.rollback()
        raise HTTPException(409,'Import conflicts with existing data or encryption is unavailable; nothing was committed') from exc
    return {'imported':len(ready),'existing':sum(r['status']=='existing' for r in checked),
            'skipped_blank':sum(r['status']=='skip_blank' for r in checked),'bank_imported':bank_count,'bank_updated':bank_updated}
