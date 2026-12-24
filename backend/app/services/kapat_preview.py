"""Non-posting demo receipts use the production rate, recovery and bill projection."""
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pydantic import BaseModel, Field
from fastapi import HTTPException
from sqlalchemy import func
from ..models import MilkRateChart,DairyKapatVersion
from .kapat import KapatSpec,start_for,pending,check_custom_conflicts,interest_for
from .settlements import cash,ZERO
from .bill_presentation import farmer_bill
from .recovery import allocate
from .rate_charts import RateChartService,RateChartError

def fail(message):
    raise HTTPException(422,message)

class KapatPreview(BaseModel):
    definition: KapatSpec
    chart_id: int | None = None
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
    from ..services.bakshis import quote
    day=start_for(db,did,pending(db,did))
    from .kapat_migration import prepare_migration
    spec,operations,migration=prepare_migration(db,did,day,body.definition)
    check_custom_conflicts(db,did,spec,day)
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
    for name,a,manual in [('अनामत नाही',ZERO,'IMMEDIATE'),
            ('अनामत आहे',body.sample_anamat if body.sample_anamat is not None else spec.anamat_rate,'DEFERRED')]:
        a=a if spec.has('anamat') else ZERO
        mode=spec.bonus_choice(a,manual) if not chart or chart.milk_type=='cow' else 'NONE'
        premium=spec.bonus_rate if spec.has('bonus') and (not chart or chart.milk_type=='cow') else ZERO
        policy=SimpleNamespace(per_litre=premium,chart_basis=spec.chart_basis)
        try: gross,amount,meta=quote(db,SimpleNamespace(milk_type='cow'),rate,Decimal(10),
            rules=(policy,SimpleNamespace(mode=mode)),managed=False)
        except RateChartError as exc: fail(str(exc))
        held=meta['bakshis_withheld']*10
        milk=cash(amount*10)
        anamat=cash(a*100)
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
        lines=[dict(date=str(day+timedelta(days=i)),session='morning',milk_type=chart.milk_type if chart else 'cow',
              litres='10',fat=str(body.fat),snf=str(body.snf),rate=str(gross),amount=str(amount),
              **{k:str(v) if isinstance(v,Decimal) else v for k,v in meta.items()}) for i in range(10)]
        snap=dict(start=str(day),end=str(demo_end),code='DEMO',name='नमुना शेतकरी',litres='100',
            milk_lines=lines,billable_litres='100',milk_amount=str(milk),total_earnings=str(total),
            total_deductions=str(cash(recovery['total_recovered'])+held),payable=recovery['payout'],
            final_payable=recovery['payout'],bakshis_withheld=str(held),recovery=recovery,
            anamat_amount=cats['anamat']['recovered'],ghasara_amount=cats['ghasara']['recovered'],
            ghasara_litres=str(Decimal(100)*ratio),difference_amount=str(diff if diff>=0 else -cash(cats['rate_difference']['recovered'])),
            advance_principal=cats['advance_principal']['recovered'],advance_interest=cats['advance_interest']['recovered'],
            platform_fee_collected=cats['platform_fee']['recovered'],
            anamat_rate_details=[{'rate':str(a)} for _ in lines])
        samples.append(dict(name=name,mode=mode,rate=str(gross-(premium if mode=='DEFERRED' else ZERO)),
            litres='100',milk=str(milk-held),anamat=cats['anamat']['recovered'],payable=recovery['payout'],
            reserve=str(held),bill=farmer_bill(snap),original_amount=str(cash(rate*10)*10)))
    # Digest binds the exact preview, chart, effective term and approved revision.
    last=db.query(func.max(DairyKapatVersion.id)).filter_by(dairy_id=did).scalar()
    payload=dict(dairy_id=did,day=str(day),input=KapatPreview.model_validate(body.model_dump()).model_dump(mode='json'),
        samples=samples,version=last,chart=(chart.id if chart else None),migration=migration,definition=spec.model_dump(mode='json'))
    token=sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    result=dict(samples=samples,effective_from=str(day),migration=migration,definition=spec.model_dump(mode='json'),chart_name=chart.name if chart else 'नमुना दर (प्रत्यक्ष दरपत्रक नाही)',digest=token,
        interest_example=str(cash(interest_for(spec,principal=Decimal(10000),outstanding=Decimal(10000),override=None,days=Decimal(10),duration=Decimal(10)))))
    return (result,operations) if include_plan else result
