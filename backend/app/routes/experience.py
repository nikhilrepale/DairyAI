"""Owner-focused API facade. Reuses existing inventory, auth and rate services.

All mutations are dairy-scoped and tenant roles are checked. Financial calculations
are deterministic; AI never supplies money to be posted.
"""
import uuid
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (Advance, AdvanceRepayment, AnamatEntry, BillingPeriod, Customer, FarmerMasterProfile,
    CashBillPayment, CustomerBill, DairyFinancialPolicy, FeedProduct, FeedSale, LedgerEntry, ScanRowCorrection,
    MilkDispatch, OperatingExpense, ScanBatch, ScanRow, V3Notification, V3OutboxEvent)
from ..security import TenantDep, OwnerManagerDep, OwnerDep
from ..services.milk_buyers import list_buyers, save_buyer
from ..services.audit import record_audit
from ..services.feed_inventory import FeedInventoryService, FeedInventoryError, payload_fingerprint
from ..services.ledger import LedgerService
from ..services.settlements import SettlementService, term_for, dec, cash, ZERO
from ..services.amount_words import marathi_rupees

router=APIRouter(prefix='/api/v2', tags=['simple dairy operations'])


def _snapshot_with_payable_words(snapshot):
    data = dict(snapshot or {})
    amount = data.get('final_payable', data.get('payable', 0))
    data.setdefault('payable_in_words', marathi_rupees(amount))
    from ..services.bill_presentation import bill_breakdown, farmer_bill
    data['bill_breakdown'] = bill_breakdown(data)
    data['farmer_receipt'] = farmer_bill(data)
    return data

class DateRange(BaseModel):
    start:date
    end:date
    @model_validator(mode='after')
    def valid(self):
        if self.end < self.start or (self.end-self.start).days > 34:
            raise ValueError('Choose a valid billing period of at most 35 days')
        return self

class AdvanceIn(BaseModel):
    request_id:str|None=Field(default=None,min_length=16,max_length=64,pattern=r"^[a-zA-Z0-9_-]+$")
    customer_id:int=Field(gt=0)
    principal:Decimal=Field(gt=0, max_digits=12, decimal_places=2)
    installment:Decimal=Field(ge=0, max_digits=12, decimal_places=2)
    advance_date:date
    note:str=Field(default='',max_length=255)
    term_interest_rate:Decimal|None=Field(default=None,ge=0,le=100,max_digits=8,decimal_places=4)

class PayoutIn(BaseModel):
    customer_id:int=Field(gt=0)
    amount:Decimal=Field(gt=0, max_digits=12, decimal_places=2)
    payout_date:date
    note:str=Field(default='',max_length=255)

class StockItemIn(BaseModel):
    product_id:int=Field(gt=0)
    quantity:Decimal=Field(gt=0, max_digits=14, decimal_places=3)
    purchase_rate:Decimal=Field(ge=0, max_digits=12, decimal_places=2)
    selling_price:Decimal|None=Field(default=None, ge=0, max_digits=12, decimal_places=2)

class BulkStockIn(BaseModel):
    purchase_date:date
    items:list[StockItemIn]=Field(min_length=1,max_length=80)
    idempotency_key:str=Field(min_length=8,max_length=100)

class DispatchIn(BaseModel):
    dispatch_date:date
    litres:Decimal=Field(gt=0,max_digits=14,decimal_places=1)
    amount:Decimal=Field(ge=0,max_digits=12,decimal_places=2)
    buyer:str=Field(default='',max_length=160)

class ExpenseIn(BaseModel):
    expense_date:date
    amount:Decimal=Field(gt=0,max_digits=12,decimal_places=2)
    category:str=Field(min_length=1,max_length=60)
    note:str=Field(default='',max_length=255)

class FeedScanApprove(BaseModel):
    row_ids:list[int]=Field(min_length=1, max_length=250)
    sale_date:date

@router.get('/home')
def home(context:TenantDep,db:Session=Depends(get_db)):
    today=date.today();start,end=term_for(today,db,context.dairy.id)
    service=SettlementService(db,context.dairy.id)
    rows=service.milk_summary(start,end)
    today_rows=[r for r in rows if r['date']==today.isoformat()]
    pending=db.query(ScanRow).join(ScanBatch).filter(
        ScanRow.dairy_id==context.dairy.id,ScanRow.approved.is_(False),
        ScanRow.approval_status!='deleted',ScanBatch.kind.in_(['milk','MILK_REGISTER','feed','CATTLE_FEED_PURCHASE'])).count()
    return {
      'today':today.isoformat(),'term_start':start.isoformat(),'term_end':end.isoformat(),
      'today_litres':str(sum((dec(r['quantity']) for r in today_rows),ZERO)),
      'today_amount':str(sum((dec(r['amount']) for r in today_rows),ZERO)),
      'term_litres':str(sum((dec(r['quantity']) for r in rows),ZERO)),
      'term_amount':str(sum((dec(r['amount']) for r in rows),ZERO)),
      'pending_rows':pending,
      'pending_batches':db.query(ScanBatch).filter(ScanBatch.dairy_id==context.dairy.id,
            ScanBatch.status.in_(['pending','partially_approved'])).count(),
      'low_stock':sum(1 for p in db.query(FeedProduct).filter_by(dairy_id=context.dairy.id,active=True)
                     if dec(p.stock_quantity)<=dec(p.low_stock_threshold)),
      'customer_count':db.query(Customer).filter_by(dairy_id=context.dairy.id,active=True).count(),
      'recent_milk':rows[:8],
    }

@router.get('/term-board')
def term_board(context:TenantDep,start:date=Query(...),end:date=Query(...),db:Session=Depends(get_db)):
    """Every registered farmer, each collection date, and current net settlement estimate.

    Recomputed on every GET from approved milk records and current draft financial
    data; finalized bills use their immutable snapshot instead.
    """
    from datetime import timedelta
    DateRange(start=start,end=end)
    service=SettlementService(db,context.dairy.id)
    current=date.today()
    through=min(current,end)
    days=[]
    day=start
    while day<=end:
        days.append(day.isoformat());day+=timedelta(days=1)
    lines=service.milk_summary(start,end)
    buckets={}
    for r in lines:
        key=(r['customer_id'],r['date'])
        if key not in buckets:buckets[key]={'litres':ZERO,'amount':ZERO,'row_ids':[]}
        buckets[key]['litres']+=dec(r['quantity'])
        buckets[key]['amount']+=cash(r['amount'])
        buckets[key]['row_ids'].append(r['id'])
    frozen=db.query(BillingPeriod).filter_by(dairy_id=context.dairy.id,start_date=start,end_date=end,status='FINALIZED').first()
    frozen_bills={}
    if frozen:
        frozen_bills={b.customer_id:b.snapshot for b in db.query(CustomerBill).filter_by(dairy_id=context.dairy.id,period_id=frozen.id)}
    farmers=[]
    for farmer in db.query(Customer).filter_by(dairy_id=context.dairy.id,active=True).order_by(Customer.code).all():
        milk_total=ZERO;milk_litres=ZERO
        day_totals={}
        for day_iso in days:
            item=buckets.get((farmer.id,day_iso))
            if item:
                day_totals[day_iso]={'litres':str(item['litres']),'amount':str(item['amount']),'row_ids':item['row_ids']}
                milk_total+=item['amount'];milk_litres+=item['litres']
            else:day_totals[day_iso]={'litres':'0','amount':'0.00','row_ids':[]}
        if farmer.id in frozen_bills:
            statement=frozen_bills[farmer.id]
        elif through>=start:
            statement=service.customer_preview(farmer,start,through)
        else:statement={'payable':'0.00','payout':'0.00','carry_forward':'0.00'}
        farmers.append({'customer_id':farmer.id,'code':farmer.code,'name':farmer.name,
            'days':day_totals,'litres':str(milk_litres),'milk_amount':str(cash(milk_total)),
            'payable':str(statement['payable']), 'payout':str(statement['payout']),
            'carry_forward':str(statement['carry_forward'])})
    return {'start':str(start),'end':str(end),'as_of':str(through),'dates':days,
        'finalized':bool(frozen),'farmers':farmers,
        'total_litres':str(sum((dec(f['litres']) for f in farmers),ZERO)),
        'total_milk_amount':str(sum((dec(f['milk_amount']) for f in farmers),ZERO)),
        'total_payable':str(sum((dec(f['payout']) for f in farmers),ZERO))}


@router.get('/milk')
def milk(context:TenantDep, start:date=Query(...),end:date=Query(...),db:Session=Depends(get_db)):
    DateRange(start=start,end=end)
    rows=SettlementService(db,context.dairy.id).milk_summary(start,end)
    return {'rows':rows,'litres':str(sum((dec(r['quantity']) for r in rows),ZERO)),
            'amount':str(sum((dec(r['amount']) for r in rows),ZERO)),'start':str(start),'end':str(end)}

@router.get('/scans')
def scan_history(context:TenantDep,limit:int=Query(30,ge=1,le=100),db:Session=Depends(get_db)):
    if context.membership.role in ('COLLECTOR', 'FARMER'):
        raise HTTPException(403, 'Scan archive restricted to management')
    batches=db.query(ScanBatch).filter_by(dairy_id=context.dairy.id).order_by(ScanBatch.id.desc()).limit(limit).all()
    return [{'id':b.id,'kind':b.kind,'status':b.status,'filename':b.filename,
      'date':b.created_at.isoformat() if b.created_at else None,
      'total_rows':len(b.rows),'pending_rows':sum(1 for r in b.rows if not r.approved and r.approval_status!='deleted')} for b in batches]

@router.post('/feed/scans/{batch_id}/approve')
def approve_feed_scan(batch_id:int,body:FeedScanApprove,context:OwnerManagerDep,db:Session=Depends(get_db)):
    batch=db.query(ScanBatch).filter_by(id=batch_id,dairy_id=context.dairy.id).first()
    if batch is None or batch.kind not in {'feed','CATTLE_FEED_PURCHASE'}:
        raise HTTPException(404,'Cattle-feed scan not found')
    if len(body.row_ids)!=len(set(body.row_ids)):
        raise HTTPException(422,'Duplicate row IDs in request')
    service=FeedInventoryService(db,context.dairy.id,context.user.id)
    posted=[]
    # All-or-nothing approval; never silently charge only a subset.
    try:
        for row_id in body.row_ids:
            row=db.query(ScanRow).filter_by(id=row_id,dairy_id=context.dairy.id,batch_id=batch.id).with_for_update().first()
            if row is None or row.approval_status=='deleted':raise ValueError(f'Row {row_id} is unavailable')
            if row.approved:
                posted.append({'row_id':row_id,'already_approved':True})
                continue
            if row.customer_id is None or not row.quantity or row.quantity<=0:
                raise ValueError(f'Row {row_id}: select farmer and quantity')
            fields=row.extracted_fields or {}
            def field(k):
                value=fields.get(k) or {}
                return str(value.get('corrected_value',value.get('value')) or '').strip()
            code,name=field('product_code'),field('product_name')
            query=db.query(FeedProduct).filter_by(dairy_id=context.dairy.id,active=True)
            product=query.filter(FeedProduct.product_code==code).first() if code else None
            if product is None and name:product=query.filter(func.lower(FeedProduct.product_name)==name.lower()).first()
            if product is None:raise ValueError(f'Row {row_id}: select a registered feed product before approval')
            details={'customer_id':row.customer_id,'sale_date':body.sale_date,'items':[
               {'product_id':product.id,'quantity':dec(row.quantity),'selling_price':None}],
               'idempotency_key':f'feed-scan-{batch_id}-row-{row_id}'}
            payload={**details,'items':[{'product_id':product.id,'quantity':str(dec(row.quantity)),'selling_price':None}]}
            sale,created=service.sell(details,payload_fingerprint(payload),allow_price_override=False)
            row.approved=True;row.approval_status='approved';row.approved_by=context.user.id
            row.approved_at=datetime.now(timezone.utc);row.amount=sale.total_amount
            posted.append({'row_id':row_id,'sale_id':sale.id,'amount':str(sale.total_amount),'created':created})
        if all(r.approved or r.approval_status=='deleted' for r in batch.rows):batch.status='approved'
        elif posted:batch.status='partially_approved'
        record_audit(db,context.dairy.id,context.user.id,'feed_scan_approved','scan_batch',batch.id,{'row_ids':body.row_ids})
        db.commit()
    except (FeedInventoryError,ValueError,IntegrityError) as exc:
        db.rollback()
        raise HTTPException(409,str(exc)) from exc
    return {'approved':posted,'batch_status':batch.status}

@router.post('/feed/stock/bulk')
def bulk_stock(body:BulkStockIn,context:OwnerManagerDep,db:Session=Depends(get_db)):
    service=FeedInventoryService(db,context.dairy.id,context.user.id)
    purchases=[]
    try:
        for index,item in enumerate(body.items):
            values={'product_id':item.product_id,'quantity':item.quantity,
             'purchase_rate':item.purchase_rate,'supplier':'Owner stock entry',
             'purchase_date':body.purchase_date,'invoice_reference':'',
             'idempotency_key':f'{body.idempotency_key}-{index}'}
            purchase,created=service.purchase(values,payload_fingerprint({k:str(v) for k,v in values.items()}))
            if created and item.selling_price is not None:
                product=db.query(FeedProduct).filter_by(id=item.product_id,dairy_id=context.dairy.id).with_for_update().one()
                product.selling_price=item.selling_price
                record_audit(db,context.dairy.id,context.user.id,'feed_selling_price_updated',
                    'feed_product',product.id,{'new_selling_price':str(item.selling_price),'stock_purchase_id':purchase.id})
            purchases.append({'id':purchase.id,'created':created})
        db.commit()
    except (FeedInventoryError,IntegrityError) as exc:
        db.rollback();raise HTTPException(409,str(exc)) from exc
    return {'purchases':purchases}

@router.post('/advances',status_code=201)
def give_advance(body:AdvanceIn,context:OwnerManagerDep,db:Session=Depends(get_db)):
    from ..services.advance_register import lock_dairy
    lock_dairy(db, context.dairy.id)
    if not db.query(Customer).filter_by(id=body.customer_id,dairy_id=context.dairy.id,active=True).with_for_update().first():
        raise HTTPException(404,'Farmer not found')
    reference = f'advance-request-{body.request_id}' if body.request_id else None
    if reference:
        prior = db.query(LedgerEntry).filter_by(dairy_id=context.dairy.id,reference=reference).first()
        if prior:
            old = db.query(Advance).filter_by(dairy_id=context.dairy.id,id=int(prior.description.split('#')[-1])).one()
            if (old.customer_id,old.principal,old.installment,old.advance_date,old.note) != (body.customer_id,body.principal,body.installment,body.advance_date,body.note) or (body.term_interest_rate is not None and old.term_interest_rate != body.term_interest_rate):
                raise HTTPException(409,'Advance request already used with different values')
            return {'id':old.id,'outstanding':str(old.outstanding),'created':False}
    # Explicit advance override wins. Otherwise snapshot the farmer's effective
    # per-term percentage. Never reinterpret their legacy annual rate as per-term.
    term_rate = body.term_interest_rate
    rate_source = 'ADVANCE' if term_rate is not None else 'DAIRY_ANNUAL_POLICY'
    from ..services.kapat import at
    did=context.dairy.id
    current_policy=at(db,did,body.advance_date)
    annual_managed=bool(current_policy and current_policy.has('interest') and current_policy.interest_basis=='ANNUAL')
    if annual_managed and term_rate is not None:
        raise HTTPException(409,'Advance interest follows the approved annual dairy policy')
    if term_rate is None and not annual_managed:
        profile = db.query(FarmerMasterProfile).filter_by(
            dairy_id=context.dairy.id, farmer_id=body.customer_id).first()
        if (profile and profile.term_interest_rate is not None and
                (profile.financial_effective_from is None or profile.financial_effective_from <= body.advance_date)):
            term_rate = profile.term_interest_rate
            rate_source = 'FARMER_TERM_DEFAULT'
    advance=Advance(dairy_id=context.dairy.id,customer_id=body.customer_id,
        principal=body.principal,outstanding=body.principal,installment=body.installment,
        advance_date=body.advance_date,note=body.note,term_interest_rate=term_rate,created_by=context.user.id)
    db.add(advance);db.flush()
    _, posted = LedgerService(db,context.dairy.id).post(body.customer_id,'advance_disbursed',-body.principal,
        f'Advance #{advance.id}',reference or f'advance-{advance.id}',body.advance_date)
    if not posted:
        db.rollback()
        raise HTTPException(409,'Advance request already used')
    record_audit(db,context.dairy.id,context.user.id,'advance_disbursed','advance',advance.id,
        {'principal':str(body.principal),'installment':str(body.installment),
         'term_interest_rate':str(term_rate) if term_rate is not None else None, 'rate_source':rate_source})
    from ..services.farmer_overview import advance_summary
    total_outstanding = dec(advance_summary(db, context.dairy.id, body.customer_id)['outstanding'])
    note = V3Notification(dairy_id=context.dairy.id, farmer_id=body.customer_id,
        kind='ADVANCE_DISBURSED', title='अॅडव्हान्स नोंद झाली',
        message=f'{body.advance_date:%d/%m/%Y} रोजी आपल्या खात्यावर ₹{body.principal:,.2f} अॅडव्हान्स नोंदवली. एकूण बाकी अॅडव्हान्स ₹{total_outstanding:,.2f}.')
    db.add(note)
    db.flush()
    db.add(V3OutboxEvent(dairy_id=context.dairy.id, notification_id=note.id,
                         event_type='ADVANCE_DISBURSED'))
    db.commit()
    return {'id':advance.id,'outstanding':str(advance.outstanding),
            'term_interest_rate':str(term_rate) if term_rate is not None else None,
            'rate_source':rate_source}

class CashAdvanceIn(BaseModel):
    request_id: str = Field(min_length=16, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')
    customer_id: int = Field(gt=0)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    paid_on: date


class AdvanceCorrectionIn(BaseModel):
    request_id: str = Field(min_length=16, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')
    expected_amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    expected_installment: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    installment: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


@router.get('/advances/register')
def advance_register(context: OwnerManagerDep, start: date, end: date, customer_id: int | None = None, db: Session = Depends(get_db)):
    from ..services.advance_register import register
    DateRange(start=start, end=end)
    return register(db, context.dairy.id, start, end, customer_id)


from ..services.advance_worksheet import AgreementBatch

@router.get('/advances/worksheet')
def advance_worksheet(context: OwnerManagerDep, day: date, mode: Literal['farmer','term','detail']='farmer',
                      customer_id: int | None = None, db: Session = Depends(get_db)):
    from ..services.advance_worksheet import worksheet
    return worksheet(db,context.dairy.id,day,mode,customer_id)


@router.put('/advances/worksheet/agreements')
def advance_worksheet_save(body: AgreementBatch,context: OwnerDep,db: Session = Depends(get_db)):
    from ..services.advance_worksheet import save_agreements
    return save_agreements(db,context,body,advance_only=True)


@router.get('/advances/register/quote')
def advance_register_quote(context: OwnerManagerDep, customer_id: int, day: date, db: Session = Depends(get_db)):
    from ..services.advance_register import quote
    return quote(db, context.dairy.id, customer_id, day)


@router.post('/advances/register/issue', status_code=201)
def issue_register_advance(body: AdvanceIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..services.advance_register import lock_dairy, check_day
    if not body.request_id:
        raise HTTPException(422, 'Request ID required')
    lock_dairy(db, context.dairy.id)
    if not body.request_id or not db.query(LedgerEntry.id).filter_by(
        dairy_id=context.dairy.id, reference='advance-request-' + body.request_id).first():
        check_day(db, context.dairy.id, body.advance_date)
    return give_advance(body, context, db)


@router.post('/advances/register/repay', status_code=201)
def receive_register_advance(body: CashAdvanceIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..services.advance_register import receive
    return receive(db, context.dairy.id, context.user.id, body)


@router.post('/advances/register/{kind}/{ident}/correct')
def correct_register_advance(kind: Literal['issue', 'repay'], ident: int, body: AdvanceCorrectionIn,
                             context: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..services.advance_register import correct
    return correct(db, context.dairy.id, context.user.id, kind, ident, body)


@router.get('/advances/interest-rate')
def advance_interest_rate(context:OwnerManagerDep,db:Session=Depends(get_db)):
    from ..services.kapat import interest_display,start_for
    from ..services.platform_remittance import india_today
    did=context.dairy.id
    day=start_for(db,did)
    return {'current':interest_display(db,did,india_today()),
            'next':interest_display(db,did,day),'next_start':str(day)}


@router.get('/advances')
def advances(context:TenantDep,customer_id:int|None=None,db:Session=Depends(get_db)):
    query=db.query(Advance).filter_by(dairy_id=context.dairy.id)
    if customer_id is not None:query=query.filter_by(customer_id=customer_id)
    from ..services.kapat import interest_display
    from ..services.platform_remittance import india_today
    info=interest_display(db,context.dairy.id,india_today())
    return [{'id':a.id,'customer_id':a.customer_id,'principal':str(a.principal),
             'interest_rate':str(a.term_interest_rate) if a.term_interest_rate is not None else info['rate'],
             'interest_basis':'PER_TERM' if a.term_interest_rate is not None else info['basis'],
             'outstanding':str(a.outstanding),'installment':str(a.installment),
             'term_interest_rate':str(a.term_interest_rate) if a.term_interest_rate is not None else None,
             'date':str(a.advance_date)} for a in query.order_by(Advance.id.desc()).all()]

@router.get('/anamat-register')
def anamat_register(context:OwnerManagerDep,db:Session=Depends(get_db)):
    from ..models import DairyCenter
    did=context.dairy.id
    balances=db.query(AnamatEntry.customer_id,func.sum(AnamatEntry.amount).label('balance')).filter_by(dairy_id=did).group_by(AnamatEntry.customer_id).subquery()
    rows=db.query(Customer,DairyCenter.name,balances.c.balance).join(balances,balances.c.customer_id==Customer.id).outerjoin(DairyCenter,(DairyCenter.id==Customer.center_id)&(DairyCenter.dairy_id==did)).filter(Customer.dairy_id==did,balances.c.balance>0).order_by(Customer.code).all()
    return {'total':str(sum((cash(balance) for _,_,balance in rows),ZERO)), 'rows':[{'id':f.id,'code':f.code,'name':f.name,'center':center or '', 'balance':str(cash(balance))} for f,center,balance in rows]}


@router.get('/anamat/{customer_id}')
def anamat_balance(customer_id:int,context:TenantDep,db:Session=Depends(get_db)):
    if not db.query(Customer).filter_by(id=customer_id,dairy_id=context.dairy.id).first():raise HTTPException(404,'Farmer not found')
    entries=db.query(AnamatEntry).filter_by(dairy_id=context.dairy.id,customer_id=customer_id).order_by(AnamatEntry.id.desc()).all()
    return {'balance':str(sum((cash(e.amount) for e in entries),ZERO)),
            'entries':[{'date':str(e.entry_date),'type':e.entry_type,'amount':str(e.amount)} for e in entries]}

@router.post('/anamat/payout',status_code=201)
def anamat_payout(body:PayoutIn,context:OwnerDep,db:Session=Depends(get_db)):
    from ..models import Dairy, SettlementCreditDraft
    db.query(Dairy).filter_by(id=context.dairy.id).with_for_update().first()
    if db.query(SettlementCreditDraft).filter_by(dairy_id=context.dairy.id,customer_id=body.customer_id,kind="ANAMAT").filter(SettlementCreditDraft.value>0).first():
        raise HTTPException(409,"Anamat is scheduled for a settlement")
    if not db.query(Customer).filter_by(dairy_id=context.dairy.id,id=body.customer_id).first():raise HTTPException(404,'Farmer not found')
    db.query(Customer).filter_by(dairy_id=context.dairy.id,id=body.customer_id).with_for_update().first()
    balance=db.query(func.coalesce(func.sum(AnamatEntry.amount),0)).filter_by(
       dairy_id=context.dairy.id,customer_id=body.customer_id).scalar()
    if cash(body.amount)>cash(balance):raise HTTPException(409,'Payout exceeds accumulated anamat')
    ref=f'anamat-payout-{uuid.uuid4().hex}'
    entry=AnamatEntry(dairy_id=context.dairy.id,customer_id=body.customer_id,
         entry_date=body.payout_date,amount=-body.amount,entry_type='payout',reference=ref,created_by=context.user.id)
    db.add(entry)
    LedgerService(db,context.dairy.id).post(body.customer_id,'anamat_payout',-body.amount,
        body.note or 'Anamat paid',ref,body.payout_date)
    db.commit()
    return {'balance':str(cash(balance)-cash(body.amount))}

class RecoveryPriorityIn(BaseModel):
    priority: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def validate_priority(self):
        from ..services.recovery import priority_order
        priority_order(self.priority)
        return self


@router.get('/billing/recovery-priority')
def recovery_priority(context:OwnerDep, db:Session=Depends(get_db)):
    from ..models import Dairy
    from ..services.recovery import priority_order
    stored = db.query(Dairy.recovery_priority).filter_by(id=context.dairy.id).scalar()
    return {'priority': priority_order(stored)}


@router.put('/billing/recovery-priority')
def save_recovery_priority(body:RecoveryPriorityIn, context:OwnerDep, db:Session=Depends(get_db)):
    from ..models import Dairy
    from ..services.recovery import priority_order
    dairy = db.query(Dairy).filter_by(id=context.dairy.id).populate_existing().with_for_update().one()
    old = priority_order(dairy.recovery_priority)
    dairy.recovery_priority = list(body.priority)
    record_audit(db, dairy.id, context.user.id, 'recovery_priority_changed', 'dairy', dairy.id,
                 {'before': old, 'after': body.priority})
    db.commit()
    return {'priority': list(body.priority)}


# Lightweight index for the bill viewer. Keep all financial totals and identity,
# never duplicate detailed milk/feed/recovery snapshots in the list response.
_BILL_INDEX_KEYS = frozenset((
    'customer_id','code','name','center_name','has_activity','payout','payout_method',
    'litres','milk_amount','feed_amount','advance_principal','advance_interest',
    'anamat_amount','difference_amount','annual_rebate','year_end_bonus','special_bonus',
    'platform_fee_due','platform_fee_collected','platform_fee_uncollected',
    'management_deduction','ghasara_litres','ghasara_amount','payable','final_payable',
    'total_deductions','total_earnings','outstanding_total','bakshis_withheld','bakshis_release'
))


def _bill_index(snapshot):
    return {key: value for key, value in (snapshot or {}).items() if key in _BILL_INDEX_KEYS}


def _bill_reconciles(item):
    from ..services.bill_presentation import bill_breakdown
    detail = bill_breakdown(item)
    return not (detail['legacy_unknown_deduction'] or any(dec(detail.get(k)) for k in
        ('credit_detail_difference','deduction_detail_difference','net_difference',
         'outstanding_detail_difference','recovery_detail_difference')))


class TermRecoveryChange(BaseModel):
    customer_id: int = Field(gt=0)
    feed: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    advance: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)

class TermRecoveryRequest(DateRange):
    revision: int = Field(ge=0)
    changes: list[TermRecoveryChange] = Field(default_factory=list, max_length=2000)

def _term_recovery_request(body, context, db, save):
    from ..services.term_deductions import preview
    changes = {r.customer_id:{'feed':str(r.feed) if r.feed is not None else None,
            'advance':str(r.advance) if r.advance is not None else None} for r in body.changes}
    if len(changes)!=len(body.changes):
        raise HTTPException(422,'Duplicate farmer in deduction changes')
    return preview(db,context.dairy.id,body.start,body.end,changes,body.revision,save,context.user.id)

@router.get('/billing/deductions')
def term_recovery(start:date, end:date, context:OwnerDep, db:Session=Depends(get_db)):
    from ..services.term_deductions import preview
    return preview(db,context.dairy.id,start,end)

@router.post('/billing/deductions/preview')
def preview_term_recovery(body:TermRecoveryRequest, context:OwnerDep, db:Session=Depends(get_db)):
    return _term_recovery_request(body,context,db,False)

@router.put('/billing/deductions')
def save_term_recovery(body:TermRecoveryRequest, context:OwnerDep, db:Session=Depends(get_db)):
    return _term_recovery_request(body,context,db,True)


@router.get('/billing/preview')
def bill_preview(context:OwnerManagerDep,start:date=Query(...),end:date=Query(...),db:Session=Depends(get_db),summary:bool=False, compact:bool=False):
    DateRange(start=start,end=end)
    from ..services.accounting_comparison import previous_bills
    comparison = None if summary else previous_bills(db, context.dairy.id, start, end)
    existing=db.query(BillingPeriod).filter_by(dairy_id=context.dairy.id,start_date=start,end_date=end,status='FINALIZED').first()
    if existing:
        bills=db.query(CustomerBill).filter_by(dairy_id=context.dairy.id,period_id=existing.id).yield_per(50)
        snapshots=[(_bill_index(bill.snapshot) if compact or summary else _snapshot_with_payable_words(bill.snapshot)) for bill in bills]
        total_keys=('litres','milk_amount','feed_amount','advance_principal','advance_interest',
                    'anamat_amount','difference_amount','annual_rebate','platform_fee_due',
                    'platform_fee_collected','platform_fee_uncollected','management_deduction','ghasara_litres','ghasara_amount','payable','total_deductions','total_earnings')
        return {'start':str(start),'end':str(end),'bills':[] if summary else snapshots,
            'totals':{key:str(sum((dec(b.get(key,0)) for b in snapshots),ZERO)) for key in total_keys},
            'bill_count':len(snapshots),'status':'FINALIZED','period_id':existing.id,'comparison':comparison,'compact':compact,
            'owner_subscription_due':str(__import__('app.services.finance_v39',fromlist=['TermAdjustments']).TermAdjustments(db,context.dairy.id,start,end).owner_subscription)}
    from ..services.advance_register import check_close
    check_close(db, context.dairy.id, end)
    if db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id==context.dairy.id,
            BillingPeriod.status=='FINALIZED',BillingPeriod.start_date<=end,BillingPeriod.end_date>=start).first():
        raise HTTPException(409,'This range includes finalized bills; choose an unsettled segment')
    service=SettlementService(db,context.dairy.id)
    def compact_project(item, customer):
        from ..services.settlements import SettlementIssue
        if not _bill_reconciles(item):
            raise SettlementIssue('BILL_RECONCILIATION',customer,item['center_name'],
                                  'Bill details do not reconcile; review settlement before finalizing')
        return _bill_index(item)
    preview=service.term_preview(start,end,isolate_issues=True,project=compact_project if compact else None)
    valid=[]
    for item in preview['bills']:
        if not compact and not _bill_reconciles(item):
            preview['settlement_issues'].append({
                'kind':'BILL_RECONCILIATION','customer_id':item['customer_id'],'code':item['code'],
                'name':item['name'],'center_name':item['center_name'],
                'message':'Bill details do not reconcile; review settlement before finalizing'})
        else:
            valid.append(item)
    if preview['settlement_issues']:
        preview['bills']=valid
        preview['bill_count']=len(valid)
        preview['totals_partial']=True
        preview['totals']={k:str(sum((dec(b.get(k,0)) for b in valid),ZERO)) for k in preview['totals']}
    for key in ('total_deductions','total_earnings'):
        preview['totals'][key]=str(sum((dec(b.get(key,0)) for b in preview['bills']),ZERO))
    from ..services.banking import decrypt_details, BankConfigurationError
    candidates={b['customer_id'] for b in preview['bills'] if b['payout_method']=='BANK' and dec(b['payable'])>ZERO}
    bank_issues=[]
    if candidates:
        for c in db.query(Customer).filter(Customer.dairy_id==context.dairy.id,Customer.id.in_(candidates)).all():
            try:ready=bool(decrypt_details(c.bank_details_encrypted))
            except BankConfigurationError:ready=False
            if not ready:bank_issues.append({'customer_id':c.id,'code':c.code,'name':c.name,'reason':'Bank details missing or unavailable'})
        try:source_ready=bool(decrypt_details(context.dairy.bank_details_encrypted))
        except BankConfigurationError:source_ready=False
        if not source_ready:bank_issues.insert(0,{'customer_id':None,'code':'DAIRY','name':context.dairy.name,'reason':'Set dairy debit account'})
    from ..services.finance_v39 import beneficiary_ready
    platform_blocked=(dec(preview['totals']['platform_fee_collected'])>0 or dec(preview.get('owner_subscription_due'))>0) and not beneficiary_ready(db)
    preview['bank_issues']=bank_issues
    preview['platform_bank_blocked']=platform_blocked
    if summary:
        preview['bills']=[]
    else:
        preview['bills']=[(_bill_index(b) if compact else _snapshot_with_payable_words(b)) for b in preview['bills']]
    return {**preview, 'status':'DRAFT', 'compact':compact, 'comparison':comparison,
        'pending_scan_count':db.query(func.count(ScanRow.id)).join(ScanBatch).filter(
            ScanRow.dairy_id==context.dairy.id,
            ScanBatch.dairy_id==context.dairy.id,
            ScanBatch.kind.in_(['milk','MILK_REGISTER']),
            ScanRow.approved.is_(False), ScanRow.approval_status!='deleted',
            ScanRow.collection_date.between(start,end)).scalar() or 0}


@router.get('/billing/draft/bill')
def draft_bill_detail(context: OwnerManagerDep, start: date, end: date, customer_id: int,
                      db: Session = Depends(get_db)):
    """Calculate only the selected farmer using the same batched term context.
    No posting, notification, or change to a finalized bill.
    """
    DateRange(start=start,end=end)
    if db.query(BillingPeriod.id).filter(
            BillingPeriod.dairy_id==context.dairy.id, BillingPeriod.status=='FINALIZED',
            BillingPeriod.start_date<=end, BillingPeriod.end_date>=start).first():
        raise HTTPException(409,'Term is finalized; refresh the bill list')
    farmer=db.query(Customer).filter_by(id=customer_id,dairy_id=context.dairy.id).first()
    if farmer is None:
        raise HTTPException(404,'Farmer not found')
    from ..services.advance_register import check_close
    check_close(db, context.dairy.id, end)
    service=SettlementService(db,context.dairy.id)
    preview=service.term_preview(start,end,customer_id=customer_id,isolate_issues=True)
    if preview['settlement_issues'] or (preview['bills'] and not _bill_reconciles(preview['bills'][0])):
        raise HTTPException(409,'Bill needs settlement review')
    if not preview['bills']:
        raise HTTPException(404,'No bill for this farmer')
    return _snapshot_with_payable_words(preview['bills'][0])


@router.get('/billing/milk-margin')
def billing_milk_margin(context: OwnerManagerDep, start: date, end: date, db: Session = Depends(get_db)):
    if end < start or (end-start).days > 34:
        raise HTTPException(422, 'Choose a valid billing period of at most 35 days')
    from ..services.owner_milk_sales import term_milk_margin
    return term_milk_margin(db, context.dairy.id, start, end)


class TrialFarmerRule(BaseModel):
    farmer_id: int = Field(gt=0)
    bakshis_mode: Literal['KEEP','NONE','IMMEDIATE','DEFERRED'] = 'KEEP'
    anamat_per_litre: Decimal | None = Field(default=None,ge=0,le=100,max_digits=10,decimal_places=3)
    difference_per_litre: Decimal | None = Field(default=None,ge=-100,le=100,max_digits=10,decimal_places=4)


class TrialBillRequest(DateRange):
    bonus_per_litre: Decimal = Field(ge=0,le=100,max_digits=10,decimal_places=4)
    chart_basis: Literal['BASE','GROSS'] = 'BASE'
    rows: list[TrialFarmerRule] = Field(default_factory=list,max_length=2500)
    expected_digest: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def unique_rows(self):
        if len({r.farmer_id for r in self.rows}) != len(self.rows):
            raise ValueError('Duplicate farmer trial settings')
        return self


def _trial_range(db,did,start,end):
    from ..services.platform_remittance import india_today
    current=india_today()
    if start!=term_for(current,db,did)[0] or end>current or end<start or end>term_for(current,db,did)[1]:
        raise HTTPException(422,'Trial must start on the current billing term and end no later than today')
    if db.query(BillingPeriod.id).filter_by(dairy_id=did,status='FINALIZED').filter(
            BillingPeriod.end_date>=start).first():
        raise HTTPException(409,'Trial cannot overlap or precede a finalized term')


@router.get('/billing/trial/options')
def trial_bill_options(context:OwnerDep,db:Session=Depends(get_db)):
    from ..models import DairyBakshisRule,FarmerBakshisRule,FarmerMilkDifference
    from ..services.platform_remittance import india_today
    did=context.dairy.id
    end=india_today();start=term_for(end,db,did)[0]
    _trial_range(db,did,start,end)
    farmers=db.query(Customer).filter_by(dairy_id=did,active=True).order_by(Customer.code,Customer.id).limit(2501).all()
    if len(farmers)>2500:raise HTTPException(413,'Trial supports up to 2500 farmers')
    profiles={p.farmer_id:p for p in db.query(FarmerMasterProfile).filter_by(dairy_id=did).all()}
    modes={r.farmer_id:r.mode for r in db.query(FarmerBakshisRule).filter_by(dairy_id=did).order_by(FarmerBakshisRule.effective_from).all()}
    differences={r.customer_id:str(r.per_litre) for r in db.query(FarmerMilkDifference).filter_by(dairy_id=did).order_by(FarmerMilkDifference.effective_from).all()}
    policy=db.query(DairyBakshisRule).filter_by(dairy_id=did).order_by(DairyBakshisRule.effective_from.desc()).first()
    svc=SettlementService(db,did)
    return {'start':str(start),'end':str(end),
            'bonus_per_litre':str(policy.per_litre) if policy else '1.50',
            'chart_basis':policy.chart_basis if policy else 'BASE',
            'farmers':[{'id':f.id,'code':f.code,'name':f.name,'center':svc._center_name(f.center_id),
                'category':profiles[f.id].milk_category if f.id in profiles else None,
                'saved_anamat':str(profiles[f.id].bachat_per_litre) if f.id in profiles else '0',
                'saved_bakshis':modes.get(f.id,'KEEP'),'saved_difference':differences.get(f.id,'0')}
                for f in farmers]}


@router.post('/billing/trial')
def trial_bill(body:TrialBillRequest,context:OwnerDep,db:Session=Depends(get_db),
               format:Literal['json','pdf','xlsx']='json'):
    """Compute from the regular settlement engine, with only in-memory overrides."""
    import hashlib, json
    from ..services.trial_settlement import TrialSettlementService
    from ..services.bill_presentation import bill_breakdown
    from ..services.pdf_statements import build_farmer_bills_pdf
    from ..services.settlement_export import build_settlement_xlsx
    did=context.dairy.id
    _trial_range(db,did,body.start,body.end)
    # Serialize against finalization and farmer financial-rule changes.
    from ..models import Dairy
    db.query(Dairy.id).filter_by(id=did).with_for_update().one()
    _trial_range(db,did,body.start,body.end)
    requested={r.farmer_id for r in body.rows}
    if requested:
        valid={x[0] for x in db.query(Customer.id).filter(Customer.dairy_id==did,Customer.active.is_(True),
                      Customer.id.in_(requested)).all()}
        if valid!=requested:raise HTTPException(404,'Trial farmer not found in this dairy')
    if db.query(func.count(Customer.id)).filter_by(dairy_id=did).scalar()>2500:
        raise HTTPException(413,'Trial supports up to 2500 farmers')
    preview=TrialSettlementService(db,did,body).term_preview(body.start,body.end,isolate_issues=True)
    pending=db.query(func.count(ScanRow.id)).join(ScanBatch).filter(
        ScanRow.dairy_id==did,ScanBatch.dairy_id==did,ScanBatch.kind.in_(['milk','MILK_REGISTER']),
        ScanRow.approved.is_(False),ScanRow.approval_status!='deleted',
        ScanRow.collection_date.between(body.start,body.end)).scalar() or 0
    bills=[b for b in preview['bills'] if b['has_activity']]
    issues=preview['settlement_issues']
    for item in bills:
        detail=bill_breakdown(item)
        if detail['legacy_unknown_deduction'] or any(dec(detail.get(k)) for k in
             ('credit_detail_difference','deduction_detail_difference','net_difference','outstanding_detail_difference','recovery_detail_difference')):
            issues.append({'kind':'BILL_RECONCILIATION','customer_id':item['customer_id'],'code':item['code'],
                           'name':item['name'],'message':'Bill details do not reconcile'})
    totals={k:str(sum((dec(b.get(k,0)) for b in bills),ZERO)) for k in
            ('litres','milk_amount','trial_original_milk_amount','trial_milk_price_change','anamat_amount',
             'difference_amount','total_earnings','total_deductions','payable')}
    # Protect preview/export parity; no server-side trial data or token is stored.
    digest=hashlib.sha256(json.dumps([body.start.isoformat(),body.end.isoformat(),bills,pending,
                preview['unreconciled_v3_count'],issues],sort_keys=True,default=str).encode()).hexdigest()
    blocked=bool(pending or preview['unreconciled_v3_count'] or issues or not bills)
    if format=='json':
        return {'status':'TRIAL','start':str(body.start),'end':str(body.end),'digest':digest,
                'can_export':not blocked,'pending_count':pending+preview['unreconciled_v3_count'],
                'issues':issues,'totals':totals,'bills':[_snapshot_with_payable_words(b) for b in bills]}
    if blocked:raise HTTPException(409,'Review pending milk and settlement issues before exporting trial bills')
    if body.expected_digest!=digest:raise HTTPException(409,'Milk or financial data changed. Generate the trial preview again.')
    dairy_name=context.dairy.name
    db.rollback() # release locks before rendering, no writes
    if format=='pdf':
        payload=build_farmer_bills_pdf(dairy_name,[{'start':str(body.start),'end':str(body.end),'snapshot':b} for b in bills])
        media='application/pdf'
    else:
        payload=build_settlement_xlsx(bills,str(body.start),str(body.end),trial=True)
        media='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    return Response(payload,media_type=media,headers={
        'Content-Disposition':f'attachment; filename="DairyAI_TRIAL_{body.start}_{body.end}.{format}"',
        'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


@router.get('/billing/history')
def billing_history(context:OwnerManagerDep,db:Session=Depends(get_db)):
    periods=db.query(BillingPeriod,func.count(CustomerBill.id)).outerjoin(CustomerBill,
        (CustomerBill.period_id==BillingPeriod.id)&(CustomerBill.dairy_id==context.dairy.id)).filter(
        BillingPeriod.dairy_id==context.dairy.id).group_by(BillingPeriod.id).order_by(BillingPeriod.start_date.desc()).all()
    return [{'id':p.id,'start':str(p.start_date),'end':str(p.end_date),'status':p.status,
      'count':count} for p,count in periods]

class OpenBakshisIn(BaseModel):
    settings_date: date
    expected_digest: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')

@router.post('/billing/apply-saved-bakshis')
def apply_open_bakshis(body:OpenBakshisIn,context:OwnerDep,db:Session=Depends(get_db)):
    from ..services.open_term_bakshis import apply_saved_bakshis
    return apply_saved_bakshis(db,context,body.settings_date,body.expected_digest)

class FinalizeBillingIn(DateRange):
    early_close: bool = False

@router.post('/billing/finalize')
def finalize_billing(body:FinalizeBillingIn,context:OwnerDep,db:Session=Depends(get_db)):
    from ..models import Dairy
    db.query(Dairy).filter_by(id=context.dairy.id).with_for_update().first()
    existing=db.query(BillingPeriod).filter_by(dairy_id=context.dairy.id,start_date=body.start,end_date=body.end).first()
    from ..services.platform_remittance import india_today
    if existing and existing.status=='FINALIZED':
        return {'period_id':existing.id,'already_finalized':True}
    from ..services.advance_register import check_close
    check_close(db, context.dairy.id, body.end)
    from ..services.billing_segments import validate_close, defer_scheduled_credits
    early=validate_close(db,context.dairy.id,body.start,body.end,india_today(),getattr(body,'early_close',False))
    overlapping=db.query(BillingPeriod).filter(
        BillingPeriod.dairy_id==context.dairy.id,BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=body.end,BillingPeriod.end_date>=body.start).first()
    if overlapping:raise HTTPException(409,'Overlapping finalized settlement period exists')
    if db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id==context.dairy.id,BillingPeriod.status=='FINALIZED',
        BillingPeriod.end_date > body.end).first():
        raise HTTPException(409,'Finalize settlement terms in chronological order; later bills already exist')
    # All pending milk rows dated inside this period must be reviewed first.
    pending=db.query(ScanRow).join(ScanBatch).filter(
        ScanRow.dairy_id==context.dairy.id,ScanBatch.dairy_id==context.dairy.id,
        ScanBatch.kind.in_(['milk','MILK_REGISTER']),
        ScanRow.approved.is_(False),ScanRow.approval_status!='deleted',
        ScanRow.collection_date.between(body.start,body.end)).count()
    if pending:raise HTTPException(409,f'{pending} milk entries still need approval')
    pending_sales = db.query(MilkDispatch.id).filter(
        MilkDispatch.dairy_id == context.dairy.id, MilkDispatch.voided_at.is_(None),
        MilkDispatch.dispatch_date.between(body.start, body.end),
        MilkDispatch.approval_status.in_(['PENDING', 'RETURNED'])).count()
    if pending_sales:
        raise HTTPException(409, f'{pending_sales} milk sales still need approval')
    # Include only owner-approved, priced AND sent V3 milk in the frozen snapshot.
    # Never allow an unapproved amount or a V2/V3 duplicate into real payments.
    service=SettlementService(db,context.dairy.id)
    reconciliation=service.reconciliation(body.start,body.end)
    if reconciliation.blocked_count:
        raise HTTPException(409, {'message': 'Review and send the remaining V3 milk records before finalizing',
            **reconciliation.details()})
    preview=service.term_preview(body.start,body.end)
    from ..services.bill_presentation import bill_breakdown
    for item in preview['bills']:
        detail = bill_breakdown(item)
        if detail['legacy_unknown_deduction'] or any(dec(detail.get(k)) for k in
                ('credit_detail_difference','deduction_detail_difference','net_difference','outstanding_detail_difference','recovery_detail_difference')):
            raise HTTPException(409, 'Bill details do not reconcile; review settlement before finalizing')
    from ..models import PlatformFeeAllocation,PlatformSubscriptionInvoice,PlatformConfiguration
    from ..services.finance_v39 import beneficiary_ready
    if (dec(preview['totals']['platform_fee_collected'])>0 or dec(preview.get('owner_subscription_due',0))>0) and not beneficiary_ready(db):
        raise HTTPException(409,'Platform beneficiary bank account must be configured before finalizing deductions')
    period=existing or BillingPeriod(dairy_id=context.dairy.id,start_date=body.start,end_date=body.end)
    db.add(period);db.flush()
    postings, notes = [], []
    def queue_post(*args):
        postings.append(args)
    advance_ids = sorted({r['advance_id'] for item in preview['bills'] for r in item['repayments']})
    locked_advances = {}
    for offset in range(0, len(advance_ids), 400):
        rows = db.query(Advance).filter(Advance.dairy_id==context.dairy.id,
            Advance.id.in_(advance_ids[offset:offset+400])).order_by(Advance.id).populate_existing().with_for_update().all()
        locked_advances.update({row.id: row for row in rows})
    cash_settled_count=0
    cash_settled_total=ZERO
    bills = []
    for item in preview['bills']:
        bill=CustomerBill(dairy_id=context.dairy.id,customer_id=item['customer_id'],
         period_id=period.id,milk_amount=dec(item['milk_amount']),feed_amount=dec(item['feed_amount']),
         advance_principal=dec(item['advance_principal']),advance_interest=dec(item['advance_interest']),
         anamat_amount=dec(item['anamat_amount']),payable=dec(item['payable']),
         snapshot=item,created_by=context.user.id)
        bills.append(bill)
    db.add_all(bills)
    db.flush()
    from ..models import V3MilkCollection
    for item, bill in zip(preview['bills'], bills):
        # Link each newly settled entry to exactly one actual bill, under the
        # same dairy lock and transaction as the frozen financial postings.
        for model, id_key, farmer_key in ((ScanRow,'scan_row_id','customer_id'),
                                         (V3MilkCollection,'v3_collection_id','farmer_id')):
            ids=[line[id_key] for line in item['milk_lines'] if line.get(id_key) is not None]
            for offset in range(0,len(ids),400):
                chunk=ids[offset:offset+400]
                linked=db.query(model).filter(model.dairy_id==context.dairy.id,
                    getattr(model,farmer_key)==item['customer_id'],model.id.in_(chunk),
                    model.settled_bill_id.is_(None),model.collection_date.between(body.start,body.end)).update(
                    {model.settled_bill_id:bill.id},synchronize_session=False)
                if linked!=len(chunk):
                    raise HTTPException(409,'Milk already settled or changed; refresh the bill')
        # Dairy policy: finalized CASH bills are assumed settled automatically.
        # This audit record does not mean the software physically handed over cash.
        # Do not post another LedgerEntry: deductions and net payable are already
        # reflected in the frozen CustomerBill snapshot.
        if item.get('payout_method')=='CASH':
            cash_payout=dec(item.get('payout',max(ZERO,dec(item['payable']))))
            if cash_payout>ZERO:
                db.add(CashBillPayment(dairy_id=context.dairy.id,period_id=period.id,
                    bill_id=bill.id,customer_id=item['customer_id'],amount=cash_payout,
                    paid_on=date.today(),note='Automatically assumed settled when term was finalized',
                    recorded_by=context.user.id))
                cash_settled_count+=1
                cash_settled_total+=cash_payout
        if dec(item['platform_fee_collected']):
            db.add(PlatformFeeAllocation(dairy_id=context.dairy.id,bill_id=bill.id,
                period_id=period.id,amount=dec(item['platform_fee_collected'])))
            queue_post(item['customer_id'],'platform_management_fee',
                -dec(item['platform_fee_collected']),f'Application fee withheld in bill #{bill.id}',
                f'bill-{bill.id}-platform-fee',body.end)
        if dec(item.get('management_deduction', 0)):
            queue_post(item['customer_id'],'dairy_management_deduction',
                -dec(item['management_deduction']),f'Dairy management expense withheld in bill #{bill.id}',
                f'bill-{bill.id}-management-deduction',body.end)
        if dec(item.get('ghasara_amount',0)):
            queue_post(item['customer_id'],'milk_ghasara_deduction',
                -dec(item['ghasara_amount']),f'Milk shrinkage withheld in bill #{bill.id}',
                f'bill-{bill.id}-ghasara',body.end)
        actual_difference = max(ZERO, dec(item['difference_amount'])) - dec(item['rate_difference_recovered'])
        if actual_difference:
            queue_post(item['customer_id'],'milk_difference_adjustment',
                actual_difference,f'Per-litre adjustment for bill #{bill.id}',
                f'bill-{bill.id}-difference',body.end)
        modern_deferred=dec(item.get('bakshis_deferred_current'))
        if modern_deferred:
            queue_post(item['customer_id'],'bakshis_deferred',-modern_deferred,
                'Diwali bonus held in milk settlement',f'bill-{bill.id}-diwali-held',body.end)
        if dec(item.get('bakshis_withheld'))-modern_deferred:
            queue_post(item['customer_id'],'bakshis_withheld',-(dec(item['bakshis_withheld'])-modern_deferred),
                'Deferred bonus held in milk settlement',f'bill-{bill.id}-bakshis-held',body.end)
        if dec(item.get('bakshis_release')):
            queue_post(item['customer_id'],'bakshis_release',dec(item['bakshis_release']),
                'Deferred bonus released',f'bill-{bill.id}-bakshis-release',body.end)
        legacy_rebate=dec(item['annual_rebate'])-dec(item.get('bakshis_release'))
        if legacy_rebate:
            queue_post(item['customer_id'],'annual_rebate_credit',
                legacy_rebate,f'Annual bonus for bill #{bill.id}',
                f'bill-{bill.id}-annual-rebate',body.end)
        for repayment in item['repayments']:
            adv=locked_advances.get(repayment['advance_id'])
            amount=dec(repayment['installment']); interest=dec(repayment['interest'])
            if adv is None or adv.customer_id != item['customer_id'] or cash(adv.outstanding)!=cash(repayment['opening_principal']) or cash(adv.outstanding)<amount:
                raise HTTPException(409,'Advance changed; refresh bills')
            if not amount and not interest:
                continue
            adv.outstanding=cash(adv.outstanding)-amount
            db.add(AdvanceRepayment(dairy_id=context.dairy.id,advance_id=adv.id,bill_id=bill.id,
                amount=amount,interest=interest))
            if amount:
                queue_post(item['customer_id'],'advance_repayment',amount,
                    f'Advance #{adv.id} principal recovered',f'bill-{bill.id}-advance-{adv.id}-principal',body.end)
                queue_post(item['customer_id'],'advance_installment_withheld',-amount,
                    f'Installment withheld in bill #{bill.id}',f'bill-{bill.id}-withheld-{adv.id}',body.end)
        if dec(item['advance_interest']):
            queue_post(item['customer_id'],'advance_interest',-dec(item['advance_interest']),
                'Advance interest for settlement',f'bill-{bill.id}-interest',body.end)
        if dec(item['anamat_amount']):
            db.add(AnamatEntry(dairy_id=context.dairy.id,customer_id=item['customer_id'],
              entry_date=body.end,amount=dec(item['anamat_amount']),entry_type='withheld',
              reference=f'bill-{bill.id}-anamat',created_by=context.user.id))
            queue_post(item['customer_id'],'anamat_withheld',-dec(item['anamat_amount']),
                'Anamat savings credit',f'bill-{bill.id}-anamat',body.end)
        from ..services.rule_posting import post_rule_results
        post_rule_results(db,context.dairy.id,bill,item,body.end,queue_post)
        from ..services.settlement_credits import post_credits
        post_credits(db,context.dairy.id,body.start,body.end,item,bill.id,context.user.id)
        if dec(item.get('anamat_distribution',0)):
            queue_post(item['customer_id'],'anamat_distribution',
                dec(item['anamat_distribution']),'Anamat returned in settlement',f'bill-{bill.id}-anamat-distribution',body.end)
        if item.get('has_activity'):
            amount = abs(dec(item.get('payable', 0)))
            direction = 'डेअरीकडून मिळणारी'
            dues = dec(item.get('outstanding_total'))
            note = V3Notification(
                dairy_id=context.dairy.id, farmer_id=item['customer_id'],
                billing_period_id=period.id, kind='BILL_FINALIZED', title='दूध बिल तयार आहे',
                message=f'{body.start} ते {body.end} या कालावधीचे बिल तयार आहे. '
                        f'{direction} रक्कम रु. {amount:,.2f}. येणे बाकी रु. {dues:,.2f}. बिल पाहण्यासाठी ही सूचना उघडा.')
            db.add(note)
            notes.append(note)
    LedgerService(db,context.dairy.id).post_many(postings)
    db.flush()
    db.add_all([V3OutboxEvent(dairy_id=context.dairy.id, notification_id=note.id,
                             event_type="BILL_FINALIZED") for note in notes])
    from ..services.finance_v39 import TermAdjustments
    from ..services.platform_remittance import accrue
    pricing=TermAdjustments(db,context.dairy.id,body.start,body.end).pricing
    if pricing and pricing.collection_cycle != 'LEGACY':
        accrue(db,period,dec(preview['totals']['platform_fee_collected']),dec(preview.get('owner_subscription_due',0)),pricing.collection_cycle)
    elif dec(preview.get('owner_subscription_due',0))>0:
        db.add(PlatformSubscriptionInvoice(dairy_id=context.dairy.id,period_id=period.id,
            amount=dec(preview['owner_subscription_due']),status='DUE'))
    if early:defer_scheduled_credits(db,context.dairy.id,body.start,body.end)
    period.status='FINALIZED';period.finalized_at=datetime.now(timezone.utc)
    record_audit(db,context.dairy.id,context.user.id,'bills_finalized','billing_period',period.id,
      {'start':str(body.start),'end':str(body.end),'count':len(preview['bills']),
       'early_close':early,'cash_assumed_settled_count':cash_settled_count,
       'cash_assumed_settled_total':str(cash_settled_total)})
    try:db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Bills already finalized or period conflict') from exc
    return {'period_id':period.id,'bill_count':len(preview['bills']),'already_finalized':False}

@router.get('/billing/{period_id}/bills')
def finalized_bills(period_id:int,context:OwnerManagerDep,db:Session=Depends(get_db)):
    period=db.query(BillingPeriod).filter_by(id=period_id,dairy_id=context.dairy.id,status='FINALIZED').first()
    if period is None:raise HTTPException(404,'Billing period not found')
    bills=db.query(CustomerBill).filter_by(period_id=period.id,dairy_id=context.dairy.id).all()
    return {'period_id':period.id,'start':str(period.start_date),'end':str(period.end_date),
            'bills':[{'id':b.id,**_snapshot_with_payable_words(b.snapshot)} for b in bills]}


@router.get('/billing/{period_id}/bill/{customer_id}')
def finalized_bill_snapshot(period_id: int, customer_id: int, context: OwnerManagerDep,
                            db: Session = Depends(get_db)):
    bill = db.query(CustomerBill).join(BillingPeriod, and_(
        BillingPeriod.id == CustomerBill.period_id, BillingPeriod.dairy_id == CustomerBill.dairy_id
    )).filter(CustomerBill.dairy_id == context.dairy.id, CustomerBill.period_id == period_id,
        CustomerBill.customer_id == customer_id, CustomerBill.status == 'FINALIZED',
        BillingPeriod.status == 'FINALIZED').first()
    if bill is None:
        raise HTTPException(404, 'Finalized bill not found')
    return _snapshot_with_payable_words(bill.snapshot)


@router.get('/billing/{period_id}/bills.pdf')
def download_finalized_bills_pdf(period_id:int,
                                 context:OwnerManagerDep,
                                 customer_id:int|None=Query(default=None,gt=0),
                                 db:Session=Depends(get_db),
                                 layout:Literal["compact","detail"]="compact",
                                 customer_ids:str|None=None):
    """One downloadable PDF containing every active farmer's finalized term bill.

    Optional customer_id is used for an owner-requested individual copy. No bank
    account is required, and draft/unfinalized values are never exported.
    """
    from ..services.pdf_statements import build_farmer_bills_pdf
    period=db.query(BillingPeriod).filter_by(
        id=period_id,dairy_id=context.dairy.id,status='FINALIZED').first()
    if period is None:raise HTTPException(404,'Finalized billing period not found')
    query=db.query(CustomerBill).filter_by(dairy_id=context.dairy.id,period_id=period.id)
    requested=None
    if customer_ids is not None:
        if customer_id is not None:raise HTTPException(422,'Select individual or multiple farmer bills')
        if len(customer_ids)>24000:raise HTTPException(422,'Invalid farmer selection')
        try:requested={int(x) for x in customer_ids.split(',')}
        except ValueError:raise HTTPException(422,'Invalid farmer selection')
        if not requested or min(requested)<=0 or len(requested)>2500:raise HTTPException(422,'Invalid farmer selection')
        query=query.filter(CustomerBill.customer_id.in_(requested))
    if customer_id is not None:
        query=query.filter_by(customer_id=customer_id)
    rows=list(query.limit(2501).yield_per(40))
    if requested is not None and {b.customer_id for b in rows}!=requested:raise HTTPException(404,'Selected bill not found')
    if len(rows)>2500:raise HTTPException(413,'Report exceeds 2500 farmers; select an individual bill')
    if customer_id is not None:
        if not rows:raise HTTPException(404,'Farmer has no finalized bill in this term')
    snapshots=[{'start':str(period.start_date),'end':str(period.end_date),'snapshot':b.snapshot}
               for b in sorted(rows,key=lambda b:str((b.snapshot or {}).get('code','')))
               if (b.snapshot or {}).get('has_activity',False)]
    if not snapshots:raise HTTPException(409,'No finalized farmer bills with activity in this term')
    dairy_name=context.dairy.name
    period_start,period_end=period.start_date,period.end_date
    db.rollback()  # Release read transaction before CPU-heavy rendering.
    try:
        payload=build_farmer_bills_pdf(dairy_name,snapshots,compact=layout!="detail" or customer_id is None)
    except (ValueError, ArithmeticError) as exc:
        import logging
        logging.getLogger(__name__).exception('Failed to generate finalized bill PDF for term %s',period_id)
        raise HTTPException(422,'Invalid finalized bill data; review backend logs') from exc
    suffix=f'_{customer_id}' if customer_id is not None else '_All_Farmers'
    return Response(payload,media_type='application/pdf',headers={
        'Content-Disposition':f'attachment; filename="DairyAI_Bills_{period_start}_{period_end}{suffix}.pdf"',
        'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})

@router.get('/billing/draft/settlement.xlsx')
def draft_settlement_excel(context:OwnerManagerDep,start:date,end:date,db:Session=Depends(get_db)):
    from ..services.settlement_export import build_settlement_xlsx
    data=bill_preview(context,start,end,db)
    if data.get('status')=='FINALIZED' or data.get('totals_partial') or data.get('settlement_issues'):
        raise HTTPException(409,'Draft register is not available; review the term')
    bills=data['bills']
    if len(bills)>2500:raise HTTPException(413,'Report exceeds 2500 farmers')
    db.rollback()
    return Response(build_settlement_xlsx(bills,str(start),str(end),trial=True),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition':f'attachment; filename="DairyAI_DRAFT_{start}_{end}.xlsx"','Cache-Control':'no-store'})

@router.get('/billing/{period_id}/settlement.xlsx')
def download_settlement_excel(period_id:int, context:OwnerManagerDep, db:Session=Depends(get_db)):
    """Export audited finalized snapshots, NOT a bank payment instruction."""
    from ..services.settlement_export import build_settlement_xlsx
    period=db.query(BillingPeriod).filter_by(id=period_id,dairy_id=context.dairy.id,status='FINALIZED').first()
    if period is None:raise HTTPException(404,'Finalized billing period not found')
    bills=db.query(CustomerBill).filter_by(dairy_id=context.dairy.id,period_id=period.id).limit(2501).all()
    if len(bills)>2500:raise HTTPException(413,'Report exceeds 2500 farmers')
    if not bills:raise HTTPException(409,'No finalized farmer bills in this period')
    snapshots=sorted((b.snapshot or {} for b in bills),key=lambda b:str(b.get('code','')))
    period_start,period_end=period.start_date,period.end_date
    db.rollback()
    try:
        payload=build_settlement_xlsx(snapshots,str(period_start),str(period_end))
    except (ValueError, ArithmeticError) as exc:
        import logging
        logging.getLogger(__name__).exception('Finalized settlement XLSX failed for period %s', period_id)
        raise HTTPException(422, 'Finalized bill contains invalid numeric data; review the server log for the affected period') from exc
    return Response(content=payload,
      media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      headers={'Content-Disposition':f'attachment; filename="DairyAI_Settlements_{period_start}_{period_end}.xlsx"',
               'Cache-Control':'no-store','Pragma':'no-cache','X-Content-Type-Options':'nosniff'})

class MilkSaleIn(BaseModel):
    quality_policy: Literal[515] | None = Field(None, exclude=True)
    dispatch_date: date
    shift: Literal['morning', 'evening']
    milk_type: Literal['cow', 'buffalo']
    buyer: str = Field(min_length=1, max_length=160)
    litres: Decimal = Field(gt=0, max_digits=14, decimal_places=1)
    fat: Decimal = Field(gt=0, le=15, max_digits=8, decimal_places=1)
    snf: Decimal = Field(gt=0, le=20, max_digits=8, decimal_places=1)

    @model_validator(mode='after')
    def valid_buyer(self):
        self.buyer = self.buyer.strip()
        if not self.buyer:
            raise ValueError('Enter a buyer')
        return self


class MilkSaleCreate(MilkSaleIn):
    request_id: str = Field(min_length=16, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')
    expected_chart_id: int = Field(gt=0)


class MilkSaleUpdate(MilkSaleIn):
    expected_version: int = Field(ge=1)
    expected_chart_id: int = Field(gt=0)


class MilkSaleReview(BaseModel):
    quality_policy: Literal[515] | None = Field(None, exclude=True)
    expected_version: int = Field(ge=1)
    decision: Literal['APPROVED', 'RETURNED']
    note: str = Field(default='', max_length=255)


def _sale_scope(db, context):
    query = db.query(MilkDispatch).filter_by(dairy_id=context.dairy.id)
    if context.membership.role == 'COLLECTOR':
        from .centers import assigned_center
        center = assigned_center(db, context)
        query = query.filter_by(center_id=center, submitted_by=context.user.id)
    return query


def _sale_edit_permission(context, item):
    if context.membership.role == 'COLLECTOR' and item.approval_status not in ('PENDING', 'RETURNED'):
        raise HTTPException(409, 'Approved milk sale can only be changed by dairy management')


def _sale_payload(item):
    return {'id': item.id, 'dispatch_date': item.dispatch_date.isoformat(),
            'shift': item.shift, 'milk_type': item.milk_type, 'buyer': item.buyer,
            'litres': str(item.litres), 'amount': str(item.amount),
            'fat': str(item.fat) if item.fat is not None else None,
            'snf': str(item.snf) if item.snf is not None else None,
            'rate_per_litre': str(item.rate_per_litre) if item.rate_per_litre is not None else None,
            'chart_id': item.rate_chart_id, 'version': item.version,
            'approval_status': item.approval_status, 'submitted_by': item.submitted_by,
            'center_id': item.center_id, 'approved_by': item.approved_by,
            'approved_at': item.approved_at.isoformat() if item.approved_at else None,
            'review_note': item.review_note}


def _sale_values(body):
    return body.model_dump(include=set(MilkSaleIn.model_fields))


def _sale_fingerprint(body):
    # Normalize Decimal representations so retries with 3.5 vs 3.50 match.
    values = _sale_values(body)
    return payload_fingerprint({k: str(v.normalize()) if isinstance(v, Decimal)
                               else str(v) for k, v in values.items()})


def _assert_today_sale(item, proposed_date=None, *, db=None, context=None):
    from ..services.platform_remittance import india_today
    day=india_today()
    if db is not None and context is not None and item.approval_status not in ('PENDING','RETURNED'):
        # Keep previously approved sales locked in finalized terms. Legacy pending
        # sales may still be reviewed without rewriting a frozen farmer bill.
        if db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id == context.dairy.id,
            BillingPeriod.status == 'FINALIZED', BillingPeriod.start_date <= item.dispatch_date,
            BillingPeriod.end_date >= item.dispatch_date).first():
            raise HTTPException(409, 'This billing term is finalized')
        if context.membership.role == 'OWNER':
            if proposed_date is not None and proposed_date != item.dispatch_date:
                raise HTTPException(409, 'Corrections must retain the original sale date')
            return
    if item.approval_status in ('PENDING','RETURNED'):
        if proposed_date is not None and proposed_date != item.dispatch_date:
            raise HTTPException(409, 'Review corrections must retain the original sale date')
        return
    if item.dispatch_date != day or (proposed_date is not None and proposed_date != day):
        raise HTTPException(409, 'Only today’s approved milk sales can be edited or cancelled')


def _sale_price(db, context, body, existing=None):
    if existing is not None:
        _assert_today_sale(existing, body.dispatch_date, db=db, context=context)
    from ..models import MilkRateChart
    from ..services.rate_charts import RateChartService, RateChartError
    service = RateChartService(db, context.dairy.id, context.user.id)
    try:
        if existing and existing.rate_chart_id and existing.dispatch_date == body.dispatch_date and existing.milk_type == body.milk_type:
            # An ordinary correction uses the originally recorded price chart.
            chart = db.query(MilkRateChart).filter_by(id=existing.rate_chart_id,
                dairy_id=context.dairy.id, purpose='SALE').first()
            if chart is None:
                raise RateChartError('Original sale chart is missing')
        else:
            chart = service.get_active_chart(body.milk_type, body.dispatch_date, 'SALE')
        if body.quality_policy == 515:
            from ..services.entry_quality import validate_entry_quality
            validate_entry_quality(chart, body.fat, body.snf)
        rate, amount = service.calculate(chart, body.litres, body.fat, body.snf)
        if amount > Decimal('9999999999.99'):
            raise RateChartError('Sale amount exceeds the supported limit')
        return chart.id, rate, amount
    except RateChartError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get('/owner-summary')
def owner_summary(day: date, context: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..services.owner_milk_sales import daily_owner_summary
    from ..models import DairyRuleAccess, MilkRateChart
    did=context.dairy.id
    access=db.get(DairyRuleAccess,did)
    settings=(access.onboarding or {}) if access else {}
    return {**daily_owner_summary(db,did,day),
            'rule_change_pending':bool(settings.get('rule_proposal')) and context.membership.role=='OWNER',
            'setup_pending':bool(settings and not settings.get('ready')),
            'purchase_chart_missing':bool(settings.get('billing_cycle') and not db.query(MilkRateChart.id).filter(
                MilkRateChart.dairy_id==did,MilkRateChart.purpose=='PURCHASE',MilkRateChart.status=='ACTIVE',
                MilkRateChart.effective_from<=day,
                or_(MilkRateChart.effective_to.is_(None),MilkRateChart.effective_to>=day)).first())}


@router.get('/milk-sales')
def milk_sales(day: date, context: OwnerManagerDep, db: Session = Depends(get_db),
               start: date | None = None, end: date | None = None):
    first,last=start or day,end or day
    if first>last or (last-first).days>34:raise HTTPException(422,'Choose a range of at most 35 days')
    rows = _sale_scope(db, context).filter(
        MilkDispatch.voided_at.is_(None),MilkDispatch.dispatch_date.between(first,last)).order_by(
        MilkDispatch.dispatch_date,MilkDispatch.shift, MilkDispatch.id).all()
    locked = db.query(BillingPeriod.start_date, BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id == context.dairy.id, BillingPeriod.status == 'FINALIZED',
        BillingPeriod.start_date <= last, BillingPeriod.end_date >= first).all()
    return {'rows': [{**payload, 'term_locked': item.approval_status not in ('PENDING','RETURNED') and any(a <= item.dispatch_date <= b for a,b in locked)}
                     for item,payload in zip(rows,_v514_sale_payloads(db,context,rows))]}


def _v514_sale_payloads(db, context, rows):
    if not rows:
        return []
    from collections import defaultdict
    days = {r.dispatch_date - timedelta(days=offset) for r in rows for offset in (1,2,3)}
    history = _sale_scope(db, context).filter(MilkDispatch.voided_at.is_(None),
        MilkDispatch.dispatch_date.in_(days)).all()
    prior = defaultdict(list)
    for r in history:
        prior[(r.buyer.strip().casefold(), r.milk_type, r.shift)].append(r)
    out = []
    for r in rows:
        entries = [x.litres for x in prior[(r.buyer.strip().casefold(), r.milk_type, r.shift)]
                   if r.dispatch_date - timedelta(days=3) <= x.dispatch_date < r.dispatch_date
                   and x.litres > 0]
        out.append({**_sale_payload(r), "volume_baseline": str(sum(entries)/len(entries)) if entries else None})
    return out


@router.get('/milk-sales/pending')
def milk_sales_pending(context: OwnerManagerDep, db: Session = Depends(get_db),
                       cursor: int | None = None):
    query = _sale_scope(db, context).filter(MilkDispatch.voided_at.is_(None),
        MilkDispatch.approval_status.in_(['PENDING','RETURNED']))
    total = query.count()
    if cursor is not None:
        query = query.filter(MilkDispatch.id < cursor)
    rows = query.order_by(MilkDispatch.id.desc()).limit(101).all()
    return {'rows': _v514_sale_payloads(db, context, rows[:100]),
            'total_pending': total, 'next_cursor': rows[99].id if len(rows) > 100 else None}


class MilkBuyerIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)


@router.get('/milk-sales/buyers')
def milk_sale_buyers(context: OwnerManagerDep, db: Session = Depends(get_db)):
    """Registered dairy buyers and prior dispatch names (collector history scoped)."""
    return {'buyers': list_buyers(db, context.dairy.id, _sale_scope(db, context))}


@router.post('/milk-sales/buyers', status_code=201)
def register_milk_sale_buyer(body: MilkBuyerIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    if context.membership.role == 'COLLECTOR':
        from .centers import assigned_center
        assigned_center(db, context)
    name = body.name.strip()
    if not name:
        raise HTTPException(422, 'Enter a buyer')
    return {'name': save_buyer(db, context.dairy.id, name, _sale_scope(db, context))}


@router.post('/milk-sales/preview')
def milk_sale_preview(body: MilkSaleIn, context: OwnerManagerDep,
                      sale_id: int | None = Query(None, gt=0), db: Session = Depends(get_db)):
    existing = None
    if sale_id is not None:
        existing = _sale_scope(db, context).filter_by(id=sale_id,voided_at=None).first()
        if existing is None:
            raise HTTPException(404, 'Milk sale not found')
        _sale_edit_permission(context, existing)
    chart, rate, amount = _sale_price(db, context, body, existing)
    return {'chart_id': chart, 'rate_per_litre': str(rate), 'amount': str(amount)}


@router.post('/milk-sales', status_code=201)
def create_milk_sale(body: MilkSaleCreate, context: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..models import Dairy
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    center_id = None
    if context.membership.role == 'COLLECTOR':
        from .centers import assigned_center
        center_id = assigned_center(db, context)
    existing = db.query(MilkDispatch).filter_by(dairy_id=context.dairy.id, request_id=body.request_id).first()
    if existing and context.membership.role == 'COLLECTOR' and (existing.submitted_by != context.user.id or existing.center_id != center_id):
        raise HTTPException(409, 'Request already used')
    fingerprint = _sale_fingerprint(body)
    if existing:
        if existing.voided_at is not None:raise HTTPException(409,'This milk sale was cancelled')
        if existing.request_fingerprint != fingerprint:
            raise HTTPException(409, 'Request already used for another milk sale')
        return _sale_payload(existing)
    chart, rate, amount = _sale_price(db, context, body)
    if chart != body.expected_chart_id:
        raise HTTPException(409, 'Selling rate changed; review the updated price')
    item = MilkDispatch(dairy_id=context.dairy.id, **_sale_values(body), rate_chart_id=chart,
                        rate_per_litre=rate, amount=amount, request_id=body.request_id,
                        request_fingerprint=fingerprint, approval_status='PENDING',
                        submitted_by=context.user.id, center_id=center_id)
    db.add(item)
    db.flush()
    record_audit(db, context.dairy.id, context.user.id, 'milk_sale_created',
                 'milk_dispatch', item.id, _sale_payload(item))
    db.commit()
    return _sale_payload(item)


@router.put('/milk-sales/{sale_id}')
def update_milk_sale(sale_id: int, body: MilkSaleUpdate, context: OwnerManagerDep,
                     db: Session = Depends(get_db)):
    from ..models import Dairy
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    item = _sale_scope(db, context).filter_by(id=sale_id,voided_at=None).with_for_update().first()
    if item is None:
        raise HTTPException(404, 'Milk sale not found')
    _sale_edit_permission(context, item)
    if item.version != body.expected_version:
        raise HTTPException(409, 'Milk sale changed; reopen the entry')
    chart, rate, amount = _sale_price(db, context, body, item)
    if chart != body.expected_chart_id:
        raise HTTPException(409, 'Selling rate changed; review the updated price')
    before = _sale_payload(item)
    for key, value in _sale_values(body).items():
        setattr(item, key, value)
    item.rate_chart_id, item.rate_per_litre, item.amount = chart, rate, amount
    item.approval_status, item.approved_by, item.approved_at, item.review_note = 'PENDING', None, None, None
    item.version += 1
    record_audit(db, context.dairy.id, context.user.id, 'milk_sale_corrected',
                 'milk_dispatch', item.id, {'before': before, 'after': _sale_payload(item)})
    db.commit()
    return _sale_payload(item)


@router.delete('/milk-sales/{sale_id}')
def cancel_milk_sale(sale_id:int, context:OwnerManagerDep, expected_version:int=Query(...,ge=1),
                     db:Session=Depends(get_db)):
    from ..models import Dairy
    from datetime import datetime,timezone
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    item=_sale_scope(db, context).filter_by(id=sale_id).with_for_update().first()
    if not item:raise HTTPException(404,'Milk sale not found')
    if item.voided_at is not None:return {'deleted':True}
    _sale_edit_permission(context, item)
    _assert_today_sale(item, db=db, context=context)
    if item.version!=expected_version:raise HTTPException(409,'Milk sale changed; refresh')
    record_audit(db,context.dairy.id,context.user.id,'milk_sale_cancelled','milk_dispatch',item.id,_sale_payload(item))
    item.voided_at=datetime.now(timezone.utc);item.version+=1;db.commit()
    return {'deleted':True}


@router.post('/milk-sales/{sale_id}/review')
def review_milk_sale(sale_id: int, body: MilkSaleReview, context: OwnerDep, db: Session = Depends(get_db)):
    # Explicit role check also protects internal/direct callers.
    if context.membership.role != 'OWNER':
        raise HTTPException(403, 'Only the owner can review milk sales')
    from ..models import Dairy
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    item = _sale_scope(db, context).filter_by(id=sale_id, voided_at=None).with_for_update().first()
    if item is None:
        raise HTTPException(404, 'Milk sale not found')
    if item.version != body.expected_version or item.approval_status not in ('PENDING','RETURNED'):
        raise HTTPException(409, 'Milk sale changed or already reviewed; refresh')
    if body.decision == 'APPROVED' and body.quality_policy == 515:
        from ..models import MilkRateChart
        from ..services.entry_quality import validate_entry_quality
        from ..services.rate_charts import RateChartError
        chart = db.query(MilkRateChart).filter_by(id=item.rate_chart_id,
            dairy_id=context.dairy.id, purpose='SALE').first() if item.rate_chart_id else None
        try:
            validate_entry_quality(chart, item.fat, item.snf)
        except RateChartError as exc:
            raise HTTPException(422, str(exc)) from exc
    before = _sale_payload(item)
    item.approval_status = body.decision
    item.approved_by = context.user.id if body.decision == 'APPROVED' else None
    item.approved_at = datetime.now(timezone.utc) if body.decision == 'APPROVED' else None
    item.review_note = body.note.strip() or None
    item.version += 1
    record_audit(db, context.dairy.id, context.user.id, 'milk_sale_reviewed',
                 'milk_dispatch', item.id, {'before': before, 'after': _sale_payload(item)})
    db.commit()
    return _sale_payload(item)


@router.post('/dispatch',status_code=201)
def dispatch(body:DispatchIn,context:OwnerManagerDep,db:Session=Depends(get_db)):
    item=MilkDispatch(dairy_id=context.dairy.id,submitted_by=context.user.id,approval_status='PENDING',**body.model_dump());db.add(item);db.commit()
    return {'id':item.id}

@router.post('/expenses',status_code=201)
def expense(body:ExpenseIn,context:OwnerManagerDep,db:Session=Depends(get_db)):
    item=OperatingExpense(dairy_id=context.dairy.id,**body.model_dump());db.add(item);db.commit()
    return {'id':item.id}

@router.get('/reports')
def reports(context:OwnerManagerDep,start:date=Query(...),end:date=Query(...),db:Session=Depends(get_db)):
    DateRange(start=start,end=end)
    return SettlementService(db,context.dairy.id).business_report(start,end)

class ManualMilkIn(BaseModel):
    customer_id:int=Field(gt=0)
    collection_date:date
    session:Literal['morning','evening']
    milk_type:Literal['cow','buffalo']='cow'
    quantity:Decimal=Field(gt=0,max_digits=14,decimal_places=4)
    fat:Decimal=Field(gt=0,le=15,max_digits=8,decimal_places=4)
    snf:Decimal=Field(gt=0,le=20,max_digits=8,decimal_places=4)

@router.post('/milk/manual',status_code=201)
def manual_milk(body:ManualMilkIn,context:OwnerManagerDep,db:Session=Depends(get_db)):
    from ..services.rate_charts import MilkRateCalculationService
    from ..services.sync_receipts import lock_dairy_for_collection
    from ..models import V3MilkCollection
    lock_dairy_for_collection(db,context.dairy.id)
    if db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id==context.dairy.id,
            BillingPeriod.status=='FINALIZED', BillingPeriod.start_date<=body.collection_date,
            BillingPeriod.end_date>=body.collection_date).first():
        raise HTTPException(409,'Milk date belongs to a finalized bill')
    if db.query(V3MilkCollection.id).filter_by(dairy_id=context.dairy.id,farmer_id=body.customer_id,
            collection_date=body.collection_date,shift=body.session,milk_type=body.milk_type).first():
        raise HTTPException(409,'Milk already exists in the review register')
    customer=db.query(Customer).filter_by(dairy_id=context.dairy.id,id=body.customer_id,active=True).first()
    if customer is None:raise HTTPException(404,'Farmer not found')
    duplicate=db.query(ScanRow).join(ScanBatch).filter(
        ScanRow.dairy_id==context.dairy.id,ScanRow.customer_id==customer.id,
        ScanRow.collection_date==body.collection_date,ScanRow.session==body.session,
        ScanRow.milk_type==body.milk_type,ScanRow.approved.is_(True),
        ScanBatch.kind.in_(['milk','MILK_REGISTER'])).first()
    if duplicate:raise HTTPException(409,'An approved entry already exists for this farmer/session; review it before adding another.')
    batch=ScanBatch(dairy_id=context.dairy.id,kind='milk',filename='Manual entry',
        raw_text='',status='pending',image_layout={'manual':True})
    db.add(batch);db.flush()
    row=ScanRow(dairy_id=context.dairy.id,batch_id=batch.id,customer_id=customer.id,
        extracted_code=customer.code,extracted_name=customer.name,
        quantity=float(body.quantity),fat=float(body.fat),snf=float(body.snf),
        collection_date=body.collection_date,session=body.session,milk_type=body.milk_type,
        confidence=1.0,field_confidence={'quantity_litres':1,'fat_percent':1,'snf_percent':1,'customer_code':1},
        approval_status='pending',extracted_fields={},extraction_warnings=[])
    db.add(row);db.flush()
    calculated=MilkRateCalculationService(db,context.dairy.id).calculate_row(row,require_confidence=False)
    if calculated['calculation_status']!='CALCULATED':
        db.rollback();raise HTTPException(422,'; '.join(calculated['warnings']))
    row.amount=cash(calculated['total_amount']);row.approved=True;row.approval_status='approved'
    row.approved_by=context.user.id;row.approved_at=datetime.now(timezone.utc)
    batch.status='approved'
    LedgerService(db,context.dairy.id).post(customer.id,'milk_credit',row.amount,
        f'Milk {body.quantity}L · FAT {body.fat} · SNF {body.snf}',
        f'milk-batch-{batch.id}-row-{row.id}',body.collection_date)
    from ..services.milk_display import farmer_milk_message
    note=V3Notification(dairy_id=context.dairy.id,farmer_id=customer.id,kind='MILK_CONFIRMED',
        title='दूध नोंद',message=farmer_milk_message(db,context.dairy.id,customer.id,
        body.collection_date,body.session,body.milk_type,body.quantity,body.fat,body.snf,
        row.rate_per_litre,row.amount,row.bakshis_withheld,row.bakshis_rate))
    db.add(note);db.flush()
    db.add(V3OutboxEvent(dairy_id=context.dairy.id,notification_id=note.id,event_type=note.kind))
    record_audit(db,context.dairy.id,context.user.id,'manual_milk_approved','scan_row',row.id,
        {'rate':str(row.rate_per_litre),'amount':str(row.amount)})
    db.commit()
    return {'id':row.id,'rate':str(row.rate_per_litre),'amount':str(row.amount)}



class CorrectApprovedMilkIn(ManualMilkIn):
    expected_version:int=Field(ge=1)

@router.put('/milk/{row_id}')
def correct_approved_milk(row_id:int, body:CorrectApprovedMilkIn,
                          context:OwnerManagerDep, db:Session=Depends(get_db)):
    """Audit an unbilled correction; append ledger adjustments, never rewrite ledger history."""
    from ..services.rate_charts import MilkRateCalculationService
    from sqlalchemy.orm.exc import StaleDataError
    from ..services.sync_receipts import lock_dairy_for_collection
    lock_dairy_for_collection(db,context.dairy.id)
    row=db.query(ScanRow).join(ScanBatch).filter(
        ScanRow.id==row_id, ScanRow.dairy_id==context.dairy.id,
        ScanRow.approved.is_(True), ScanBatch.kind.in_(['milk','MILK_REGISTER'])
    ).with_for_update().first()
    if row is None: raise HTTPException(404,'Approved milk entry not found')
    if row.version != body.expected_version:
        raise HTTPException(409,'Entry was updated by another user; refresh before editing')
    for dt in [row.collection_date,body.collection_date]:
        frozen=db.query(BillingPeriod.id).filter(
            BillingPeriod.dairy_id==context.dairy.id,
            BillingPeriod.status=='FINALIZED',
            BillingPeriod.start_date<=dt,BillingPeriod.end_date>=dt).first()
        if frozen:raise HTTPException(409,'Entry belongs to a finalized bill. Use a separate authorized settlement adjustment.')
    customer=db.query(Customer).filter_by(dairy_id=context.dairy.id,id=body.customer_id,active=True).first()
    if not customer:raise HTTPException(404,'Farmer not found')
    duplicate=db.query(ScanRow.id).join(ScanBatch).filter(
        ScanRow.dairy_id==context.dairy.id,ScanRow.id!=row.id,ScanRow.approved.is_(True),
        ScanBatch.kind.in_(['milk','MILK_REGISTER']),
        ScanRow.customer_id==customer.id,ScanRow.collection_date==body.collection_date,
        ScanRow.session==body.session,ScanRow.milk_type==body.milk_type).first()
    if duplicate:raise HTTPException(409,'Another approved milk entry already exists for this farmer/session')
    old={'customer_id':row.customer_id,'collection_date':row.collection_date,
         'session':row.session,'milk_type':row.milk_type,'quantity':row.quantity,
         'fat':row.fat,'snf':row.snf,'amount':str(row.calculated_amount)}
    for key,value in body.model_dump(exclude={'expected_version'}).items():
        setattr(row,key,float(value) if key in {'quantity','fat','snf'} else value)
    if any(old[k]!=getattr(row,k) for k in ('customer_id','collection_date','milk_type')) and row.bakshis_mode is not None:
        # A priced entry is tied to its original farmer/date eligibility. Do not
        # silently transfer one farmer's bonus choice to another.
        db.rollback()
        raise HTTPException(409,'Use the milk register to correct farmer, date or milk type for bonus-priced milk')
    # This field is called customer_id in both the request and SQLAlchemy model.
    calculated=MilkRateCalculationService(db,context.dairy.id).calculate_row(row,require_confidence=False)
    if calculated['calculation_status']!='CALCULATED':
        db.rollback();raise HTTPException(422,'; '.join(calculated['warnings']))
    new_amount=cash(row.calculated_amount); old_amount=cash(old['amount'])
    row.amount=new_amount;row.corrected_by=context.user.id;row.corrected_at=datetime.now(timezone.utc)
    ledger=LedgerService(db,context.dairy.id)
    reference=f'milk-correction-{row.id}-v{body.expected_version}'
    if old['customer_id']==row.customer_id:
        difference=new_amount-old_amount
        if difference:
            ledger.post(row.customer_id,'milk_correction',difference,
              f'Milk entry #{row.id} correction',reference,body.collection_date)
    else:
        ledger.post(old['customer_id'],'milk_correction',-old_amount,
          f'Milk entry #{row.id} moved to another farmer',reference+'-reverse',old['collection_date'])
        ledger.post(row.customer_id,'milk_correction',new_amount,
          f'Milk entry #{row.id} reassigned to farmer',reference+'-new',body.collection_date)
    for key,old_value in old.items():
        new_value=getattr(row,key) if key!='amount' else str(new_amount)
        if str(old_value)!=str(new_value):
            db.add(ScanRowCorrection(dairy_id=context.dairy.id,row_id=row.id,
               user_id=context.user.id,field_name=key,original_value=str(old_value),corrected_value=str(new_value)))
    record_audit(db,context.dairy.id,context.user.id,'approved_milk_corrected','scan_row',row.id,
      {'old':{k:str(v) for k,v in old.items()},'new_amount':str(new_amount),
       'new_customer_id':row.customer_id,'reference':reference})
    try: db.commit()
    except (IntegrityError,StaleDataError) as exc:
        db.rollback();raise HTTPException(409,'Concurrent edit or conflict; refresh and retry') from exc
    return {'id':row.id,'rate':str(row.rate_per_litre),
       'amount':str(row.calculated_amount),'version':row.version}


class BakshisPolicyIn(BaseModel):
    per_litre: Decimal = Field(ge=0,le=100,max_digits=10,decimal_places=4)
    chart_basis: Literal['BASE','GROSS'] = 'BASE'
    effective_from: date


@router.get('/bakshis-policy')
def get_bakshis_policy(context:OwnerDep,db:Session=Depends(get_db)):
    from datetime import timedelta
    from ..models import DairyBakshisRule,V3MilkCollection,V3MilkValuation
    from ..services.bakshis import today
    from ..services.billing_segments import open_segment
    did=context.dairy.id
    day=today()
    from ..services.kapat import at, start_for
    managed=at(db,did,start_for(db,did))
    if managed is not None and 'bonus' not in managed.legacy_passthrough:
        return {'managed':True,'per_litre':str(managed.bonus_rate if managed.has('bonus') else 0),
            'chart_basis':managed.chart_basis,'effective_from':str(start_for(db,did)),
            'next_allowed_from':str(start_for(db,did)), 'active_rule':None,'scheduled_rules':[],
            'open_term':{'available':False}}
    rules=db.query(DairyBakshisRule).filter_by(dairy_id=did).order_by(DairyBakshisRule.effective_from.desc()).all()
    row=rules[0] if rules else None
    # Consecutive identical rows are one continuously effective rate. This
    # matters after an open-term correction reconciles in-term saved rules.
    active=None
    for r in (r for r in rules if r.effective_from<=day):
        if active and (r.per_litre!=active.per_litre or r.chart_basis!=active.chart_basis):
            break
        active=r
    scheduled=[r for r in reversed(rules) if r.effective_from>day]
    def rule_json(r):
        return {'per_litre':str(r.per_litre),'chart_basis':r.chart_basis,
                'effective_from':str(r.effective_from)} if r else None
    last_v3=db.query(func.max(V3MilkCollection.collection_date)).join(V3MilkValuation).filter(V3MilkCollection.dairy_id==did).scalar()
    last_v2=db.query(func.max(ScanRow.collection_date)).join(ScanBatch).filter(ScanRow.dairy_id==did,
            ScanBatch.dairy_id==did,ScanBatch.kind.in_(['milk','MILK_REGISTER']),ScanRow.approved.is_(True)).scalar()
    last_final=db.query(func.max(BillingPeriod.end_date)).filter_by(dairy_id=did,status='FINALIZED').scalar()
    next_allowed=max([day]+[x+timedelta(days=1) for x in (last_v3,last_v2,last_final) if x])
    start,end=open_segment(db,did,day)
    return {'managed':True,**(rule_json(row) or {'per_litre':'0','chart_basis':'BASE','effective_from':str(day)}),
            'next_allowed_from':str(next_allowed),'active_rule':rule_json(active),
            'scheduled_rules':[rule_json(r) for r in scheduled],
            'open_term':{'start':str(start),'end':str(end),
                         'available':start<=day<=end and (last_final is None or last_final<start)}}


class OpenTermPolicyIn(BaseModel):
    per_litre: Decimal = Field(gt=0,le=100,max_digits=10,decimal_places=4)
    chart_basis: Literal['BASE','GROSS'] = 'BASE'
    expected_digest: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')


@router.post('/bakshis-policy/apply-open-term')
def apply_open_term_policy(body:OpenTermPolicyIn,context:OwnerDep,db:Session=Depends(get_db)):
    raise HTTPException(403,'Bonus policy is managed by the platform administrator')


@router.put('/bakshis-policy')
def put_bakshis_policy(body:BakshisPolicyIn,context:OwnerDep,db:Session=Depends(get_db)):
    raise HTTPException(403,'Bonus policy is managed by the platform administrator')


class CreditRow(BaseModel):
    farmer_id: int
    value: Decimal = Field(ge=0,max_digits=14,decimal_places=4)
    expected_litres: Decimal | None = Field(default=None,ge=0,max_digits=14,decimal_places=4)

class CreditBatch(DateRange):
    rows: list[CreditRow]
    full_balance: bool = False

@router.get('/settlement-credits/{kind}')
def credit_register(kind:Literal['ANAMAT','REBATE','BAKSHIS'],start:date,end:date,context:OwnerDep,db:Session=Depends(get_db)):
    from ..services.settlement_credits import drafts
    from ..routes.bonus_messages import _assert_payout_unlocked, eligible_totals
    from ..services.billing_segments import is_closing_window
    if not is_closing_window(db,context.dairy.id,start,end):raise HTTPException(422,'Choose the open closing settlement term')
    _assert_payout_unlocked(db,context.dairy.id,start,end)
    did=context.dairy.id
    saved={r.customer_id:str(r.value) for r in drafts(db,did,start,end) if r.kind==kind}
    amounts=SettlementService(db,did).available_anamat(start,end) if kind=='ANAMAT' else {}
    if kind=='BAKSHIS':
        from ..services.bakshis import reserve_balances
        amounts=reserve_balances(db,did,start)
        for fid,lines in SettlementService(db,did).reconciliation(start,end).lines_by_farmer.items():
            amounts[fid]=cash(amounts.get(fid,ZERO)+sum((dec(line.get('bakshis_withheld')) for line in lines if not line.get('modern_deferred')),ZERO))
    if kind=='REBATE':
        amounts=eligible_totals(db,did,date(1900,1,1),end)
    rows=[]
    centers={}
    if kind=='REBATE':
        from ..models import DairyCenter
        centers=dict(db.query(DairyCenter.id,DairyCenter.name).filter_by(dairy_id=did).all())
    for f in db.query(Customer).filter_by(dairy_id=did).order_by(Customer.code).all():
        available=max(ZERO,amounts.get(f.id,ZERO))
        if available>ZERO or f.id in saved:
            row={'id':f.id,'code':f.code,'name':f.name,'available':str(available),'value':saved.get(f.id)}
            if kind=='REBATE':
                row['center_name']=centers.get(f.center_id,'')
                from ..services.settlement_credits import eligible, deferred_liability
                legacy,v3,_,_=eligible(db,did,f.id,end)
                row['deferred_amount']=str(deferred_liability(db,did,legacy,v3))
            rows.append(row)
    return {'rows':rows,'start':str(start),'end':str(end)}

@router.post('/settlement-credits/{kind}')
def save_credit_register(kind:Literal['ANAMAT','REBATE','BAKSHIS'],body:CreditBatch,context:OwnerDep,db:Session=Depends(get_db)):
    from ..models import Dairy,SettlementCreditDraft
    did=context.dairy.id
    db.query(Dairy).filter_by(id=did).with_for_update().first()
    if db.query(SettlementCreditDraft.id).filter_by(dairy_id=did,start_date=body.start,end_date=body.end).filter(
            SettlementCreditDraft.source_start.isnot(None)).first():
        raise HTTPException(409,'Use the new combined Anamat and Bakshis distribution register')
    data=credit_register(kind,body.start,body.end,context,db)
    allowed={r['id']:dec(r['available']) for r in data['rows']}
    if db.query(SettlementCreditDraft).filter(SettlementCreditDraft.dairy_id==did,SettlementCreditDraft.kind==kind,SettlementCreditDraft.start_date!=body.start,SettlementCreditDraft.value>0).first():
        raise HTTPException(409,'Finish or clear the existing distribution in its settlement first')
    if len({r.farmer_id for r in body.rows})!=len(body.rows):raise HTTPException(422,'Duplicate farmer')
    for r in body.rows:
        if kind=='REBATE' and r.value>ZERO:
            if r.expected_litres is not None and r.expected_litres!=allowed.get(r.farmer_id):
                raise HTTPException(409,'Eligible milk changed; reload the annual bonus register')
            if cash(r.value*allowed.get(r.farmer_id,ZERO))<=ZERO:
                raise HTTPException(422,'Select eligible milk and a bonus of at least Rs 0.01')
        if (kind=='BAKSHIS' and r.value>ZERO or (kind=='ANAMAT' and body.full_balance)) and r.farmer_id in allowed and r.value != allowed[r.farmer_id]:
            raise HTTPException(409,('Bonus' if kind=='BAKSHIS' else 'Anamat')+' balance changed; reload the register and select again')
        if r.farmer_id not in allowed or (kind in ('ANAMAT','BAKSHIS') and (r.value>allowed[r.farmer_id] or cash(r.value)!=r.value)) or (kind=='REBATE' and r.value>100):
            raise HTTPException(422,'Invalid distribution or rebate rate')
    db.query(SettlementCreditDraft).filter_by(dairy_id=did,start_date=body.start,end_date=body.end,kind=kind).delete()
    for r in body.rows:
        if kind=='REBATE' and r.value==ZERO:
            continue
        db.add(SettlementCreditDraft(dairy_id=did,customer_id=r.farmer_id,start_date=body.start,end_date=body.end,kind=kind,value=r.value,created_by=context.user.id,
            eligible_litres_snapshot=allowed[r.farmer_id] if kind=='REBATE' else None))
    db.commit()
    return {'saved':True}


class CombinedCreditRow(BaseModel):
    farmer_id: int = Field(gt=0)
    anamat: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    bakshis: Decimal = Field(ge=0, max_digits=14, decimal_places=2)

class CombinedCreditBatch(DateRange):
    source_start: date
    source_end: date
    rows: list[CombinedCreditRow] = Field(max_length=2500)

@router.get('/combined-distribution')
def combined_distribution(start:date,end:date,source_start:date,source_end:date,
                          context:OwnerDep,db:Session=Depends(get_db)):
    from ..services.combined_distribution import read_register
    return read_register(db,context.dairy.id,start,end,source_start,source_end)

@router.post('/combined-distribution')
def save_combined_distribution(body:CombinedCreditBatch,context:OwnerDep,db:Session=Depends(get_db)):
    from ..models import Dairy,SettlementCreditDraft
    from ..services.combined_distribution import read_register,KINDS
    did=context.dairy.id
    db.query(Dairy.id).filter_by(id=did).with_for_update().one()
    data=read_register(db,did,body.start,body.end,body.source_start,body.source_end)
    allowed={r['id']:r for r in data['rows']}
    if len({r.farmer_id for r in body.rows})!=len(body.rows):raise HTTPException(422,'Duplicate farmer')
    if db.query(SettlementCreditDraft.id).filter(SettlementCreditDraft.dairy_id==did,
        SettlementCreditDraft.kind.in_(KINDS),
        SettlementCreditDraft.start_date!=body.start,SettlementCreditDraft.value>0).first():
        raise HTTPException(409,'Finish or clear the previous distribution first')
    for r in body.rows:
        a=allowed.get(r.farmer_id)
        if not a or cash(a['anamat'])!=r.anamat or cash(a['bakshis'])!=r.bakshis:
            raise HTTPException(409,'Eligible balance changed; review again')
        if dec(a['exact_bonus']) and db.query(SettlementCreditDraft.id).filter_by(
            dairy_id=did,customer_id=r.farmer_id,kind='REBATE').filter(SettlementCreditDraft.value>0).first():
            raise HTTPException(409,'Existing rebate must be completed or cleared first')
    db.query(SettlementCreditDraft).filter_by(dairy_id=did,start_date=body.start,end_date=body.end).filter(
        SettlementCreditDraft.kind.in_(KINDS)).delete(synchronize_session=False)
    for r in body.rows:
        a=allowed[r.farmer_id]
        for kind,amount in [('ANAMAT',r.anamat),('BAKSHIS',dec(a['legacy_bonus'])),('BAKSHIS_EX',dec(a['exact_bonus']))]:
            if amount:db.add(SettlementCreditDraft(dairy_id=did,customer_id=r.farmer_id,
                start_date=body.start,end_date=body.end,kind=kind,value=amount,created_by=context.user.id,
                source_start=body.source_start,source_end=body.source_end))
    record_audit(db,did,context.user.id,'combined_distribution_saved','dairy',did,
        {'start':str(body.start),'end':str(body.end),'source_start':str(body.source_start),'source_end':str(body.source_end),
         'rows':[r.model_dump(mode='json') for r in body.rows]})
    db.commit()
    return {'saved':True}

class AnamatReviewIn(DateRange):
    customer_id: int = Field(gt=0)
    expected_value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    value: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


@router.post('/billing/anamat-review')
def review_anamat_distribution(body: AnamatReviewIn, context: OwnerDep, db: Session = Depends(get_db)):
    from ..models import Dairy, SettlementCreditDraft
    from ..routes.bonus_messages import _assert_payout_unlocked
    did=context.dairy.id
    db.query(Dairy.id).filter_by(id=did).with_for_update().one()
    from ..services.billing_segments import is_closing_window
    if not is_closing_window(db,did,body.start,body.end):
        raise HTTPException(422,'Choose a complete settlement term')
    _assert_payout_unlocked(db,did,body.start,body.end)
    row=db.query(SettlementCreditDraft).filter_by(dairy_id=did,customer_id=body.customer_id,
        start_date=body.start,end_date=body.end,kind='ANAMAT').with_for_update().first()
    if row is None or cash(row.value)!=body.expected_value:
        raise HTTPException(409,'Distribution changed; refresh the settlement')
    if body.value>body.expected_value:
        raise HTTPException(422,'Review cannot increase the scheduled distribution')
    if body.value:
        available=SettlementService(db,did).available_anamat(body.start,body.end).get(body.customer_id,ZERO)
        if body.value>available:
            raise HTTPException(409,'Anamat balance changed; refresh the settlement')
    record_audit(db,did,context.user.id,'anamat_distribution_review','settlement_credit_draft',row.id,
                 {'customer_id':body.customer_id,'before':str(row.value),'after':str(body.value),
                  'start':str(body.start),'end':str(body.end)})
    if body.value:
        row.value=body.value
    else:
        db.delete(row)
    db.commit()
    return {'saved':True}
