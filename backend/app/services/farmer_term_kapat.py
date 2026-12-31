"""Owner-approved changes in the open settlement segment, never frozen bills."""
from decimal import Decimal
from datetime import timedelta
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from ..models import (BillingPeriod, FarmerTermKapat, Advance, FarmerAnamatRule,
    FarmerMilkDifference, FarmerLitreGhasara, MilkBonusAllocation, MilkBonusV3Allocation,
    ScanRow, ScanBatch, V3MilkCollection, V3MilkQualityTest, V3MilkValuation, MilkRateChart)
from .audit import record_audit

class TermChanges(BaseModel):
    annual_interest_rate: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=4)
    installment_total: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)

def open_day(db,did):
    from .billing_segments import open_segment
    from .platform_remittance import india_today
    day=india_today()
    start,end=open_segment(db,did,day)
    last=db.query(func.max(BillingPeriod.end_date)).filter_by(dairy_id=did,status='FINALIZED').scalar()
    if start>day or (last and last>=start):
        raise HTTPException(409,'No current unfinalized bill; finalized history cannot be changed')
    return start

def effective(db,did,fid,day):
    return db.query(FarmerTermKapat).filter_by(dairy_id=did,farmer_id=fid).filter(
        FarmerTermKapat.effective_from<=day).order_by(FarmerTermKapat.effective_from.desc()).first()

def profile_options(db,did,fid,day):
    from .kapat import interest_display
    row=effective(db,did,fid,day)
    loans=db.query(Advance).filter_by(dairy_id=did,customer_id=fid).filter(Advance.outstanding>0).all()
    return {'effective_from':str(day),
        'annual_interest_rate':str(row.annual_interest_rate) if row and row.annual_interest_rate is not None else None,
        'use_dairy_interest':bool(row and row.use_dairy_interest),
        'dairy_interest':interest_display(db,did,day),
        'installment_total':str(row.installment_total) if row and row.installment_total is not None else str(sum((min(a.installment,a.outstanding) for a in loans),Decimal(0))),
        'outstanding':str(sum((a.outstanding for a in loans),Decimal(0))),
        'legacy_term_rates':sorted({str(a.term_interest_rate) for a in loans if a.term_interest_rate is not None})}

def save_term_changes(db,ctx,fid,body,day):
    did=ctx.dairy.id
    fields=body.model_fields_set
    if not fields:return
    old=effective(db,did,fid,day)
    row=db.get(FarmerTermKapat,(did,fid,day))
    if row is None:
        row=FarmerTermKapat(dairy_id=did,farmer_id=fid,effective_from=day,
            annual_interest_rate=old.annual_interest_rate if old else None,
            use_dairy_interest=old.use_dairy_interest if old else False,
            installment_total=old.installment_total if old else None)
        db.add(row)
    if 'annual_interest_rate' in fields:
        row.annual_interest_rate=body.annual_interest_rate
        row.use_dairy_interest=body.annual_interest_rate is None
    if 'installment_total' in fields:row.installment_total=body.installment_total
    record_audit(db,did,ctx.user.id,'farmer_current_term_kapat','customer',fid,
        {'effective_from':str(day),**body.model_dump(mode='json',exclude_unset=True)})

def replace_dated(db,ctx,fid,model,day,values,action):
    """Replace the active agreement from this open segment, preserving later calendar terms."""
    from .settlements import term_for
    did=ctx.dairy.id
    through=term_for(day,db,did)[1]
    rows=db.query(model).filter_by(dairy_id=did,customer_id=fid).filter(
        model.effective_from.between(day,through)).all()
    previous=[{'date':str(r.effective_from),**{k:str(getattr(r,k)) for k in values}} for r in rows]
    for r in rows:db.delete(r)
    db.flush()
    db.add(model(dairy_id=did,customer_id=fid,effective_from=day,created_by=ctx.user.id,**values))
    record_audit(db,did,ctx.user.id,action,'customer',fid,{'effective_from':str(day),'replaced':previous,
        **{k:str(v) for k,v in values.items()}})

def refresh_auto_bonus(db,ctx,fid,start):
    """Reprice only this farmer's unfinalized, priced rows using original chart.
    Do not send or change delivery state. Existing explicit annual allocations
    and frozen milk are never altered. Gross amounts must still reconcile.
    """
    from types import SimpleNamespace
    from .kapat import at
    from .settlements import term_for,dec,cash
    from .bakshis import quote
    from .rate_charts import RateChartService, RateChartError
    from .ledger import LedgerService
    from sqlalchemy.orm import selectinload
    did=ctx.dairy.id
    spec=at(db,did,start)
    if not spec or not spec.has('bonus') or spec.bonus_mode!='AUTO_ANAMAT':return
    end=term_for(start,db,did)[1]
    db.flush()
    v3=db.query(V3MilkCollection,V3MilkQualityTest,V3MilkValuation).join(V3MilkQualityTest,
        V3MilkQualityTest.collection_id==V3MilkCollection.id).join(V3MilkValuation,
        V3MilkValuation.collection_id==V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id==did,V3MilkCollection.farmer_id==fid,
        V3MilkCollection.collection_date.between(start,end),V3MilkCollection.milk_type=='cow',
        V3MilkCollection.state=='PRICED',V3MilkCollection.settled_bill_id.is_(None)).all()
    v2=db.query(ScanRow).join(ScanBatch).filter(ScanRow.dairy_id==did,ScanBatch.dairy_id==did,
        ScanRow.customer_id==fid,ScanRow.collection_date.between(start,end),ScanRow.milk_type=='cow',
        ScanBatch.kind.in_(['milk','MILK_REGISTER']),ScanRow.approved.is_(True),ScanRow.settled_bill_id.is_(None)).all()
    chart_ids={v.rate_chart_id for _,_,v in v3}|{r.rate_chart_id for r in v2}
    charts={c.id:c for c in db.query(MilkRateChart).options(selectinload(MilkRateChart.entries)).filter(
        MilkRateChart.dairy_id==did,MilkRateChart.purpose=='PURCHASE',MilkRateChart.id.in_(chart_ids)).all()}
    ledger=LedgerService(db,did)
    def apply(source,row,val,qty,fat,snf):
        if source=='V3' and row.pending_review:
            raise HTTPException(409,'Complete pending milk review before changing Bakshis')
        model=MilkBonusV3Allocation if source=='V3' else MilkBonusAllocation
        if db.query(model.id).filter_by(dairy_id=did,**({'collection_id':row.id} if source=='V3' else {'scan_row_id':row.id})).first():
            raise HTTPException(409,'Milk is already allocated to annual bonus')
        try:
            chart=charts[val.rate_chart_id]
            base=RateChartService._rate_for_chart(chart,fat,snf)
            proxy=SimpleNamespace(dairy_id=did,farmer_id=fid,collection_date=row.collection_date,milk_type='cow')
            rate,amount,meta=quote(db,proxy,base,qty)
        except (KeyError,RateChartError,ArithmeticError,ValueError,TypeError) as exc:
            raise HTTPException(409,'Original rate chart cannot price this milk; review entry first') from exc
        before=dec(val.amount if source=='V3' else val.calculated_amount)
        prior={'rate':str(val.rate_per_litre),'amount':str(before),'mode':val.bakshis_mode,'held':str(val.bakshis_withheld or 0)}
        if rate==dec(val.rate_per_litre) and amount==before and all(getattr(val,k,None)==v for k,v in meta.items() if hasattr(val,k)):return
        val.rate_per_litre=rate
        if source=='V3':
            val.amount=amount
        else:
            row.calculated_amount=amount;row.amount=amount
            if amount!=before:
                ledger.post(fid,'milk_correction',amount-before,'Current term farmer deduction change',
                    f'v495-bonus-{row.id}-{row.version}',row.collection_date)
        for k,v in meta.items():
            if hasattr(val,k):setattr(val,k,v)
        row.version+=1
        record_audit(db,did,ctx.user.id,'farmer_term_bonus_repriced',source,row.id,
            {'before':prior,'after':{'rate':str(rate),'amount':str(amount),'mode':meta['bakshis_mode'],'held':str(meta['bakshis_withheld'])}})
    for row,quality,val in v3:apply('V3',row,val,row.quantity_litres,quality.fat,quality.snf)
    for row in v2:apply('V2',row,row,row.quantity,row.fat,row.snf)
