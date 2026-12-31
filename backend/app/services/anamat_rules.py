"""Preserve the Anamat agreement for each milk date, including explicit zero."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func

from ..models import BillingPeriod, FarmerAnamatRule
from .audit import record_audit

LEGACY_START = date(1900, 1, 1)


def next_anamat_term(db, dairy_id):
    from .bakshis import today
    from .settlements import term_for
    first = term_for(today(),db,dairy_id)[1] + timedelta(days=1)
    frozen = db.query(func.max(BillingPeriod.end_date)).filter_by(
        dairy_id=dairy_id, status='FINALIZED').scalar()
    if frozen and frozen >= first:
        first = term_for(frozen,db,dairy_id)[1] + timedelta(days=1)
    return first


def schedule_anamat(db, ctx, farmer_id, profile, new_rate, *, current_term=False, force=False, explicit_open_day=None):
    """Called under the dairy/profile lock; never change an earlier agreement."""
    did = ctx.dairy.id
    old_rate = Decimal(str(profile.bachat_per_litre or 0))
    new_rate = Decimal(str(new_rate))
    if old_rate == new_rate and not current_term and not force:
        return
    rules = db.query(FarmerAnamatRule).filter_by(
        dairy_id=did, farmer_id=farmer_id).order_by(FarmerAnamatRule.effective_from).all()
    effective = next_anamat_term(db, did)
    from .kapat import at, start_for
    managed_start=start_for(db,did)
    if at(db,did,managed_start) is not None:effective=managed_start
    if current_term:
        from fastapi import HTTPException
        from .bakshis import today
        from .settlements import term_for
        if ctx.membership.role!='OWNER':
            raise HTTPException(403,'Owner permission required for current-term change')
        effective=explicit_open_day or term_for(today(),db,did)[0]
        if db.query(BillingPeriod.id).filter_by(dairy_id=did,status='FINALIZED').filter(
                BillingPeriod.end_date>=effective).first():
            raise HTTPException(409,'Cannot change Anamat for a finalized term')
    if not rules and old_rate > 0:
        old_day = profile.financial_effective_from or LEGACY_START
        if old_day < effective:
            db.add(FarmerAnamatRule(dairy_id=did, farmer_id=farmer_id,
                    effective_from=old_day, per_litre=old_rate))
    # A previously scheduled change may be replaced. With explicit current-term
    # agreement, record all superseded dates/rates in the audit.
    replaced=[]
    for pending in rules:
        if pending.effective_from >= effective and (explicit_open_day is None or pending.effective_from <= term_for(effective,db,did)[1]):
            replaced.append({'effective_from':str(pending.effective_from),'rate':str(pending.per_litre)})
            db.delete(pending)
    db.flush()
    db.add(FarmerAnamatRule(dairy_id=did, farmer_id=farmer_id,
            effective_from=effective, per_litre=new_rate))
    record_audit(db,did,ctx.user.id,'farmer_anamat_scheduled','customer',farmer_id,
                 {'old_rate':str(old_rate),'new_rate':str(new_rate),'effective_from':str(effective),'current_term_agreement_confirmed':current_term,'replaced_rules':replaced})
    return effective


def current_anamat_rate(db,dairy_id,farmer_id,profile):
    """Farmer-facing profile shows the active rule, never a future deduction."""
    from .bakshis import today
    from ..models import DairyFinancialPolicy
    day=today()
    from .kapat import at, anamat_for_farmer
    spec=at(db,dairy_id,day)
    if spec is not None and 'anamat' not in spec.legacy_passthrough:return anamat_for_farmer(db,dairy_id,farmer_id,day,spec)
    rules=db.query(FarmerAnamatRule).filter_by(dairy_id=dairy_id,farmer_id=farmer_id).order_by(FarmerAnamatRule.effective_from.desc()).all()
    active=next((rule for rule in rules if rule.effective_from<=day),None)
    if active is not None:
        return active.per_litre
    if not rules and profile and profile.bachat_per_litre>0 and (
            not profile.financial_effective_from or profile.financial_effective_from<=day):
        return profile.bachat_per_litre
    policy=db.query(DairyFinancialPolicy).filter(DairyFinancialPolicy.dairy_id==dairy_id,
        DairyFinancialPolicy.effective_from<=day,(DairyFinancialPolicy.effective_to.is_(None)|
        (DairyFinancialPolicy.effective_to>=day))).order_by(DairyFinancialPolicy.effective_from.desc()).first()
    if not policy or not policy.anamat_enabled:
        return Decimal('0')
    override=policy.anamat_buffalo_rate if profile and profile.milk_category=='BUFFALO' else policy.anamat_cow_rate
    return override if override is not None else policy.anamat_rate
