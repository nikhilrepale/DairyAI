"""Non-posting demo receipts use the production rate, recovery and bill projection."""
from datetime import timedelta
from typing import Literal
from decimal import Decimal
from hashlib import sha256
import json
from pydantic import BaseModel, Field
from fastapi import HTTPException
from sqlalchemy import func
from ..models import MilkRateChart,DairyKapatVersion,Customer,FarmerAnamatRule,FarmerMasterProfile
from .kapat import KapatSpec,start_for,pending,check_custom_conflicts,interest_for,managed_anamat,carry_for
from .settlements import cash,ZERO
from .bill_presentation import farmer_bill,farmer_milk_line
from .business_rules import RuleBook,Version,evaluate,latest,dec
from .recovery import allocate
from .rate_charts import RateChartService,RateChartError

def fail(message):
    raise HTTPException(422,message)

class KapatPreview(BaseModel):
    definition: KapatSpec
    replace_bonus_keys: list[str] = Field(default_factory=list,max_length=100)
    replace_legacy_bonus: bool = False
    chart_id: int | None = None
    sample_farmer_id: int | None = None
    sample_shift: Literal["morning","evening"] = "morning"
    fat: Decimal = Field(default=Decimal('3.5'),ge=0,le=15)
    snf: Decimal = Field(default=Decimal('8.5'),ge=0,le=15)
    sample_rate: Decimal = Field(default=Decimal('42'),ge=0,le=1000)
    sample_anamat: Decimal | None = Field(default=None,ge=0,le=100)
    difference: Decimal = Field(default=ZERO,ge=-100,le=100)
    base_litres: Decimal = Field(default=Decimal(100),gt=0,le=100000)
    deduction_litres: Decimal = Field(default=ZERO,ge=0,le=100000)
    advance: Decimal = Field(default=ZERO,ge=0,le=1000000)
    installment: Decimal = Field(default=ZERO,ge=0,le=1000000)
    fee: Decimal = Field(default=ZERO,ge=0,le=100000)

def kapat_preview(db,did,body,*,include_plan=False):
    from types import SimpleNamespace
    from ..services.bakshis import quote,dairy_rule,farmer_rule
    day=start_for(db,did,pending(db,did))
    from .kapat_migration import prepare_migration,plan_bonus_replacement
    if body.definition.has('interest') and body.definition.interest_basis!='ANNUAL':
        fail('Enter the annual interest percentage; existing per-bill agreements remain unchanged')
    retirement=plan_bonus_replacement(db,did,day,body.replace_bonus_keys,body.definition)
    spec,operations,migration=prepare_migration(db,did,day,body.definition,retiring=body.replace_bonus_keys,
        replace_legacy_bonus=body.replace_legacy_bonus)
    check_custom_conflicts(db,did,spec,day,retiring=body.replace_bonus_keys)
    chart=None
    rate=body.sample_rate
    if body.chart_id:
        chart=db.query(MilkRateChart).filter_by(dairy_id=did,id=body.chart_id,purpose='PURCHASE',status='ACTIVE').first()
        if not chart or chart.effective_from>day or (chart.effective_to and chart.effective_to<day):
            fail('Select an active purchase chart valid for this term')
        try: rate,_=RateChartService(db,did,0).calculate(chart,Decimal(10),body.fat,body.snf)
        except RateChartError as exc: fail(str(exc))
    if body.deduction_litres>=body.base_litres: fail('Litre deduction must be smaller than base litres')
    if body.installment>body.advance: fail('Sample instalment must not exceed advance')
    samples=[]
    demo_end=day+timedelta(days=9)
    book=RuleBook(db,did,day,demo_end)
    # Compare the actual active RATE versions, not a second basic rule.
    # Other custom financial rules have their own full bill simulator; this
    # onboarding preview uses synthetic deductions, not live farmer balances.
    rate_keys={v.key for v in book.versions if v.spec.kind=='RATE' and v.key not in body.replace_bonus_keys}
    # A later revision may change kind: retain it as a disabled marker so a
    # superseded RATE cannot accidentally reappear in the preview.
    rate_versions=[v if v.spec.kind=='RATE' else Version(v.key,v.revision,v.effective,
        v.spec.model_copy(update={'enabled':False})) for v in book.versions if v.key in rate_keys]
    selected_customer=None
    if body.sample_farmer_id:
        selected_customer=db.query(Customer).filter_by(dairy_id=did,id=body.sample_farmer_id).first()
        if not selected_customer: fail('Sample farmer not found in this dairy')
    scenarios=[('अनामत नाही',ZERO,'IMMEDIATE',None),
        ('अनामत आहे',body.sample_anamat if body.sample_anamat is not None else Decimal('2'),'DEFERRED',None)]
    if selected_customer:
        agreements=db.query(FarmerAnamatRule).filter_by(dairy_id=did,farmer_id=selected_customer.id).order_by(FarmerAnamatRule.effective_from).all()
        profile=db.query(FarmerMasterProfile).filter_by(dairy_id=did,farmer_id=selected_customer.id).first()
        def sample_anamat(day):
            # Use the planned carry, but do not persist it during the sample.
            old=carry_for(db,did,selected_customer.id,day)
            planned=[(d,c,b) for fid,d,c,b in operations if fid==selected_customer.id and d<=day]
            if planned:
                _,cow,buffalo=max(planned,key=lambda x:x[0])
                old=SimpleNamespace(cow_rate=cow,buffalo_rate=buffalo)
            return managed_anamat(spec,day,agreements,profile,carry=old,milk_type=milk_type)
        scenarios.append(('रोल '+str(selected_customer.code)+' · प्रत्यक्ष दर नियम',ZERO,'NONE',selected_customer))
    if rate_versions:
        scenarios[:2]=[(('नियमित दर · नमुना प्रकार' if m=='IMMEDIATE' else 'दिवाळी · नमुना प्रकार'),a,m,c) for _,a,m,c in scenarios[:2]]
    milk_type=chart.milk_type if chart else 'cow'
    for name,a,manual,customer in scenarios:
        a=a if spec.has('anamat') else ZERO
        lines=[]
        modes=set()
        sample_anamat_rates=[]
        for i in range(10):
            milk_day=day+timedelta(days=i)
            pref=farmer_rule(db,did,customer.id,milk_day) if customer else None
            preference=(pref.mode if pref else 'NONE') if customer else manual
            daily_anamat=sample_anamat(milk_day) if customer else a
            sample_anamat_rates.append(daily_anamat)
            mode=spec.bonus_choice(daily_anamat,preference) if milk_type=='cow' else 'NONE'
            policy=SimpleNamespace(per_litre=spec.bonus_rate if spec.has('bonus') else ZERO,chart_basis=spec.chart_basis)
            if 'bonus' in spec.legacy_passthrough:
                # Exactly the legacy valuation that remains active on migration.
                policy=dairy_rule(db,did,milk_day)
                mode=preference if milk_type=='cow' else 'NONE'
                # Synthetic type comparisons must not assume a legacy bonus
                # enrolment when the dairy already has configurable RATE rules.
                if not customer and rate_versions:policy=None;mode='NONE'
            try: gross,amount,meta=quote(db,SimpleNamespace(milk_type=milk_type),rate,Decimal(10),
                rules=(policy,SimpleNamespace(mode=mode)),managed=False)
            except RateChartError as exc: fail(str(exc))
            modes.add(mode)
            lines.append(dict(date=str(milk_day),session=body.sample_shift,milk_type=milk_type,
                litres='10',fat=str(body.fat),snf=str(body.snf),rate=str(gross),amount=str(amount),
                **{k:str(v) if isinstance(v,Decimal) else v for k,v in meta.items()}))
        def active_version(key,d):
            return next((v for v in reversed(rate_versions) if v.key==key and v.effective<=d),None)
        def group(d):
            if customer:
                row=latest(book.assignments[customer.id],d)
                return row.group_id if row else None
            return None
        def override(key,d):
            if customer:
                row=latest(book.overrides[(customer.id,key)],d)
                return row.settings if row else None
            v=active_version(key,d)
            if not v:return None
            # Choose only an existing named type with the requested payout.
            # Never fabricate an immediate/deferred override or bypass scopes.
            sp=v.spec
            if sp.variants:
                matching=[k for k,t in sp.variants.items() if (t.payout or sp.payout)==manual]
                if matching:return {'mode':'OVERRIDE','variant_key':matching[0]}
                if sp.assignment_required:return None
            return None
        try:
            ev=evaluate(lines,rate_versions,farmer_id=customer.id if customer else None,
                center_id=customer.center_id if customer else None,group_at=group,override_at=override,end=demo_end)
        except ValueError as exc: fail(str(exc))
        lines=ev.lines
        held=sum((cash(r.get('bakshis_withheld')) for r in lines),ZERO)
        custom_reserve=sum((cash(r['amount']) for r in ev.deferred.values()),ZERO)
        milk=sum((cash(r['amount']) for r in lines),ZERO)
        displayed=[farmer_milk_line(r) for r in lines]
        shown_rates=sorted({dec(r['rate']) for r in displayed})
        applications=[r for r in ev.applications if r['kind']=='RATE']
        mode=next(iter(modes)) if len(modes)==1 else 'MIXED'
        if applications:
            applied_modes={r['payout'] for r in applications}
            mode=next(iter(applied_modes)) if len(applied_modes)==1 else 'MIXED'
        anamat=sum((cash(a*10) for a in sample_anamat_rates),ZERO)
        diff=cash(body.difference*100) if spec.has('difference') else ZERO
        if diff < -milk:fail('Sample rate deduction exceeds milk value')
        ratio=body.deduction_litres/body.base_litres if spec.has('quantity') else ZERO
        ghat=cash(milk*ratio)
        instal=body.installment if spec.has('advance') else ZERO
        interest=cash(interest_for(spec,principal=body.advance,outstanding=body.advance,override=None,days=Decimal(10),duration=Decimal(10)))
        fee=body.fee if spec.has('digital') else ZERO
        total=cash(milk+max(ZERO,diff))
        planned=[dict(advance_id=1,opening_principal=str(body.advance),installment=str(instal),interest=str(interest))] if body.advance else []
        recovery=allocate(total-held,{'anamat':anamat,'ghasara':ghat,'rate_difference':max(ZERO,-diff),'platform_fee':fee},
                          None,planned,None,demo_end)
        cats=recovery['categories']
        snap=dict(start=str(day),end=str(demo_end),code='DEMO',name='नमुना शेतकरी',litres='100',
            milk_lines=lines,billable_litres='100',milk_amount=str(milk),total_earnings=str(total),
            total_deductions=str(cash(recovery['total_recovered'])+held),payable=recovery['payout'],
            final_payable=recovery['payout'],bakshis_withheld=str(held),recovery=recovery,
            anamat_amount=cats['anamat']['recovered'],ghasara_amount=cats['ghasara']['recovered'],
            ghasara_litres=str(Decimal(100)*ratio),difference_amount=str(diff if diff>=0 else -cash(cats['rate_difference']['recovered'])),
            advance_principal=cats['advance_principal']['recovered'],advance_interest=cats['advance_interest']['recovered'],
            platform_fee_collected=cats['platform_fee']['recovered'],
            anamat_rate_details=[{'rate':str(a)} for a in sample_anamat_rates])
        samples.append(dict(name=name,mode=mode,rate=str(shown_rates[0]) if len(shown_rates)==1 else None,
            rates=[str(x) for x in shown_rates],chart_rate=str(rate),
            rate_difference=[str(x-rate) for x in shown_rates],
            litres='100',milk=str(milk-held),anamat=cats['anamat']['recovered'],payable=recovery['payout'],
            reserve=str(held+custom_reserve),bill=farmer_bill(snap),original_amount=str(cash(rate*10)*10),
            rate_applications=applications,farmer_id=customer.id if customer else None))
    # Digest binds the exact preview, chart, effective term and approved revision.
    last=db.query(func.max(DairyKapatVersion.id)).filter_by(dairy_id=did).scalar()
    payload=dict(dairy_id=did,day=str(day),input=KapatPreview.model_validate(body.model_dump()).model_dump(mode='json'),
        samples=samples,retirement=retirement,carry_operations=[(fid,str(d),str(c),str(b)) for fid,d,c,b in operations],rate_versions=[(v.key,v.revision,str(v.effective),v.spec.model_dump(mode='json')) for v in rate_versions],version=last,chart=(chart.id if chart else None),migration=migration,definition=spec.model_dump(mode='json'))
    token=sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    rate_rules=[dict(key=v.key,revision=v.revision,effective_from=str(v.effective),definition=v.spec.model_dump(mode='json')) for v in rate_versions if v.spec.kind=='RATE' and v.spec.enabled and (v.effective>=day or active_version(v.key,day)==v)]
    result=dict(samples=samples,rate_rules=rate_rules,retirement=[{k:v for k,v in r.items() if k!='definition'} for r in retirement],preserved_anamat=len({r[0] for r in operations}),effective_from=str(day),migration=migration,definition=spec.model_dump(mode='json'),chart_name=chart.name if chart else 'नमुना दर (प्रत्यक्ष दरपत्रक नाही)',digest=token,
        interest_example=str(cash(interest_for(spec,principal=Decimal(10000),outstanding=Decimal(10000),override=None,days=Decimal(10),duration=Decimal(10)))))
    return (result,operations,retirement) if include_plan else result


def current_rate_review(db,did,farmer_id,start,end):
    """Inspect approved/frozen current milk facts with production settlement math.

    Return only the milk-rate evidence (no account details, name or phone).
    This is independent of the proposed next-term onboarding configuration.
    """
    from .settlements import SettlementService
    customer=db.query(Customer).filter_by(dairy_id=did,id=farmer_id).first()
    if not customer:fail('Sample farmer not found in this dairy')
    snap=SettlementService(db,did).customer_preview(customer,start,end)
    chart_service=RateChartService(db,did,0)
    charts={}
    rows=[]
    for line in snap.get('milk_lines',[]):
        shown=farmer_milk_line(line)
        chart_id=line.get('chart_id')
        chart_rate=None
        if chart_id:
            if chart_id not in charts:
                charts[chart_id]=db.query(MilkRateChart).filter_by(dairy_id=did,id=chart_id).first()
            chart=charts[chart_id]
            if chart:
                try:chart_rate,_=chart_service.calculate(chart,dec(line['litres']),dec(line['fat']) if line.get('fat') is not None else None,dec(line['snf']) if line.get('snf') is not None else None)
                except (RateChartError,ValueError,TypeError):pass
        rows.append({**{k:shown.get(k) for k in ('date','session','milk_type','litres','fat','snf','rate','amount')},
            'chart_rate':str(chart_rate) if chart_rate is not None else None,
            'difference':str(dec(shown['rate'])-chart_rate) if chart_rate is not None else None})
    reserve=cash(snap.get('bakshis_withheld'))+sum((cash(r['amount']) for r in snap.get('custom_rule_deferred',[])),ZERO)
    return dict(code=customer.code,start=str(start),end=str(end),rows=rows,reserve=str(reserve),
        applications=[{k:r.get(k) for k in ('name','payout','amount','reserve')} for r in snap.get('custom_rule_applications',[]) if r.get('kind')=='RATE'])
