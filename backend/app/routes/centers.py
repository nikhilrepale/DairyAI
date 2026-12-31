"""V3.1 collection-center security and farmer master data.

Cow IDs here mean an official cattle identifier, not the COW1/COW2 milk
saving categories. IFSC autocomplete is scoped to the dairy and branch.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import secrets
from threading import BoundedSemaphore
from decimal import Decimal
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, File, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, and_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from .finance_v39 import ProfileDifferenceIn, save_profile_difference
from ..schemas import FeedSaleIn
from ..models import (Customer, User, DairyMembership, DairyCenter, CenterCollector,
                      CenterFarmer, FarmerMasterProfile, FarmerCowId, DairyBankBranch,
                      Advance, AnamatEntry, LedgerEntry, FarmerMilkDifference, FarmerLitreGhasara, Dairy, BillingPeriod, FarmerAnamatRule)
from ..security import EcosystemDep, TenantContext, hash_password, require_v3_roles, validate_regular_password
from ..services.audit import record_audit
from ..services.business_rules import Override
from ..services.farmer_term_kapat import TermChanges
from ..services.master_codes import center_code, find_or_create_named_center
from ..services.bank_branches import remember_branch
from ..services.banking import BankConfigurationError, encrypt_details, decrypt_details, masked_details, validate_details
from ..services.roll_numbers import allocate_roll, lock_center, used_rolls, next_free_roll

_COLLECTOR_OCR_SLOT = BoundedSemaphore(1)

router = APIRouter(prefix='/api/v3', tags=['centers and farmer profiles'])
Manage = Annotated[TenantContext, Depends(require_v3_roles('OWNER', 'MANAGER'))]


def assigned_center(db: Session, ctx: TenantContext) -> int:
    assignment = db.query(CenterCollector).filter_by(dairy_id=ctx.dairy.id, user_id=ctx.user.id).first()
    if not assignment or not db.query(DairyCenter.id).filter_by(id=assignment.center_id,
            dairy_id=ctx.dairy.id, active=True).first():
        raise HTTPException(403, 'Collector must be assigned to an active center')
    return assignment.center_id


def farmer_center(db: Session, dairy_id: int, farmer_id: int) -> int | None:
    row = db.query(CenterFarmer).filter_by(dairy_id=dairy_id, farmer_id=farmer_id).first()
    return row.center_id if row else None


def require_farmer_access(db: Session, ctx: TenantContext, farmer_id: int):
    farmer = db.query(Customer).filter_by(dairy_id=ctx.dairy.id, id=farmer_id, active=True).first()
    if not farmer:
        raise HTTPException(404, 'Farmer not found in this dairy')
    if ctx.membership.role == 'COLLECTOR' and farmer_center(db, ctx.dairy.id, farmer_id) != assigned_center(db, ctx):
        raise HTTPException(404, 'Farmer not found in your center')
    return farmer


class CenterIn(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=2, max_length=120)


class CenterCreateIn(BaseModel):
    code: str | None = Field(default=None, max_length=32)
    name: str = Field(min_length=2, max_length=120)


@router.get('/centers')
def centers(ctx: EcosystemDep, db: Session = Depends(get_db)):
    if ctx.membership.role == 'COLLECTOR':
        center_id = assigned_center(db, ctx)
        rows = db.query(DairyCenter).filter_by(dairy_id=ctx.dairy.id, id=center_id).all()
    elif ctx.membership.role in ('OWNER','MANAGER','TESTER','OPERATOR'):
        rows = db.query(DairyCenter).filter_by(dairy_id=ctx.dairy.id, active=True).order_by(DairyCenter.name).all()
    else:
        raise HTTPException(403, 'Staff only')
    return {'centers':[{'id': x.id,'code': x.code,'name': x.name} for x in rows]}


@router.get('/owner/centres-directory')
def centres_directory(ctx: Manage, db: Session = Depends(get_db)):
    # Three bounded tenant-scoped aggregates; no per-centre round trips.
    did = ctx.dairy.id
    rows = db.query(DairyCenter).filter_by(dairy_id=did, active=True).order_by(DairyCenter.name).all()
    farmers = dict(db.query(CenterFarmer.center_id, func.count(Customer.id))
        .join(Customer, and_(Customer.id == CenterFarmer.farmer_id, Customer.dairy_id == did))
        .filter(CenterFarmer.dairy_id == did, Customer.active.is_(True))
        .group_by(CenterFarmer.center_id).all())
    collectors = dict(db.query(CenterCollector.center_id, func.count(User.id))
        .join(User, User.id == CenterCollector.user_id)
        .join(DairyMembership, and_(DairyMembership.user_id == User.id, DairyMembership.dairy_id == did))
        .filter(CenterCollector.dairy_id == did, User.active.is_(True),
                DairyMembership.active.is_(True), DairyMembership.role == 'COLLECTOR')
        .group_by(CenterCollector.center_id).all())
    return {'centers': [{'id': c.id, 'name': c.name, 'code': c.code,
        'farmer_count': farmers.get(c.id, 0), 'collector_count': collectors.get(c.id, 0)} for c in rows]}


@router.put('/centers/{center_id}')
def update_center(center_id: int, body: CenterIn, ctx: Manage, db: Session = Depends(get_db)):
    row = db.query(DairyCenter).filter_by(dairy_id=ctx.dairy.id, id=center_id, active=True).first()
    if not row:
        raise HTTPException(404, 'Collection centre not found')
    code, name = body.code.strip(), body.name.strip()
    if not code or len(name) < 2:
        raise HTTPException(422, 'Enter a centre code and name')
    row.code, row.name = code, name
    try:
        db.flush()
        record_audit(db, ctx.dairy.id, ctx.user.id, 'center_updated', 'dairy_center', row.id, {'code': code})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Center code already exists') from exc
    return {'id': center_id, 'code': code, 'name': name}


@router.post('/centers', status_code=201)
def create_center(body: CenterCreateIn, ctx: Manage, db: Session = Depends(get_db)):
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(422, 'Enter a centre name')
    try:
        code = center_code(db, ctx.dairy.id, body.code)
        row = DairyCenter(dairy_id=ctx.dairy.id, code=code, name=name)
        db.add(row); db.flush()
        record_audit(db,ctx.dairy.id,ctx.user.id,'center_created','dairy_center',row.id,{'code':row.code})
        db.commit(); db.refresh(row)
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409,'Center code already exists') from exc
    return {'id': row.id, 'code': row.code, 'name': row.name}


@router.get('/centers/{center_id}/next-roll')
def preview_next_roll(center_id: int, ctx: EcosystemDep, db: Session = Depends(get_db)):
    """Display-only preview. POST allocates atomically and may return a new number."""
    if ctx.membership.role not in ('OWNER', 'MANAGER', 'COLLECTOR'):
        raise HTTPException(403, 'Staff only')
    if ctx.membership.role == 'COLLECTOR' and assigned_center(db, ctx) != center_id:
        raise HTTPException(403, 'Collector cannot view another centre')
    center = db.query(DairyCenter).filter_by(id=center_id, dairy_id=ctx.dairy.id, active=True).first()
    if not center:
        raise HTTPException(404, 'Collection centre not found')
    return {'center_id': center_id, 'roll': next_free_roll(used_rolls(db, ctx.dairy.id, center_id)),
            'note': 'Preview only. The final roll is assigned when the farmer is saved.'}


class OwnerCollectorIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r'^[6-9][0-9]{9}$')
    center_id: int = Field(gt=0)
    password: str | None = Field(default=None, max_length=128)


@router.get('/owner/collectors')
def owner_collectors(ctx: Manage, db: Session = Depends(get_db)):
    """Only show collectors attached to the signed-in owner's dairy."""
    rows = (db.query(User, CenterCollector, DairyCenter)
        .join(DairyMembership, (DairyMembership.user_id == User.id) &
              (DairyMembership.dairy_id == ctx.dairy.id))
        .outerjoin(CenterCollector, (CenterCollector.user_id == User.id) &
                   (CenterCollector.dairy_id == ctx.dairy.id))
        .outerjoin(DairyCenter, (DairyCenter.id == CenterCollector.center_id) &
                   (DairyCenter.dairy_id == ctx.dairy.id))
        .filter(DairyMembership.role == 'COLLECTOR', DairyMembership.active.is_(True),
                User.active.is_(True)).order_by(User.name).all())
    return {'collectors': [{'user_id': user.id, 'name': user.name, 'phone': user.phone or '',
                            'center_id': assign.center_id if assign else None,
                            'center_name': center.name if center else None}
                           for user, assign, center in rows]}


@router.post('/owner/collectors', status_code=201)
def owner_create_collector(body: OwnerCollectorIn, ctx: Manage, db: Session = Depends(get_db)):
    """Owner creates or reassigns a password-based collector, no platform admin needed.

    Use a separate collector account; never take over another dairy's collector.
    """
    center = db.query(DairyCenter).filter_by(id=body.center_id,
                        dairy_id=ctx.dairy.id, active=True).first()
    if center is None:
        raise HTTPException(404, 'Active center not found in your dairy')
    phone = body.phone.strip()
    user = db.query(User).filter_by(phone=phone, account_kind="COLLECTOR").first()
    if user is not None:
        membership = db.query(DairyMembership).filter_by(
            dairy_id=ctx.dairy.id, user_id=user.id, role='COLLECTOR', active=True).first()
        if not user.active or membership is None:
            raise HTTPException(409, 'Phone already belongs to another account; use a different number')
        created = False
    else:
        # Collector PIN is created by the recipient through administrator invitation.
        # Never store a password chosen by the dairy owner.
        user = User(name=body.name.strip(), phone=phone, account_kind="COLLECTOR",
                    password_hash=hash_password(secrets.token_urlsafe(48)), active=True)
        db.add(user)
        db.flush()
        db.add(DairyMembership(dairy_id=ctx.dairy.id, user_id=user.id, role='COLLECTOR', active=True))
        created = True
    assign = db.query(CenterCollector).filter_by(dairy_id=ctx.dairy.id, user_id=user.id).first()
    if assign:
        assign.center_id = center.id
    else:
        db.add(CenterCollector(dairy_id=ctx.dairy.id, center_id=center.id, user_id=user.id))
    record_audit(db, ctx.dairy.id, ctx.user.id, 'collector_created' if created else 'collector_reassigned',
                 'user', user.id, {'center_id': center.id})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Collector already exists or assignment changed; refresh') from exc
    return {'user_id': user.id, 'name': user.name, 'phone': phone, 'created': created,
            'center_id': center.id, 'center_name': center.name,
            'login_url': '/ecosystem/collector.html', 'login_method': 'INVITATION_PIN'}


class CollectorPasswordChange(BaseModel):
    password: str = Field(min_length=8, max_length=128)


@router.put('/owner/collectors/{user_id}/password')
def owner_reset_collector_password(user_id:int, body:CollectorPasswordChange,
                                   ctx:Manage, db:Session=Depends(get_db)):
    try:validate_regular_password(body.password)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    member=db.query(DairyMembership).filter_by(dairy_id=ctx.dairy.id,user_id=user_id,
        role='COLLECTOR',active=True).first()
    assignment=db.query(CenterCollector).filter_by(dairy_id=ctx.dairy.id,user_id=user_id).first()
    user=db.query(User).filter_by(id=user_id,active=True).with_for_update().first()
    if not member or not assignment or not user:
        raise HTTPException(404,'Active collector not found in this dairy')
    user.password_hash=hash_password(body.password)
    record_audit(db,ctx.dairy.id,ctx.user.id,'collector_password_reset','user',user.id,{})
    db.commit()
    return {'ok':True}


class CollectorAssign(BaseModel):
    user_id: int = Field(gt=0)


@router.put('/centers/{center_id}/collector')
def assign_collector(center_id: int, body: CollectorAssign, ctx: Manage, db: Session=Depends(get_db)):
    center=db.query(DairyCenter).filter_by(dairy_id=ctx.dairy.id,id=center_id,active=True).first()
    if not center: raise HTTPException(404,'Center not found')
    member=db.query(DairyMembership).filter_by(dairy_id=ctx.dairy.id,user_id=body.user_id,role='COLLECTOR',active=True).first()
    if not member: raise HTTPException(404,'Active collector not found in this dairy')
    existing=db.query(CenterCollector).filter_by(dairy_id=ctx.dairy.id,user_id=body.user_id).first()
    if existing: existing.center_id=center.id
    else: db.add(CenterCollector(dairy_id=ctx.dairy.id,center_id=center.id,user_id=body.user_id))
    db.commit()
    return {'user_id':body.user_id, 'center_id':center_id}


@router.put('/centers/{center_id}/farmers/{farmer_id}')
def assign_farmer(center_id:int,farmer_id:int,ctx:Manage,db:Session=Depends(get_db)):
    if not db.query(DairyCenter.id).filter_by(dairy_id=ctx.dairy.id,id=center_id,active=True).first():
        raise HTTPException(404,'Center not found')
    farmer=require_farmer_access(db,ctx,farmer_id)
    # Moving to a centre where this roll is already used assigns a free roll;
    # all financial history still references the unchanged farmer.id.
    roll=allocate_roll(db,ctx.dairy.id,center_id,farmer.code,exclude_id=farmer_id,
                       reallocate_on_conflict=True)
    farmer.center_id=center_id
    farmer.code=roll
    existing=db.query(CenterFarmer).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).first()
    if existing: existing.center_id=center_id
    else: db.add(CenterFarmer(dairy_id=ctx.dairy.id,center_id=center_id,farmer_id=farmer_id))
    try: db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Centre or roll was changed; retry') from exc
    return {'farmer_id':farmer_id,'center_id':center_id,'code':farmer.code}


class QuickFarmer(BaseModel):
    code: str = Field(default='',max_length=30)
    name: str = Field(min_length=2,max_length=120)
    phone: str = Field(default='',max_length=20)
    village: str = Field(default='',max_length=100)
    milk_category: Literal['COW1','COW2','BUFFALO'] = 'COW1'


@router.post('/collector/farmers',status_code=201)
def collector_add_farmer(body:QuickFarmer,ctx:EcosystemDep,db:Session=Depends(get_db)):
    if ctx.membership.role!='COLLECTOR': raise HTTPException(403,'Collector role required')
    center_id=assigned_center(db,ctx)
    from ..services.farmer_contacts import require_unique_farmer_phone
    phone=require_unique_farmer_phone(db,ctx.dairy.id,body.phone)
    roll=allocate_roll(db,ctx.dairy.id,center_id,body.code)
    farmer=Customer(dairy_id=ctx.dairy.id,center_id=center_id,code=roll,name=body.name.strip(),
                    phone=phone,village=body.village.strip(),active=True)
    try:
        db.add(farmer);db.flush()
        db.add(CenterFarmer(dairy_id=ctx.dairy.id,center_id=center_id,farmer_id=farmer.id))
        db.add(FarmerMasterProfile(dairy_id=ctx.dairy.id,farmer_id=farmer.id,
                                   milk_category=body.milk_category,verified=False))
        db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Roll number already exists in collection centre') from exc
    return {'id':farmer.id,'code':farmer.code,'name':farmer.name,
            'center_id':center_id,'verified':False}


def _masked_pan(profile):
    return 'Saved (encrypted)' if profile and profile.pan_encrypted else ''


def latest_ghasara(db, dairy_id, farmer_id):
    return db.query(FarmerLitreGhasara).filter_by(
        dairy_id=dairy_id, customer_id=farmer_id).order_by(
        FarmerLitreGhasara.effective_from.desc()).first()


def ghasara_info(row):
    return {'enabled': bool(row and row.deduction_litres),
            'base_litres': str(row.base_litres) if row else '100',
            'deduction_litres': str(row.deduction_litres) if row else '0',
            'effective_from': str(row.effective_from) if row else None}


@router.get('/farmer-profiles/{farmer_id}')
def farmer_profile(farmer_id:int,ctx:Manage,db:Session=Depends(get_db)):
    farmer=require_farmer_access(db,ctx,farmer_id)
    profile=db.query(FarmerMasterProfile).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).first()
    cows=db.query(FarmerCowId.cow_id).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).order_by(FarmerCowId.cow_id).all()
    from ..models import DairyBakshisRule,FarmerBakshisRule
    policy=db.query(DairyBakshisRule).filter_by(dairy_id=ctx.dairy.id).order_by(DairyBakshisRule.effective_from.desc()).first()
    bonus=db.query(FarmerBakshisRule).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).order_by(FarmerBakshisRule.effective_from.desc()).first()
    anamat_rules=db.query(FarmerAnamatRule).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).order_by(FarmerAnamatRule.effective_from.desc()).all()
    from ..services.bakshis import today as india_today
    active_anamat=next((r for r in anamat_rules if r.effective_from<=india_today()),None)
    scheduled_anamat=next((r for r in anamat_rules if r.effective_from>india_today()),None)
    return {'id':farmer.id,'code':farmer.code,'name':farmer.name,'phone':farmer.phone,'village':farmer.village,
            'anamat_effective_from':str(anamat_rules[0].effective_from) if anamat_rules else None,
            'anamat_scheduled_from':str(scheduled_anamat.effective_from) if scheduled_anamat else None,
            'anamat_current_rate':str(active_anamat.per_litre) if active_anamat else None,
            'whatsapp_phone':farmer.whatsapp_phone or '', 'payout_method':farmer.payout_method,
            'center_id':farmer_center(db,ctx.dairy.id,farmer_id),
            'government_farmer_id':profile.govt_farmer_id if profile else '',
            'milk_category':profile.milk_category if profile else 'COW1',
            'bachat_per_litre':str(profile.bachat_per_litre) if profile else '0',
            'annual_interest_rate': str(profile.annual_interest_rate) if profile and profile.annual_interest_rate is not None else None,
            'term_interest_rate': str(profile.term_interest_rate) if profile and profile.term_interest_rate is not None else None,
            'financial_effective_from': str(profile.financial_effective_from) if profile and profile.financial_effective_from else None,
            'version': profile.version if profile else 1,
            'aadhaar_last4':profile.aadhaar_last4 if profile else None,
            'pan_status':_masked_pan(profile), 'verified':bool(profile.verified) if profile else False,
            'cow_ids':[c[0] for c in cows],
            'bakshis_rate':str(policy.per_litre) if policy else '0',
            'bakshis_policy_effective_from':str(policy.effective_from) if policy else None,
            'bakshis_mode':bonus.mode if bonus else 'NONE',
            'bakshis_effective_from':str(bonus.effective_from) if bonus else None,
            'ghasara':ghasara_info(latest_ghasara(db,ctx.dairy.id,farmer_id))}


class FarmerProfileUpdate(BaseModel):
    government_farmer_id: str = Field(default='',max_length=70)
    milk_category: Literal['COW1','COW2','BUFFALO']
    bachat_per_litre: Decimal = Field(ge=0,le=100,decimal_places=3)
    # These previously missing fields caused owner_create_farmer to raise AttributeError.
    annual_interest_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=8, decimal_places=4)
    term_interest_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=8, decimal_places=4)
    financial_effective_from: date | None = None
    anamat_apply_current_term: bool = False
    anamat_override_changed: bool = False
    cow_ids: list[str] = Field(default_factory=list,max_length=30)
    pan: str | None = None
    aadhaar_last4: str | None = None
    aadhaar_number: str | None = None
    aadhaar_consent: bool = False
    verified: bool = False

    @field_validator('cow_ids')
    @classmethod
    def validate_cows(cls,value):
        cleaned=[x.strip().upper() for x in value if x.strip()]
        if len(cleaned)!=len(set(cleaned)) or any(len(x)>70 for x in cleaned):
            raise ValueError('Cow IDs must be unique and at most 70 characters')
        return cleaned

    @field_validator('pan')
    @classmethod
    def validate_pan(cls, value):
        if value is None or value.strip()=='': return None
        value=value.strip().upper()
        if not re.fullmatch(r'[A-Z]{5}[0-9]{4}[A-Z]',value):
            raise ValueError('PAN format invalid')
        return value

    @field_validator('aadhaar_last4')
    @classmethod
    def validate_aadhaar(cls,value):
        if value is None or value=='': return None
        if not re.fullmatch(r'[0-9]{4}',value):
            raise ValueError('Use only Aadhaar last 4 digits')
        return value

    @field_validator('aadhaar_number')
    @classmethod
    def validate_full_aadhaar(cls, value):
        if value is None or not value.strip():
            return None
        # Permit pasted "1234 5678 9012" but store an encrypted normalized value.
        number = re.sub(r'[ -]', '', value.strip())
        if not re.fullmatch(r'[0-9]{12}', number):
            raise ValueError('Aadhaar must have exactly 12 digits')
        return number


def encrypted_aadhaar(body: FarmerProfileUpdate) -> str | None:
    if not body.aadhaar_number:
        return None
    if not body.aadhaar_consent:
        raise HTTPException(422, 'Farmer consent is required to store the optional 12-digit Aadhaar number')
    try:
        return encrypt_details({'aadhaar': body.aadhaar_number})
    except BankConfigurationError as exc:
        raise HTTPException(503, str(exc)) from exc




class GhasaraUpdate(BaseModel):
    enabled: bool
    base_litres: Decimal = Field(default=Decimal('100'), gt=0, max_digits=10, decimal_places=3)
    deduction_litres: Decimal = Field(default=Decimal('0'), ge=0, max_digits=10, decimal_places=3)


class OwnerFarmerCreate(FarmerProfileUpdate):
    current_term_kapat: bool = False
    term_changes: TermChanges | None = None
    rule_changes: list[Override] = Field(default_factory=list,max_length=100)
    bakshis_mode: Literal['NONE','IMMEDIATE','DEFERRED'] | None = None
    code: str = Field(default='',max_length=30)
    name: str = Field(min_length=2,max_length=120)
    phone: str = Field(default='',max_length=20)
    whatsapp_phone: str | None = Field(default=None,max_length=20)
    village: str = Field(default='',max_length=100)
    center_id: int | None = Field(default=None,ge=1)
    new_center_name: str | None = Field(default=None,min_length=2,max_length=120)
    bank_details: dict | None = None
    payout_method: Literal['BANK', 'CASH'] = 'BANK'
    ghasara: GhasaraUpdate | None = None
    difference: ProfileDifferenceIn | None = None
    auto_financial_effective: bool = False


def next_profile_financial_date(db, dairy_id):
    from ..services.kapat import at, start_for
    next_term=start_for(db,dairy_id)
    if at(db,dairy_id,next_term) is not None:
        return next_term
    day = max(date.today(), datetime.now(ZoneInfo('Asia/Kolkata')).date())
    frozen = db.query(func.max(BillingPeriod.end_date)).filter_by(
        dairy_id=dairy_id, status='FINALIZED').scalar()
    return max(day, frozen + timedelta(days=1)) if frozen else day


def _verify_saved_branch(db, dairy_id, raw, details):
    selected=raw.get('saved_branch_ifsc')
    if selected is None:
        return
    row=db.query(DairyBankBranch).filter_by(dairy_id=dairy_id,ifsc=selected).with_for_update().first()
    from ..models import BankDirectoryBranch
    shared=db.get(BankDirectoryBranch,selected)
    identity=(details['ifsc'],details['bank_name'],details['branch_name'])
    if not any(r and (r.ifsc,r.bank_name,r.branch_name)==identity for r in (row,shared)):
        raise HTTPException(409,'Saved bank branch changed; reopen the bank picker and verify the details')


def _validate_rule_changes(db,ctx,changes):
    if not changes:return
    if ctx.membership.role!='OWNER':raise HTTPException(403,'Owner permission required for rule changes')
    if len({r.rule_key for r in changes})!=len(changes):raise HTTPException(422,'Duplicate rule')
    from .business_rules import checked_override
    for r in changes:checked_override(db,ctx.dairy.id,r)

def _write_rule_changes(db,ctx,farmer_id,changes):
    if not changes:return
    from .business_rules import write_override
    for r in changes:write_override(db,ctx.dairy.id,farmer_id,r)
    record_audit(db,ctx.dairy.id,ctx.user.id,'RULE_OVERRIDE','farmer',farmer_id,
                 {'changes':[r.model_dump(mode='json') for r in changes]})

@router.post('/owner/farmers',status_code=201)
def owner_create_farmer(body:OwnerFarmerCreate,ctx:Manage,db:Session=Depends(get_db)):
    """One transaction for farmer, center, verified identity metadata and optional encrypted bank data."""
    from ..services.farmer_contacts import lock_farmer_contacts, require_unique_farmer_phone
    lock_farmer_contacts(db,ctx.dairy.id)
    phone=require_unique_farmer_phone(db,ctx.dairy.id,body.phone)
    from ..services.kapat import at, start_for
    current_day=None
    from ..services.farmer_term_kapat import open_day, save_term_changes, replace_dated
    if body.current_term_kapat or body.term_changes is not None:
        if ctx.membership.role!='OWNER' or not body.current_term_kapat:
            raise HTTPException(403,'Owner current-term agreement required')
        from .business_rules import open_start
        current_day=open_start(db,ctx.dairy.id)
    policy=at(db,ctx.dairy.id,current_day or start_for(db,ctx.dairy.id))
    if body.bakshis_mode is not None and policy and policy.has('bonus') and policy.bonus_mode!='MANUAL':
        raise HTTPException(409,'Bonus is calculated automatically from the approved dairy policy')
    _validate_rule_changes(db,ctx,body.rule_changes)
    if body.new_center_name is not None:
        if body.center_id is not None:
            raise HTTPException(422, 'Choose an existing centre or a new centre')
        center = find_or_create_named_center(db,ctx,body.new_center_name)
        body = body.model_copy(update={'center_id':center.id})
    has_centers=db.query(DairyCenter.id).filter_by(dairy_id=ctx.dairy.id,active=True).first()
    if has_centers and body.center_id is None:
        raise HTTPException(422,'Choose collection center before adding farmer')
    if body.center_id and not db.query(DairyCenter.id).filter_by(
        dairy_id=ctx.dairy.id,id=body.center_id,active=True).first():
        raise HTTPException(404,'Center not found')
    if body.center_id is not None:
        roll=allocate_roll(db,ctx.dairy.id,body.center_id,body.code)
    else:
        # No centre exists yet: keep legacy registrations distinct within dairy.
        roll=(body.code or '').strip().upper() or next_free_roll({r[0] for r in
            db.query(Customer.code).filter_by(dairy_id=ctx.dairy.id,center_id=None,active=True).all()})
    aadhaar_encrypted = encrypted_aadhaar(body)
    if body.pan or body.bank_details:
        try:
            pan_encrypted=encrypt_details({'pan':body.pan}) if body.pan else None
            bank_details=validate_details(body.bank_details) if body.bank_details else None
            if bank_details:
                _verify_saved_branch(db,ctx.dairy.id,body.bank_details,bank_details)
            bank_encrypted=encrypt_details(bank_details) if bank_details else None
        except BankConfigurationError as exc:
            raise HTTPException(422,str(exc)) from exc
    else:
        pan_encrypted=bank_encrypted=None
    farmer=Customer(dairy_id=ctx.dairy.id,center_id=body.center_id,code=roll,name=body.name.strip(),
                    phone=phone,whatsapp_phone=(body.whatsapp_phone or "").strip() or None,
                    village=body.village.strip(),bank_details_encrypted=bank_encrypted,
                    payout_method=body.payout_method,active=True)
    try:
        db.add(farmer);db.flush()
        _write_rule_changes(db,ctx,farmer.id,body.rule_changes)
        if body.bakshis_mode is not None:
            if ctx.membership.role!='OWNER':
                raise HTTPException(403,'Owner permission required for bonus configuration')
            if body.bakshis_mode!='NONE':
                from ..models import FarmerBakshisRule
                effective=next_profile_financial_date(db,ctx.dairy.id)
                db.add(FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=farmer.id,
                    effective_from=effective,mode=body.bakshis_mode))
                record_audit(db,ctx.dairy.id,ctx.user.id,'farmer_bakshis_mode_saved','customer',farmer.id,
                    {'mode':body.bakshis_mode,'effective_from':str(effective)})
        if body.ghasara is not None:
            if current_day:
                g=body.ghasara;deduction=g.deduction_litres if g.enabled else Decimal(0)
                if deduction>=g.base_litres or (g.enabled and deduction<=0):raise HTTPException(422,'Invalid litre deduction')
                replace_dated(db,ctx,farmer.id,FarmerLitreGhasara,current_day,{'base_litres':g.base_litres,'deduction_litres':deduction},'farmer_ghasara_updated')
            else:save_ghasara(db,ctx,farmer.id,body.ghasara)
        if body.difference is not None:
            if current_day:replace_dated(db,ctx,farmer.id,FarmerMilkDifference,current_day,{'per_litre':body.difference.per_litre,'note':'Current term farmer agreement'},'milk_difference_set')
            else:save_profile_difference(db,ctx,farmer.id,body.difference)
        if body.term_changes is not None:save_term_changes(db,ctx,farmer.id,body.term_changes,current_day)
        if body.center_id:
            db.add(CenterFarmer(dairy_id=ctx.dairy.id,center_id=body.center_id,farmer_id=farmer.id))
        db.add(FarmerMasterProfile(dairy_id=ctx.dairy.id,farmer_id=farmer.id,
            govt_farmer_id=body.government_farmer_id.strip(),milk_category=body.milk_category,
            bachat_per_litre=body.bachat_per_litre,annual_interest_rate=body.annual_interest_rate,
            term_interest_rate=body.term_interest_rate,
            financial_effective_from=(current_day or (next_profile_financial_date(db,ctx.dairy.id) if body.auto_financial_effective and body.financial_effective_from is None else body.financial_effective_from)),verified=body.verified,
            pan_encrypted=pan_encrypted,aadhaar_encrypted=aadhaar_encrypted,
            aadhaar_last4=body.aadhaar_number[-4:] if aadhaar_encrypted else body.aadhaar_last4))
        from ..services.kapat import at, start_for
        managed_create=at(db,ctx.dairy.id,start_for(db,ctx.dairy.id))
        if current_day or body.bachat_per_litre > 0 or managed_create is not None:
            db.add(FarmerAnamatRule(dairy_id=ctx.dairy.id,farmer_id=farmer.id,
                effective_from=current_day or max(next_profile_financial_date(db,ctx.dairy.id),body.financial_effective_from or date.min),
                per_litre=body.bachat_per_litre))
        for cow_id in body.cow_ids:
            db.add(FarmerCowId(dairy_id=ctx.dairy.id,farmer_id=farmer.id,cow_id=cow_id))
        if body.bank_details:
            remember_branch(db, ctx.dairy.id, validate_details(body.bank_details))
        record_audit(db,ctx.dairy.id,ctx.user.id,'owner_farmer_created','customer',farmer.id,
                     {'center_id':body.center_id,'milk_category':body.milk_category,
                      'cow_id_count':len(body.cow_ids),'bank_configured':bool(bank_encrypted),
                      'payout_method':body.payout_method})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,'Roll number already allocated in centre, or bank branch changed') from exc
    return {'id':farmer.id,'code':farmer.code,'name':farmer.name,
            'center_id':body.center_id,'verified':body.verified}



def _register_differences(db: Session, did: int, ids: list[int]):
    """Latest effective rate difference for this page, in one scoped query."""
    if not ids:
        return {}
    latest_difference = (db.query(FarmerMilkDifference.customer_id.label('customer_id'),
                                  func.max(FarmerMilkDifference.effective_from).label('effective_from'))
                         .filter(FarmerMilkDifference.dairy_id == did,
                                 FarmerMilkDifference.customer_id.in_(ids),
                                 FarmerMilkDifference.effective_from <= date.today())
                         .group_by(FarmerMilkDifference.customer_id).subquery())
    difference_rows = (db.query(FarmerMilkDifference.customer_id,
                                FarmerMilkDifference.per_litre,
                                FarmerMilkDifference.effective_from)
                       .join(latest_difference, and_(
                           FarmerMilkDifference.customer_id == latest_difference.c.customer_id,
                           FarmerMilkDifference.effective_from == latest_difference.c.effective_from))
                       .filter(FarmerMilkDifference.dairy_id == did).all())
    return {fid: (amount, effective_from) for fid, amount, effective_from in difference_rows}


# Dense owner register: one page query plus four grouped queries, not one API/SQL
# request per farmer. Sensitive fields stay masked and OWNER/MANAGER-only.
from ..services.advance_worksheet import AgreementBatch

@router.put('/owner/farmer-register/agreements')
def owner_farmer_register_agreements(body: AgreementBatch, ctx: Manage, db: Session = Depends(get_db)):
    from ..services.advance_worksheet import save_agreements
    return save_agreements(db,ctx,body)


@router.get('/owner/farmer-register')
def owner_farmer_register(
    ctx: Manage, db: Session = Depends(get_db),
    q: str = Query(default='', max_length=90),
    center_id: int | None = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0, le=100000),
    limit: int = Query(default=250, ge=1, le=250),
    compact: Annotated[bool, Query()] = False,
    edit_values: bool = False,
    bakshis_mode: Annotated[Literal["IMMEDIATE","DEFERRED","NONE"] | None, Query()] = None,
):
    from ..models import FarmerBakshisRule
    from sqlalchemy.orm import aliased
    did = ctx.dairy.id
    query = (db.query(Customer, FarmerMasterProfile, CenterFarmer, DairyCenter)
        .outerjoin(FarmerMasterProfile, and_(FarmerMasterProfile.farmer_id == Customer.id,
                                           FarmerMasterProfile.dairy_id == did))
        .outerjoin(CenterFarmer, and_(CenterFarmer.farmer_id == Customer.id,
                                    CenterFarmer.dairy_id == did))
        .outerjoin(DairyCenter, and_(DairyCenter.id == CenterFarmer.center_id,
                                    DairyCenter.dairy_id == did))
        .filter(Customer.dairy_id == did, Customer.active.is_(True)))
    if center_id is not None:
        query = query.filter(CenterFarmer.center_id == center_id)
    term = q.strip().translate(str.maketrans('०१२३४५६७८९', '0123456789'))
    if term and re.fullmatch(r'[0-9]+', term):
        query = query.filter(Customer.code == term)
    elif term:
        # Prefix matching avoids an expensive unbounded substring scan.
        safe = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        query = query.filter(or_(Customer.code.ilike(safe + '%', escape='\\'),
                                 Customer.name.ilike(safe + '%', escape='\\'),
                                 Customer.village.ilike(safe + '%', escape='\\'),
                                 DairyCenter.name.ilike(safe + '%', escape='\\')))
    # Classify by the latest saved preference (including a scheduled change),
    # not by the Anamat rate. One tenant-scoped join, before pagination.
    preference = aliased(FarmerBakshisRule)
    latest_id = db.query(FarmerBakshisRule.id).filter(
        FarmerBakshisRule.dairy_id == did, FarmerBakshisRule.farmer_id == Customer.id
        ).order_by(FarmerBakshisRule.effective_from.desc(), FarmerBakshisRule.id.desc()
        ).limit(1).correlate(Customer).scalar_subquery()
    if compact or bakshis_mode is not None:
        query = query.outerjoin(preference, preference.id == latest_id)
    if bakshis_mode is not None:
        query = query.filter(func.coalesce(preference.mode, 'NONE') == bakshis_mode)
    total = query.with_entities(func.count(Customer.id)).scalar() or 0
    if compact:
        rows = query.with_entities(Customer.id, Customer.code, Customer.name, Customer.phone,
            Customer.whatsapp_phone, Customer.village, Customer.payout_method,
            CenterFarmer.center_id, DairyCenter.name.label('center_name'),
            FarmerMasterProfile.bachat_per_litre, FarmerMasterProfile.term_interest_rate,
            preference.mode.label('bakshis_mode'), preference.effective_from.label('bakshis_effective_from')).order_by(
                Customer.code, Customer.id).offset(offset).limit(limit).all()
        differences = _register_differences(db, did, [r.id for r in rows])
        result = []
        for row in rows:
            item = dict(row._mapping)
            # Keep exact decimal semantics and distinguish an inherited rate from zero.
            item['bachat_per_litre'] = str(row.bachat_per_litre or 0)
            item['term_interest_rate'] = str(row.term_interest_rate) if row.term_interest_rate is not None else None
            item['difference_per_litre'] = str(differences[row.id][0]) if row.id in differences else '0'
            item['bakshis_mode'] = row.bakshis_mode or 'NONE'
            item['bakshis_effective_from'] = str(row.bakshis_effective_from) if row.bakshis_effective_from else None
            result.append(item)
        from ..services.rule_workspace import directory
        from ..services.platform_remittance import india_today
        columns=directory(db,did,india_today(),result)
        if edit_values and ctx.membership.role=='OWNER' and result:
            from ..services.advance_worksheet import settings
            from ..services.billing_segments import open_segment
            customers=db.query(Customer).filter(Customer.dairy_id==did,
                Customer.id.in_([r['id'] for r in result])).all()
            opts=settings(db,did,customers,open_segment(db,did,india_today())[0],full=True)
            for item in result:item['settings']=opts[item['id']]
        return {'rows': result, 'rule_columns':columns, 'total': total,
                'offset': offset, 'limit': limit,
                'next_offset': offset + len(result) if offset + len(result) < total else None}
    joined = query.order_by(Customer.code, Customer.id).offset(offset).limit(limit).all()
    ids = [farmer.id for farmer, _, _, _ in joined]
    if not ids:
        return {'rows': [], 'total': total, 'offset': offset, 'limit': limit, 'next_offset': None}

    cow_rows = (db.query(FarmerCowId.farmer_id, FarmerCowId.cow_id)
                .filter(FarmerCowId.dairy_id == did, FarmerCowId.farmer_id.in_(ids))
                .order_by(FarmerCowId.farmer_id, FarmerCowId.cow_id).all())
    cows = {}
    for fid, cid in cow_rows:
        cows.setdefault(fid, []).append(cid)
    advance_rows = (db.query(Advance.customer_id, func.sum(Advance.outstanding), func.sum(Advance.installment))
                    .filter(Advance.dairy_id == did, Advance.customer_id.in_(ids),
                            Advance.outstanding > 0)
                    .group_by(Advance.customer_id).all())
    advances = {fid: (balance, installment) for fid, balance, installment in advance_rows}
    saved_rows = (db.query(AnamatEntry.customer_id, func.sum(AnamatEntry.amount))
                  .filter(AnamatEntry.dairy_id == did, AnamatEntry.customer_id.in_(ids))
                  .group_by(AnamatEntry.customer_id).all())
    saved = dict(saved_rows)
    ledger_rows = (db.query(LedgerEntry.customer_id, func.sum(LedgerEntry.amount))
                   .filter(LedgerEntry.dairy_id == did, LedgerEntry.customer_id.in_(ids),
                           LedgerEntry.entry_type.notin_(['advance_disbursed',
                                                          'advance_repayment', 'anamat_payout']))
                   .group_by(LedgerEntry.customer_id).all())
    ledger = dict(ledger_rows)
    # One bounded query for the whole visible page, not one query per farmer.
    # An effective-dated difference can affect a finalized bill, so this is
    # display-only; changes still use the audited versioned finance endpoint.
    differences = _register_differences(db, did, ids)

    result = []
    for farmer, profile, assignment, center in joined:
        bank = {'configured': False}
        if farmer.bank_details_encrypted:
            try:
                bank = masked_details(decrypt_details(farmer.bank_details_encrypted))
            except BankConfigurationError:
                # Do not expose key material or ciphertext if the key is missing.
                bank = {'configured': True, 'unavailable': True}
        outstanding, installment = advances.get(farmer.id, (0, 0))
        result.append({
            'id': farmer.id, 'code': farmer.code, 'name': farmer.name,
            'phone': farmer.phone or '', 'whatsapp_phone': farmer.whatsapp_phone or '',
            'village': farmer.village or '',
            'center_id': assignment.center_id if assignment else None,
            'center_name': center.name if center else '',
            'government_farmer_id': profile.govt_farmer_id if profile else '',
            'milk_category': profile.milk_category if profile else 'COW1',
            'bachat_per_litre': str(profile.bachat_per_litre) if profile else '0',
            'annual_interest_rate': (str(profile.annual_interest_rate)
                                     if profile and profile.annual_interest_rate is not None else None),
            'term_interest_rate': (str(profile.term_interest_rate)
                                   if profile and profile.term_interest_rate is not None else None),
            'financial_effective_from': (str(profile.financial_effective_from)
                                         if profile and profile.financial_effective_from else None),
            'cow_ids': cows.get(farmer.id, []),
            'aadhaar_last4': profile.aadhaar_last4 if profile else None,
            'aadhaar_configured': bool(profile and profile.aadhaar_encrypted),
            'pan_configured': bool(profile.pan_encrypted) if profile else False,
            'verified': bool(profile.verified) if profile else False,
            'bank_configured': bool(bank.get('configured')),
            'payout_method': farmer.payout_method,
            'bank_unavailable': bool(bank.get('unavailable')),
            'masked_account': bank.get('masked_account', ''),
            'bank_name': bank.get('bank_name', ''),
            'branch_name': bank.get('branch_name', ''),
            'ifsc': bank.get('ifsc', ''),
            'beneficiary_name': bank.get('beneficiary_name', ''),
            'account_type': bank.get('account_type', ''),
            'payment_mode': bank.get('payment_mode', ''),
            'advance_outstanding': str(outstanding or 0),
            'advance_installment': str(installment or 0),
            'difference_per_litre': str(differences[farmer.id][0]) if farmer.id in differences else '0',
            'difference_effective_from': str(differences[farmer.id][1]) if farmer.id in differences else None,
            'anamat_balance': str(saved.get(farmer.id) or 0),
            'ledger_balance': str(ledger.get(farmer.id) or 0),
        })
    return {'rows': result, 'total': total, 'offset': offset, 'limit': limit,
            'next_offset': offset + len(result) if offset + len(result) < total else None}


def save_ghasara(db, ctx, farmer_id, body):
    if ctx.membership.role != 'OWNER':
        raise HTTPException(403, 'Only the owner can change litre ghasara')
    base, deduction = body.base_litres, body.deduction_litres if body.enabled else Decimal('0')
    if (body.enabled and deduction <= 0) or deduction >= base:
        raise HTTPException(422, 'Deduction must be positive and smaller than base litres')
    did = ctx.dairy.id
    current = latest_ghasara(db, did, farmer_id)
    if (not current and not deduction) or (current and current.base_litres == base and current.deduction_litres == deduction):
        return
    # Only future/current milk dates, never dates covered by a frozen bill.
    day = datetime.now(ZoneInfo('Asia/Kolkata')).date()
    frozen = db.query(func.max(BillingPeriod.end_date)).filter_by(dairy_id=did,status='FINALIZED').scalar()
    effective = next_profile_financial_date(db,did)
    if current and current.effective_from >= effective:
        current.base_litres, current.deduction_litres, current.created_by = base, deduction, ctx.user.id
    else:
        db.add(FarmerLitreGhasara(dairy_id=did, customer_id=farmer_id,
            effective_from=effective, base_litres=base, deduction_litres=deduction, created_by=ctx.user.id))
    record_audit(db,did,ctx.user.id,'farmer_ghasara_updated','customer',farmer_id,
                 {'effective_from':str(effective),'base_litres':str(base),'deduction_litres':str(deduction)})


class OwnerFarmerCompleteEdit(FarmerProfileUpdate):
    current_term_kapat: bool = False
    term_changes: TermChanges | None = None
    rule_changes: list[Override] = Field(default_factory=list,max_length=100)
    bakshis_mode: Literal['NONE','IMMEDIATE','DEFERRED'] | None = None
    """One atomic save for farmer details and optional encrypted banking details."""
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(default='', max_length=20)
    whatsapp_phone: str | None = Field(default=None, max_length=20)
    village: str = Field(default='', max_length=100)
    center_id: int | None = Field(default=None, ge=1)
    expected_version: int = Field(ge=1)
    bank_details: dict | None = None
    payout_method: Literal['BANK', 'CASH'] | None = None
    ghasara: GhasaraUpdate | None = None
    difference: ProfileDifferenceIn | None = None
    auto_financial_effective: bool = False


@router.put('/owner/farmers/{farmer_id}/complete')
def update_complete_farmer(farmer_id: int, body: OwnerFarmerCompleteEdit,
                           ctx: Manage, db: Session = Depends(get_db)):
    """Update contact, center, savings, and identity together (no partial saves).

    Account numbers and full Aadhaar are encrypted at rest and never returned.
    If bank data is supplied, validation happens before any farmer mutation.
    """
    did = ctx.dairy.id
    db.query(Dairy).filter_by(id=did).with_for_update().one()
    farmer = (db.query(Customer).filter_by(dairy_id=did, id=farmer_id, active=True)
              .with_for_update().first())
    if farmer is None:
        raise HTTPException(404, 'Farmer not found in this dairy')
    from ..services.farmer_contacts import require_unique_farmer_phone
    old_phone=farmer.phone or ''
    phone=require_unique_farmer_phone(db,did,body.phone,farmer_id=farmer_id,previous=old_phone)
    profile = (db.query(FarmerMasterProfile)
               .filter_by(dairy_id=did, farmer_id=farmer_id)
               .with_for_update().first())
    version = profile.version if profile else 1
    if body.expected_version != version:
        raise HTTPException(409, 'Farmer details changed. Reload before saving.')
    if body.center_id is not None and not db.query(DairyCenter.id).filter_by(
        dairy_id=did, id=body.center_id, active=True).first():
        raise HTTPException(404, 'Collection center not found')
    aadhaar_encrypted = encrypted_aadhaar(body)
    bank_encrypted = None
    normalized_bank = None
    if body.bank_details is not None:
        try:
            normalized_bank = validate_details(body.bank_details)
            _verify_saved_branch(db,did,body.bank_details,normalized_bank)
            bank_encrypted = encrypt_details(normalized_bank)
        except BankConfigurationError as exc:
            raise HTTPException(422, str(exc)) from exc
    encrypted_pan = None
    if body.pan:
        try:
            encrypted_pan = encrypt_details({'pan': body.pan})
        except BankConfigurationError as exc:
            raise HTTPException(503, str(exc)) from exc
    from ..services.kapat import at, start_for
    from ..services.farmer_term_kapat import open_day, save_term_changes, replace_dated, refresh_auto_bonus
    current_day=None
    if body.current_term_kapat or body.term_changes is not None:
        if ctx.membership.role!='OWNER' or not body.current_term_kapat:
            raise HTTPException(403,'Owner current-term agreement required')
        current_day=open_day(db,did)
    policy=at(db,did,current_day or start_for(db,did))
    if body.bakshis_mode is not None and policy and policy.has('bonus') and policy.bonus_mode!='MANUAL':
        raise HTTPException(409,'Bonus is calculated automatically from the approved dairy policy')
    _validate_rule_changes(db,ctx,body.rule_changes)
    _write_rule_changes(db,ctx,farmer_id,body.rule_changes)
    if body.ghasara is not None:
        if current_day:
            g=body.ghasara
            deduction=g.deduction_litres if g.enabled else Decimal(0)
            if deduction>=g.base_litres or (g.enabled and deduction<=0):
                raise HTTPException(422,'Invalid litre deduction')
            replace_dated(db,ctx,farmer_id,FarmerLitreGhasara,current_day,
                {'base_litres':g.base_litres,'deduction_litres':deduction},'farmer_ghasara_updated')
        else:save_ghasara(db,ctx,farmer_id,body.ghasara)
    if body.difference is not None:
        if current_day:
            replace_dated(db,ctx,farmer_id,FarmerMilkDifference,current_day,
                {'per_litre':body.difference.per_litre,'note':'Current term farmer agreement'},'milk_difference_set')
        else:save_profile_difference(db,ctx,farmer_id,body.difference)
    if body.term_changes is not None:save_term_changes(db,ctx,farmer_id,body.term_changes,current_day)
    old = {'center_id': farmer_center(db, did, farmer_id),
           'name': farmer.name, 'milk_category': profile.milk_category if profile else 'COW1',
           'version': version}
    farmer.name = body.name.strip()
    farmer.phone = phone
    if old_phone != phone:
        from .onboarding import deactivate_farmer_login
        deactivate_farmer_login(db,did,farmer_id)
    farmer.whatsapp_phone = (body.whatsapp_phone or '').strip() or None
    farmer.village = body.village.strip()
    if body.payout_method is not None:
        farmer.payout_method = body.payout_method
    if body.center_id is not None:
        if body.center_id != farmer.center_id:
            farmer.code = allocate_roll(db,did,body.center_id,farmer.code,exclude_id=farmer_id,
                                        reallocate_on_conflict=True)
        farmer.center_id=body.center_id
        assignment = db.query(CenterFarmer).filter_by(dairy_id=did, farmer_id=farmer_id).first()
        if assignment:
            assignment.center_id = body.center_id
        else:
            db.add(CenterFarmer(dairy_id=did, center_id=body.center_id, farmer_id=farmer_id))
    if profile is None:
        profile = FarmerMasterProfile(dairy_id=did, farmer_id=farmer_id, version=version)
        db.add(profile)
    profile.govt_farmer_id = body.government_farmer_id.strip()
    if body.bakshis_mode is not None:
        if ctx.membership.role != 'OWNER':
            raise HTTPException(403,'Owner permission required for bonus configuration')
        from ..models import FarmerBakshisRule,V3MilkCollection,V3MilkValuation
        latest=db.query(FarmerBakshisRule).filter_by(dairy_id=did,farmer_id=farmer_id).order_by(FarmerBakshisRule.effective_from.desc()).first()
        if (latest.mode if latest else 'NONE') != body.bakshis_mode:
            # Selecting a preference is independent of configuring a premium.
            # Keep the existing last-priced/finalized date guards.
            effective=next_profile_financial_date(db,did)
            last_priced=db.query(func.max(V3MilkCollection.collection_date)).join(V3MilkValuation,V3MilkValuation.collection_id==V3MilkCollection.id).filter(
                V3MilkCollection.dairy_id==did,V3MilkCollection.farmer_id==farmer_id).scalar()
            from ..models import ScanRow, ScanBatch
            last_legacy=db.query(func.max(ScanRow.collection_date)).join(ScanBatch).filter(
                ScanRow.dairy_id==did,ScanBatch.dairy_id==did,ScanRow.customer_id==farmer_id,
                ScanBatch.kind.in_(['milk','MILK_REGISTER']),ScanRow.approved.is_(True)).scalar()
            for priced_day in (last_priced,last_legacy):
                if priced_day and priced_day>=effective:effective=priced_day+timedelta(days=1)
            if latest and latest.effective_from>=effective:effective=latest.effective_from
            if latest and latest.effective_from==effective:latest.mode=body.bakshis_mode
            else: db.add(FarmerBakshisRule(dairy_id=did,farmer_id=farmer_id,effective_from=effective,mode=body.bakshis_mode))
            record_audit(db,did,ctx.user.id,'farmer_bakshis_mode_saved','customer',farmer_id,
                {'mode':body.bakshis_mode,'effective_from':str(effective)})
    profile.milk_category = body.milk_category
    from ..services.anamat_rules import schedule_anamat
    from ..services.kapat import at, start_for
    managed=at(db,did,start_for(db,did))
    anamat_changed=(body.anamat_override_changed or Decimal(str(profile.bachat_per_litre or 0))!=body.bachat_per_litre)
    schedule_anamat(db,ctx,farmer_id,profile,body.bachat_per_litre,
        current_term=(bool(current_day) and anamat_changed) or (body.anamat_apply_current_term and managed is None),
        force=body.anamat_override_changed,
        explicit_open_day=current_day if anamat_changed else None)
    profile.bachat_per_litre = body.bachat_per_litre
    if 'annual_interest_rate' in body.model_fields_set:
        profile.annual_interest_rate = body.annual_interest_rate
    if 'term_interest_rate' in body.model_fields_set:
        profile.term_interest_rate = body.term_interest_rate
    if current_day and body.auto_financial_effective:
        profile.financial_effective_from=current_day
    elif body.auto_financial_effective and body.financial_effective_from is None:
        profile.financial_effective_from = next_profile_financial_date(db,did)
    elif 'financial_effective_from' in body.model_fields_set:
        profile.financial_effective_from = body.financial_effective_from
    profile.verified = body.verified
    profile.version = version + 1
    if body.aadhaar_last4 is not None:
        profile.aadhaar_last4 = body.aadhaar_last4
    if aadhaar_encrypted:
        profile.aadhaar_encrypted = aadhaar_encrypted
        profile.aadhaar_last4 = body.aadhaar_number[-4:]
    if encrypted_pan is not None:
        profile.pan_encrypted = encrypted_pan
    if bank_encrypted:
        farmer.bank_details_encrypted = bank_encrypted
        remember_branch(db, did, normalized_bank)
    db.query(FarmerCowId).filter_by(dairy_id=did, farmer_id=farmer_id).delete(synchronize_session=False)
    db.flush()
    db.add_all(FarmerCowId(dairy_id=did, farmer_id=farmer_id, cow_id=cow_id)
               for cow_id in body.cow_ids)
    record_audit(db, did, ctx.user.id, 'owner_farmer_complete_updated', 'customer', farmer_id,
                 {'before': old, 'center_id': body.center_id,
                  'category': body.milk_category, 'verified': body.verified,
                  'version': profile.version, 'cow_id_count': len(body.cow_ids),
                  'pan_changed': encrypted_pan is not None,
                  'aadhaar_changed': aadhaar_encrypted is not None,
                  'bank_changed': bank_encrypted is not None,
                  'payout_method': farmer.payout_method})
    if current_day and anamat_changed:
        refresh_auto_bonus(db,ctx,farmer_id,current_day)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Farmer update conflicts with an existing record') from exc
    return {'id': farmer_id, 'code': farmer.code, 'name': farmer.name,
            'center_id': farmer_center(db, did, farmer_id), 'version': profile.version}


class FarmerContactUpdate(BaseModel):
    phone: str = Field(default='', max_length=20)
    whatsapp_phone: str | None = Field(default=None, max_length=20)
    village: str = Field(default='', max_length=100)


@router.put('/owner/farmers/{farmer_id}/contact')
def update_owner_farmer_contact(
    farmer_id: int, body: FarmerContactUpdate, ctx: Manage, db: Session = Depends(get_db)
):
    from ..services.farmer_contacts import lock_farmer_contacts, require_unique_farmer_phone
    lock_farmer_contacts(db,ctx.dairy.id)
    farmer = require_farmer_access(db, ctx, farmer_id)
    phone=require_unique_farmer_phone(db,ctx.dairy.id,body.phone,farmer_id=farmer_id,previous=farmer.phone or "")
    original = {'phone': farmer.phone or '', 'whatsapp_phone': farmer.whatsapp_phone or '',
                'village': farmer.village or ''}
    farmer.phone = phone
    if original["phone"] != phone:
        from .onboarding import deactivate_farmer_login
        deactivate_farmer_login(db,ctx.dairy.id,farmer_id)
    farmer.whatsapp_phone = (body.whatsapp_phone or '').strip() or None
    farmer.village = body.village.strip()
    record_audit(db, ctx.dairy.id, ctx.user.id, 'farmer_contact_updated', 'customer', farmer_id,
                 {'old': original, 'new': {'phone': farmer.phone,
                  'whatsapp_phone': farmer.whatsapp_phone or '', 'village': farmer.village}})
    db.commit()
    return {'id': farmer.id, 'phone': farmer.phone,
            'whatsapp_phone': farmer.whatsapp_phone or '', 'village': farmer.village}


@router.put('/farmer-profiles/{farmer_id}')
def update_farmer_profile(farmer_id:int,body:FarmerProfileUpdate,ctx:Manage,db:Session=Depends(get_db)):
    db.query(Dairy).filter_by(id=ctx.dairy.id).with_for_update().one()
    require_farmer_access(db,ctx,farmer_id)
    profile=db.query(FarmerMasterProfile).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).with_for_update().first()
    if profile is None:
        profile=FarmerMasterProfile(dairy_id=ctx.dairy.id,farmer_id=farmer_id)
        db.add(profile)
    profile.govt_farmer_id=body.government_farmer_id.strip()
    profile.milk_category=body.milk_category
    from ..services.anamat_rules import schedule_anamat
    schedule_anamat(db,ctx,farmer_id,profile,body.bachat_per_litre,current_term=body.anamat_apply_current_term)
    profile.bachat_per_litre=body.bachat_per_litre
    if 'annual_interest_rate' in body.model_fields_set:
        profile.annual_interest_rate=body.annual_interest_rate
    if 'term_interest_rate' in body.model_fields_set:
        profile.term_interest_rate=body.term_interest_rate
    if 'financial_effective_from' in body.model_fields_set:
        profile.financial_effective_from=body.financial_effective_from
    profile.verified=body.verified
    if body.aadhaar_last4 is not None: profile.aadhaar_last4=body.aadhaar_last4
    aadhaar_encrypted=encrypted_aadhaar(body)
    if aadhaar_encrypted:
        profile.aadhaar_encrypted=aadhaar_encrypted
        profile.aadhaar_last4=body.aadhaar_number[-4:]
    if body.pan:
        try: profile.pan_encrypted=encrypt_details({'pan':body.pan})
        except BankConfigurationError as exc: raise HTTPException(503,str(exc)) from exc
    db.query(FarmerCowId).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).delete(synchronize_session=False)
    db.flush()
    for id_value in body.cow_ids:
        db.add(FarmerCowId(dairy_id=ctx.dairy.id,farmer_id=farmer_id,cow_id=id_value))
    record_audit(db,ctx.dairy.id,ctx.user.id,'farmer_profile_updated','customer',farmer_id,
                 {'category':body.milk_category,'verified':body.verified,'cow_id_count':len(body.cow_ids)})
    db.commit()
    return farmer_profile(farmer_id,ctx,db)


@router.get('/banks/directory')
def bank_directory(ctx: Manage, db: Session = Depends(get_db)):
    # Recover metadata of existing accounts once, without changing the accounts.
    from ..models import DairyBankDirectoryState
    from ..services.bank_branches import backfill_saved_branches
    from ..services.banking import BankConfigurationError
    if db.get(DairyBankDirectoryState,ctx.dairy.id) is None:
        try:
            db.query(Dairy.id).filter_by(id=ctx.dairy.id).with_for_update().one()
            if db.get(DairyBankDirectoryState,ctx.dairy.id) is None:
                backfill_saved_branches(db,ctx.dairy.id,apply=True)
                db.add(DairyBankDirectoryState(dairy_id=ctx.dairy.id))
            db.commit()
        except (BankConfigurationError, IntegrityError):
            db.rollback()  # Existing cached branches remain available.
    # A complete bounded directory is required for unambiguous offline matching.
    rows = db.query(DairyBankBranch).filter_by(dairy_id=ctx.dairy.id).order_by(
        DairyBankBranch.ifsc).limit(1001).all()
    return {'complete': len(rows) <= 1000, 'branches': [
        {'bank_name': row.bank_name, 'branch_name': row.branch_name, 'ifsc': row.ifsc}
        for row in rows[:1000]]}


@router.get('/banks/catalog')
def shared_bank_catalog(ctx: Manage, q: str = Query('',max_length=100),
                        offset: int = Query(0,ge=0,le=1000000), db: Session = Depends(get_db)):
    from ..services.bank_catalog import search_catalog
    term=q.strip()
    if len(term)<2:
        return {'branches':[],'more':False}
    return search_catalog(db,term,offset)


@router.get('/banks/suggest')
def bank_suggestions(ctx:Manage,q:str=Query('',max_length=60),
                     bank_name:str=Query('',max_length=120),
                     branch:str=Query('',max_length=120),db:Session=Depends(get_db)):
    query=db.query(DairyBankBranch).filter_by(dairy_id=ctx.dairy.id)
    term=q.strip()
    if term:
        safe=term.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        query=query.filter(or_(DairyBankBranch.bank_name.ilike(safe,escape='\\'),
                               DairyBankBranch.branch_name.ilike(safe,escape='\\'),
                               DairyBankBranch.ifsc.ilike(safe,escape='\\')))
    if bank_name.strip():
        safe=bank_name.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        query=query.filter(DairyBankBranch.bank_name.ilike(safe,escape='\\'))
    if branch.strip():
        safe=branch.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        query=query.filter(DairyBankBranch.branch_name.ilike(safe,escape='\\'))
    rows=query.order_by(DairyBankBranch.bank_name,DairyBankBranch.branch_name).limit(20).all()
    return {'suggestions':[{'bank_name':x.bank_name,'branch_name':x.branch_name,'ifsc':x.ifsc} for x in rows]}


class BankBranchIn(BaseModel):
    bank_name: str=Field(min_length=2,max_length=120)
    branch_name: str=Field(default='',max_length=120)
    ifsc: str=Field(pattern=r'^[A-Z]{4}0[A-Z0-9]{6}$')


@router.post('/banks/suggest',status_code=201)
def save_bank_branch(body:BankBranchIn,ctx:Manage,db:Session=Depends(get_db)):
    row=db.query(DairyBankBranch).filter_by(dairy_id=ctx.dairy.id,ifsc=body.ifsc).first()
    if row is None:
        row=DairyBankBranch(dairy_id=ctx.dairy.id,ifsc=body.ifsc)
        db.add(row)
    row.bank_name=body.bank_name.strip();row.branch_name=body.branch_name.strip()
    db.commit()
    return {'bank_name':row.bank_name,'branch_name':row.branch_name,'ifsc':row.ifsc}


@router.get('/collector/register')
def collector_register(ctx: EcosystemDep,
                       collection_date: date,
                       shift: Literal['morning','evening'],
                       q: str = Query('',max_length=40),
                       cursor: str | None = Query(None,max_length=30),
                       limit: int = Query(50,ge=1,le=100),
                       db:Session=Depends(get_db)):
    """One bounded query for the mobile register, not N per-farmer requests."""
    if ctx.membership.role != 'COLLECTOR': raise HTTPException(403,'Collector only')
    center_id = assigned_center(db,ctx)
    from sqlalchemy import and_
    from ..models import V3MilkCollection, V3MilkQualityTest, V3MilkValuation
    locked = bool(db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id==ctx.dairy.id, BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=collection_date, BillingPeriod.end_date>=collection_date).first())
    query = db.query(Customer, V3MilkCollection, FarmerMasterProfile).join(
        CenterFarmer, and_(CenterFarmer.farmer_id==Customer.id,
                           CenterFarmer.dairy_id==ctx.dairy.id,
                           CenterFarmer.center_id==center_id)).outerjoin(
        FarmerMasterProfile, and_(FarmerMasterProfile.farmer_id==Customer.id,
                                  FarmerMasterProfile.dairy_id==ctx.dairy.id)).outerjoin(
        V3MilkCollection,and_(V3MilkCollection.dairy_id==ctx.dairy.id,
                              V3MilkCollection.farmer_id==Customer.id,
                              V3MilkCollection.collection_date==collection_date,
                              V3MilkCollection.shift==shift)).filter(
        Customer.dairy_id==ctx.dairy.id,Customer.active.is_(True))
    term=q.strip().translate(str.maketrans('०१२३४५६७८९','0123456789'))
    if term:
        if term.isascii() and term.isdigit():
            query=query.filter(Customer.code==term)
        else:
            query=query.filter(or_(Customer.code.ilike(term+'%'), Customer.name.ilike(term+'%')))
    if cursor: query=query.filter(Customer.code>cursor)
    rows=query.order_by(Customer.code).limit(limit+1).all()
    more=len(rows)>limit; rows=rows[:limit]
    ids=[c.id for _,c,_ in rows if c]
    quality={r.collection_id:r for r in db.query(V3MilkQualityTest).filter(V3MilkQualityTest.dairy_id==ctx.dairy.id,V3MilkQualityTest.collection_id.in_(ids)).all()} if ids else {}
    valuation={r.collection_id:r for r in db.query(V3MilkValuation).filter(V3MilkValuation.dairy_id==ctx.dairy.id,V3MilkValuation.collection_id.in_(ids)).all()} if ids else {}
    return {'center_id':center_id,'shift':shift,'collection_date':str(collection_date),'locked':locked,
            'rows':[{'id':f.id,'code':f.code,'name':f.name,
                     'milk_category':p.milk_category if p else 'COW1',
                     'collection_id':c.id if c else None,
                     'litres':str(c.quantity_litres) if c else None,
                     'collector_fat':str(c.collector_fat) if c and c.collector_fat is not None else None,
                     'collector_snf':str(c.collector_snf) if c and c.collector_snf is not None else None,
                     'version':c.version if c else None,
                     'created_at':c.created_at.isoformat() if c and c.created_at else None,
                     'status':c.state if c else 'EMPTY',
                     'milk_type':c.milk_type if c else ('buffalo' if p and p.milk_category=='BUFFALO' else 'cow'),
                     'editable':not locked and (not c or (c.state=='RECEIVED' and c.collector_id==ctx.user.id and c.delivery_state!='SENT' and not c.pending_review and c.settled_bill_id is None)),
                     'fat':str(quality[c.id].fat) if c and c.id in quality else (str(c.collector_fat) if c and c.collector_fat is not None else None),
                     'snf':str(quality[c.id].snf) if c and c.id in quality else (str(c.collector_snf) if c and c.collector_snf is not None else None),
                     'rate':str(valuation[c.id].rate_per_litre) if c and c.id in valuation else None,
                     'amount':str(valuation[c.id].amount) if c and c.id in valuation else None} for f,c,p in rows],
            'next_cursor':rows[-1][0].code if more else None}


@router.get('/collector/feed-products')
def collector_feed_products(ctx:EcosystemDep,db:Session=Depends(get_db)):
    if ctx.membership.role!='COLLECTOR': raise HTTPException(403,'Collector role required')
    assigned_center(db,ctx)
    from ..models import FeedProduct
    from ..services.feed_preferences import recent_product_counts
    counts=recent_product_counts(db,ctx.dairy.id)
    rows=db.query(FeedProduct).filter_by(dairy_id=ctx.dairy.id,active=True).order_by(FeedProduct.product_name).all()
    rows.sort(key=lambda p:(-counts.get(p.id,0),p.product_name,p.id))
    return {'products':[{'id':x.id,'name':x.product_name,'unit':x.unit,
                         'price':str(x.selling_price),'available':str(x.stock_quantity),'low_stock':x.stock_quantity<=x.low_stock_threshold,'sales_count':counts.get(x.id,0)} for x in rows]}


@router.post('/collector/feed-sales',status_code=201)
def collector_feed_sale(body:FeedSaleIn,
                        ctx:EcosystemDep,db:Session=Depends(get_db)):
    if ctx.membership.role!='COLLECTOR': raise HTTPException(403,'Collector role required')
    require_farmer_access(db,ctx,body.customer_id)
    from ..services.feed_inventory import FeedInventoryService,FeedInventoryError,payload_fingerprint
    values=body.model_dump()
    # Even a stale installed collector or previously queued payload cannot send a receipt.
    # Keep the original fingerprint so old idempotency keys still replay safely.
    values["auto_notify"]=False
    try:
        sale, created=FeedInventoryService(db,ctx.dairy.id,ctx.user.id).sell(
            values,payload_fingerprint(body.model_dump(mode='json')),allow_price_override=False)
        db.commit()
    except FeedInventoryError as exc:
        db.rollback();raise HTTPException(exc.status_code,str(exc)) from exc
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Feed sale conflicts with existing transaction') from exc
    return {'created':created,'sale_id':sale.id,'total_amount':str(sale.total_amount)}


class CollectorFeedBatchIn(BaseModel):
    sales: list[FeedSaleIn] = Field(min_length=1, max_length=50)


@router.post('/collector/feed-sales/batch')
def collector_feed_sales_batch(body: CollectorFeedBatchIn, ctx: EcosystemDep,
                              db: Session = Depends(get_db)):
    """Idempotent, partial-success batch for feed sales queued by offline collectors."""
    if ctx.membership.role != 'COLLECTOR':
        raise HTTPException(403, 'Collector role required')
    assigned_center(db, ctx)
    from ..services.feed_inventory import FeedInventoryService, FeedInventoryError, payload_fingerprint
    results = []
    keys = [sale.idempotency_key for sale in body.sales]
    if len(keys) != len(set(keys)):
        raise HTTPException(422, 'Each feed sale needs a unique idempotency key')
    for sale_body in body.sales:
        result = {'idempotency_key': sale_body.idempotency_key, 'customer_id': sale_body.customer_id}
        try:
            require_farmer_access(db, ctx, sale_body.customer_id)
            sale, created = FeedInventoryService(db, ctx.dairy.id, ctx.user.id).sell(
                {**sale_body.model_dump(), "auto_notify": False}, payload_fingerprint(sale_body.model_dump(mode='json')),
                allow_price_override=False)
            db.commit()
            result.update(state='confirmed', created=created, sale_id=sale.id,
                          total_amount=str(sale.total_amount))
        except HTTPException as exc:
            db.rollback()
            result.update(state='conflict' if exc.status_code in (403, 404, 409) else 'invalid',
                          status_code=exc.status_code, error=str(exc.detail))
        except FeedInventoryError as exc:
            db.rollback()
            result.update(state='conflict' if exc.status_code in (409, 403, 404) else 'invalid',
                          status_code=exc.status_code, error=str(exc))
        except IntegrityError:
            db.rollback()
            result.update(state='conflict', status_code=409, error='Feed sale conflicts with an existing transaction')
        results.append(result)
    return {'results': results,
            'confirmed': sum(x.get('state') == 'confirmed' for x in results),
            'needs_review': sum(x.get('state') != 'confirmed' for x in results)}


@router.get('/owner/quality-grid')
def owner_quality_grid(
    ctx: EcosystemDep,
    collection_date: date,
    shift: Literal['morning', 'evening'],
    center_id: int | None = Query(default=None, ge=1),
    q: str = Query('', max_length=40),
    only_pending: bool = False,
    cursor: int | None = Query(None, ge=1),
    limit: int = Query(80, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """A bounded, center-scoped owner grid in one query; no per-row API calls."""
    if ctx.membership.role not in ('OWNER', 'MANAGER', 'TESTER'):
        raise HTTPException(403, 'Quality testing role required')
    from sqlalchemy import and_
    from ..models import V3MilkCollection, V3MilkQualityTest, V3MilkValuation
    if center_id is not None and not db.query(DairyCenter.id).filter_by(
        dairy_id=ctx.dairy.id, id=center_id, active=True
    ).first():
        raise HTTPException(404, 'Center not found')
    qry = db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation).join(
        Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                       Customer.dairy_id == ctx.dairy.id)
    ).outerjoin(
        V3MilkQualityTest,
        and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
             V3MilkQualityTest.dairy_id == ctx.dairy.id)
    ).outerjoin(
        V3MilkValuation,
        and_(V3MilkValuation.collection_id == V3MilkCollection.id,
             V3MilkValuation.dairy_id == ctx.dairy.id)
    ).filter(
        V3MilkCollection.dairy_id == ctx.dairy.id,
        V3MilkCollection.collection_date == collection_date,
        V3MilkCollection.shift == shift,
    )
    if center_id is not None:
        qry = qry.filter(V3MilkCollection.center_id == center_id)
    if only_pending:
        qry = qry.filter(V3MilkCollection.state == 'RECEIVED')
    term = q.strip()
    if term:
        qry = qry.filter(or_(Customer.code.ilike(term + '%'), Customer.name.ilike(term + '%')))
    if cursor:
        qry = qry.filter(V3MilkCollection.id < cursor)
    result = qry.order_by(V3MilkCollection.id.desc()).limit(limit + 1).all()
    has_more = len(result) > limit
    result = result[:limit]
    from ..services.quantity_alerts import three_day_baselines, warning_for
    baselines = three_day_baselines(db, ctx.dairy.id, collection_date,
                                   [row[0].farmer_id for row in result], shift=shift)
    return {
        'rows': [{
            'id': col.id, 'farmer_id': farmer.id, 'code': farmer.code,
            'name': farmer.name, 'center_id': col.center_id,
            'litres': str(col.quantity_litres), 'status': col.state,
            'version': col.version, 'milk_type': col.milk_type,
            'fat': str(test.fat) if test else None,
            'snf': str(test.snf) if test else None,
            'rate': str(value.rate_per_litre) if value else None,
            'amount': str(value.amount) if value else None,
            'quantity_warning': warning_for(baselines.get((farmer.id, col.milk_type, col.shift)), col.quantity_litres),
        } for col, farmer, test, value in result],
        'next_cursor': result[-1][0].id if has_more else None,
    }


@router.post('/collector/scan-preview')
async def collector_scan_preview(
    ctx: EcosystemDep,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Extract a milk photo into *review-only* suggestions for this collector's center.

    Nothing here creates a collection or posts a financial amount. No cross-center
    farmer data is returned. The UI must explicitly review and save each row.
    """
    from starlette.concurrency import run_in_threadpool
    from ..services.ocr import OCRService, OCRProviderError
    if ctx.membership.role != 'COLLECTOR':
        raise HTTPException(403, 'Collector only')
    center_id = assigned_center(db, ctx)
    if (file.content_type not in ('image/png', 'image/jpeg') or
            not (file.filename or '').lower().endswith(('.png', '.jpg', '.jpeg'))):
        raise HTTPException(400, 'JPG or PNG required')
    db.rollback()  # Do not hold a connection during upload/OCR.
    if not _COLLECTOR_OCR_SLOT.acquire(blocking=False):
        raise HTTPException(503, 'Photo scanning busy; retry shortly', headers={'Retry-After':'5'})
    try:
        image = await file.read(8 * 1024 * 1024 + 1)
        if not image or len(image) > 8 * 1024 * 1024:
            raise HTTPException(413, 'Image must be under 8 MB')
        service = OCRService()
        result = await run_in_threadpool(service.recognize, image, [], 'MILK_REGISTER')
    except OCRProviderError as exc:
        raise HTTPException(503, str(exc)) from exc
    finally:
        _COLLECTOR_OCR_SLOT.release()
    if ctx.membership.role != 'COLLECTOR' or assigned_center(db, ctx) != center_id:
        raise HTTPException(409, 'Collector assignment changed; retry scan')
    structured = result.get('structured_extraction') or {}
    entries = structured.get('extracted_rows') or []
    if not isinstance(entries, list):
        raise HTTPException(422, 'OCR did not produce milk register rows')
    center_farmers = db.query(Customer.code, Customer.id).join(
        CenterFarmer, CenterFarmer.farmer_id == Customer.id
    ).filter(
        Customer.dairy_id == ctx.dairy.id,
        CenterFarmer.dairy_id == ctx.dairy.id,
        CenterFarmer.center_id == center_id,
        Customer.active.is_(True),
    ).all()
    permitted = {str(code).strip(): farmer_id for code, farmer_id in center_farmers}

    def scalar(value):
        if isinstance(value, dict):
            return value.get('value')
        return value

    def confidence(value):
        if isinstance(value, dict) and value.get('confidence') is not None:
            return float(value['confidence'])
        return None

    preview = []
    unmatched = 0
    for raw in entries[:200]:
        if not isinstance(raw, dict):
            continue
        code = str(scalar(raw.get('customer_code')) or '').strip()
        if code not in permitted:
            unmatched += 1
            continue
        quantity_obj = raw.get('quantity_litres')
        if quantity_obj is None:
            quantity_obj = raw.get('quantity')
        amount = scalar(quantity_obj)
        try:
            val = Decimal(str(amount))
            valid = val.is_finite() and val > 0
        except (ValueError, TypeError, ArithmeticError):
            val, valid = None, False
        score = confidence(quantity_obj)
        preview.append({
            'farmer_id': permitted[code], 'code': code,
            'litres': str(val) if valid else None,
            'needs_review': not valid or (valid and val > 200) or score is None or score < 0.9,
            'confidence': score,
        })
    return {
        'provider': result.get('provider'), 'rows': preview,
        'unmatched_count': unmatched,
        'total_extracted': len(entries),
        'note': 'Review every suggestion. No entries have been saved.',
    }


@router.get('/farmer/profile-summary')
def farmer_self_profile(ctx: EcosystemDep, db: Session = Depends(get_db)):
    """Limited public-to-self profile: never return Aadhaar, PAN, or bank numbers."""
    from ..models import V3FarmerLogin
    if ctx.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer only')
    link = db.query(V3FarmerLogin).filter_by(dairy_id=ctx.dairy.id, user_id=ctx.user.id).first()
    if not link:
        raise HTTPException(403, 'Farmer account not linked')
    farmer = db.query(Customer).filter_by(dairy_id=ctx.dairy.id, id=link.farmer_id, active=True).first()
    if not farmer:
        raise HTTPException(404, 'Farmer not found')
    profile = db.query(FarmerMasterProfile).filter_by(dairy_id=ctx.dairy.id, farmer_id=farmer.id).first()
    cows = db.query(FarmerCowId.cow_id).filter_by(dairy_id=ctx.dairy.id, farmer_id=farmer.id).all()
    from ..services.anamat_rules import current_anamat_rate
    return {
        'code': farmer.code, 'name': farmer.name,
        'government_farmer_id': profile.govt_farmer_id if profile else '',
        'milk_category': profile.milk_category if profile else 'COW1',
        'bachat_per_litre': str(current_anamat_rate(db,ctx.dairy.id,farmer.id,profile)),
        'cow_ids': [c[0] for c in cows],
        'verified': bool(profile.verified) if profile else False,
    }
