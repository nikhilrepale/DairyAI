"""Owner-only bank payment download. No bank-side transaction is initiated."""
import hashlib
from datetime import date
import re
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import Dairy, Customer, CustomerBill, BillingPeriod, BankPaymentExport, CashBillPayment, PlatformFeeAllocation, PlatformConfiguration
from ..security import OwnerManagerDep, OwnerDep
from ..services.audit import record_audit
from ..services.bank_branches import remember_branch
from ..services.banking import (BankConfigurationError,build_payment_xlsx,
    encrypt_details,decrypt_details,masked_details,validate_details)

router=APIRouter(prefix='/api/v2/bank',tags=['secure bank details and payment exports'])

class AccountIn(BaseModel):
    beneficiary_name:str=Field(min_length=2,max_length=120)
    account_number:str=Field(min_length=6,max_length=30)
    confirm_account_number:str=Field(min_length=6,max_length=30)
    ifsc:str=Field(min_length=11,max_length=11)
    bank_name:str=Field(default='',max_length=120)
    branch_name:str=Field(default='',max_length=120)
    account_type:str=Field(default='',max_length=30)
    payment_mode:str=Field(default='NEFT',pattern='^(NEFT|FT|RTGS)$')

def _decode(encrypted):
    try:return decrypt_details(encrypted)
    except BankConfigurationError as exc:raise HTTPException(503,str(exc)) from exc

def _store(body):
    try:return encrypt_details(validate_details(body.model_dump()))
    except BankConfigurationError as exc:raise HTTPException(422,str(exc)) from exc

@router.get('/dairy')
def dairy_account(context:OwnerDep):
    return masked_details(_decode(context.dairy.bank_details_encrypted))

@router.put('/dairy')
def set_dairy_account(body:AccountIn,context:OwnerDep,db:Session=Depends(get_db)):
    context.dairy.bank_details_encrypted=_store(body)
    remember_branch(db, context.dairy.id, validate_details(body.model_dump()))
    record_audit(db,context.dairy.id,context.user.id,'dairy_bank_updated','dairy',context.dairy.id,{'has_bank_account':True})
    db.commit()
    return masked_details(_decode(context.dairy.bank_details_encrypted))

@router.post('/customers/import-accounts')
async def bulk_bank_accounts(context:OwnerDep, file:UploadFile=File(...),
        mapping:str=Form('{}'), commit:bool=Form(False), expected_digest:str=Form(''),
        db:Session=Depends(get_db)):
    import json
    from starlette.concurrency import run_in_threadpool
    from ..services.bank_account_import import import_accounts
    from ..services.farmer_import import MAX_BYTES
    try:
        mappings=json.loads(mapping)
        if not isinstance(mappings,dict) or len(mappings)>1000:raise ValueError()
    except (ValueError,TypeError):
        raise HTTPException(422,'Invalid collection center mapping')
    payload=await file.read(MAX_BYTES+1)
    return await run_in_threadpool(import_accounts,db,context,payload,file.filename or '',mappings,commit,expected_digest)

@router.get('/customers/{customer_id}')
def customer_bank(customer_id:int,context:OwnerManagerDep,db:Session=Depends(get_db)):
    farmer=db.query(Customer).filter_by(id=customer_id,dairy_id=context.dairy.id).first()
    if farmer is None: raise HTTPException(404,'Farmer not found')
    return masked_details(_decode(farmer.bank_details_encrypted))

@router.put('/customers/{customer_id}')
def set_customer_bank(customer_id:int,body:AccountIn,context:OwnerManagerDep,db:Session=Depends(get_db)):
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    farmer=db.query(Customer).filter_by(id=customer_id,dairy_id=context.dairy.id).with_for_update().first()
    if farmer is None:raise HTTPException(404,'Farmer not found')
    farmer.bank_details_encrypted=_store(body)
    remember_branch(db, context.dairy.id, validate_details(body.model_dump()))
    record_audit(db,context.dairy.id,context.user.id,'farmer_bank_updated','customer',customer_id,{'has_bank_account':True})
    db.commit()
    return masked_details(_decode(farmer.bank_details_encrypted))

def _mask(value, visible=4):
    """Payment previews must never disclose full account or mobile numbers."""
    raw = str(value or '')
    if not raw:
        return ''
    return '•' * max(0, len(raw) - visible) + raw[-visible:]


def _bill_payout(bill):
    """The finalized snapshot is authoritative for bank payment amounts."""
    amount = Decimal(str((bill.snapshot or {}).get('payout', max(Decimal('0'), bill.payable))))
    if not amount.is_finite():
        raise HTTPException(409, 'Invalid finalized payout amount')
    return amount


def _mobile(value):
    digits=re.sub(r'\D','',value or '')
    if len(digits)==12 and digits.startswith('91'):
        digits=digits[2:]
    return digits if len(digits)==10 else ''

def _method(bill, customer):
    # Finalized snapshot wins; later changes to a farmer's preference must not
    # silently re-route an older payment from cash to a bank or vice versa.
    method=(bill.snapshot or {}).get('payout_method') or customer.payout_method or 'BANK'
    return method if method in ('CASH', 'BANK') else 'BANK'


def _prepare(db,dairy,period_id,remittances=None,*,metrics=None):
    from ..models import PlatformRemittance
    from ..services.platform_remittance import due_rows,total
    remittances=due_rows(db,dairy.id) if remittances is None else remittances
    period=db.query(BillingPeriod).filter_by(id=period_id,dairy_id=dairy.id,status='FINALIZED').first()
    if period is None:raise HTTPException(409,'Finalize this billing period before generating bank payments')
    bills=db.query(CustomerBill,Customer).join(Customer,Customer.id==CustomerBill.customer_id).filter(
        CustomerBill.dairy_id==dairy.id,CustomerBill.period_id==period.id,
        Customer.dairy_id==dairy.id).order_by(Customer.code).limit(2501).all()
    if len(bills)>2500:raise HTTPException(413,'Bank export exceeds 2500 farmer bills; contact support')
    missing=[];rows=[];cash_bills=[]
    source=_decode(dairy.bank_details_encrypted)
    for bill,customer in bills:
        amount=_bill_payout(bill)
        if amount <= 0:continue
        if _method(bill,customer)=='CASH':
            cash_bills.append((bill,customer,amount))
            continue
        dest=_decode(customer.bank_details_encrypted)
        if not dest:
            missing.append({'customer_id':customer.id,'code':customer.code,'name':customer.name,
                'reason':'Bank details missing'})
            continue
        if not source:continue
        rows.append({'debit_account':source['account_number'],'name':dest['beneficiary_name'],
            'account':dest['account_number'],'ifsc':dest['ifsc'],'amount':amount,
            'payment_mode':dest.get('payment_mode','NEFT'),'bank_name':dest.get('bank_name',''),
            'mobile':_mobile(customer.phone), 'code':customer.code,'bill_id':bill.id,
            'customer_id':customer.id,'farmer_name':customer.name})
    # A single additional beneficiary row represents fees ACTUALLY withheld,
    # never the fee quoted to farmers or the dairy's separate subscription.
    allocations=db.query(PlatformFeeAllocation).filter_by(dairy_id=dairy.id,period_id=period.id).all()
    fee_total=sum((Decimal(str(a.amount)) for a in allocations),Decimal('0.00'))
    billed_fee=sum((Decimal(str((bill.snapshot or {}).get('platform_fee_collected',0)))
                   for bill,_ in bills),Decimal('0.00'))
    if fee_total != billed_fee:
        raise HTTPException(409,'Fee ledger and finalized farmer bills do not reconcile')
    if metrics is not None:
        metrics.update(eligible=sum(1 for bill,_ in bills if _bill_payout(bill)>0), platform_fee_total=billed_fee)
    # Legacy terms retain their old export behavior; new accruals are paid only after cycle close.
    if db.query(PlatformRemittance.id).filter_by(dairy_id=dairy.id,period_id=period.id).first():
        fee_total=Decimal('0.00')
    remittance_total=total(remittances)
    if fee_total or remittance_total:
        config=db.get(PlatformConfiguration,1)
        if not config or not config.bank_details_encrypted:
            missing.append({'customer_id':None,'code':'PLATFORM','name':'Platform management',
                            'reason':'Platform beneficiary account missing'})
        elif source:
            dest=_decode(config.bank_details_encrypted)
            for code,amount in [('PLATFORM',fee_total),('PLATFORM-SUBSCRIPTION',remittance_total)]:
                if amount:rows.append({'debit_account':source['account_number'],'name':dest['beneficiary_name'],
                    'account':dest['account_number'],'ifsc':dest['ifsc'],'amount':amount,
                    'payment_mode':dest.get('payment_mode','NEFT'),'bank_name':dest.get('bank_name',''), 'mobile':'',
                    'code':code,'bill_id':None,'customer_id':None})
    if not source and (any(_bill_payout(b)>0 and _method(b,c)=='BANK' for b,c in bills) or fee_total>0 or remittance_total>0):
        missing.insert(0,{'customer_id':None,'code':'DAIRY','name':dairy.name,'reason':'Set dairy debit account'})
    return period,rows,missing,cash_bills

def _route_new_legacy_icici(db, source, rows):
    if source and source['ifsc'].startswith('ICIC'):
        from ..services.bank_catalog import routing_modes, automatic_template
        from ..services.payout_files import default_template
        routing_modes(db,'ICICI',source,rows,automatic_template('ICICI',default_template('ICICI')),legacy_same_branch=True)


@router.get('/billing/{period_id}/preview')
def payment_preview(period_id:int,context:OwnerDep,response:Response,payment_date:date|None=Query(None),db:Session=Depends(get_db),all_rows:bool=False):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    from ..services.platform_remittance import due_rows,total as remittance_total
    due=due_rows(db,context.dairy.id)
    metrics={}
    period,rows,missing,cash_bills=_prepare(db,context.dairy,period_id,due,metrics=metrics)
    eligible=metrics['eligible']
    platform_fee_total=metrics['platform_fee_total']
    last=db.query(BankPaymentExport).filter_by(dairy_id=context.dairy.id,period_id=period.id).order_by(BankPaymentExport.id.desc()).first()
    if not last or last.automatic_routing:_route_new_legacy_icici(db,_decode(context.dairy.bank_details_encrypted),rows)
    receipts={p.bill_id:p for p in db.query(CashBillPayment).filter_by(
        dairy_id=context.dairy.id,period_id=period.id).all()}
    cash_rows=[{'bill_id':bill.id,'customer_id':customer.id,'code':customer.code,
        'name':customer.name,'amount':str(amount),'paid':True,
        'assumed_settled':True,
        'paid_on':str(receipts[bill.id].paid_on) if bill.id in receipts else (
            period.finalized_at.date().isoformat() if period.finalized_at else None)}
        for bill,customer,amount in cash_bills]
    cash_total=sum((amount for _,_,amount in cash_bills),Decimal('0.00'))
    return {'period_id':period.id,'start':str(period.start_date),'end':str(period.end_date),
        'eligible':eligible,'ready':len(rows),'missing':missing,
        'cash':cash_rows,'cash_count':len(cash_rows),'cash_total':str(cash_total),
        'cash_assumed_settled':True,
        'cash_paid_count':len(cash_rows),'cash_outstanding':'0.00',
        'platform_fee_total':str(platform_fee_total),
        'subscription_due':str(remittance_total(due)),
        'total':str(sum((r['amount'] for r in rows),Decimal('0.00'))),
        'exported_before':last is not None,
        # This is a read-only rendering of the actual export rows. Never reveal the
        # full source or beneficiary account number through JSON or the browser UI.
        'preview_rows':[{'customer_id':r['customer_id'], 'code':r['code'],
            'name':r['name'], 'farmer_name':r.get('farmer_name',r['name']), 'mode':r['payment_mode'],
            'debit_account_masked':_mask(r['debit_account']),
            'beneficiary_account_masked':_mask(r['account']),
            'ifsc':r['ifsc'], 'amount':str(r['amount']),
            'mobile_masked':_mask(r['mobile'])} for r in (rows if all_rows else rows[:100])],
        'farmer_transfers':[{ 'customer_id':r['customer_id'], 'amount':str(r['amount'])} for r in rows if r['customer_id'] is not None],
        'platform_transfers':[{'code':r['code'],'name':r['name'],'amount':str(r['amount'])} for r in rows if r['customer_id'] is None],
        'preview_limit':len(rows) if all_rows else 100,'can_export':bool(rows) and not missing,
        'format':'ICICI_PAB_VENDOR_19_COLUMNS_SAMPLE_MATCH','payment_date':str(payment_date or date.today())}

@router.post('/billing/{period_id}/export')
def download_bank_xlsx(period_id:int,context:OwnerDep,payment_date:date|None=Query(None),subscription_expected:Decimal|None=Query(None),db:Session=Depends(get_db)):
    return build_bank_export(period_id, context, payment_date, subscription_expected, db)


def build_bank_export(period_id, context, payment_date, subscription_expected, db, *, commit=True):
    from ..models import Dairy
    from ..services.platform_remittance import due_rows,total
    db.query(Dairy).filter_by(id=context.dairy.id).with_for_update().first()
    from .payouts import guard_legacy
    guard_legacy(db,context.dairy.id,"FARMER",period_id)
    remittances=due_rows(db,context.dairy.id,lock=True)
    if (remittances or subscription_expected is not None) and subscription_expected!=total(remittances):
        raise HTTPException(409,'Subscription amount changed; reopen payment preview and confirm')
    period,rows,missing,_=_prepare(db,context.dairy,period_id,remittances)
    if missing:raise HTTPException(409,{'message':'Complete bank details before exporting the full batch','missing':missing})
    if not rows:raise HTTPException(409,'No positive-payable farmers in this finalized period')
    last=db.query(BankPaymentExport).filter_by(dairy_id=context.dairy.id,period_id=period.id).order_by(BankPaymentExport.id.desc()).first()
    automatic=not last or bool(last.automatic_routing)
    if automatic:_route_new_legacy_icici(db,_decode(context.dairy.bank_details_encrypted),rows)
    selected_date=payment_date or date.today()
    data=build_payment_xlsx(rows,selected_date)
    item=BankPaymentExport(dairy_id=context.dairy.id,period_id=period.id,created_by=context.user.id,
        beneficiary_count=len(rows),total_amount=sum((r['amount'] for r in rows),Decimal('0.00')),
        content_sha256=hashlib.sha256(data).hexdigest(),automatic_routing=automatic)
    db.add(item);db.flush()
    for remittance in remittances:remittance.export_id=item.id
    record_audit(db,context.dairy.id,context.user.id,'bank_batch_downloaded','bank_payment_export',item.id,
        {'period_id':period.id,'count':len(rows),'amount':str(item.total_amount),'format':'ICICI_PAB_VENDOR_19_COLUMNS','payment_date':str(selected_date)})
    if commit: db.commit()
    else: db.flush()
    return Response(content=data,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={
        'Content-Disposition':f'attachment; filename="ICICI_PAB_Payments_{period.start_date}_{period.end_date}_pay_{selected_date}.xlsx"',
        'Cache-Control':'no-store','Pragma':'no-cache','X-Content-Type-Options':'nosniff'})
