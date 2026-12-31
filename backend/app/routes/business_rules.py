"""Owner-controlled, tenant-scoped policy definitions and non-posting previews."""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import (Dairy, Customer, DairyCenter, MilkRateChart, BillingPeriod, AuditLog,
    DairyRuleVersion, DairyRuleGroup, DairyRuleAssignment, DairyRuleOverride,
    DairyRuleAccess, DairyRulePresentation, DairyRuleAccountEvent, DairyRuleRelease)
from ..security import OwnerDep
from .platform_v39 import PlatformDep
from ..services.audit import record_audit
from ..services.business_rules import RuleSpec, Version, RuleBook, evaluate, cash, dec, ZERO, latest, custom_presentation, resolve_rule, Override
from ..services.rule_workspace import BASIC, preferences, policy_rows
from ..services.bill_presentation import farmer_bill
from ..services.recovery import allocate, LABELS
from ..services.rate_charts import RateChartService
from ..services.settlements import term_for
def india_today():
    from ..services.platform_remittance import india_today as clock
    return clock()

router = APIRouter(prefix='/api/v2/rules', tags=['dairy rules'])
platform_router = APIRouter(prefix='/api/platform/dairies/{dairy_id}/rules', tags=['dairy rule support'])

def fail(message, code=422):
    raise HTTPException(code, message)

def lock(db,did):
    if not db.query(Dairy).filter_by(id=did).with_for_update().first(): fail('Dairy not found',404)

def open_start(db,did):
    today=india_today()
    last=db.query(func.max(BillingPeriod.end_date)).filter_by(dairy_id=did,status='FINALIZED').scalar()
    return max(term_for(today,db,did)[0],last+timedelta(days=1) if last else date.min)

def check_date(db,did,day):
    if day<open_start(db,did): fail('Choose the current unfinalized term or a future date')

def scoped(db,model,did,ids):
    ids=set(ids)
    if ids and db.query(model.id).filter(model.dairy_id==did,model.id.in_(ids)).count()!=len(ids):
        fail('Record not found in this dairy',404)

def support(db,did):
    lock(db,did)  # Platform administrators administer dairy policy directly.

def rows(db,did):
    return db.query(DairyRuleVersion).filter_by(dairy_id=did).order_by(DairyRuleVersion.rule_key,DairyRuleVersion.revision).all()

def serialize(r):
    return dict(id=r.id,rule_key=r.rule_key,revision=r.revision,status=r.status,
                effective_from=r.effective_from.isoformat(),definition=r.definition,created_by=r.created_by,approved_by=r.approved_by)

def config(db,did,admin=False,include_farmers=True):
    g=db.get(DairyRuleAccess,did)
    start=open_start(db,did)
    p=db.query(DairyRulePresentation).filter(DairyRulePresentation.dairy_id==did,
        DairyRulePresentation.effective_from<=start).order_by(DairyRulePresentation.effective_from.desc(),DairyRulePresentation.id.desc()).first()
    return dict(rules=[serialize(r) for r in rows(db,did)],
        groups=[dict(id=x.id,name=x.name) for x in db.query(DairyRuleGroup).filter_by(dairy_id=did).order_by(DairyRuleGroup.name)],
        farmers=[dict(id=x.id,name=x.code if admin else x.name,code=x.code,center_id=x.center_id) for x in db.query(Customer).filter_by(dairy_id=did).order_by(Customer.code)] if include_farmers else [],
        centers=[dict(id=x.id,name=x.name) for x in db.query(DairyCenter).filter_by(dairy_id=did)],
        charts=[dict(id=x.id,name=x.name,milk_type=x.milk_type,version=x.version,status=x.status,effective_from=x.effective_from.isoformat(),effective_to=x.effective_to.isoformat() if x.effective_to else None) for x in db.query(MilkRateChart).filter_by(dairy_id=did,purpose='PURCHASE').filter(MilkRateChart.status!='DRAFT').order_by(MilkRateChart.version.desc())],
        open_start=start.isoformat(),term_end=term_for(start,db,did)[1].isoformat(),
        today=india_today().isoformat(),support_until=g.support_until.isoformat() if g and g.support_until else None,
        standard_labels=LABELS,presentation=p.settings if p else {}, basic_rules=BASIC, ui=preferences(db,did), kapat=kapat_state(db,did))

class Draft(BaseModel):
    rule_key: str | None = None
    effective_from: date
    definition: RuleSpec

def draft(db,did,uid,body):
    lock(db,did)
    check_date(db,did,body.effective_from)
    sp=body.definition
    scoped(db,Customer,did,sp.farmer_ids)
    scoped(db,DairyCenter,did,sp.center_ids)
    scoped(db,DairyRuleGroup,did,sp.group_ids+list(sp.group_modes))
    history=db.query(DairyRuleVersion).filter_by(dairy_id=did,rule_key=body.rule_key).order_by(DairyRuleVersion.revision.desc()).all() if body.rule_key else []
    if body.rule_key and not history: fail('Rule not found',404)
    # Existing named categories remain stable across revisions; changing a name
    # or rate is versioned, removing an assigned key cannot silently change bills.
    if history:
        old_keys={k for r in history if r.status=='ACTIVE' for k in r.definition.get('variants',{})}
        if old_keys-set(sp.variants): fail('Keep existing farmer types; rename or change their rates instead')
    if history and history[0].definition['kind']!=sp.kind: fail('Create a new rule to change the calculation type')
    if history and any(x.status=='ACTIVE' and x.effective_from>body.effective_from for x in history):
        fail('New revision cannot precede an already approved future version')
    row=DairyRuleVersion(dairy_id=did,rule_key=body.rule_key or str(uuid4()),revision=history[0].revision+1 if history else 1,
         effective_from=body.effective_from,status='DRAFT',definition=sp.model_dump(mode='json'),created_by=uid)
    db.add(row); db.flush()
    record_audit(db,did,uid,'RULE_DRAFT','dairy_rule',row.id,serialize(row))
    db.commit()
    return serialize(row)

def digest(db,did,row):
    # Changes to an approved policy invalidate previously reviewed drafts.
    active=[serialize(r) for r in rows(db,did) if r.status=='ACTIVE']
    audit_revision=db.query(func.max(AuditLog.id)).filter(AuditLog.dairy_id==did,AuditLog.action.like('RULE_%')).scalar()
    payload=[serialize(row),active,audit_revision]
    return sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()

class Preview(BaseModel):
    version_ids: list[int] = Field(default_factory=list,max_length=100)
    chart_id: int | None = None
    farmer_id: int | None = None
    group_id: int | None = None
    variant_keys: dict[str,str] = Field(default_factory=dict,max_length=100)
    milk_type: Literal['cow','buffalo'] = 'cow'
    fat: Decimal = Field(default=Decimal('3.5'),ge=0,le=15)
    snf: Decimal = Field(default=Decimal('8.5'),ge=0,le=20)
    litres: Decimal = Field(default=Decimal('5'),gt=0,le=1000)
    standard_anamat: Decimal = Field(default=ZERO,ge=0,le=100)
    demo_debt: Decimal = Field(default=Decimal('850'),ge=0,le=1000000)

def preview(db,did,b):
    selected=[r for r in rows(db,did) if r.id in b.version_ids and r.status!='DISCARDED']
    if len(selected)!=len(set(b.version_ids)): fail('Rule version not found',404)
    if len({r.rule_key for r in selected})!=len(selected): fail('Select only one version of each rule')
    scoped(db,Customer,did,[b.farmer_id] if b.farmer_id else [])
    scoped(db,DairyRuleGroup,did,[b.group_id] if b.group_id else [])
    customer=db.get(Customer,b.farmer_id) if b.farmer_id else None
    # Exactly ten synthetic dates, ending at month end for fixed monthly rules.
    today=india_today(); end=date(today.year,today.month,monthrange(today.year,today.month)[1]); start=end-timedelta(days=9)
    rate=Decimal('42'); chart_name='नमुना दर ₹42'
    milk_type=b.milk_type
    if b.chart_id:
        chart=db.query(MilkRateChart).filter_by(id=b.chart_id,dairy_id=did,purpose='PURCHASE').first()
        if not chart: fail('Chart not found',404)
        milk_type=chart.milk_type
        try: rate,_=RateChartService(db,did,0).calculate(chart,b.litres,b.fat,b.snf)
        except ValueError as e: fail(str(e))
        chart_name=chart.name
    base=[dict(date=(start+timedelta(days=i)).isoformat(),session=shift,milk_type=milk_type,litres=str(b.litres),
        fat=str(b.fat),snf=str(b.snf),rate=str(rate),amount=str(cash(b.litres*rate))) for i in range(10) for shift in ('morning','evening')]
    versions=[Version(r.rule_key,r.revision,start,RuleSpec.model_validate(r.definition)) for r in selected]
    book=RuleBook(db,did,open_start(db,did),max([today]+[r.effective_from for r in selected]))
    ref=max([today]+[r.effective_from for r in selected])
    assignments=db.query(DairyRuleAssignment).filter_by(dairy_id=did,farmer_id=b.farmer_id).filter(
        DairyRuleAssignment.effective_from<=ref).order_by(DairyRuleAssignment.effective_from).all() if b.farmer_id else []
    assignment=latest(assignments,ref)
    group=b.group_id if b.group_id is not None else assignment.group_id if assignment else None
    specs={v.key:v.spec for v in versions}
    for key,variant in b.variant_keys.items():
        if key not in specs or variant not in specs[key].variants: fail('Unknown sample farmer type')
    def override(key,_):
        if key in b.variant_keys:
            return {'mode':'OVERRIDE','variant_key':b.variant_keys[key]}
        o=latest(book.overrides[(b.farmer_id,key)],ref)
        if o: return o.settings
        if b.farmer_id is None and specs[key].assignment_required and not specs[key].variants:
            return {'mode':'OVERRIDE'}  # synthetic enrolled farmer
        return None
    try:
        ev=evaluate(base,versions,farmer_id=b.farmer_id,center_id=customer.center_id if customer else None,
            group_at=lambda _:group,override_at=override,
            balances={r.rule_key:{'debt':b.demo_debt} for r in selected},end=end)
        anamat=sum((cash(dec(r['billable_litres'] if ev.anamat.get(i,{}).get('basis')=='BILLABLE' else r['litres'])*
                     dec(ev.anamat.get(i,{}).get('rate',b.standard_anamat))) for i,r in enumerate(ev.lines)),ZERO)
        milk=sum((cash(r['amount']) for r in ev.lines),ZERO)
        gross=milk+sum((cash(r['amount']) for r in ev.credits.values()),ZERO)
        recovery=allocate(gross,{'anamat':anamat,**{k:v['amount'] for k,v in ev.deductions.items()}},None,[],None,end,dynamic=ev.deductions)
    except ValueError as e: fail(str(e))
    snap=dict(start=str(start),end=str(end),name='नमुना शेतकरी',code='DEMO',litres=str(b.litres*20),
        billable_litres=str(ev.billable_litres),milk_lines=ev.lines,milk_amount=str(milk),
        total_earnings=str(gross),total_deductions=recovery['total_recovered'],final_payable=recovery['payout'],
        payable=recovery['payout'],anamat_amount=recovery['categories']['anamat']['new_recovered'],
        recovery=recovery,custom_rule_credits=list(ev.credits.values()),presentation=custom_presentation(book.presentation,ev),
        anamat_rate_details=[dict(rate=str(ev.anamat.get(i,{}).get('rate',b.standard_anamat))) for i in range(len(ev.lines))])
    return dict(bill=farmer_bill(snap),chart_name=chart_name,original_amount=str(cash(b.litres*rate)*20),
        owner_reserve=str(sum((cash(r['amount']) for r in ev.deferred.values()),ZERO)+
            sum((cash(v['recovered']) for v in recovery['categories'].values() if v.get('rule_meta',{}).get('kind')=='RESERVE'),ZERO)),
        activation_digests={str(r.id):digest(db,did,r) for r in selected if r.status=='DRAFT'})

@router.get('')
def owner_config(context:OwnerDep,db:Session=Depends(get_db)):
    return config(db,context.dairy.id)

@router.post('/draft')
def owner_draft(body:Draft,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)


@router.post('/preview')
def owner_preview(body:Preview,context:OwnerDep,db:Session=Depends(get_db)):
    return preview(db,context.dairy.id,body)

@platform_router.get('')
def admin_config(dairy_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    support(db,dairy_id)
    data=config(db,dairy_id,True)
    from ..services.kapat_migration import admin_migration_state
    data['kapat']['migration']=admin_migration_state(db,dairy_id,date.fromisoformat(data['kapat']['next_start']))
    return data

@platform_router.post('/draft')
def admin_draft(dairy_id:int,body:Draft,admin:PlatformDep,db:Session=Depends(get_db)):
    lock(db,dairy_id);support(db,dairy_id)
    if body.effective_from<start_for(db,dairy_id,pending(db,dairy_id)):fail('Admin rule changes start from the next bill')
    return draft(db,dairy_id,admin.id,body)

@platform_router.post('/preview')
def admin_preview(dairy_id:int,body:Preview,admin:PlatformDep,db:Session=Depends(get_db)):
    support(db,dairy_id);return preview(db,dairy_id,body)

class Approval(BaseModel):
    digest: str
    approval_note: str = Field(default="",max_length=500)
@router.post('/activate/{rule_id}')
def activate(rule_id:int,body:Approval,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)


@platform_router.post('/activate/{rule_id}')
def admin_activate(rule_id:int,dairy_id:int,body:Approval,admin:PlatformDep,db:Session=Depends(get_db)):
    if len(body.approval_note.strip())<5:fail('Record owner approval')
    row=db.query(DairyRuleVersion).filter_by(id=rule_id,dairy_id=dairy_id,status='DRAFT').first()
    if row and row.effective_from<start_for(db,dairy_id,pending(db,dairy_id)):fail('Create a new draft for the next bill')
    return activate_rule(db,dairy_id,admin.id,rule_id,body)

def activate_rule(db,did,uid,rule_id,body):
    lock(db,did)
    row=db.query(DairyRuleVersion).filter_by(id=rule_id,dairy_id=did,status='DRAFT').first()
    if not row: fail('Draft not found',404)
    check_date(db,did,row.effective_from)
    if digest(db,did,row)!=body.digest: fail('Configuration changed; preview the draft again',409)
    if any(x.status=='ACTIVE' and x.rule_key==row.rule_key and (x.revision>row.revision or x.effective_from>row.effective_from) for x in rows(db,did)):
        fail('A newer revision is already approved',409)
    if row.definition['enabled'] and row.definition['kind']=='ANAMAT':
        candidates=[r for r in rows(db,did) if r.status=='ACTIVE' and r.rule_key!=row.rule_key and r.definition['kind']=='ANAMAT']
        histories={}
        for r in sorted(candidates,key=lambda r:(r.effective_from,r.revision)):
            histories.setdefault(r.rule_key,[]).append(r)
        for history in histories.values():
            relevant=[r for r in history if r.effective_from>=row.effective_from]
            prior=[r for r in history if r.effective_from<row.effective_from]
            if prior:relevant.insert(0,prior[-1])
            for r in relevant:
                a,b=row.definition,r.definition
                if not b['enabled']:continue
                disjoint=any(a[k] and b[k] and not set(a[k])&set(b[k]) for k in ('farmer_ids','center_ids','group_ids'))
                disjoint=disjoint or any(a[k]!='all' and b[k]!='all' and a[k]!=b[k] for k in ('milk_type','shift'))
                if not disjoint:fail('An overlapping Anamat rule is already approved. Disable or narrow the other rule first.',409)
    # Validate stored overrides against this definition before approval. An
    # incompatible old amount/type must be reviewed, not fail during billing.
    sp=RuleSpec.model_validate(row.definition)
    if sp.enabled and sp.allow_override:
        by_farmer={}
        for o in db.query(DairyRuleOverride).filter_by(dairy_id=did,rule_key=row.rule_key).order_by(DairyRuleOverride.effective_from):
            if o.effective_from<=row.effective_from: by_farmer[o.farmer_id]=o
            else:
                try: resolve_rule(sp,None,o.settings)
                except ValueError as e: fail(str(e))
        for o in by_farmer.values():
            try: resolve_rule(sp,None,o.settings)
            except ValueError as e: fail(str(e))
    from ..services.kapat import KapatBook
    basic={'ANAMAT':'anamat','QUANTITY':'quantity','RATE':'bonus'}.get(sp.kind)
    if sp.enabled and basic:
        book=KapatBook(db,did)
        specs=[book.at(row.effective_from)]+[s for day,s in book.rows if day>row.effective_from]
        if any(s and s.has(basic) for s in specs):fail('This calculation already has an enabled basic rule',409)
    row.status='ACTIVE';row.approved_by=uid
    record_audit(db,did,uid,'RULE_ACTIVATE','dairy_rule',row.id,{**serialize(row),'approval_note':body.approval_note})
    db.commit();return serialize(row)

@router.delete('/draft/{rule_id}')
def discard(rule_id:int,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)


@platform_router.delete('/draft/{rule_id}')
def admin_discard(rule_id:int,dairy_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    lock(db,dairy_id)
    row=db.query(DairyRuleVersion).filter_by(id=rule_id,dairy_id=dairy_id,status='DRAFT').first()
    if not row:fail('Draft not found',404)
    row.status='DISCARDED'
    record_audit(db,dairy_id,admin.id,'RULE_DISCARD','dairy_rule',row.id,serialize(row))
    db.commit();return {'discarded':True}

@router.get('/audit')
def rule_audit(context:OwnerDep,db:Session=Depends(get_db)):
    return {'events':[dict(id=r.id,action=r.action,entity_id=r.entity_id,user_id=r.user_id,
                 date=r.created_at.isoformat(),details=r.details)
             for r in db.query(AuditLog).filter(AuditLog.dairy_id==context.dairy.id,
                      AuditLog.action.like('RULE_%')).order_by(AuditLog.id.desc()).limit(100)]}

class Grant(BaseModel):
    days:int=Field(ge=0,le=30)
@router.put('/support')
def grant(body:Grant,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)


class Group(BaseModel):
    name:str=Field(min_length=1,max_length=100)
@router.post('/groups')
def group_create(body:Group,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)

@platform_router.post('/groups')
def admin_group_create(dairy_id:int,body:Group,admin:PlatformDep,db:Session=Depends(get_db)):
    did=dairy_id;lock(db,did);name=body.name.strip()
    if not name:fail('Group name required')
    if db.query(DairyRuleGroup).filter_by(dairy_id=did,name=name).first():fail('Group already exists',409)
    r=DairyRuleGroup(dairy_id=did,name=name);db.add(r);db.flush()
    record_audit(db,did,admin.id,'RULE_GROUP','rule_group',r.id,dict(name=name));db.commit()
    return dict(id=r.id,name=r.name)



class Assignment(BaseModel):
    farmer_ids:list[int]=Field(min_length=1,max_length=5000)
    group_id:int|None=None
    effective_from:date
@router.put('/assignments')
def assign(body:Assignment,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)

@platform_router.put('/assignments')
def admin_assign(dairy_id:int,body:Assignment,admin:PlatformDep,db:Session=Depends(get_db)):
    did=dairy_id;lock(db,did);check_date(db,did,body.effective_from)
    if body.effective_from<start_for(db,did,pending(db,did)):fail('Admin changes apply from the next bill')
    scoped(db,Customer,did,body.farmer_ids);scoped(db,DairyRuleGroup,did,[body.group_id] if body.group_id else [])
    for fid in set(body.farmer_ids):
        r=db.query(DairyRuleAssignment).filter_by(dairy_id=did,farmer_id=fid,effective_from=body.effective_from).first()
        if not r:r=DairyRuleAssignment(dairy_id=did,farmer_id=fid,effective_from=body.effective_from)
        r.group_id=body.group_id;db.add(r)
    record_audit(db,did,admin.id,'RULE_ASSIGN','dairy',did,body.model_dump(mode='json'));db.commit()
    return {'saved':len(set(body.farmer_ids))}



@router.get('/profile-options')
def profile_options(context:OwnerDep,db:Session=Depends(get_db)):
    return config(db,context.dairy.id,include_farmers=False)

@router.get('/farmers/{farmer_id}')
def farmer_config(farmer_id:int,context:OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id;scoped(db,Customer,did,[farmer_id])
    data=config(db,did,include_farmers=False)
    data.pop('farmers')
    from ..models import FarmerAnamatRule, FarmerMasterProfile
    from ..services.kapat import managed_anamat, carry_for
    day=date.fromisoformat(data['open_start'])
    from ..services.farmer_term_kapat import profile_options as term_options
    from ..models import FarmerMilkDifference, FarmerLitreGhasara
    from ..services.anamat_rules import current_anamat_rate
    data['term_kapat']=term_options(db,did,farmer_id,day)
    difference=db.query(FarmerMilkDifference).filter_by(dairy_id=did,customer_id=farmer_id).filter(FarmerMilkDifference.effective_from<=day).order_by(FarmerMilkDifference.effective_from.desc()).first()
    ghasara=db.query(FarmerLitreGhasara).filter_by(dairy_id=did,customer_id=farmer_id).filter(FarmerLitreGhasara.effective_from<=day).order_by(FarmerLitreGhasara.effective_from.desc()).first()
    data['term_kapat']['difference']=str(difference.per_litre) if difference else '0'
    data['term_kapat']['ghasara']={'base_litres':str(ghasara.base_litres) if ghasara else '100','deduction_litres':str(ghasara.deduction_litres) if ghasara else '0','enabled':bool(ghasara and ghasara.deduction_litres>0)}
    agreements=db.query(FarmerAnamatRule).filter_by(dairy_id=did,farmer_id=farmer_id).order_by(FarmerAnamatRule.effective_from).all()
    profile=db.query(FarmerMasterProfile).filter_by(dairy_id=did,farmer_id=farmer_id).first()
    for when,key in [(day,'farmer_current_anamat'),(date.fromisoformat(data['kapat']['next_start']),'farmer_anamat')]:
        spec=kapat_at(db,did,when)
        if spec is not None:
            data[key+'_rate']=str(managed_anamat(spec,when,agreements,profile,carry=carry_for(db,did,farmer_id,when)))
            data[key+'_inherited']=not any(r.effective_from<=when for r in agreements) and not (not agreements and profile and profile.bachat_per_litre>0)
        elif when==day:
            data[key+'_rate']=str(current_anamat_rate(db,did,farmer_id,profile))
    data['assignments']=[dict(group_id=r.group_id,effective_from=str(r.effective_from)) for r in db.query(DairyRuleAssignment).filter_by(dairy_id=did,farmer_id=farmer_id).order_by(DairyRuleAssignment.effective_from)]
    data['overrides']=[dict(rule_key=r.rule_key,effective_from=str(r.effective_from),**r.settings) for r in db.query(DairyRuleOverride).filter_by(dairy_id=did,farmer_id=farmer_id).order_by(DairyRuleOverride.effective_from)]
    return data
def checked_override(db,did,body):
    check_date(db,did,body.effective_from)
    rule=db.query(DairyRuleVersion).filter_by(dairy_id=did,rule_key=body.rule_key,status='ACTIVE').filter(DairyRuleVersion.effective_from<=body.effective_from).order_by(DairyRuleVersion.effective_from.desc(),DairyRuleVersion.revision.desc()).first()
    if not rule:fail('No approved rule effective on this date')
    sp=RuleSpec.model_validate(rule.definition)
    if not sp.enabled:fail('This rule is no longer active',409)
    if not sp.allow_override:fail('This rule does not allow farmer overrides')
    if body.mode=='OVERRIDE':
        if body.base_litres is not None and sp.kind!='QUANTITY':fail('Base litres are only for litre deduction')
        if body.variant_key is not None and body.variant_key not in sp.variants:fail('Unknown farmer type')
        if not (sp.assignment_required or sp.variants or any(v is not None for v in (body.amount,body.payout,body.base_litres,body.variant_key))):fail('Enter an override')
        try:resolve_rule(sp,None,body.model_dump(mode='json'))
        except ValueError as e:fail(str(e))
        # Also verify any already scheduled revisions.
        for row in db.query(DairyRuleVersion).filter_by(dairy_id=did,rule_key=body.rule_key,status='ACTIVE').filter(DairyRuleVersion.effective_from>body.effective_from):
            try:resolve_rule(RuleSpec.model_validate(row.definition),None,body.model_dump(mode='json'))
            except ValueError as e:fail(str(e))
    return sp

def write_override(db,did,farmer_id,body):
    r=db.query(DairyRuleOverride).filter_by(dairy_id=did,farmer_id=farmer_id,rule_key=body.rule_key,effective_from=body.effective_from).first()
    if not r:r=DairyRuleOverride(dairy_id=did,farmer_id=farmer_id,rule_key=body.rule_key,effective_from=body.effective_from)
    r.settings=body.model_dump(mode='json',exclude={'rule_key','effective_from'});db.add(r)
    return r.settings

@router.put('/farmers/{farmer_id}/override')
def save_override(farmer_id:int,body:Override,context:OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id;lock(db,did);scoped(db,Customer,did,[farmer_id]);checked_override(db,did,body)
    result=write_override(db,did,farmer_id,body)
    record_audit(db,did,context.user.id,'RULE_OVERRIDE','farmer',farmer_id,body.model_dump(mode='json'));db.commit();return result

class FarmerChanges(BaseModel):
    changes:list[Override]=Field(min_length=1,max_length=100)

@router.put('/farmers/{farmer_id}/overrides')
def save_farmer_rules(farmer_id:int,body:FarmerChanges,context:OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id;lock(db,did);scoped(db,Customer,did,[farmer_id])
    if len({r.rule_key for r in body.changes})!=len(body.changes):fail('Duplicate rule')
    for change in body.changes:checked_override(db,did,change)
    for change in body.changes:write_override(db,did,farmer_id,change)
    record_audit(db,did,context.user.id,'RULE_OVERRIDE','farmer',farmer_id,body.model_dump(mode='json'))
    db.commit();return {'saved':len(body.changes)}

class BulkType(BaseModel):
    farmer_ids:list[int]=Field(min_length=1,max_length=5000)
    change:Override

@router.put('/farmer-types')
def bulk_types(body:BulkType,context:OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id;lock(db,did);checked_override(db,did,body.change)
    scoped(db,Customer,did,body.farmer_ids)
    for fid in set(body.farmer_ids):write_override(db,did,fid,body.change)
    record_audit(db,did,context.user.id,'RULE_OVERRIDE','dairy',did,body.model_dump(mode='json'))
    db.commit();return {'saved':len(set(body.farmer_ids))}

class UISettings(BaseModel):
    basic:list[str]=Field(max_length=7)
    mobile:list[str]=Field(max_length=3)

@router.put('/workspace')
def save_workspace(body:UISettings,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)


class Display(BaseModel):
    label:str=Field(min_length=1,max_length=100)
    display:Literal['AMOUNT','DETAIL']='DETAIL'
    order:int=Field(default=100,ge=0,le=10000)
    show_zero:bool=False
class Presentation(BaseModel):
    effective_from:date
    standard:dict[str,Display]
@router.put('/presentation')
def presentation(body:Presentation,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)

@platform_router.put('/presentation')
def admin_presentation(dairy_id:int,body:Presentation,admin:PlatformDep,db:Session=Depends(get_db)):
    did=dairy_id;lock(db,did);check_date(db,did,body.effective_from)
    if body.effective_from<start_for(db,did,pending(db,did)):fail('Admin changes apply from the next bill')
    if set(body.standard)-set(LABELS):fail('Unknown standard deduction')
    data={'standard':{k:v.model_dump() for k,v in body.standard.items()}}
    db.add(DairyRulePresentation(dairy_id=did,effective_from=body.effective_from,settings=data,created_by=admin.id))
    record_audit(db,did,admin.id,'RULE_PRESENTATION','dairy',did,body.model_dump(mode='json'));db.commit();return data



@router.get('/accounts')
def accounts(context:OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id
    book=RuleBook(db,did,open_start(db,did),india_today())
    drafts=db.query(DairyRuleRelease).filter_by(dairy_id=did,posted_bill_id=None).all()
    return {'accounts':[dict(farmer_id=fid,rule_key=key,**{k:str(v) for k,v in balance.items()}) for fid,rs in book.balances.items() for key,balance in rs.items()],
            'releases':[dict(farmer_id=r.farmer_id,rule_key=r.rule_key,term_start=str(r.term_start),term_end=str(r.term_end),amount=str(r.amount)) for r in drafts]}

class AccountChange(BaseModel):
    farmer_id:int
    rule_key:str
    amount:Decimal=Field(ge=0,le=100000000,decimal_places=2)
    effective_from:date
    request_id:str=Field(min_length=8,max_length=60)
def account_rule(db,did,body,kinds):
    scoped(db,Customer,did,[body.farmer_id])
    r=db.query(DairyRuleVersion).filter_by(dairy_id=did,rule_key=body.rule_key,status='ACTIVE').filter(DairyRuleVersion.effective_from<=body.effective_from).order_by(DairyRuleVersion.effective_from.desc(),DairyRuleVersion.revision.desc()).first()
    if not r or r.definition['kind'] not in kinds:fail('Wrong rule type or not approved')
    check_date(db,did,body.effective_from)
    return r
@router.post('/debt')
def debt(body:AccountChange,context:OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id;lock(db,did);account_rule(db,did,body,('RECOVERY',))
    if not body.amount:fail('Enter a positive obligation')
    ref='manual:'+body.request_id
    old=db.query(DairyRuleAccountEvent).filter_by(dairy_id=did,reference=ref).first()
    if old:
        if (old.farmer_id,old.rule_key,old.amount,old.event_date)!=(body.farmer_id,body.rule_key,body.amount,body.effective_from):fail('Request already used',409)
        return {'saved':True}
    db.add(DairyRuleAccountEvent(dairy_id=did,farmer_id=body.farmer_id,rule_key=body.rule_key,event_date=body.effective_from,kind='DEBT_CREATED',amount=body.amount,reference=ref))
    record_audit(db,did,context.user.id,'RULE_DEBT','farmer',body.farmer_id,body.model_dump(mode='json'));db.commit();return {'saved':True}
@router.put('/release')
def release(body:AccountChange,context:OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id;lock(db,did);account_rule(db,did,body,('RATE','RESERVE'))
    start,end=term_for(body.effective_from,db,did);start=max(start,open_start(db,did))
    book=RuleBook(db,did,start,end)
    balance=book.balances[body.farmer_id][body.rule_key]['reserve']
    pending=db.query(DairyRuleRelease).filter_by(dairy_id=did,farmer_id=body.farmer_id,rule_key=body.rule_key,posted_bill_id=None).all()
    r=next((x for x in pending if x.term_start==start and x.term_end==end),None)
    if body.amount+sum((x.amount for x in pending if x is not r),ZERO)>balance:fail('Distribution exceeds available posted reserve')
    if not r:r=DairyRuleRelease(dairy_id=did,farmer_id=body.farmer_id,rule_key=body.rule_key,term_start=start,term_end=end,created_by=context.user.id)
    r.amount=body.amount;db.add(r)
    record_audit(db,did,context.user.id,'RULE_RELEASE_DRAFT','farmer',body.farmer_id,body.model_dump(mode='json'));db.commit()
    return {'saved':True,'term_start':str(start),'term_end':str(end)}

# Administrative setup is distinct from the custom-rule workspace. Existing
# dairies have no onboarding flag and retain their current access/calculations.
from ..services.kapat import KapatSpec, at as kapat_at, start_for, pending
from ..services.kapat_preview import KapatPreview, kapat_preview
from ..models import DairyKapatVersion
from ..schemas import MilkRateChartIn
from ..services.rate_charts import RateChartError

def kapat_state(db,did):
    access=db.get(DairyRuleAccess,did)
    initial=pending(db,did)
    day=start_for(db,did,initial)
    row=db.query(DairyKapatVersion).filter_by(dairy_id=did).order_by(
        DairyKapatVersion.effective_from.desc(),DairyKapatVersion.id.desc()).first()
    from ..services.kapat import interest_display
    from ..services.kapat_migration import bonus_at
    current_day=india_today()
    next_spec=kapat_at(db,did,day)
    legacy=bonus_at(db,did,current_day)
    legacy_next=bonus_at(db,did,day)
    def bonus_json(r):
        return {'rate':str(r.per_litre),'chart_basis':r.chart_basis,'effective_from':str(r.effective_from)} if r else None
    return dict(managed=bool(row),pending=initial,next_start=str(day),
        next_definition=next_spec.model_dump(mode='json') if next_spec else None,
        legacy_bonus=bonus_json(legacy),legacy_bonus_next=bonus_json(legacy_next),
        interest_current=interest_display(db,did,current_day),interest_next=interest_display(db,did,day),
        definition=row.definition if row else None,
        effective_from=str(row.effective_from) if row else None,
        current=(spec.model_dump(mode='json') if (spec:=kapat_at(db,did,india_today())) else None),
        onboarding={k:v for k,v in (access.onboarding or {}).items() if k!="rule_proposal"} if access else None,
        proposal=(access.onboarding or {}).get("rule_proposal") if access else None)

class KapatApproval(KapatPreview):
    digest: str
    approval_note: str = Field(min_length=5,max_length=500)
    owner_confirmed: bool
    setup_confirmed: bool = False
    migration_changes_confirmed: bool = False

@platform_router.get('/kapat')
def admin_kapat(dairy_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    lock(db,dairy_id)
    state=kapat_state(db,dairy_id)
    from ..services.kapat_migration import admin_migration_state
    state['migration']=admin_migration_state(db,dairy_id,date.fromisoformat(state['next_start']))
    return state

@platform_router.post('/kapat/chart')
def onboarding_chart(dairy_id:int,body:MilkRateChartIn,admin:PlatformDep,db:Session=Depends(get_db)):
    lock(db,dairy_id)
    if not pending(db,dairy_id): fail('Use the existing rate-chart workflow for an operational dairy',409)
    if body.purpose!='PURCHASE' or body.effective_from!=start_for(db,dairy_id,True):
        fail('Initial purchase chart must start from the first open term')
    try:
        service=RateChartService(db,dairy_id,admin.id)
        chart=service.create_draft(body.model_dump())
        service.activate(chart.id)
    except RateChartError as exc: fail(str(exc))
    record_audit(db,dairy_id,admin.id,'KAPAT_ONBOARDING_CHART','milk_rate_chart',chart.id,{'name':chart.name})
    db.commit()
    return {'id':chart.id}

@platform_router.get('/kapat/current-rate')
def admin_current_rate(dairy_id:int,farmer_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    from ..services.kapat_preview import current_rate_review
    lock(db,dairy_id)
    start=open_start(db,dairy_id)
    return current_rate_review(db,dairy_id,farmer_id,start,term_for(start,db,dairy_id)[1])

@platform_router.post('/kapat/preview')
def admin_kapat_preview(dairy_id:int,body:KapatPreview,admin:PlatformDep,db:Session=Depends(get_db)):
    lock(db,dairy_id);return kapat_preview(db,dairy_id,body)

def _approval_plan(db,dairy_id,body,initial):
    result,operations,retirement=kapat_preview(db,dairy_id,body,include_plan=True)
    if result['digest']!=body.digest:fail('Preview the current setup again',409)
    if not body.approval_note.strip():fail('Record the administrator approval note')
    migration=result.get('migration')
    if (retirement or body.replace_legacy_bonus or result.get('preserved_anamat') or (migration and (migration['counts'].get('bonus_changed') or migration['disabled_existing'] or migration['dairy_rate_changes']))) and not body.migration_changes_confirmed:
        fail('Confirm the changes from the existing farmer rules before activating',409)
    if initial and not body.setup_confirmed:
        fail('Confirm the dairy setup')
    effective=date.fromisoformat(result['effective_from'])
    future=db.query(DairyKapatVersion.id).filter_by(dairy_id=dairy_id).filter(DairyKapatVersion.effective_from>effective).first()
    if future:fail('A later policy is already scheduled',409)
    return result,operations,retirement,effective


def _apply_approved(db,dairy_id,body,admin_id,owner_id,initial,plan):
    result,operations,retirement,effective=plan
    row=DairyKapatVersion(dairy_id=dairy_id,effective_from=effective,
        definition=result['definition'],approved_by=admin_id,approval_note=body.approval_note.strip())
    db.add(row);db.flush()
    from ..services.kapat_migration import apply_carry,apply_bonus_replacement
    apply_carry(db,dairy_id,operations)
    apply_bonus_replacement(db,dairy_id,admin_id,retirement)
    access=db.get(DairyRuleAccess,dairy_id) or DairyRuleAccess(dairy_id=dairy_id)
    access.ui_settings={'basic':body.definition.enabled,'mobile':['anamat','difference','interest']}
    config=dict(access.onboarding or {})
    config.pop('rule_proposal',None)
    if initial:
        config.update(ready=True,approved_by=admin_id,version_id=row.id,
            chart_id=body.chart_id,approval_note=body.approval_note.strip(),effective_from=str(effective))
    else:
        config['ready']=True
    access.onboarding=config
    db.add(access)
    record_audit(db,dairy_id,admin_id,'KAPAT_PUBLISH','dairy',dairy_id,
        {'version_id':row.id,'effective_from':str(effective),'definition':row.definition,'approval_note':row.approval_note,
         'migration':result.get('migration'),'retirement':result['retirement'],'replace_legacy_bonus':body.replace_legacy_bonus,
         'owner_confirmed':owner_id is not None,'owner_approved_by':owner_id,
         'initial_admin_approved':bool(initial and body.setup_confirmed),'setup_confirmed':bool(initial and body.setup_confirmed),'chart_id':body.chart_id})
    db.commit()
    return kapat_state(db,dairy_id)


@platform_router.post('/kapat/publish')
def publish_kapat(dairy_id:int,body:KapatApproval,admin:PlatformDep,db:Session=Depends(get_db)):
    lock(db,dairy_id)
    initial=pending(db,dairy_id)
    plan=_approval_plan(db,dairy_id,body,initial)
    if initial:
        # No actual chart is required to approve zero/optional rules. The
        # production milk rate engine still requires a valid chart to price milk.
        return _apply_approved(db,dairy_id,body,admin.id,None,True,plan)
    # A platform administrator cannot claim the owner's approval by checkbox.
    # Persist the exact preview, never alter live rules until the owner accepts.
    result=plan[0]
    access=db.get(DairyRuleAccess,dairy_id) or DairyRuleAccess(dairy_id=dairy_id)
    config=dict(access.onboarding or {'ready':True})
    existing=kapat_at(db,dairy_id,plan[3])
    before=None
    if existing:
        try:
            before=kapat_preview(db,dairy_id,body.model_copy(update={'definition':existing,
                'replace_bonus_keys':[],'replace_legacy_bonus':False}))
        except HTTPException:
            # Some legacy custom-rule combinations cannot be represented by a
            # basic-only simulation. Do not invent an old bill.
            pass
    proposal={'id':str(uuid4()),'admin_id':admin.id,'request':body.model_dump(mode='json'),
              'preview':result,'before_preview':before,'current':existing.model_dump(mode='json') if existing else None,
              'effective_from':result['effective_from']}
    config['rule_proposal']=proposal
    access.onboarding=config
    db.add(access)
    record_audit(db,dairy_id,admin.id,'KAPAT_PROPOSE','dairy',dairy_id,
                 {'proposal_id':proposal['id'],'effective_from':proposal['effective_from'],
                  'definition':result['definition'],'approval_note':body.approval_note})
    db.commit()
    return kapat_state(db,dairy_id)


class RuleDecision(BaseModel):
    proposal_id: str
    accept: bool


@router.post('/kapat/decision')
def decide_kapat(body:RuleDecision,context:OwnerDep,db:Session=Depends(get_db)):
    if getattr(context,'platform_actor',None) is not None:
        fail('Only the actual dairy owner can approve a rule change',403)
    did=context.dairy.id
    lock(db,did)
    access=db.get(DairyRuleAccess,did)
    config=dict(access.onboarding or {}) if access else {}
    proposal=config.get('rule_proposal')
    if not proposal or proposal['id']!=body.proposal_id:
        fail('The proposal changed. Refresh and review the current rules.',409)
    if body.accept:
        request=KapatApproval.model_validate(proposal['request'])
        # Recalculate under the dairy lock. If a chart, term, farmer agreement
        # or policy changed since preview, require a new review by both parties.
        plan=_approval_plan(db,did,request,False)
        record_audit(db,did,context.user.id,'KAPAT_ACCEPT','dairy',did,{'proposal_id':proposal['id']})
        return _apply_approved(db,did,request,proposal['admin_id'],context.user.id,False,plan)
    config.pop('rule_proposal')
    access.onboarding=config
    record_audit(db,did,context.user.id,'KAPAT_REJECT','dairy',did,{'proposal_id':proposal['id']})
    db.commit()
    return kapat_state(db,did)


@router.get('/kapat')
def owner_kapat(context:OwnerDep,db:Session=Depends(get_db)):
    return kapat_state(db,context.dairy.id)

class InterestChange(BaseModel):
    rate: Decimal = Field(ge=0,le=100,decimal_places=4)

@router.put('/kapat/interest')
def owner_interest(body:InterestChange,context:OwnerDep,db:Session=Depends(get_db)):
    fail('Contact the platform administrator for dairy rule configuration',403)
