"""Versioned basic policies. No version = preserve every legacy calculation."""
from datetime import timedelta
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from fastapi import HTTPException
from sqlalchemy import func
from ..models import DairyKapatVersion, DairyRuleAccess, BillingPeriod, FarmerAnamatRule, FarmerMasterProfile, DairyKapatFarmerCarry

BASIC_KEYS = ('anamat', 'difference', 'interest', 'bonus', 'quantity', 'advance', 'digital')
ZERO = Decimal(0)


class KapatSpec(BaseModel):
    enabled: list[Literal['anamat','difference','interest','bonus','quantity','advance','digital']] = Field(default_factory=list, max_length=7)
    # Migration-only compatibility for already-approved custom rules. Not a second basic rule.
    legacy_passthrough: list[Literal['anamat','bonus','quantity']] = Field(default_factory=list,max_length=3)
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
        if len(set(self.legacy_passthrough)) != len(self.legacy_passthrough) or set(self.enabled) & set(self.legacy_passthrough):
            raise ValueError('Legacy compatibility and basic rule cannot both be selected')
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
        self.db,self.did=db,did
        self._carry=None
        self.rows = [(r.effective_from, KapatSpec.model_validate(r.definition))
                     for r in db.query(DairyKapatVersion).filter_by(dairy_id=did)
                     .order_by(DairyKapatVersion.effective_from, DairyKapatVersion.id)]

    def carries(self,fid,day):
        if self._carry is None:
            from collections import defaultdict
            self._carry=defaultdict(list)
            for row in self.db.query(DairyKapatFarmerCarry).filter_by(dairy_id=self.did).order_by(DairyKapatFarmerCarry.effective_from):
                self._carry[row.farmer_id].append(row)
        return next((row for row in reversed(self._carry[fid]) if row.effective_from<=day),None)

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
    start, end = term_for(india_today(),db,did)
    day = start if initial else end + timedelta(days=1)
    last = db.query(func.max(BillingPeriod.end_date)).filter_by(dairy_id=did,status='FINALIZED').scalar()
    if last and last >= day:
        day = term_for(last,db,did)[1] + timedelta(days=1)
    # A first setup may be approved after the owner has started recording milk.
    # Never apply new valuation rules retroactively to already priced entries.
    from ..models import V3MilkCollection, V3MilkValuation, ScanRow, ScanBatch
    priced=db.query(func.max(V3MilkCollection.collection_date)).join(V3MilkValuation,
        V3MilkValuation.collection_id==V3MilkCollection.id).filter(V3MilkCollection.dairy_id==did).scalar()
    legacy=db.query(func.max(ScanRow.collection_date)).join(ScanBatch).filter(
        ScanRow.dairy_id==did,ScanBatch.kind.in_(['milk','MILK_REGISTER']),ScanRow.approved.is_(True)).scalar()
    latest=max([date for date in (priced,legacy) if date] or [day-timedelta(days=1)])
    if latest>=day:day=term_for(latest,db,did)[1]+timedelta(days=1)
    return day


def pending(db, did):
    row = db.get(DairyRuleAccess,did)
    return bool(row and row.onboarding and not row.onboarding.get('ready'))


def onboarding_repair_evidence(db, did):
    """A stale flag can be repaired only from the original explicit approval.
    An active rate chart alone or an ordinary saved draft is never approval.
    """
    from ..models import AuditLog, MilkRateChart
    access = db.get(DairyRuleAccess,did)
    config = access.onboarding if access and access.onboarding else {}
    if config.get('ready') or not config:
        return None
    # A previously recorded complete approval is sufficient only if the
    # original published version, actor and chart are still verifiable.
    events=db.query(AuditLog).filter_by(dairy_id=did,action='KAPAT_PUBLISH',
        entity_type='dairy',entity_id=str(did)).order_by(AuditLog.id.desc()).all()
    for event in events:
        details=event.details or {}
        if not details.get('version_id'):
            continue
        version=db.query(DairyKapatVersion).filter_by(dairy_id=did,id=details['version_id']).first()
        if not version or not version.approval_note.strip() or event.user_id!=version.approved_by or details.get('approval_note')!=version.approval_note:
            continue
        known=(config.get('version_id')==version.id and config.get('chart_id') and
            config.get('approved_by')==version.approved_by and config.get('approval_note')==version.approval_note)
        explicit=details.get('setup_confirmed') is True and (details.get('owner_confirmed') is True or details.get('initial_admin_approved') is True) and details.get('chart_id')
        chart_id=config.get('chart_id') if known else details.get('chart_id') if explicit else None
        # Older onboarding publishes did not log the chart id; only recover
        # when that dairy's unique audited setup chart matches the approval date.
        if not chart_id and not config.get('version_id'):
            setup_charts=db.query(MilkRateChart).filter_by(dairy_id=did,purpose='PURCHASE',effective_from=version.effective_from).all()
            audited={str(a.entity_id) for a in db.query(AuditLog).filter_by(dairy_id=did,action='KAPAT_ONBOARDING_CHART',entity_type='milk_rate_chart').all() if a.user_id==event.user_id and a.id<event.id}
            candidates=[c for c in setup_charts if str(c.id) in audited and c.status in ('ACTIVE','RETIRED')]
            if len(candidates)==1 and not details.get('setup_confirmed') is False:
                chart_id=candidates[0].id
        if not chart_id:
            continue
        chart=db.query(MilkRateChart).filter_by(dairy_id=did,id=chart_id,purpose='PURCHASE').first()
        if chart and chart.status in ('ACTIVE','RETIRED'):
            return {**config,'version_id':version.id,'chart_id':chart.id,'approved_by':version.approved_by,
                    'approval_note':version.approval_note,'effective_from':str(version.effective_from)}
    return None


def repair_onboarding(db,did,actor):
    from .feed_inventory import lock_feed_writes
    from .audit import record_audit
    lock_feed_writes(db,did)
    if not pending(db,did):
        return False
    config = onboarding_repair_evidence(db,did)
    if not config:
        raise HTTPException(409,'No verified previous setup approval. Complete billing setup and publish it.')
    db.get(DairyRuleAccess,did).onboarding={**config,'ready':True}
    record_audit(db,did,actor,'KAPAT_ONBOARDING_REPAIR','dairy',did,{'version_id':config['version_id'],'chart_id':config['chart_id']})
    db.flush()
    return True


def require_ready(db, did, actor=None):
    if pending(db,did) and actor is not None and onboarding_repair_evidence(db,did):
        repair_onboarding(db,did,actor)
    if pending(db,did):
        raise HTTPException(409,'Dairy setup is pending. Ask the platform administrator to approve billing configuration.')


def carry_for(db,did,fid,day):
    return db.query(DairyKapatFarmerCarry).filter_by(dairy_id=did,farmer_id=fid).filter(
        DairyKapatFarmerCarry.effective_from<=day).order_by(DairyKapatFarmerCarry.effective_from.desc()).first()


def managed_anamat(spec, day, agreements, profile, *, carry=None, milk_type=None):
    if not spec.has('anamat'):
        return ZERO
    agreement = next((r for r in reversed(agreements) if r.effective_from <= day), None)
    if agreement is not None:
        return Decimal(agreement.per_litre)
    if carry is not None:
        buffalo=milk_type=='buffalo' or (milk_type is None and profile and profile.milk_category=='BUFFALO')
        return Decimal(carry.buffalo_rate if buffalo else carry.cow_rate)
    if not agreements and profile and profile.bachat_per_litre > 0 and (
            not profile.financial_effective_from or profile.financial_effective_from <= day):
        return Decimal(profile.bachat_per_litre)
    return spec.anamat_rate


def anamat_for_farmer(db, did, fid, day, spec, *, milk_type=None):
    if not spec.has('anamat'):
        return ZERO
    agreements = db.query(FarmerAnamatRule).filter_by(dairy_id=did,farmer_id=fid).order_by(FarmerAnamatRule.effective_from).all()
    profile = db.query(FarmerMasterProfile).filter_by(dairy_id=did,farmer_id=fid).first()
    return managed_anamat(spec, day, agreements, profile,carry=carry_for(db,did,fid,day),milk_type=milk_type)


def interest_for(spec, *, principal, outstanding, override, days, duration):
    if not spec.has('interest'):
        return ZERO
    basis = principal if spec.interest_method == 'SIMPLE' else outstanding
    if override is not None or spec.interest_basis == 'PER_TERM':
        return basis * (override if override is not None else spec.interest_rate) / 100 * days / duration
    return basis * spec.interest_rate / 100 * days / (360 if spec.day_count == 'ACTUAL_360' else 365)


def check_custom_conflicts(db, did, spec, day, retiring=()):
    """Do not activate two overlapping implementations of a basic calculation."""
    from ..models import DairyRuleVersion
    mapping = {'ANAMAT':'anamat','QUANTITY':'quantity','RATE':'bonus'}
    active = {}
    future = {}
    for row in db.query(DairyRuleVersion).filter_by(dairy_id=did,status='ACTIVE').order_by(
            DairyRuleVersion.effective_from,DairyRuleVersion.revision):
        if row.rule_key in retiring:continue
        if row.effective_from <= day:
            active[row.rule_key] = row
        else:
            future[(row.rule_key,row.effective_from)] = row
    for row in [*active.values(),*future.values()]:
        if row.definition.get('enabled') and spec.has(mapping.get(row.definition.get('kind'))):
            raise HTTPException(409,'Custom rule '+row.definition['name']+' overlaps an enabled basic rule. Keep only one implementation.')

def interest_display(db,did,day):
    """Exactly the stored effective dairy percentage and period."""
    spec=at(db,did,day)
    if spec is not None:
        return {'rate':str(spec.interest_rate if spec.has('interest') else ZERO),
            'basis':spec.interest_basis,'enabled':spec.has('interest')}
    from .kapat_migration import policy_at
    policy=policy_at(db,did,day)
    return {'rate':str(policy.annual_interest_rate if policy and policy.interest_enabled else ZERO),
        'basis':'ANNUAL','enabled':bool(policy and policy.interest_enabled)}
