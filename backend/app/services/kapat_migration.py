"""Read-only migration planning; approval writes only next-term carry snapshots.

Existing agreements, loans, fees, configurable rules and their account balances
remain in their original tables. Only inherited Anamat needs a new snapshot:
creating a future legacy agreement would change the historical profile fallback.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json

from fastapi import HTTPException
from ..models import (Customer, FarmerMasterProfile, FarmerAnamatRule, FarmerBakshisRule,
    DairyFinancialPolicy, DairyBakshisRule, DairyKapatFarmerCarry,
    FarmerMilkDifference, FarmerLitreGhasara, Advance, PlatformFarmerFee,
    PlatformDairyPricing, DairyRuleVersion, DairyRuleAssignment, DairyRuleOverride)
from .kapat import KapatSpec, BASIC_KEYS, ZERO, at, pending


def migration_available(db,did,day):
    return (not pending(db,did) and at(db,did,day-timedelta(days=1)) is None and
        not db.query(DairyKapatFarmerCarry.farmer_id).filter_by(dairy_id=did).first())


def policy_at(db,did,day):
    return db.query(DairyFinancialPolicy).filter(DairyFinancialPolicy.dairy_id==did,
        DairyFinancialPolicy.effective_from<=day,(DairyFinancialPolicy.effective_to.is_(None) |
        (DairyFinancialPolicy.effective_to>=day))).order_by(DairyFinancialPolicy.effective_from.desc()).first()


def bonus_at(db,did,day):
    return db.query(DairyBakshisRule).filter_by(dairy_id=did).filter(
        DairyBakshisRule.effective_from<=day).order_by(DairyBakshisRule.effective_from.desc()).first()


def legacy_anamat(policy,agreements,profile,day,milk_type):
    """Match the legacy settlement precedence, including zero and future rows."""
    agreement=next((r for r in reversed(agreements) if r.effective_from<=day),None)
    if agreement is not None:return Decimal(agreement.per_litre)
    if not agreements and profile and Decimal(profile.bachat_per_litre or 0)>0 and (
        profile.financial_effective_from is None or profile.financial_effective_from<=day):
        return Decimal(profile.bachat_per_litre)
    if not policy or not policy.anamat_enabled:return ZERO
    rate=policy.anamat_buffalo_rate if milk_type=='buffalo' else policy.anamat_cow_rate
    return Decimal(rate if rate is not None else policy.anamat_rate)


def custom_compatibility(db,did,day,retiring=()):
    """Keep custom rules and their accounting intact, including future versions."""
    kinds={'ANAMAT':'anamat','RATE':'bonus','QUANTITY':'quantity'}
    rows=db.query(DairyRuleVersion).filter_by(dairy_id=did,status='ACTIVE').order_by(
        DairyRuleVersion.effective_from,DairyRuleVersion.revision).all()
    latest={r.rule_key:r for r in rows if r.effective_from<=day}
    future={(r.rule_key,r.effective_from):r for r in rows if r.effective_from>day}
    overlaps=defaultdict(set)
    for r in [*latest.values(),*future.values()]:
        if r.rule_key in retiring:continue
        key=kinds.get(r.definition.get('kind'))
        if key and r.definition.get('enabled'):overlaps[key].add(r.definition.get('name') or r.rule_key)
    return {k:sorted(names) for k,names in sorted(overlaps.items())}


def suggested_definition(db,did,day):
    legacy=policy_at(db,did,day)
    bonus=bonus_at(db,did,day)
    overlap=custom_compatibility(db,did,day)
    return KapatSpec(enabled=[key for key in BASIC_KEYS if key not in overlap],
        legacy_passthrough=list(overlap),
        anamat_rate=ZERO,
        bonus_rate=bonus.per_litre if bonus else ZERO,
        chart_basis=bonus.chart_basis if bonus else 'BASE',bonus_mode='MANUAL',
        interest_rate=legacy.annual_interest_rate if legacy and legacy.interest_enabled else ZERO,
        interest_method=legacy.interest_method if legacy else 'REDUCING_BALANCE',
        day_count=legacy.day_count_convention if legacy else 'ACTUAL_365')


def admin_migration_state(db,did,day):
    available=migration_available(db,did,day)
    return {'available':available,'suggestion':suggested_definition(db,did,day).model_dump(mode='json') if available else None,
        'custom_compatibility':custom_compatibility(db,did,day),
        'legacy_bonus_future':bool(db.query(DairyBakshisRule.id).filter_by(dairy_id=did).filter(DairyBakshisRule.effective_from>day).first())}


def prepare_migration(db,did,day,requested,*,retiring=(),replace_legacy_bonus=False):
    """Return canonical approved definition, snapshot operations and review summary.

    Never trust the client to set compatibility flags. On subsequent versions,
    retain only previously approved passthrough flags which were not replaced.
    """
    available=migration_available(db,did,day)
    previous=at(db,did,day)
    overlaps=custom_compatibility(db,did,day,retiring)
    bridge=[k for k in (overlaps if available else (previous.legacy_passthrough if previous else []))
            if k not in requested.enabled]
    spec=KapatSpec.model_validate({**requested.model_dump(),'legacy_passthrough':bridge,'anamat_rate':ZERO})
    if spec.has('bonus') and spec.bonus_mode=='AUTO_ANAMAT' and 'anamat' in bridge:
        raise HTTPException(409,'Anamat uses a custom rule. Keep the farmer-specific bonus types, or choose a common payout method.')
    if not available:
        # A v490-v492 dairy may have inherited a nonzero default. Freeze that
        # amount for existing farmers only; new farmers start at zero.
        operations=[]
        if previous and previous.has('anamat') and previous.anamat_rate>0 and spec.has('anamat'):
            from .kapat import managed_anamat
            agreements=defaultdict(list)
            carries=defaultdict(list)
            for r in db.query(FarmerAnamatRule).filter_by(dairy_id=did).order_by(FarmerAnamatRule.effective_from):
                agreements[r.farmer_id].append(r)
            for r in db.query(DairyKapatFarmerCarry).filter_by(dairy_id=did).order_by(DairyKapatFarmerCarry.effective_from):
                carries[r.farmer_id].append(r)
            profiles={r.farmer_id:r for r in db.query(FarmerMasterProfile).filter_by(dairy_id=did)}
            for f in db.query(Customer).filter_by(dairy_id=did).order_by(Customer.id):
                if any(r.effective_from<=day for r in agreements[f.id]+carries[f.id]):continue
                # Preserve the old default prior to any already scheduled
                # explicit agreement or carry-forward.
                cow=managed_anamat(previous,day,agreements[f.id],profiles.get(f.id),milk_type='cow')
                buffalo=managed_anamat(previous,day,agreements[f.id],profiles.get(f.id),milk_type='buffalo')
                if cow or buffalo:
                    operations.append((f.id,day,cow,buffalo))
        return spec,operations,None

    # The first cutover cannot silently drop a previously scheduled dairy-wide
    # policy. Farmer-specific future versions remain linked automatically.
    policy=policy_at(db,did,day)
    if ('anamat' not in bridge or spec.has('interest')) and (
        db.query(DairyFinancialPolicy.id).filter_by(dairy_id=did).filter(DairyFinancialPolicy.effective_from>day).first()
        or (policy and policy.effective_to is not None and policy.effective_to>=day)):
        raise HTTPException(409,'A legacy dairy financial policy changes after this cutover. Review the scheduled policy before migrating.')
    if 'bonus' not in bridge and not (spec.has('bonus') and replace_legacy_bonus) and db.query(DairyBakshisRule.id).filter_by(dairy_id=did).filter(DairyBakshisRule.effective_from>day).first():
        raise HTTPException(409,'A legacy dairy bonus rate is already scheduled after this cutover. Review that rate before migrating.')

    farmers=db.query(Customer).filter_by(dairy_id=did).order_by(Customer.id).all()
    profiles={r.farmer_id:r for r in db.query(FarmerMasterProfile).filter_by(dairy_id=did)}
    def indexed(model,key):
        result=defaultdict(list)
        for row in db.query(model).filter_by(dairy_id=did).order_by(model.effective_from,model.id):
            result[getattr(row,key)].append(row)
        return result
    agreements=indexed(FarmerAnamatRule,'farmer_id')
    bonuses=indexed(FarmerBakshisRule,'farmer_id')
    differences=indexed(FarmerMilkDifference,'customer_id')
    quantities=indexed(FarmerLitreGhasara,'customer_id')
    fees=indexed(PlatformFarmerFee,'customer_id')
    loans=defaultdict(list)
    for adv in db.query(Advance).filter_by(dairy_id=did).order_by(Advance.id):
        loans[adv.customer_id].append(adv)
    def latest(rows):
        return next((r for r in reversed(rows) if r.effective_from<=day),None)
    operations=[]; fingerprints=[]; modes=Counter(); proposed=Counter(); counts=Counter()
    old_bonus=bonus_at(db,did,day)
    old_pricing=db.query(PlatformDairyPricing).filter_by(dairy_id=did).filter(PlatformDairyPricing.effective_from<=day,PlatformDairyPricing.accepted_at.isnot(None)).order_by(PlatformDairyPricing.effective_from.desc()).first()
    for farmer in farmers:
        fid=farmer.id; profile=profiles.get(fid); rules=agreements[fid]
        cow=legacy_anamat(policy,rules,profile,day,'cow')
        buffalo=legacy_anamat(policy,rules,profile,day,'buffalo')
        counts['active']+=int(bool(farmer.active))
        counts['anamat']+=int(cow>0 or buffalo>0)
        counts['anamat_zero']+=int(cow==0 and buffalo==0)
        counts['explicit_anamat']+=int(latest(rules) is not None)
        # Preserve effective inherited rates even when the new default differs.
        # Explicit agreement rows are reused and win over the carry snapshot.
        if latest(rules) is None:
            operations.append((fid,day,cow,buffalo))
            if (not rules and profile and profile.financial_effective_from and
                profile.financial_effective_from>day and Decimal(profile.bachat_per_litre or 0)>0):
                value=Decimal(profile.bachat_per_litre)
                operations.append((fid,profile.financial_effective_from,value,value))
        bonus=latest(bonuses[fid]); mode=bonus.mode if bonus else 'NONE'
        modes[mode]+=1
        effective_anamat=cow if spec.has('anamat') or 'anamat' in bridge else ZERO
        new_mode=mode if 'bonus' in bridge else spec.bonus_choice(effective_anamat,mode)
        proposed[new_mode]+=1
        counts['bonus_changed']+=int(mode!=new_mode)
        diff=latest(differences[fid]); qty=latest(quantities[fid])
        counts['difference']+=int(bool(diff and diff.per_litre))
        counts['quantity']+=int(bool(qty and qty.deduction_litres))
        counts['interest_override']+=int(bool(profile and profile.term_interest_rate is not None))
        counts['advance']+=int(any(adv.outstanding>0 for adv in loans[fid]))
        counts['interest']+=int(any(adv.outstanding>0 and (adv.term_interest_rate if adv.term_interest_rate is not None else (policy.annual_interest_rate if policy and policy.interest_enabled else ZERO))>0 for adv in loans[fid]))
        accepted=[r for r in fees[fid] if r.effective_from<=day and r.accepted_at is not None]
        counts['digital']+=int(bool((accepted[-1].fee if accepted else (old_pricing.farmer_term_fee if old_pricing and old_pricing.collection_cycle=='LEGACY' else ZERO))>0))
        # Digest protects review against all changes to future and current farmer
        # settings; no names, bank details, balances or PII returned to browser.
        fingerprints.append([fid,farmer.active,str(cow),str(buffalo),
            [str(getattr(profile,key,None)) for key in ('version','milk_category','bachat_per_litre','term_interest_rate','financial_effective_from')],
            [(str(r.effective_from),str(r.per_litre)) for r in rules],
            [(str(r.effective_from),r.mode) for r in bonuses[fid]],
            [(str(r.effective_from),str(r.per_litre)) for r in differences[fid]],
            [(str(r.effective_from),str(r.base_litres),str(r.deduction_litres)) for r in quantities[fid]],
            [(r.id,str(r.installment),str(r.outstanding),str(r.term_interest_rate)) for r in loans[fid]],
            [(r.id,str(r.effective_from),str(r.accepted_at),str(r.fee)) for r in fees[fid]]])
    extras=[]
    for model,fields in [(DairyBakshisRule,('id','effective_from','per_litre','chart_basis')),(DairyRuleVersion,('id','status','effective_from','definition')),
            (DairyRuleAssignment,('id','farmer_id','group_id','effective_from')),
            (DairyRuleOverride,('id','farmer_id','rule_key','effective_from','settings')),
            (PlatformDairyPricing,('id','effective_from','accepted_at','farmer_term_fee','owner_term_fee','collection_cycle'))]:
        extras.append([[getattr(row,k) for k in fields] for row in db.query(model).filter_by(dairy_id=did).order_by(model.id)])
    source_digest=sha256(json.dumps([fingerprints,extras,[getattr(policy,k) for k in ('id','effective_from','effective_to','anamat_enabled','anamat_rate','anamat_cow_rate','anamat_buffalo_rate','interest_enabled','annual_interest_rate','interest_method','day_count_convention')] if policy else None,
        old_bonus.id if old_bonus else None,str(old_bonus.per_litre) if old_bonus else '0',
        old_bonus.chart_basis if old_bonus else None],sort_keys=True,default=str).encode()).hexdigest()
    changes=[]
    if spec.has('bonus') and (spec.bonus_rate != (old_bonus.per_litre if old_bonus else ZERO)
            or (spec.bonus_rate>0 and spec.chart_basis!=(old_bonus.chart_basis if old_bonus else 'BASE'))):
        changes.append('bonus')
    if spec.has('interest') and (spec.interest_rate != (policy.annual_interest_rate if policy and policy.interest_enabled else ZERO)
            or spec.interest_basis!='ANNUAL' or spec.interest_method!=(policy.interest_method if policy else 'REDUCING_BALANCE')
            or spec.day_count!=(policy.day_count_convention if policy else 'ACTUAL_365')):
        changes.append('interest')
    if not spec.has('bonus') and 'bonus' not in bridge and old_bonus and old_bonus.per_litre>0:
        changes.append('bonus')
    summary=dict(farmers=len(farmers),counts=dict(counts),bonus_before={k:modes[k] for k in ('IMMEDIATE','DEFERRED','NONE')},
        bonus_after={k:proposed[k] for k in ('IMMEDIATE','DEFERRED','NONE')},
        inherited=len({r[0] for r in operations}),custom_compatibility={k:overlaps[k] for k in bridge if k in overlaps},
        disabled_existing=[k for k in ('anamat','difference','quantity','advance','digital','interest') if not spec.has(k) and k not in bridge and counts[k]],
        dairy_rate_changes=changes,
        source_digest=source_digest)
    return spec,operations,summary


def apply_carry(db,did,operations):
    """Called only under the publish transaction after the exact preview is approved."""
    for fid,day,cow,buffalo in operations:
        db.add(DairyKapatFarmerCarry(dairy_id=did,farmer_id=fid,effective_from=day,
            cow_rate=cow,buffalo_rate=buffalo))


def plan_bonus_replacement(db,did,day,keys,spec):
    """Append disabled revisions, never delete an approved rule or its ledger.

    Every scheduled enabled version at/after the cutover is superseded on
    its own date. Earlier versions continue to settle earlier milk dates.
    """
    if not keys:return []
    if len(set(keys))!=len(keys) or not spec.has('bonus'):
        raise HTTPException(422,'Select distinct old rate rules and enable the replacement bonus')
    plans=[]
    for key in sorted(keys):
        history=db.query(DairyRuleVersion).filter_by(dairy_id=did,rule_key=key).order_by(
            DairyRuleVersion.effective_from,DairyRuleVersion.revision).all()
        active=[r for r in history if r.status=='ACTIVE']
        relevant=[r for r in active if r.effective_from<=day]
        dates={day}|{r.effective_from for r in active if r.effective_from>day}
        revision=max((r.revision for r in history),default=0)
        key_plans=[]
        for effective in sorted(dates):
            source=next((r for r in reversed(active) if r.effective_from<=effective),None)
            if not source or not source.definition.get('enabled'):continue
            if source.definition.get('kind')!='RATE':
                raise HTTPException(409,'Only milk-rate rules can be replaced here')
            revision+=1
            key_plans.append(dict(rule_key=key,source_id=source.id,source_revision=source.revision,
                revision=revision,effective_from=str(effective),name=source.definition['name'],
                definition={**source.definition,'enabled':False}))
        if not key_plans:raise HTTPException(409,'Old rate rule is no longer active; refresh the setup')
        plans.extend(key_plans)
    return plans


def apply_bonus_replacement(db,did,uid,plans):
    from datetime import date
    from .audit import record_audit
    for p in plans:
        row=DairyRuleVersion(dairy_id=did,rule_key=p['rule_key'],revision=p['revision'],
            effective_from=date.fromisoformat(p['effective_from']),status='ACTIVE',
            definition=p['definition'],created_by=uid,approved_by=uid)
        db.add(row);db.flush()
        record_audit(db,did,uid,'RULE_RETIRE','dairy_rule',row.id,
            {k:v for k,v in p.items() if k!='definition'})
