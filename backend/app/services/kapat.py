"""Versioned basic policies. No version = preserve every legacy calculation."""
from datetime import timedelta
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from fastapi import HTTPException
from sqlalchemy import func
from ..models import DairyKapatVersion, DairyRuleAccess, BillingPeriod, FarmerAnamatRule, FarmerMasterProfile

BASIC_KEYS = ('anamat', 'difference', 'interest', 'bonus', 'quantity', 'advance', 'digital')
ZERO = Decimal(0)


class KapatSpec(BaseModel):
    enabled: list[Literal['anamat','difference','interest','bonus','quantity','advance','digital']] = Field(default_factory=list, max_length=7)
    anamat_rate: Decimal = Field(default=ZERO, ge=0, le=100, decimal_places=4)
    anamat_distribution: str = Field(default='', max_length=300)
    bonus_rate: Decimal = Field(default=ZERO, ge=0, le=100, decimal_places=4)
    bonus_mode: Literal['AUTO_ANAMAT','MANUAL','ALL_IMMEDIATE','ALL_DEFERRED'] = 'AUTO_ANAMAT'
    chart_basis: Literal['BASE','GROSS'] = 'BASE'
    interest_rate: Decimal = Field(default=ZERO, ge=0, le=100, decimal_places=4)
    interest_basis: Literal['ANNUAL','PER_TERM'] = 'ANNUAL'
    interest_method: Literal['SIMPLE','REDUCING_BALANCE'] = 'REDUCING_BALANCE'
    day_count: Literal['ACTUAL_365','ACTUAL_360'] = 'ACTUAL_365'

    @model_validator(mode='after')
    def valid(self):
        if len(set(self.enabled)) != len(self.enabled):
            raise ValueError('Duplicate basic rule')
        return self

    def has(self, key):
        return key in self.enabled

    def bonus_choice(self, anamat, manual='NONE'):
        if not self.has('bonus'):
            return 'NONE'
        if self.bonus_mode == 'AUTO_ANAMAT':
            return 'DEFERRED' if anamat > 0 else 'IMMEDIATE'
        if self.bonus_mode == 'MANUAL':
            return manual
        return 'IMMEDIATE' if self.bonus_mode == 'ALL_IMMEDIATE' else 'DEFERRED'


class KapatBook:
    def __init__(self, db, did):
        self.rows = [(r.effective_from, KapatSpec.model_validate(r.definition))
                     for r in db.query(DairyKapatVersion).filter_by(dairy_id=did)
                     .order_by(DairyKapatVersion.effective_from, DairyKapatVersion.id)]

    def at(self, day):
        return next((spec for start, spec in reversed(self.rows) if start <= day), None)


def at(db, did, day):
    row = db.query(DairyKapatVersion).filter_by(dairy_id=did).filter(
        DairyKapatVersion.effective_from <= day).order_by(
        DairyKapatVersion.effective_from.desc(), DairyKapatVersion.id.desc()).first()
    return KapatSpec.model_validate(row.definition) if row else None


def start_for(db, did, initial=False):
    from .platform_remittance import india_today
    from .settlements import term_for
    start, end = term_for(india_today())
    day = start if initial else end + timedelta(days=1)
    last = db.query(func.max(BillingPeriod.end_date)).filter_by(dairy_id=did,status='FINALIZED').scalar()
    if last and last >= day:
        day = term_for(last)[1] + timedelta(days=1)
    if not initial:
        from ..models import V3MilkCollection, V3MilkValuation, ScanRow, ScanBatch
        priced=db.query(func.max(V3MilkCollection.collection_date)).join(V3MilkValuation,
            V3MilkValuation.collection_id==V3MilkCollection.id).filter(V3MilkCollection.dairy_id==did).scalar()
        legacy=db.query(func.max(ScanRow.collection_date)).join(ScanBatch).filter(
            ScanRow.dairy_id==did,ScanBatch.kind.in_(['milk','MILK_REGISTER']),ScanRow.approved.is_(True)).scalar()
        latest=max([date for date in (priced,legacy) if date] or [day-timedelta(days=1)])
        if latest>=day:day=term_for(latest)[1]+timedelta(days=1)
    return day


def pending(db, did):
    row = db.get(DairyRuleAccess,did)
    return bool(row and row.onboarding and not row.onboarding.get('ready'))


def require_ready(db, did):
    if pending(db,did):
        raise HTTPException(409,'Dairy setup is pending. Ask the platform administrator to approve billing configuration.')


def managed_anamat(spec, day, agreements, profile):
    if not spec.has('anamat'):
        return ZERO
    agreement = next((r for r in reversed(agreements) if r.effective_from <= day), None)
    if agreement is not None:
        return Decimal(agreement.per_litre)
    if not agreements and profile and profile.bachat_per_litre > 0 and (
            not profile.financial_effective_from or profile.financial_effective_from <= day):
        return Decimal(profile.bachat_per_litre)
    return spec.anamat_rate


def anamat_for_farmer(db, did, fid, day, spec):
    if not spec.has('anamat'):
        return ZERO
    agreements = db.query(FarmerAnamatRule).filter_by(dairy_id=did,farmer_id=fid).order_by(FarmerAnamatRule.effective_from).all()
    profile = db.query(FarmerMasterProfile).filter_by(dairy_id=did,farmer_id=fid).first()
    return managed_anamat(spec, day, agreements, profile)


def interest_for(spec, *, principal, outstanding, override, days, duration):
    if not spec.has('interest'):
        return ZERO
    basis = principal if spec.interest_method == 'SIMPLE' else outstanding
    if override is not None or spec.interest_basis == 'PER_TERM':
        return basis * (override if override is not None else spec.interest_rate) / 100 * days / duration
    return basis * spec.interest_rate / 100 * days / (360 if spec.day_count == 'ACTUAL_360' else 365)


def check_custom_conflicts(db, did, spec, day):
    """Do not activate two overlapping implementations of a basic calculation."""
    from ..models import DairyRuleVersion
    mapping = {'ANAMAT':'anamat','QUANTITY':'quantity','RATE':'bonus'}
    active = {}
    for row in db.query(DairyRuleVersion).filter_by(dairy_id=did,status='ACTIVE').order_by(
            DairyRuleVersion.effective_from,DairyRuleVersion.revision):
        if row.effective_from <= day:
            active[row.rule_key] = row
        elif row.definition.get('enabled') and spec.has(mapping.get(row.definition.get('kind'))):
            raise HTTPException(409,'A scheduled custom rule overlaps an enabled basic rule. Review it first.')
    for row in active.values():
        if row.definition.get('enabled') and spec.has(mapping.get(row.definition.get('kind'))):
            raise HTTPException(409,'Custom rule '+row.definition['name']+' overlaps an enabled basic rule. Keep only one implementation.')
