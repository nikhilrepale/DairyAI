"""Owner-driven file payout batches, isolated from billing and bank authentication."""
from datetime import date, datetime, timezone
from decimal import Decimal
import base64
import csv
import io
import hashlib
import json
import re
from typing import Literal, Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy import func, case
from sqlalchemy.orm import Session, defer
from starlette.concurrency import run_in_threadpool

from ..database import get_db
from ..models import (BankPayoutProfile, BankPayoutBatch, BankPayoutRow, BankPaymentExport,
    Dairy, Customer, DairyWorker, SalaryRun, SalaryLine, AuditLog, BillingPeriod, PlatformRemittance,
    V3Notification, V3OutboxEvent)
from ..security import OwnerDep
from ..services.audit import record_audit
from ..services.banking import encrypt_details, decrypt_details, BankConfigurationError
from ..services.bank_catalog import automatic_template, routing_modes
from ..services.payout_files import bank_handoff, BANKS, default_template, validate_template, make_file, report_rows, MAX_ROWS, MAX_SIZE, preview_columns, preview_cells
from ..services.platform_remittance import due_rows, total, india_today
from .banking import _prepare, _decode, _mask, _mobile
from .platform_v39 import PlatformDep

router=APIRouter(prefix='/api/v2/payouts', tags=['bank file payout batches'])
admin_router=APIRouter(prefix='/api/platform/dairies', tags=['bank payout onboarding'])
Kind=Literal['FARMER','SALARY']
ZERO=Decimal('0.00')


def _now(): return datetime.now(timezone.utc)
def _private(response): response.headers['Cache-Control']='no-store';response.headers['Pragma']='no-cache'
def _lock(db,did): db.query(Dairy).filter_by(id=did).populate_existing().with_for_update().one()
def _profile(db,did): return db.get(BankPayoutProfile,did)

def profile_view(p):
    return {'bank':p.bank,'enabled':p.enabled,'template':p.template,'validation_note':p.validation_note,
            **bank_handoff(p.bank)} if p else {'bank':'ICICI','enabled':False,'template':default_template('ICICI'),'validation_note':'',**bank_handoff('ICICI')}

class ProfileIn(BaseModel):
    bank:Literal['ICICI','AXIS','SBI','HDFC']
    enabled:bool=False
    template:dict
    validation_note:str=Field(default='',max_length=255)
    verified:bool=False

@admin_router.get('/{dairy_id}/payout-profile')
def admin_get_profile(dairy_id:int,admin:PlatformDep,response:Response,db:Session=Depends(get_db)):
    _private(response)
    if not db.get(Dairy,dairy_id): raise HTTPException(404,'Dairy not found')
    return {**profile_view(_profile(db,dairy_id)), 'examples':{k:default_template(k) for k in BANKS}}

@admin_router.put('/{dairy_id}/payout-profile')
def admin_save_profile(dairy_id:int,body:ProfileIn,admin:PlatformDep,db:Session=Depends(get_db)):
    if not db.get(Dairy,dairy_id):raise HTTPException(404,'Dairy not found')
    _lock(db,dairy_id)
    try:template=validate_template(body.bank,body.template)
    except ValueError as exc:raise HTTPException(422,str(exc))
    if body.enabled and (not body.verified or len(body.validation_note.strip())<8):
        raise HTTPException(422,'Confirm bank template and report validation; enter test reference/note')
    admin_id=admin.id
    p=_profile(db,dairy_id)
    if p is None:p=BankPayoutProfile(dairy_id=dairy_id);db.add(p)
    p.bank=body.bank;p.enabled=body.enabled;p.template=template;p.validation_note=body.validation_note.strip();p.updated_by=admin_id;p.updated_at=_now()
    record_audit(db,dairy_id,admin_id,'bank_payout_profile_updated','dairy',dairy_id,{'bank':body.bank,'enabled':body.enabled,'validation_note':p.validation_note})
    db.commit();return profile_view(p)

@router.get('/profile')
def owner_profile(ctx:OwnerDep,response:Response,db:Session=Depends(get_db)):
    _private(response);p=profile_view(_profile(db,ctx.dairy.id))
    return {'bank':p['bank'],'enabled':p['enabled'],**bank_handoff(p['bank'])}

def _source(db,ctx,kind,sid,lock=False):
    did=ctx.dairy.id
    if kind=='FARMER':
        rem=due_rows(db,did,lock=lock)
        _,rows,missing,cash=_prepare(db,ctx.dairy,sid,rem)
        for r in rows:r['obligation']='bill:'+str(r['bill_id']) if r['bill_id'] else r['code']
        return rows,missing,rem,sum((v[2] for v in cash),ZERO)
    run=db.query(SalaryRun).filter_by(dairy_id=did,id=sid,status='FINALIZED').first()
    if not run:raise HTTPException(409,'Finalize this payroll first')
    source=_decode(run.debit_snapshot_encrypted)
    lines=db.query(SalaryLine).filter_by(dairy_id=did,run_id=sid).order_by(SalaryLine.worker_code_snapshot,SalaryLine.id).limit(MAX_ROWS+1).all()
    if len(lines)>MAX_ROWS:raise HTTPException(413,'Too many payout rows')
    rows=[];missing=[]
    for l in lines:
        if l.net_salary<=0:continue
        dest=_decode(l.bank_snapshot_encrypted)
        if not source or not dest:
            missing.append({'code':l.worker_code_snapshot,'name':l.worker_name_snapshot,'reason':'Finalized bank snapshot missing'})
            continue
        rows.append(dict(obligation='salary:'+str(l.id),code=l.worker_code_snapshot,name=dest['beneficiary_name'],
            farmer_name=l.worker_name_snapshot,customer_id=None,amount=l.net_salary,debit_account=source['account_number'],
            account=dest['account_number'],ifsc=dest['ifsc'],payment_mode=dest.get('payment_mode','NEFT'),
            mobile='',source_ifsc=source['ifsc'],bank_name=dest.get('bank_name','')))
    return rows,missing,[],ZERO

def _batches(db,did,kind,sid):
    return db.query(BankPayoutBatch).options(defer(BankPayoutBatch.file_encrypted)).filter_by(dairy_id=did,source_kind=kind,source_id=sid)

def _legacy(db,did,kind,sid):
    if kind=='FARMER':
        return db.query(BankPaymentExport.id).filter_by(dairy_id=did,period_id=sid).first() is not None
    return db.query(AuditLog.id).filter_by(dairy_id=did,action='salary_bank_exported',entity_type='salary_run',entity_id=str(sid)).first() is not None

def guard_legacy(db,did,kind,sid):
    """Called under the dairy lock by both legacy download routes, including jobs."""
    if _batches(db,did,kind,sid).first() or (_profile(db,did) and not _legacy(db,did,kind,sid)):
        raise HTTPException(409,'Use the tracked bank payment workspace to avoid duplicate payouts')

def _batch(db,did,bid):
    b=db.query(BankPayoutBatch).options(defer(BankPayoutBatch.file_encrypted)).filter_by(id=bid,dairy_id=did).first()
    if not b:raise HTTPException(404,'Payment batch not found')
    return b

def _display_state():
    return case(((BankPayoutRow.status=='SUBMITTED') & BankPayoutRow.owner_failed_at.is_not(None), 'OWNER_FAILED'), else_=BankPayoutRow.status)

def _summary(db,b):
    counts={};amounts={}
    state_expr=_display_state()
    for state,n,v in db.query(state_expr,func.count(BankPayoutRow.id),func.sum(BankPayoutRow.amount)).filter_by(batch_id=b.id).group_by(state_expr).all():
        counts[state]=n;amounts[state]=v
    retry_count=db.query(func.count(BankPayoutRow.id)).filter(BankPayoutRow.batch_id==b.id,BankPayoutRow.status=='FAILED',
        ~BankPayoutRow.id.in_(db.query(BankPayoutRow.previous_id).filter(BankPayoutRow.previous_id.is_not(None)))).scalar()
    status=('AWAITING_BANK_UPLOAD' if not b.submitted_at and not (counts.get('PAID') or counts.get('FAILED') or counts.get('OWNER_CONFIRMED')) else
        'PAID' if counts.get('PAID')==sum(counts.values()) else 'NEEDS_ATTENTION' if counts.get('FAILED') or counts.get('OWNER_FAILED') else
        'OWNER_CONFIRMED' if not counts.get('GENERATED') and not counts.get('SUBMITTED') and counts.get('OWNER_CONFIRMED') else 'AWAITING_RESULT')
    return dict(id=b.id,bank=b.bank,source_kind=b.source_kind,source_id=b.source_id,filename=b.filename,
        payment_date=str(b.payment_date),created_at=str(b.created_at),parent_id=b.parent_id,
        downloaded=bool(b.downloaded_at),submitted=bool(b.submitted_at),status=status,
        count=sum(counts.values()),counts=counts,total=str(sum(amounts.values(),ZERO)),
        paid_amount=str(amounts.get('PAID',ZERO)),owner_confirmed_amount=str(amounts.get('OWNER_CONFIRMED',ZERO)),retry_count=retry_count,**bank_handoff(b.bank))

def _validate_rows(db,ctx,kind,sid,p,rows,template=None):
    if len(rows)>MAX_ROWS:raise HTTPException(413,'Too many payout rows')
    if not rows:return []
    if kind=='FARMER':src=_decode(ctx.dairy.bank_details_encrypted)
    else:src=_decode(db.get(SalaryRun,sid).debit_snapshot_encrypted)
    if not src or not src['ifsc'].startswith(BANKS[p.bank][0]):
        raise HTTPException(409,'Configured source bank does not match the debit account IFSC')
    seen=set();accounts={};warnings=[]
    for r in rows:
        if r['obligation'] in seen:raise HTTPException(409,'Duplicate payout obligation')
        seen.add(r['obligation'])
        if not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}',r['ifsc']) or not re.fullmatch(r'[A-Z0-9]{6,24}',r['account']):
            raise HTTPException(422,'Invalid beneficiary account or IFSC for roll '+str(r['code']))
        k=(r['account'],r['ifsc'])
        if k in accounts:warnings.append({'code':r['code'],'other_code':accounts[k]})
        else:accounts[k]=r['code']
        r['source_ifsc']=src['ifsc']
    routing_modes(db,p.bank,src,rows,template if template is not None else automatic_template(p.bank,p.template))
    return warnings

def _fingerprint(p,rows):
    material={'bank':p.bank,'template':automatic_template(p.bank,p.template),'rows':[{**r,'amount':str(r['amount'])} for r in rows]}
    return hashlib.sha256(json.dumps(material,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def _preview_rows(rows,page,size,template):
    return [{'code':r['code'],'name':r.get('farmer_name',r['name']),'customer_id':r.get('customer_id'),
             'line_id':int(r['obligation'].split(':')[1]) if r['obligation'].startswith('salary:') else None,
             'amount':str(r['amount']),'ifsc':r['ifsc'],'account_masked':_mask(r['account']),
             'file_cells':preview_cells(template,r)}
            for r in rows[page*size:(page+1)*size]]


@router.get('/draft-columns')
def draft_columns(kind:Kind,ctx:OwnerDep,response:Response,ids:Annotated[str,Query(max_length=1500)]='',db:Session=Depends(get_db)):
    """Read only the current page of bank details. No file, references, or payment state."""
    _private(response)
    try: wanted={int(x) for x in ids.split(',') if x}
    except ValueError: raise HTTPException(422,'Invalid payee IDs')
    if len(wanted)>100 or any(x<=0 for x in wanted):raise HTTPException(422,'Maximum 100 payees')
    p=_profile(db,ctx.dairy.id)
    template=p.template if p else default_template('ICICI')
    debit=_decode(ctx.dairy.bank_details_encrypted) or {}
    model=Customer if kind=='FARMER' else DairyWorker
    people=db.query(model).filter(model.dairy_id==ctx.dairy.id,model.id.in_(wanted)).all() if wanted else []
    data={}
    for person in people:
        dest=_decode(person.bank_details_encrypted) or {}
        r={'debit_account':debit.get('account_number',''),'name':dest.get('beneficiary_name',''),
           'account':dest.get('account_number',''),'ifsc':dest.get('ifsc',''),
           'payment_mode':dest.get('payment_mode','NEFT') if dest else '',
           'mobile':_mobile(person.phone) if kind=='FARMER' else '',
           'code':person.code if kind=='FARMER' else person.employee_code}
        data[str(person.id)]=preview_cells(template,r)
    return {'bank':p.bank if p else 'ICICI','columns':preview_columns(template),'date_format':'DD-MM-YYYY' if template['format']=='ICICI' else template['date_format'],'rows':data}


@router.get('/{kind}/{sid}/review')
def review(kind:Kind,sid:int,ctx:OwnerDep,response:Response,page:int=Query(0,ge=0,le=100),size:int=Query(25,ge=1,le=100),q:Annotated[str,Query(max_length=120)]='',db:Session=Depends(get_db)):
    _private(response);did=ctx.dairy.id;p=_profile(db,did)
    batches=_batches(db,did,kind,sid).order_by(BankPayoutBatch.id.desc()).limit(30).all()
    if batches:
        return {'managed':True,'enabled':bool(p and p.enabled),'batches':[_summary(db,b) for b in batches]}
    if not p:return {'managed':False,'enabled':False,'batches':[]}
    if _legacy(db,did,kind,sid):return {'managed':False,'enabled':p.enabled,'legacy':True,'batches':[]}
    if not p.enabled:return {'managed':True,'enabled':False,'bank':p.bank,'batches':[]}
    rows,missing,rem,cash=_source(db,ctx,kind,sid)
    warnings=_validate_rows(db,ctx,kind,sid,p,rows)
    search=q.strip().casefold().translate(str.maketrans('०१२३४५६७८९','0123456789'))
    matched=[r for r in rows if (str(r['code']).translate(str.maketrans('०१२३४५६७८९','0123456789')) == search if search.isascii() and search.isdigit() else search in (str(r['code'])+' '+r.get('farmer_name',r['name'])).casefold().translate(str.maketrans('०१२३४५६७८९','0123456789')))]
    return {'managed':True,'enabled':True,'bank':p.bank,**bank_handoff(p.bank),
            'count':len(rows),'total':str(sum((r['amount'] for r in rows),ZERO)),'cash_total':str(cash),
            'subscription_due':str(total(rem)),'warnings':warnings[:100],'warning_count':len(warnings),
            'missing':missing[:100],'missing_count':len(missing),'can_create':bool(rows and not missing),
            'digest':_fingerprint(p,rows),'columns':preview_columns(p.template),'date_format':'DD-MM-YYYY' if p.template['format']=='ICICI' else p.template['date_format'],'matched_count':len(matched),'rows':_preview_rows(matched,page,size,automatic_template(p.bank,p.template)),'batches':[]}

class CreateIn(BaseModel):
    payment_date:date
    digest:str=Field(min_length=64,max_length=64)
    acknowledge_shared_accounts:bool=False

class RetryIn(BaseModel):
    payment_date:date
    confirm:bool=False
    acknowledge_shared_accounts:bool=False

def _make_batch(db,ctx,kind,sid,bank,template,rows,day,remittances=(),parent=None):
    # Generate once; exact file is retained encrypted for safe same-batch redownload.
    if not rows or len(rows)>MAX_ROWS:raise HTTPException(409,'No eligible payout rows')
    b=BankPayoutBatch(dairy_id=ctx.dairy.id,source_kind=kind,source_id=sid,bank=bank,
        payment_date=day,template=template,filename='',file_sha256='',file_encrypted='',
        parent_id=parent.id if parent else None,created_by=ctx.user.id)
    db.add(b);db.flush()
    for r in rows:r['reference']='DA'+uuid4().hex[:18].upper()
    try:
        filename,data=make_file(bank,template,rows,day,b.id)
        b.filename=filename;b.file_sha256=hashlib.sha256(data).hexdigest()
        b.file_encrypted=encrypt_details({'b64':base64.b64encode(data).decode('ascii')})
        for r in rows:
            snap={k:r.get(k,'') for k in ('debit_account','name','account','ifsc','payment_mode','mobile','source_ifsc','bank_name')}
            db.add(BankPayoutRow(batch_id=b.id,obligation=r['obligation'],farmer_id=r.get('customer_id'),
                code=r['code'],name=r.get('farmer_name',r['name']),amount=r['amount'],reference=r['reference'],
                details_encrypted=encrypt_details(snap),previous_id=r.get('previous_id')))
    except (ValueError,BankConfigurationError,UnicodeError) as exc:
        db.rollback();raise HTTPException(422,'Bank file cannot be generated; verify the bank template and details') from exc
    if kind=='FARMER' and not parent:
        export=BankPaymentExport(dairy_id=ctx.dairy.id,period_id=sid,created_by=ctx.user.id,
            beneficiary_count=len(rows),total_amount=sum((r['amount'] for r in rows),ZERO),content_sha256=b.file_sha256)
        db.add(export);db.flush();b.export_id=export.id
        for rem in remittances:rem.export_id=export.id
    elif parent:b.export_id=parent.export_id
    record_audit(db,ctx.dairy.id,ctx.user.id,'bank_payout_generated','bank_payout_batch',b.id,
        {'source_kind':kind,'source_id':sid,'bank':bank,'count':len(rows),'amount':str(sum((r['amount'] for r in rows),ZERO)),'sha256':b.file_sha256,'parent_id':b.parent_id})
    db.flush();result=_summary(db,b);db.commit();return result

@router.post('/{kind}/{sid}/create')
def create(kind:Kind,sid:int,body:CreateIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    did=ctx.dairy.id;_lock(db,did);p=_profile(db,did)
    existing=_batches(db,did,kind,sid).order_by(BankPayoutBatch.id).first()
    if existing:return _summary(db,existing)
    if not p or not p.enabled:raise HTTPException(409,'Bank payout profile is not enabled')
    if _legacy(db,did,kind,sid):raise HTTPException(409,'Legacy export exists; reconcile it separately to avoid duplicate payments')
    if body.payment_date<india_today():raise HTTPException(422,'Select today or a future payment date')
    rows,missing,rem,_=_source(db,ctx,kind,sid,lock=True)
    if missing:raise HTTPException(409,'Correct all missing bank details first')
    warnings=_validate_rows(db,ctx,kind,sid,p,rows)
    if warnings and not body.acknowledge_shared_accounts:raise HTTPException(409,'Review farmers sharing a beneficiary account')
    if body.digest!=_fingerprint(p,rows):raise HTTPException(409,'Payment details changed; review again')
    return _make_batch(db,ctx,kind,sid,p.bank,automatic_template(p.bank,p.template),rows,body.payment_date,rem)

@router.get('/history')
def history(ctx:OwnerDep,response:Response,offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=50),db:Session=Depends(get_db)):
    _private(response)
    q=db.query(BankPayoutBatch).options(defer(BankPayoutBatch.file_encrypted)).filter_by(dairy_id=ctx.dairy.id)
    found=q.order_by(BankPayoutBatch.id.desc()).offset(offset).limit(limit+1).all()
    return {'batches':[_summary(db,b) for b in found[:limit]],'more':len(found)>limit}

@router.get('/batches/{bid}')
def get_batch(bid:int,ctx:OwnerDep,response:Response,page:int=Query(0,ge=0,le=100),size:int=Query(25,ge=1,le=100),
              status:Literal['ALL','FAILED','PAID','SUBMITTED','GENERATED','OWNER_CONFIRMED','OWNER_FAILED']='ALL',q:Annotated[str,Query(max_length=120)]='',db:Session=Depends(get_db)):
    _private(response);b=_batch(db,ctx.dairy.id,bid)
    search=q.strip().casefold().translate(str.maketrans('०१२३४५६७८९','0123456789'))
    query=db.query(BankPayoutRow).filter_by(batch_id=b.id)
    if status!='ALL':query=query.filter(_display_state()==status)
    if search:
        if search.isascii() and search.isdigit():
            code=BankPayoutRow.code
            for mr,en in zip('०१२३४५६७८९','0123456789'):
                code=func.replace(code,mr,en)
            query=query.filter(code==search)
        else:
            query=query.filter(func.lower(BankPayoutRow.code+' '+BankPayoutRow.name).contains(search,autoescape=True))
    count=query.count()
    rows=query.order_by(BankPayoutRow.id).offset(page*size).limit(size).all()
    worker_ids={}
    if b.source_kind=='SALARY':
        ids=[int(r.obligation.split(':')[1]) for r in rows if r.status=='FAILED']
        if ids:worker_ids={i:w for i,w in db.query(SalaryLine.id,SalaryLine.worker_id).filter(SalaryLine.dairy_id==b.dairy_id,SalaryLine.run_id==b.source_id,SalaryLine.id.in_(ids)).all()}
    result=_summary(db,b);result.update(columns=preview_columns(b.template),row_count=count,rows=[{'id':r.id,'code':r.code,'name':r.name,'farmer_id':r.farmer_id,
        'worker_id':worker_ids.get(int(r.obligation.split(':')[1])) if b.source_kind=='SALARY' else None,
        'line_id':int(r.obligation.split(':')[1]) if b.source_kind=='SALARY' else None,
        'file_cells':preview_cells(b.template,{**(_decode(r.details_encrypted) or {}),'amount':r.amount,'reference':r.reference,'code':r.code},b.payment_date),
        'amount':str(r.amount),'reference':r.reference,'status':'OWNER_FAILED' if r.status=='SUBMITTED' and r.owner_failed_at else r.status,'utr':r.utr,'reason':r.reason} for r in rows])
    return result

@router.post('/batches/{bid}/file')
def download(bid:int,ctx:OwnerDep,db:Session=Depends(get_db)):
    _lock(db,ctx.dairy.id);b=_batch(db,ctx.dairy.id,bid)
    if b.submitted_at:raise HTTPException(409,'Batch already submitted; no repeat download')
    try:data=base64.b64decode(decrypt_details(b.file_encrypted)['b64'],validate=True)
    except (BankConfigurationError,ValueError):raise HTTPException(503,'Cannot read stored bank file')
    if hashlib.sha256(data).hexdigest()!=b.file_sha256:raise HTTPException(409,'Stored file checksum mismatch')
    b.downloaded_at=b.downloaded_at or _now()
    record_audit(db,ctx.dairy.id,ctx.user.id,'bank_payout_downloaded','bank_payout_batch',b.id,{'sha256':b.file_sha256})
    filename=b.filename;db.commit()
    mime={'.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','.csv':'text/csv','.txt':'text/plain'}.get('.'+filename.rsplit('.',1)[-1].lower(),'application/octet-stream')
    return Response(data,media_type=mime,headers={'Content-Disposition':f'attachment; filename="{filename}"','Cache-Control':'no-store','Pragma':'no-cache','X-Content-Type-Options':'nosniff'})

@router.post('/batches/{bid}/submitted')
def submitted(bid:int,ctx:OwnerDep,db:Session=Depends(get_db)):
    _lock(db,ctx.dairy.id);b=_batch(db,ctx.dairy.id,bid)
    if not b.downloaded_at:raise HTTPException(409,'Download the batch before submitting')
    if not b.submitted_at:
        b.submitted_at=_now()
        db.query(BankPayoutRow).filter_by(batch_id=b.id,status='GENERATED').update({'status':'SUBMITTED'})
        record_audit(db,ctx.dairy.id,ctx.user.id,'bank_payout_submitted','bank_payout_batch',b.id,{})
    db.flush();result=_summary(db,b);db.commit();return result

class AttestIn(BaseModel):
    confirm:bool=False

@router.post('/batches/{bid}/attest')
def attest(bid:int,body:AttestIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    """Owner attestation is deliberately not PAID, nor proof for retries."""
    if not body.confirm:raise HTTPException(422,"Explicit owner confirmation is required")
    _lock(db,ctx.dairy.id);b=_batch(db,ctx.dairy.id,bid)
    if not b.submitted_at:raise HTTPException(409,'Mark the file submitted first')
    count=db.query(BankPayoutRow).filter_by(batch_id=b.id,status='SUBMITTED',owner_failed_at=None).update({'status':'OWNER_CONFIRMED'})
    record_audit(db,ctx.dairy.id,ctx.user.id,'bank_payout_owner_confirmed','bank_payout_batch',b.id,{'count':count})
    db.flush();result=_summary(db,b);db.commit();return result

class OwnerOutcomeIn(BaseModel):
    row_ids:list[int]=Field(min_length=1,max_length=100)
    outcome:Literal['SUCCESS','FAILED','PENDING']
    confirm:bool=False

@router.post('/batches/{bid}/owner-outcome')
def owner_outcome(bid:int,body:OwnerOutcomeIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    # Manual evidence is intentionally separate from bank-reported terminal states.
    if not body.confirm or len(set(body.row_ids))!=len(body.row_ids) or any(x<=0 for x in body.row_ids):
        raise HTTPException(422,'Confirm the selected bank results')
    _lock(db,ctx.dairy.id);b=_batch(db,ctx.dairy.id,bid)
    if not b.submitted_at:raise HTTPException(409,'Mark the file submitted first')
    rows=db.query(BankPayoutRow).filter(BankPayoutRow.batch_id==b.id,BankPayoutRow.id.in_(body.row_ids)).all()
    if len(rows)!=len(body.row_ids) or any(r.status not in ('SUBMITTED','OWNER_CONFIRMED') for r in rows):
        raise HTTPException(409,'Select only unresolved or owner-reviewed rows in this batch')
    for r in rows:
        r.status='OWNER_CONFIRMED' if body.outcome=='SUCCESS' else 'SUBMITTED'
        r.owner_failed_at=_now() if body.outcome=='FAILED' else None
    record_audit(db,b.dairy_id,ctx.user.id,'bank_payout_owner_outcome','bank_payout_batch',b.id,
        {'row_ids':body.row_ids,'outcome':body.outcome})
    db.flush();out=_summary(db,b);db.commit();return out

@router.get('/batches/{bid}/audit.csv')
def audit_csv(bid:int,ctx:OwnerDep,db:Session=Depends(get_db)):
    b=_batch(db,ctx.dairy.id,bid)
    buf=io.StringIO(newline='');w=csv.writer(buf)
    w.writerow(['Batch','Reference','Amount','Status','UTR'])
    rows=db.query(BankPayoutRow.reference,BankPayoutRow.amount,_display_state(),BankPayoutRow.utr).filter(BankPayoutRow.batch_id==b.id).order_by(BankPayoutRow.id).all()
    for ref,amount,status,utr in rows:w.writerow([b.id,ref,str(amount),status,utr or ''])
    return Response(buf.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="DairyAI_Payout_{bid}_Audit.csv"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

def _reconcile(db,ctx,bid,payload,filename):
    _lock(db,ctx.dairy.id);b=_batch(db,ctx.dairy.id,bid)
    if not b.downloaded_at:raise HTTPException(409,'Download the batch before reconciliation')
    try:results=report_rows(payload,filename,b.template)
    except Exception as exc:
        # Don't expose parser internals, file contents or identifying account data.
        msg=str(exc) if isinstance(exc,ValueError) and len(str(exc))<160 else 'Invalid or unsupported bank report'
        raise HTTPException(422,msg) from exc
    all_rows={x.reference:x for x in db.query(BankPayoutRow).filter_by(batch_id=b.id).all()}
    changes=[];unknown=0;pending=0
    received_utrs=[r['utr'] for r in results if r['state']=='PAID']
    if len(set(received_utrs))!=len(received_utrs):raise HTTPException(409,'Multiple transactions have the same bank UTR')
    existing_utrs={r.utr:r.id for r in db.query(BankPayoutRow).join(BankPayoutBatch).filter(
        BankPayoutBatch.dairy_id==b.dairy_id,BankPayoutRow.utr.in_(received_utrs)).all()} if received_utrs else {}
    for r in results:
        item=all_rows.get(r['reference'])
        if not item:unknown+=1;continue
        if r['state']=='PAID' and r['utr'] in existing_utrs and existing_utrs[r['utr']]!=item.id:raise HTTPException(409,'Bank UTR was already used for another transfer')
        if r['amount']!=item.amount:raise HTTPException(409,'Report amount mismatch for payment '+item.reference)
        if r['state']=='PENDING':pending+=1;continue
        if item.status in ('PAID','FAILED'):
            if item.status!=r['state'] or (item.status=='PAID' and item.utr!=r['utr']):
                raise HTTPException(409,'Conflicting final bank result; contact support before retrying')
            continue
        changes.append((item,r))
    if unknown:raise HTTPException(409,'Report contains references outside this batch; select the correct report')
    b.submitted_at=b.submitted_at or _now()
    for item in all_rows.values():
        if item.status=='GENERATED':item.status='SUBMITTED'
    notices=[]
    for item,r in changes:
        item.status=r['state'];item.owner_failed_at=None;item.utr=r['utr'] if item.status=='PAID' else None
        item.reason=re.sub(r'\b\d{6,}\b','••••',r['reason']) if item.status=='FAILED' else None
        if item.status=='PAID' and item.farmer_id:
            n=V3Notification(dairy_id=b.dairy_id,farmer_id=item.farmer_id,billing_period_id=b.source_id,
                kind='BANK_PAYOUT_PAID',title='दूध बिलाचे पेमेंट',message=f'बँक रिपोर्टनुसार ₹{item.amount:.2f} जमा. UTR: {item.utr}')
            db.add(n);notices.append(n)
    db.flush()
    db.add_all([V3OutboxEvent(dairy_id=b.dairy_id,notification_id=n.id,event_type=n.kind) for n in notices])
    record_audit(db,b.dairy_id,ctx.user.id,'bank_payout_report_imported','bank_payout_batch',b.id,
        {'sha256':hashlib.sha256(payload).hexdigest(),'matched':len(results),'updated':len(changes),'pending':pending})
    db.flush();out=_summary(db,b);out.update(matched=len(results),updated=len(changes),pending=pending);db.commit();return out

@router.post('/batches/{bid}/reconcile')
async def reconcile(bid:int,ctx:OwnerDep,file:UploadFile=File(...),db:Session=Depends(get_db)):
    payload=await file.read(MAX_SIZE+1)
    await file.close()
    return await run_in_threadpool(_reconcile,db,ctx,bid,payload,file.filename or '')

@router.post('/batches/{bid}/retry')
def retry(bid:int,body:RetryIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    _lock(db,ctx.dairy.id);b=_batch(db,ctx.dairy.id,bid)
    if not body.confirm:raise HTTPException(422,'Confirm bank-reported failures before retry')
    if body.payment_date<india_today():raise HTTPException(422,'Select today or a future payment date')
    p=_profile(db,ctx.dairy.id)
    # Old batch retains its bank mapping; profile changes cannot silently redirect retries.
    if not p or not p.enabled or p.bank!=b.bank or (automatic_template(p.bank,p.template) if b.template.get('mode')=='AUTO' else p.template)!=b.template:raise HTTPException(409,'Bank profile changed; contact admin before retry')
    failed=db.query(BankPayoutRow).filter(BankPayoutRow.batch_id==b.id,BankPayoutRow.status=='FAILED',
        ~BankPayoutRow.id.in_(db.query(BankPayoutRow.previous_id).filter(BankPayoutRow.previous_id.is_not(None)))).order_by(BankPayoutRow.id).all()
    if not failed:
        prior=db.query(BankPayoutBatch).filter_by(parent_id=b.id,dairy_id=b.dairy_id).order_by(BankPayoutBatch.id.desc()).first()
        if prior:return _summary(db,prior)
        raise HTTPException(409,'No confirmed failed payments to retry')
    rows=[]
    src=_decode(ctx.dairy.bank_details_encrypted) if b.source_kind=='FARMER' else _decode(db.get(SalaryRun,b.source_id).debit_snapshot_encrypted)
    for item in failed:
        details=_decode(item.details_encrypted)
        if not src or src['account_number']!=details['debit_account'] or src['ifsc']!=details['source_ifsc']:
            raise HTTPException(409,'Debit account changed; contact admin before retry')
        if item.obligation=='PLATFORM-SUBSCRIPTION' and db.query(PlatformRemittance.id).filter_by(export_id=b.export_id).filter(PlatformRemittance.paid_at.is_not(None)).first():
            raise HTTPException(409,'Platform remittance already verified; contact admin')
        if item.farmer_id:
            farmer=db.query(Customer).filter_by(id=item.farmer_id,dairy_id=b.dairy_id).first()
            dest=_decode(farmer.bank_details_encrypted) if farmer else None
            if not dest:raise HTTPException(409,'Correct beneficiary account for '+item.code)
            details.update(name=dest['beneficiary_name'],account=dest['account_number'],ifsc=dest['ifsc'],payment_mode=dest['payment_mode'],bank_name=dest.get('bank_name',''))
        elif b.source_kind=='SALARY':
            line=db.query(SalaryLine).filter_by(id=int(item.obligation.split(':')[1]),dairy_id=b.dairy_id,run_id=b.source_id).first()
            worker=db.query(DairyWorker).filter_by(id=line.worker_id,dairy_id=b.dairy_id).first() if line else None
            dest=_decode(worker.bank_details_encrypted) if worker else None
            if dest:details.update(name=dest['beneficiary_name'],account=dest['account_number'],ifsc=dest['ifsc'],payment_mode=dest['payment_mode'],bank_name=dest.get('bank_name',''))
        rows.append({**details,'obligation':item.obligation,'code':item.code,'farmer_name':item.name,
            'amount':item.amount,'customer_id':item.farmer_id,'previous_id':item.id})
    warnings=_validate_rows(db,ctx,b.source_kind,b.source_id,p,rows,template=b.template)
    if warnings and not body.acknowledge_shared_accounts:raise HTTPException(409,'Shared beneficiary accounts; verify with support before retry')
    return _make_batch(db,ctx,b.source_kind,b.source_id,b.bank,b.template,rows,body.payment_date,parent=b)
