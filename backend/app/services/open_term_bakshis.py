"""Explicit, auditable price corrections before an actual settlement."""
from types import SimpleNamespace
from datetime import timedelta
import hashlib
import json
from fastapi import HTTPException
from sqlalchemy import func
from ..models import (Dairy, Customer, DairyBakshisRule, FarmerBakshisRule, V3MilkCollection,
    V3MilkValuation, V3MilkQualityTest, ScanRow, ScanBatch, V3Notification,V3OutboxEvent,
    MilkBonusAllocation,MilkBonusV3Allocation,MilkRateChart,BillingPeriod)
from .settlements import dec,cash,ZERO
from .billing_segments import open_segment
from .bakshis import dairy_rule,farmer_rule,quote
from .milk_display import farmer_milk_message
from .audit import record_audit
from .ledger import LedgerService
from .rate_charts import RateChartService, RateChartError
from sqlalchemy.orm import selectinload

def apply_saved_bakshis(db,ctx,as_of,expected_digest=None,*,proposed_policy=None):
    """One pricing/confirmation pipeline for saved or directly entered rates.

    A proposed policy is applied from the current open segment, with existing
    dairy rules inside that segment reconciled and later-term rules preserved.
    """
    from .kapat import at, start_for
    if at(db,ctx.dairy.id,start_for(db,ctx.dairy.id)) is not None:
        raise HTTPException(409,'Bonus is managed by the platform administrator; changes start next term')
    from .platform_remittance import india_today
    from ..routes.ecosystem import notify
    did=ctx.dairy.id;today=india_today()
    db.query(Dairy.id).filter_by(id=did).with_for_update().one()
    start,end=open_segment(db,did,today)
    if start>today or start>end:
        raise HTTPException(409,'There is no unfinalized billing term to correct')
    if db.query(BillingPeriod.id).filter_by(dairy_id=did,status='FINALIZED').filter(
            BillingPeriod.end_date>=start).first():
        raise HTTPException(409,'A later finalized bill exists; review the settlement boundaries first')
    direct=proposed_policy is not None
    if direct:
        # Use the latest preferences saved for today/tomorrow, but never take
        # a next-term preference into today's closing term.
        as_of=min(today+timedelta(days=1),end)
        policy=proposed_policy
        if (db.query(V3MilkCollection.id).join(V3MilkValuation).filter(
                V3MilkCollection.dairy_id==did,V3MilkCollection.collection_date>today).first()
            or db.query(ScanRow.id).join(ScanBatch).filter(
                ScanRow.dairy_id==did,ScanBatch.dairy_id==did,
                ScanBatch.kind.in_(['milk','MILK_REGISTER']),ScanRow.approved.is_(True),
                ScanRow.collection_date>today).first()):
            raise HTTPException(409,'Review future-dated priced milk before applying a current-term rule')
    else:
        if as_of<start or as_of>today+timedelta(days=1):
            raise HTTPException(422,'Choose today or tomorrow’s saved Bakshis settings in the open term')
        policy=dairy_rule(db,did,as_of)
    if not policy or policy.per_litre<=0:
        raise HTTPException(409,'Choose a positive Bakshis amount and the actual chart basis before applying')
    current_schedule=db.query(DairyBakshisRule).filter_by(dairy_id=did).order_by(
        DairyBakshisRule.effective_from).all()
    changed_schedule=[str(r.effective_from) for r in current_schedule
        if direct and start<r.effective_from<=end
        and (r.per_litre!=policy.per_litre or r.chart_basis!=policy.chart_basis)]
    rules={}
    for r in db.query(FarmerBakshisRule).filter(FarmerBakshisRule.dairy_id==did,
            FarmerBakshisRule.effective_from<=as_of).order_by(FarmerBakshisRule.effective_from).all():
        rules[r.farmer_id]=r
    if not rules and not direct:raise HTTPException(409,'Choose immediate or annual Bakshis on the farmer profiles first')
    v3=db.query(V3MilkCollection,V3MilkQualityTest,V3MilkValuation).join(V3MilkQualityTest,
        V3MilkQualityTest.collection_id==V3MilkCollection.id).join(V3MilkValuation,
        V3MilkValuation.collection_id==V3MilkCollection.id).filter(V3MilkCollection.dairy_id==did,
        V3MilkCollection.collection_date.between(start,today),V3MilkCollection.state=='PRICED',
        V3MilkCollection.milk_type=='cow').order_by(V3MilkCollection.id).all()
    v2=db.query(ScanRow).join(ScanBatch).filter(ScanRow.dairy_id==did,ScanBatch.dairy_id==did,
        ScanBatch.kind.in_(['milk','MILK_REGISTER']),ScanRow.approved.is_(True),ScanRow.milk_type=='cow',
        ScanRow.collection_date.between(start,today)).order_by(ScanRow.id).all()
    keys={(c.farmer_id,c.collection_date,c.shift) for c,_,_ in v3}
    if any((r.customer_id,r.collection_date,{'AM':'morning','PM':'evening'}.get(r.session,r.session)) in keys for r in v2):
        raise HTTPException(409,'Resolve duplicate V2/V3 milk before correcting prices')
    chart_ids={v.rate_chart_id for _,_,v in v3}|{r.rate_chart_id for r in v2}
    charts={c.id:c for c in db.query(MilkRateChart).options(selectinload(MilkRateChart.entries)).filter(
        MilkRateChart.dairy_id==did, MilkRateChart.purpose=='PURCHASE', MilkRateChart.id.in_(chart_ids)).all()}
    def plan(source,row,val,fid,day,qty,fat,snf,shift):
        rule=rules.get(fid)
        if not rule and not direct:return
        if row.settled_bill_id is not None:
            raise HTTPException(409,'A milk entry is already settled; review the settlement boundaries first')
        old_rate=val.rate_per_litre
        old_amount=val.amount if source=='V3' else val.calculated_amount
        if old_rate is None or old_amount is None or dec(qty)<=0:
            raise HTTPException(409,'Review incomplete milk valuation before correcting prices')
        adjustment=val.bakshis_rate_adjustment
        if adjustment is None and val.bakshis_mode not in (None,'NONE'):
            raise HTTPException(409,'Legacy bonus valuation requires individual review')
        if source=='V3' and ((dec(val.bakshis_withheld)>0 and val.bakshis_rate_adjustment is None) or row.pending_review):
            raise HTTPException(409,'Resolve existing bonus withholding or staged correction first')
        # Read the original chart cell; subtracting the adjustment from a
        # corrupted stored rate would perpetuate the earlier repricing bug.
        chart=charts.get(val.rate_chart_id)
        if chart is None or chart.milk_type!='cow' or (chart.chart_type=='FIXED_RATE' and chart.fixed_rate is None):
            raise HTTPException(409,'Original milk rate chart missing; review the individual entry first')
        try:
            base=RateChartService._rate_for_chart(chart,fat,snf)
        except (RateChartError, ValueError, ArithmeticError) as exc:
            raise HTTPException(409,'Original milk rate chart cannot price this entry; review it first') from exc
        proxy=SimpleNamespace(dairy_id=did,farmer_id=fid,collection_date=day,milk_type='cow')
        rate,amount,meta=quote(db,proxy,base,qty,rules=(policy,rule),managed=False)
        if amount-dec(meta['bakshis_withheld'])<cash(old_amount)-dec(val.bakshis_withheld):
            raise HTTPException(409,'This would reduce a previously priced milk amount; review the individual correction first')
        if meta['bakshis_mode']==val.bakshis_mode and rate==old_rate and amount==cash(old_amount) and dec(adjustment)==dec(meta['bakshis_rate_adjustment']) and dec(val.bakshis_withheld)==dec(meta['bakshis_withheld']) and (val.bakshis_rate is not None and dec(val.bakshis_rate)==dec(meta['bakshis_rate'])):return
        if db.query((MilkBonusAllocation if source=='V2' else MilkBonusV3Allocation).id).filter_by(
                **({'scan_row_id':row.id} if source=='V2' else {'collection_id':row.id})).first():
            raise HTTPException(409,'Milk has an allocated annual bonus; review this farmer first')
        changes.append((source,row,val,fid,day,qty,fat,snf,shift,rate,amount,meta,old_rate,cash(old_amount)))
    changes=[]
    for c,q,v in v3:plan('V3',c,v,c.farmer_id,c.collection_date,c.quantity_litres,q.fat,q.snf,c.shift)
    for r in v2:plan('V2',r,r,r.customer_id,r.collection_date,r.quantity,r.fat,r.snf,r.session)
    serial=[(s,r.id,r.version,str(old),str(old_amount),str(rate),str(amount),str(m['bakshis_withheld']),m['bakshis_mode']) for s,r,v,f,d,l,fa,sn,sh,rate,amount,m,old,old_amount in changes]
    digest=hashlib.sha256(json.dumps([str(start),str(end),str(today),str(policy.per_litre),policy.chart_basis,str(as_of),direct,
          [(str(r.effective_from),str(r.per_litre),r.chart_basis) for r in current_schedule],
          sorted((fid,r.mode,str(r.effective_from)) for fid,r in rules.items()),serial],default=str).encode()).hexdigest()
    farmers={f.id:f for f in db.query(Customer).filter_by(dairy_id=did).all()}
    summary={}
    for item in changes:
        fid=item[3];f=farmers[fid]
        entry=summary.setdefault(fid,{'code':f.code,'name':f.name,'count':0,'increase':ZERO,'gross_increase':ZERO,'held_increase':ZERO})
        entry['count']+=1
        entry['gross_increase']+=item[10]-item[13]
        entry['held_increase']+=dec(item[11]['bakshis_withheld'])-dec(item[2].bakshis_withheld)
        entry['increase']=entry['gross_increase']-entry['held_increase']
    result={'digest':digest,'start':str(start),'end':str(today),'rate':str(policy.per_litre),
            'rows':len(changes),'farmers':list(summary.values()),'increase':str(sum((x['increase'] for x in summary.values()),ZERO)),
            'term_end':str(end),'chart_basis':policy.chart_basis,'settings_date':str(as_of),
            'scheduled_dates_changed':changed_schedule}
    if expected_digest is None:return result
    if expected_digest!=digest:raise HTTPException(409,'Milk or settings changed; preview again')
    # Backdate only the agreed current open segment, never an already finalized period.
    for model,filters,values in [(DairyBakshisRule,{'dairy_id':did},{'per_litre':policy.per_litre,'chart_basis':policy.chart_basis})]+[
        (FarmerBakshisRule,{'dairy_id':did,'farmer_id':fid},{'mode':r.mode}) for fid,r in rules.items()]:
        m=db.query(model).filter_by(**filters,effective_from=start).first()
        if m is None:m=model(**filters,effective_from=start,**values);db.add(m)
        else:
            for k,v in values.items():setattr(m,k,v)
        # Existing in-segment rules are deliberately reconciled to the reviewed setting.
        through=end if direct and model is DairyBakshisRule else as_of if direct else today
        for m in db.query(model).filter_by(**filters).filter(model.effective_from>start,model.effective_from<=through).all():
            for k,v in values.items():setattr(m,k,v)
    ledger=LedgerService(db,did)
    for source,row,val,fid,day,qty,fat,snf,shift,rate,amount,meta,old,old_amount in changes:
        ref=f'bonus-price-{source}-{row.id}-v{row.version}'
        from .bill_presentation import farmer_milk_line
        common={'litres':str(qty),'fat':str(fat),'snf':str(snf)}
        before={**common,'rate':str(old),'amount':str(old_amount),'bakshis_withheld':str(val.bakshis_withheld or 0),
                'bakshis_rate':str(val.bakshis_rate) if val.bakshis_rate is not None else None}
        after={**common,'rate':str(rate),'amount':str(amount),'bakshis_withheld':str(meta['bakshis_withheld'] or 0),
               'bakshis_rate':str(meta['bakshis_rate']) if meta['bakshis_rate'] is not None else None}
        shown_before,shown_after=farmer_milk_line(before),farmer_milk_line(after)
        visible_change=any(dec(shown_before[k])!=dec(shown_after[k]) for k in ('rate','amount'))
        val.rate_per_litre=rate
        if source=='V3':
            val.amount=amount
            for k,v in meta.items():setattr(val,k,v)
            row.version+=1
            if row.delivery_state=='SENT' and visible_change:
                notify(db,ctx,row,f'MILK_CORRECTED_V{row.version}','दूध दर दुरुस्ती',
                    'सुधारित: '+farmer_milk_message(db,did,fid,day,shift,'cow',qty,fat,snf,rate,amount,meta['bakshis_withheld'],meta['bakshis_rate']))
        else:
            row.calculated_amount=amount;row.amount=amount
            row.bakshis_mode=meta['bakshis_mode'];row.bakshis_rate_adjustment=meta['bakshis_rate_adjustment'];row.bakshis_rate=meta['bakshis_rate'];row.bakshis_withheld=meta['bakshis_withheld']
            if amount!=old_amount:
                ledger.post(fid,'milk_correction',amount-old_amount,'Milk rate correction',ref,day)
            if visible_change:
                note=V3Notification(dairy_id=did,farmer_id=fid,kind='MILK_RATE_CORRECTED',title='दूध दर दुरुस्ती',
                    message='सुधारित: '+farmer_milk_message(db,did,fid,day,shift,'cow',qty,fat,snf,rate,amount,meta['bakshis_withheld'],meta['bakshis_rate']))
                db.add(note);db.flush();db.add(V3OutboxEvent(dairy_id=did,notification_id=note.id,event_type=note.kind))
        record_audit(db,did,ctx.user.id,'milk_rate_corrected_for_bakshis','v3_milk_collection' if source=='V3' else 'scan_row',row.id,
            {'version':row.version,'reason':'दूध दर दुरुस्ती','before':before,'after':after,'reference':ref})
    record_audit(db,did,ctx.user.id,'open_term_bakshis_applied','dairy',did,
        {'start':str(start),'end':str(today),'settings_date':str(as_of),'premium':str(policy.per_litre),'rows':len(changes),'direct_rule':direct,'term_end':str(end),
         'scheduled_dates_changed':changed_schedule,'chart_basis':policy.chart_basis})
    db.commit()
    return dict(result,applied=True)
