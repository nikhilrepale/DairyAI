"""Standalone platform administration: NEVER authenticated by a dairy membership token."""
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import re
import secrets
from typing import Annotated, Literal

import jwt
from fastapi import APIRouter,Depends,HTTPException,Response
from fastapi.security import HTTPAuthorizationCredentials,HTTPBearer
from pydantic import BaseModel,Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (Customer,Dairy,DairyMembership,PlatformAdministrator,PlatformConfiguration,
                      PlatformDairyPricing,PlatformFarmerFee,PlatformFeeAllocation,
                      PlatformSubscriptionInvoice,User,BillingPeriod)
from ..security import _jwt_secret,hash_password,verify_password,create_platform_account_token
from ..services.audit import record_audit
from ..services.banking import encrypt_details,validate_details,decrypt_details,masked_details,BankConfigurationError

router=APIRouter(prefix='/api/platform',tags=['platform administration'])
bearer=HTTPBearer(auto_error=False)


class PlatformLogin(BaseModel):
    identifier:str
    password:str


@router.post('/login')
def platform_login(body:PlatformLogin,db:Session=Depends(get_db)):
    user=db.query(User).filter(func.lower(User.email)==body.identifier.strip().lower(),User.active.is_(True)).first()
    if not user or not verify_password(body.password,user.password_hash):
        raise HTTPException(401,'Invalid platform credentials')
    if not db.query(PlatformAdministrator.id).filter_by(user_id=user.id,active=True).first():
        raise HTTPException(403,'Not a platform administrator')
    now=datetime.now(timezone.utc)
    token=jwt.encode({'sub':str(user.id),'type':'platform_admin','iat':now,'exp':now+timedelta(hours=4)},
                     _jwt_secret(),algorithm='HS256')
    return {'access_token':token,'token_type':'bearer','user':{'name':user.name}}


def platform_user(credentials:Annotated[HTTPAuthorizationCredentials|None,Depends(bearer)],
                  db:Annotated[Session,Depends(get_db)]) -> User:
    if not credentials or credentials.scheme.lower()!='bearer':raise HTTPException(401,'Platform login required')
    try:
        payload=jwt.decode(credentials.credentials,_jwt_secret(),algorithms=['HS256'])
        if payload.get('type')!='platform_admin':raise ValueError('Incorrect token type')
        uid=int(payload['sub'])
    except (jwt.PyJWTError,ValueError,KeyError,TypeError):raise HTTPException(401,'Invalid platform token')
    user=db.get(User,uid)
    if not user or not user.active or not db.query(PlatformAdministrator.id).filter_by(user_id=uid,active=True).first():
        raise HTTPException(403,'No platform administrator privilege')
    return user

PlatformDep=Annotated[User,Depends(platform_user)]


class NewDairyIn(BaseModel):
    dairy_name: str = Field(min_length=2,max_length=160)
    dairy_code: str = Field(min_length=3,max_length=40,pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]*$')
    owner_name: str = Field(min_length=2,max_length=120)
    owner_phone: str
    owner_email: str | None = None
    referrer_id: int | None = Field(default=None,gt=0)
    billing_cycle: Literal["TEN_DAY","HALF_MONTH","MONTHLY"] = "TEN_DAY"


class NewOwnerIn(BaseModel):
    owner_name: str = Field(min_length=2,max_length=120)
    owner_phone: str
    owner_email: str | None = None


def _new_owner(db:Session,body:NewOwnerIn):
    """Create an invitation-only owner; no reusable/default password is issued."""
    name=body.owner_name.strip()
    phone=body.owner_phone.strip()
    email=(body.owner_email or '').strip().lower() or None
    if len(name)<2 or not re.fullmatch(r'[6-9]\d{9}',phone):
        raise HTTPException(422,'Enter an owner name and a valid 10-digit Indian mobile number')
    if email and (len(email)>255 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email)):
        raise HTTPException(422,'Enter a valid owner email address or leave it blank')
    if db.query(User.id).filter(User.phone==phone, User.account_kind=="OWNER").first():
        raise HTTPException(409,'This mobile number already belongs to a user. No new owner was created.')
    if email and db.query(User.id).filter(func.lower(User.email)==email).first():
        raise HTTPException(409,'This email already belongs to a user. No new owner was created.')
    # The owner must activate via a short-lived, single-use WhatsApp invitation.
    # The random placeholder credential is never shown, stored in plain text, or reusable.
    owner=User(name=name,phone=phone,email=email,
               password_hash=hash_password(secrets.token_urlsafe(32)),active=True)
    db.add(owner)
    db.flush()
    return owner


@router.post('/dairies',status_code=201)
def create_dairy_with_owner(body:NewDairyIn,admin:PlatformDep,db:Session=Depends(get_db)):
    """Bootstrap a dairy and its initial OWNER from a completely empty database."""
    name=body.dairy_name.strip()
    code=body.dairy_code.strip().upper()
    if len(name)<2:
        raise HTTPException(422,'Enter a dairy name (at least two characters)')
    if db.query(Dairy.id).filter(func.lower(Dairy.dairy_code)==code.lower()).first():
        raise HTTPException(409,'Dairy code already exists. Choose a different code.')
    try:
        if body.referrer_id is not None and not db.query(Dairy.id).filter_by(id=body.referrer_id,active=True).first():
            raise HTTPException(422,'Referring dairy must be active')
        dairy=Dairy(name=name,dairy_code=code,preferred_language='mr',active=True,referred_by_dairy_id=body.referrer_id)
        db.add(dairy)
        db.flush()
        owner=_new_owner(db,NewOwnerIn(owner_name=body.owner_name,owner_phone=body.owner_phone,
                                       owner_email=body.owner_email))
        db.add(DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER',active=True))
        from ..models import DairyRuleAccess
        db.add(DairyRuleAccess(dairy_id=dairy.id,onboarding={'ready':False,'billing_cycle':body.billing_cycle}))
        record_audit(db,dairy.id,admin.id,'dairy_created','dairy',dairy.id,
                     {'code':code,'initial_owner_user_id':owner.id})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Dairy code, owner mobile, or email already exists. Refresh and retry.')
    except Exception:
        db.rollback()
        raise
    return {'dairy':{'id':dairy.id,'name':dairy.name,'code':dairy.dairy_code},
            'owner':{'user_id':owner.id,'name':owner.name,'phone':owner.phone},
            'next_step':'Approve the initial dairy rules (or no deductions); invite the owner.','setup_required':True}


@router.post('/dairies/{dairy_id}/owners',status_code=201)
def add_dairy_owner(dairy_id:int,body:NewOwnerIn,admin:PlatformDep,db:Session=Depends(get_db)):
    """Let a platform administrator invite another owner to an existing dairy."""
    dairy=db.query(Dairy).filter_by(id=dairy_id,active=True).first()
    if dairy is None:
        raise HTTPException(404,'Active dairy not found')
    try:
        owner=_new_owner(db,body)
        db.add(DairyMembership(dairy_id=dairy_id,user_id=owner.id,role='OWNER',active=True))
        record_audit(db,dairy_id,admin.id,'dairy_owner_created','user',owner.id,
                     {'role':'OWNER'})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Owner mobile or email already exists. Refresh and retry.')
    except Exception:
        db.rollback()
        raise
    return {'dairy_id':dairy_id,'owner':{'user_id':owner.id,'name':owner.name,'phone':owner.phone},
            'next_step':'Send the owner a WhatsApp activation link from the staff list.'}


@router.get('/dairies')
def platform_dairies(admin:PlatformDep,db:Session=Depends(get_db)):
    counts=dict(db.query(Customer.dairy_id,func.count(Customer.id)).filter(Customer.active.is_(True)).group_by(Customer.dairy_id).all())
    dairies=db.query(Dairy).order_by(Dairy.id).all()
    owners={}
    for membership,user in db.query(DairyMembership,User).join(User,User.id==DairyMembership.user_id).filter(
        DairyMembership.role=='OWNER',DairyMembership.active.is_(True)).all():
        owners.setdefault(membership.dairy_id,[]).append({'name':user.name,'email':user.email or '',
            'phone':user.phone or ''})
    from ..models import DairyRuleAccess, DairyKapatVersion, DairyRuleVersion
    from ..services.platform_remittance import india_today
    access={r.dairy_id:r.onboarding or {} for r in db.query(DairyRuleAccess).all()}
    versions={}
    for r in db.query(DairyKapatVersion).filter(DairyKapatVersion.effective_from<=india_today()).order_by(DairyKapatVersion.effective_from,DairyKapatVersion.id):
        versions[r.dairy_id]=r.definition
    current_custom={}
    for r in db.query(DairyRuleVersion).filter(DairyRuleVersion.status=='ACTIVE',
            DairyRuleVersion.effective_from<=india_today()).order_by(DairyRuleVersion.effective_from,DairyRuleVersion.revision):
        current_custom.setdefault(r.dairy_id,{})[r.rule_key]=r.definition
    return {'dairies':[{'id':d.id,'name':d.name,'code':d.dairy_code,'active':d.active,
        'farmer_count':counts.get(d.id,0),'owners':owners.get(d.id,[]),
        'billing_cycle':access.get(d.id,{}).get('billing_cycle','TEN_DAY'),
        'setup_pending':bool(access.get(d.id) and not access[d.id].get('ready')),
        'rule_change_pending':bool(access.get(d.id,{}).get('rule_proposal')),
        'active_rules':versions.get(d.id),
        'custom_rules':[r['name'] for r in current_custom.get(d.id,{}).values() if r.get('enabled')]} for d in dairies]}


@router.get('/dairies/{dairy_id}/accounts')
def platform_accounts(dairy_id:int, admin:PlatformDep, response:Response, db:Session=Depends(get_db)):
    if not db.query(Dairy.id).filter_by(id=dairy_id,active=True).first():
        raise HTTPException(404, 'Active dairy not found')
    rows=db.query(DairyMembership,User).join(User,User.id==DairyMembership.user_id).filter(
        DairyMembership.dairy_id==dairy_id,DairyMembership.active.is_(True),User.active.is_(True),
        DairyMembership.role.in_(('OWNER','MANAGER','OPERATOR','COLLECTOR','FARMER'))).order_by(
        DairyMembership.role,User.name,User.id).all()
    response.headers['Cache-Control']='no-store'
    return {'accounts':[{'user_id':u.id,'name':u.name,'phone':u.phone or '', 'role':m.role} for m,u in rows]}


@router.post('/dairies/{dairy_id}/accounts/{user_id}/login')
def platform_account_login(dairy_id:int,user_id:int,admin:PlatformDep,response:Response,
                           credentials:Annotated[HTTPAuthorizationCredentials,Depends(bearer)],
                           db:Session=Depends(get_db)):
    from ..services.device_sessions import active_identity
    membership=db.query(DairyMembership).filter_by(dairy_id=dairy_id,user_id=user_id,active=True).first()
    if not membership or membership.role not in ('OWNER','MANAGER','OPERATOR','COLLECTOR','FARMER'):
        raise HTTPException(404,'Active account not found')
    user,dairy,membership=active_identity(db,user_id,dairy_id,membership.role)
    expires_at=datetime.fromtimestamp(jwt.decode(credentials.credentials,_jwt_secret(),algorithms=['HS256'])['exp'],timezone.utc)
    token=create_platform_account_token(user,dairy,membership,admin,expires_at)
    record_audit(db,dairy_id,admin.id,'platform_account_login','user',user.id,{'role':membership.role})
    db.commit()
    response.headers['Cache-Control']='no-store'
    return {'access_token':token,'role':membership.role,'dairy_id':dairy.id}


@router.get('/dairies/{dairy_id}/farmers')
def platform_dairy_farmers(dairy_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    if not db.get(Dairy,dairy_id):raise HTTPException(404,'Dairy not found')
    rows=db.query(Customer.id,Customer.code,Customer.name).filter(
         Customer.dairy_id==dairy_id,Customer.active.is_(True)).order_by(Customer.code).limit(1000).all()
    return {'farmers':[{'id':r.id,'code':r.code,'name':r.name} for r in rows]}


class DairyPricingIn(BaseModel):
    collection_cycle:Literal['MONTHLY','YEARLY']='MONTHLY'
    effective_from:date
    farmer_term_fee:Decimal=Field(ge=0,le=100000,max_digits=12,decimal_places=2)
    owner_term_fee:Decimal=Field(ge=0,le=100000,max_digits=12,decimal_places=2)


def no_finalized_from(db,dairy_id,effective_from):
    if db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id==dairy_id,
        BillingPeriod.status=='FINALIZED',BillingPeriod.end_date>=effective_from).first():
        raise HTTPException(409,'Cannot modify charges effective in finalized terms; choose a future period')


@router.put('/dairies/{dairy_id}/pricing')
def set_pricing(dairy_id:int,body:DairyPricingIn,admin:PlatformDep,db:Session=Depends(get_db)):
    dairy=db.get(Dairy,dairy_id)
    if not dairy or not dairy.active:raise HTTPException(404,'Dairy not found')
    if body.effective_from < date.today():raise HTTPException(409,'Set rates prospectively, not retroactively')
    no_finalized_from(db,dairy_id,body.effective_from)
    if db.query(PlatformDairyPricing.id).filter_by(dairy_id=dairy_id,effective_from=body.effective_from).first():
        raise HTTPException(409,'A pricing version exists on this date; use a new effective date')
    row=PlatformDairyPricing(dairy_id=dairy_id,effective_from=body.effective_from,
        farmer_term_fee=body.farmer_term_fee,owner_term_fee=body.owner_term_fee,collection_cycle=body.collection_cycle,created_by=admin.id)
    db.add(row);db.flush()
    record_audit(db,dairy_id,admin.id,'platform_pricing_set','platform_pricing',row.id,
        {'farmer_term_fee':str(row.farmer_term_fee),'owner_term_fee':str(row.owner_term_fee),'date':str(row.effective_from)})
    db.commit()
    return {'id':row.id,'effective_from':str(row.effective_from)}


class FarmerPricingIn(BaseModel):
    effective_from:date
    fee:Decimal=Field(ge=0,le=100000,max_digits=12,decimal_places=2)


@router.put('/dairies/{dairy_id}/farmers/{farmer_id}/fee')
def set_farmer_fee(dairy_id:int,farmer_id:int,body:FarmerPricingIn,admin:PlatformDep,db:Session=Depends(get_db)):
    if not db.query(Customer.id).filter_by(id=farmer_id,dairy_id=dairy_id,active=True).first():
        raise HTTPException(404,'Farmer not found in dairy')
    if body.effective_from < date.today():raise HTTPException(409,'Choose a current or future rate')
    no_finalized_from(db,dairy_id,body.effective_from)
    if db.query(PlatformFarmerFee.id).filter_by(dairy_id=dairy_id,customer_id=farmer_id,effective_from=body.effective_from).first():
        raise HTTPException(409,'A fee version already exists for this date')
    row=PlatformFarmerFee(dairy_id=dairy_id,customer_id=farmer_id,effective_from=body.effective_from,
        fee=body.fee,created_by=admin.id)
    db.add(row);db.flush()
    record_audit(db,dairy_id,admin.id,'platform_farmer_fee_set','customer',farmer_id,
        {'fee':str(body.fee),'effective_from':str(body.effective_from)})
    db.commit()
    return {'id':row.id,'fee':str(row.fee)}


@router.get('/dairies/{dairy_id}/charges')
def charges(dairy_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    if not db.get(Dairy,dairy_id):raise HTTPException(404,'Dairy not found')
    prices=db.query(PlatformDairyPricing).filter_by(dairy_id=dairy_id).order_by(PlatformDairyPricing.effective_from.desc()).limit(25).all()
    invoices=db.query(PlatformSubscriptionInvoice,BillingPeriod).join(
        BillingPeriod,BillingPeriod.id==PlatformSubscriptionInvoice.period_id).filter(
        PlatformSubscriptionInvoice.dairy_id==dairy_id).order_by(BillingPeriod.end_date.desc()).limit(30).all()
    allocations=db.query(PlatformFeeAllocation.period_id,func.sum(PlatformFeeAllocation.amount)).filter_by(
        dairy_id=dairy_id).group_by(PlatformFeeAllocation.period_id).all()
    from ..services.platform_remittance import history
    return {'remittances':history(db,dairy_id),'pricing':[{'effective_from':str(p.effective_from),'farmer_term_fee':str(p.farmer_term_fee),
                'owner_term_fee':str(p.owner_term_fee),
                'accepted':bool(p.accepted_at),'collection_cycle':p.collection_cycle} for p in prices],
        'owner_invoices':[{'id':i.id,'period_start':str(p.start_date),'period_end':str(p.end_date),
             'amount':str(i.amount),'status':i.status} for i,p in invoices],
        'farmer_fee_allocations':[{'period_id':pid,'amount':str(v)} for pid,v in allocations]}


class BankAccountIn(BaseModel):
    beneficiary_name:str=Field(min_length=2,max_length=120)
    account_number:str=Field(min_length=6,max_length=30)
    confirm_account_number:str=Field(min_length=6,max_length=30)
    ifsc:str=Field(min_length=11,max_length=11)
    bank_name:str=''
    branch_name:str=''
    account_type:str=''
    payment_mode:str='NEFT'


@router.get('/bank')
def platform_bank(admin:PlatformDep,db:Session=Depends(get_db)):
    row=db.get(PlatformConfiguration,1)
    try:return masked_details(decrypt_details(row.bank_details_encrypted if row else None))
    except BankConfigurationError as exc:raise HTTPException(503,str(exc)) from exc


@router.put('/bank')
def set_platform_bank(body:BankAccountIn,admin:PlatformDep,db:Session=Depends(get_db)):
    try:encrypted=encrypt_details(validate_details(body.model_dump()))
    except BankConfigurationError as exc:raise HTTPException(422,str(exc)) from exc
    row=db.get(PlatformConfiguration,1)
    if row is None:row=PlatformConfiguration(id=1);db.add(row)
    row.bank_details_encrypted=encrypted;row.updated_by=admin.id
    db.commit()
    return masked_details(decrypt_details(encrypted))


@router.post('/invoices/{invoice_id}/mark-paid')
def mark_invoice_paid(invoice_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    row=db.query(PlatformSubscriptionInvoice).filter_by(id=invoice_id).with_for_update().first()
    if not row:raise HTTPException(404,'Invoice not found')
    if row.status!='DUE':raise HTTPException(409,'Already marked paid')
    row.status='PAID'  # manually recorded, requires reconciliation outside the application
    record_audit(db,row.dairy_id,admin.id,'platform_subscription_marked_paid','subscription_invoice',row.id,
        {'amount':str(row.amount),'manual_only':True})
    db.commit()
    return {'id':row.id,'status':'PAID'}


class RemittanceVerification(BaseModel):
    reference:str=Field(min_length=4,max_length=120)
    amount:Decimal=Field(gt=0,max_digits=14,decimal_places=2)

@router.post('/dairies/{dairy_id}/remittances/{export_id}/verify')
def verify_remittance(dairy_id:int,export_id:int,body:RemittanceVerification,admin:PlatformDep,db:Session=Depends(get_db)):
    from ..models import PlatformRemittance
    from ..services.platform_remittance import total
    db.query(Dairy).filter_by(id=dairy_id).with_for_update().first()
    rows=db.query(PlatformRemittance).filter_by(dairy_id=dairy_id,export_id=export_id).with_for_update().all()
    if not rows or any(r.paid_at for r in rows):raise HTTPException(409,'Export missing or already verified')
    if total(rows)!=body.amount:raise HTTPException(422,'Bank receipt amount does not match export')
    ref=body.reference.strip().upper()
    if len(ref)<4:raise HTTPException(422,'Enter bank transaction reference')
    db.query(PlatformConfiguration).filter_by(id=1).with_for_update().first()
    if db.query(PlatformRemittance).filter_by(payment_reference=ref).first():raise HTTPException(409,'Reference already used')
    for r in rows:r.paid_at=datetime.now(timezone.utc);r.payment_reference=ref
    record_audit(db,dairy_id,admin.id,'platform_remittance_verified','bank_payment_export',export_id,{'amount':str(body.amount),'reference':ref})
    db.commit()
    return {'status':'PAID'}

@router.post('/dairies/{dairy_id}/remittances/{export_id}/release')
def release_remittance(dairy_id:int,export_id:int,body:RemittanceVerification,admin:PlatformDep,db:Session=Depends(get_db)):
    from ..models import PlatformRemittance, BankPayoutBatch
    from ..services.platform_remittance import total
    db.query(Dairy).filter_by(id=dairy_id).with_for_update().first()
    rows=db.query(PlatformRemittance).filter_by(dairy_id=dairy_id,export_id=export_id).with_for_update().all()
    if db.query(BankPayoutBatch.id).filter_by(dairy_id=dairy_id,export_id=export_id).first():raise HTTPException(409,"Tracked payout: reconcile the batch and retry its failed row instead")
    if not rows or any(r.paid_at for r in rows) or total(rows)!=body.amount:raise HTTPException(409,'Cannot release export')
    if len(body.reference.strip())<4:raise HTTPException(422,'Reconciliation note required')
    for r in rows:r.export_id=None
    record_audit(db,dairy_id,admin.id,'platform_remittance_released_after_nonpayment_check','bank_payment_export',export_id,{'amount':str(body.amount),'note':body.reference})
    db.commit()
    return {'status':'DUE'}


class BulkFarmerPricingIn(FarmerPricingIn):
    farmer_ids:list[int]=Field(min_length=1,max_length=1000)

@router.post('/dairies/{dairy_id}/farmer-fees/bulk')
def bulk_farmer_fees(dairy_id:int,body:BulkFarmerPricingIn,admin:PlatformDep,db:Session=Depends(get_db)):
    if body.effective_from<date.today():raise HTTPException(409,'Choose a current or future rate')
    no_finalized_from(db,dairy_id,body.effective_from)
    ids=set(body.farmer_ids)
    if len(ids)!=len(body.farmer_ids):raise HTTPException(422,'Duplicate farmer IDs')
    found={r.id for r in db.query(Customer.id).filter(Customer.dairy_id==dairy_id,Customer.active.is_(True),Customer.id.in_(ids)).all()}
    if found!=ids:raise HTTPException(404,'Farmer not found in dairy')
    if db.query(PlatformFarmerFee.id).filter(PlatformFarmerFee.dairy_id==dairy_id,PlatformFarmerFee.customer_id.in_(ids),PlatformFarmerFee.effective_from==body.effective_from).first():raise HTTPException(409,'Some farmers already have a proposal for this date')
    for farmer_id in ids:db.add(PlatformFarmerFee(dairy_id=dairy_id,customer_id=farmer_id,effective_from=body.effective_from,fee=body.fee,created_by=admin.id))
    record_audit(db,dairy_id,admin.id,'platform_bulk_farmer_fee_proposed','dairy',dairy_id,{'farmer_ids':sorted(ids),'fee':str(body.fee),'effective_from':str(body.effective_from)})
    try:db.commit()
    except IntegrityError as exc:db.rollback();raise HTTPException(409,'Conflicting fee proposal') from exc
    return {'count':len(ids)}
