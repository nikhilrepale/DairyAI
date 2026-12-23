"""Update only existing farmers' missing bank accounts from a reviewed workbook."""
import hashlib
import json
import unicodedata
from collections import Counter
from fastapi import HTTPException
from ..models import Customer, Dairy, DairyCenter
from .farmer_import import read_workbook, canonical_roll
from .banking import validate_details, encrypt_details, BankConfigurationError
from .bank_branches import remember_branch
from .audit import record_audit

def norm(s):
    return ' '.join(unicodedata.normalize('NFKC',str(s or '')).casefold().split())

def import_accounts(db,ctx,payload,filename,mapping,commit=False,expected_digest=''):
    did=ctx.dairy.id
    if commit:db.query(Dairy.id).filter_by(id=did).with_for_update().one()
    records=read_workbook(payload,filename)
    centers=db.query(DairyCenter).filter_by(dairy_id=did).all()
    center_ids={c.id for c in centers}
    if any(type(v)!=int or v not in center_ids for v in mapping.values()):
        raise HTTPException(422,'Choose a collection center belonging to this dairy')
    farmers=db.query(Customer).filter_by(dairy_id=did).order_by(Customer.id)
    if commit:farmers=farmers.with_for_update()
    farmers=farmers.all()
    prepared=[];result=[]
    for row in records:
        line=row['line']; info={'line':line,'roll':row['roll'],'name':row['name'],'source_center':row['center']}
        candidates=[f for f in farmers if canonical_roll(f.code)==canonical_roll(row['roll'])]
        target=mapping.get(row['center'])
        if target is not None:candidates=[f for f in candidates if f.center_id==target]
        names={norm(row['name']),norm(row['english'])}-{''}
        matches=[f for f in candidates if norm(f.name) in names and row['name_ok']]
        # Never infer a beneficiary from roll alone; roll is local to a center.
        if len(matches)!=1:
            result.append(dict(info,status='UNMATCHED',reason='Confirm center and farmer name'));continue
        f=matches[0];info.update(farmer_id=f.id,name=f.name,center_id=f.center_id)
        if f.bank_details_encrypted:
            result.append(dict(info,status='EXISTS',reason='Existing bank account kept'));continue
        if not row['account'] or not row['ifsc']:
            result.append(dict(info,status='MISSING',reason='Account number or IFSC missing'));continue
        # Numeric spreadsheet IDs exceeding Excel's precision cannot be recovered.
        if row.get('unsafe_account'):
            result.append(dict(info,status='INVALID',reason='Account number lost precision; enter from bank passbook'));continue
        try:
            details=validate_details({'beneficiary_name':row['english'] or row['name'],
                'account_number':row['account'],'confirm_account_number':row['account'],
                'ifsc':row['ifsc'],'bank_name':row['bank'] if row['bank_ok'] else ''})
        except BankConfigurationError as exc:
            result.append(dict(info,status='INVALID',reason=str(exc)));continue
        result.append(dict(info,status='READY',masked_account='••••'+details['account_number'][-4:],ifsc=details['ifsc']))
        prepared.append((f,details,line))
    counts=Counter(r["farmer_id"] for r in result if "farmer_id" in r)
    for r in result:
        if r['status']=='READY' and counts[r['farmer_id']]>1:r.update(status='DUPLICATE',reason='Multiple workbook rows for this farmer')
    prepared=[(f,d,l) for f,d,l in prepared if counts[f.id]==1]
    # Digest covers file, mappings and live row statuses; no raw details returned.
    digest=hashlib.sha256(payload+json.dumps([mapping,result],sort_keys=True).encode()).hexdigest()
    if commit:
        if not expected_digest or expected_digest!=digest:raise HTTPException(409,'Workbook or farmer records changed; preview again')
        if not prepared:raise HTTPException(422,'No valid missing accounts to import')
        try:
            for f,d,_ in prepared:
                f.bank_details_encrypted=encrypt_details(d)
                remember_branch(db,did,d)
            record_audit(db,did,ctx.user.id,'farmer_bank_bulk_import','dairy',did,
                {'count':len(prepared),'farmer_ids':[f.id for f,_,_ in prepared]})
            db.commit()
        except BankConfigurationError as exc:
            db.rollback();raise HTTPException(503,str(exc)) from exc
    return {'digest':digest,'ready':len(prepared),'saved':len(prepared) if commit else 0,
        'rows':result,'centers':[{'id':c.id,'name':c.name} for c in centers],
        'source_centers':sorted({r['center'] for r in records})}
