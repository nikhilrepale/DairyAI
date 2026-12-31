"""Operating estimates, not a settlement or a cash-flow ledger."""
from datetime import timedelta
from collections import defaultdict
from sqlalchemy import func
from ..models import (AnnualMilkRebate, MilkBonusAward, OperatingExpense, FeedSale, FeedSaleItem,
                      SettlementCreditDraft, PlatformSubscriptionInvoice, BillingPeriod, FarmerMasterProfile, CustomerBill, DairyRuleVersion)
from .settlements import ZERO, cash, dec, term_for, SettlementService
from .owner_milk_sales import milk_days, margin_ready
from .finance_v39 import TermAdjustments, InvalidFinancialRule


def operating_report(db,did,start,end):
    days=milk_days(db,did,start,end)
    adjustments=TermAdjustments(db,did,start,end)
    costs=defaultdict(lambda: defaultdict(lambda: ZERO))
    issues=[]
    service=SettlementService(db,did)
    profiles={r.farmer_id:r for r in db.query(FarmerMasterProfile).filter_by(dairy_id=did)}
    # For settled dates use actual recovered Anamat from frozen bills rather than current rules.
    # For unsettled dates the nominal amount is an estimate, not earned revenue.
    for bill,period in db.query(CustomerBill,BillingPeriod).join(BillingPeriod).filter(
            CustomerBill.dairy_id==did,BillingPeriod.dairy_id==did,BillingPeriod.status=='FINALIZED',
            BillingPeriod.end_date.between(start,end)):
        costs[period.end_date]['anamat_collected']+=dec(bill.anamat_amount)
        snap=bill.snapshot or {}
        # New earnings, deferred liabilities and real physical shrinkage change
        # milk cost; debt recovery/reserve release do not earn income a second time.
        applied=dec(snap.get('custom_rate_delta'))
        applied+=sum((dec(x['amount']) for x in snap.get('custom_rule_deferred',[])),ZERO)
        applied+=sum((dec(x['amount']) for x in snap.get('custom_rule_credits',[]) if x.get('kind')=='CREDIT'),ZERO)
        applied-=sum((dec(x['recovered']) for x in snap.get('recovery',{}).get('categories',{}).values()
                      if x.get('rule_meta',{}).get('kind')=='QUANTITY'),ZERO)
        costs[period.end_date]['custom_rule_adjustment']+=applied
    finalized=db.query(BillingPeriod).filter(BillingPeriod.dairy_id==did,BillingPeriod.status=='FINALIZED',
                  BillingPeriod.start_date<=end,BillingPeriod.end_date>=start).all()
    rule_versions=db.query(DairyRuleVersion).filter(DairyRuleVersion.dairy_id==did,
                  DairyRuleVersion.status=='ACTIVE',DairyRuleVersion.effective_from<=end).order_by(
                  DairyRuleVersion.effective_from,DairyRuleVersion.revision).all()
    def rules_enabled(day):
        current={r.rule_key:r.definition for r in rule_versions if r.effective_from<=day}
        return any(r.get('enabled',True) for r in current.values())
    pending_rules=0

    for day, item in days.items():
        grouped=defaultdict(list)
        costs[day]['immediate_bakshis']=sum((line['immediate_bakshis'] for _,line in item['lines']),ZERO)
        costs[day]['deferred_bakshis']=sum((line['deferred_bakshis'] for _,line in item['lines']),ZERO)
        for fid,line in item['lines']:
            grouped[fid].append(line)
        for fid,lines in grouped.items():
            try:
                costs[day]['difference']+=adjustments.difference(fid,lines)[0]
                costs[day]['anamat_due']+=service._anamat_for_lines(profiles.get(fid),lines,fid)[0]
            except InvalidFinancialRule:
                issues.append({'date':day.isoformat(),'customer_id':fid,'message':'Review rate difference'})
    for model in (AnnualMilkRebate,MilkBonusAward):
        for day,amount in db.query(model.payout_end,func.sum(model.amount_snapshot)).filter(
                model.dairy_id==did,model.status=='APPROVED',model.payout_end.between(start,end)).group_by(model.payout_end):
            costs[day]['bonus']+=cash(amount)
    for day,held in db.query(MilkBonusAward.payout_end,func.sum(MilkBonusAward.deferred_amount_snapshot)).filter(
            MilkBonusAward.dairy_id==did,MilkBonusAward.status=='APPROVED',MilkBonusAward.payout_end.between(start,end)).group_by(MilkBonusAward.payout_end):
        costs[day]['deferred_settled']+=cash(held)
    # Draft rebates are estimates; never count legacy reserve releases a second time.
    from ..routes.bonus_messages import eligible_totals
    snapshots={}
    for row in db.query(SettlementCreditDraft).filter(SettlementCreditDraft.dairy_id==did,
            SettlementCreditDraft.kind=='REBATE',SettlementCreditDraft.value>0,
            SettlementCreditDraft.end_date.between(start,end)):
        if row.end_date not in snapshots:
            from datetime import date
            from fastapi import HTTPException
            try:
                snapshots[row.end_date]=eligible_totals(db,did,date(1900,1,1),row.end_date)
            except HTTPException:
                snapshots[row.end_date]=None
        if snapshots[row.end_date] is None:
            issues.append({'date':row.end_date.isoformat(),'customer_id':row.customer_id,'message':'Reconcile duplicate milk before bonus'})
            continue
        qty=snapshots[row.end_date].get(row.customer_id,ZERO)
        if row.eligible_litres_snapshot is not None and qty!=dec(row.eligible_litres_snapshot):
            issues.append({'date':row.end_date.isoformat(),'customer_id':row.customer_id,'message':'Review bonus'})
            continue
        costs[row.end_date]['scheduled_bonus']+=cash(qty*dec(row.value))
        from .settlement_credits import eligible,deferred_liability
        legacy,v3,_,_=eligible(db,did,row.customer_id,row.end_date)
        costs[row.end_date]['scheduled_deferred_settled']+=deferred_liability(db,did,legacy,v3)
    for day,amount in db.query(OperatingExpense.expense_date,func.sum(OperatingExpense.amount)).filter(
            OperatingExpense.dairy_id==did,OperatingExpense.expense_date.between(start,end)).group_by(OperatingExpense.expense_date):
        costs[day]['expenses']+=cash(amount)
    for day,qty,unit_cost,amount in db.query(FeedSale.sale_date,FeedSaleItem.quantity,
            FeedSaleItem.purchase_cost,FeedSaleItem.line_total).join(FeedSale,FeedSale.id==FeedSaleItem.sale_id).filter(
            FeedSale.dairy_id==did,FeedSaleItem.dairy_id==did,FeedSale.voided_at.is_(None),
            FeedSale.sale_date.between(start,end)):
        costs[day]['feed_revenue']+=cash(amount)
        costs[day]['feed_cost']+=cash(dec(qty)*dec(unit_cost))
    # Charge each actual term only once, on its closing day. Use frozen invoice for finalized terms.
    invoices=dict(db.query(BillingPeriod.end_date,PlatformSubscriptionInvoice.amount).join(
        PlatformSubscriptionInvoice,PlatformSubscriptionInvoice.period_id==BillingPeriod.id).filter(
        BillingPeriod.dairy_id==did,PlatformSubscriptionInvoice.dairy_id==did,
        BillingPeriod.end_date.between(start,end),BillingPeriod.status=='FINALIZED'))
    term_start,term_end=term_for(start,db,did)
    while term_end<=end:
        costs[term_end]['expenses']+=cash(invoices[term_end] if term_end in invoices else
            TermAdjustments(db,did,term_start,term_end).owner_subscription)
        term_start,term_end=term_for(term_end+timedelta(days=1),db,did)
    totals=defaultdict(lambda: ZERO)
    rows=[]
    incomplete_days=0
    milk_active_days=0
    approved_days=0
    pending_purchases=0
    pending_sales=0
    day=start
    while day<=end:
        item=days[day]; c=costs[day]
        raw=cash(item['incoming_amount']); revenue=cash(item['outgoing_amount'])
        feed_margin=cash(c['feed_revenue']-c['feed_cost'])
        milk_cost=cash(raw+c['difference']+c['bonus']+c['scheduled_bonus']-c['deferred_settled']-c['scheduled_deferred_settled']+c['custom_rule_adjustment'])
        spread=cash(revenue-raw)
        net=cash(revenue-milk_cost+feed_margin-c['expenses'])
        pending=item['pending_prices']; count=item['dispatch_count']
        active=bool(item['purchase_count'] or count or item['pending_purchase'] or item['pending_sales'])
        ready=margin_ready(item)
        milk_active_days+=int(active)
        approved_days+=int(ready)
        pending_purchases+=item['pending_purchase']
        pending_sales+=item['pending_sales']
        pending_rule=bool(item['purchase_count'] and rules_enabled(day) and not any(p.start_date<=day<=p.end_date for p in finalized))
        if pending_rule: pending_rules+=1
        if active and not ready:
            incomplete_days+=1
        valid=(ready or not active) and not any(i['date']==day.isoformat() for i in issues)
        for k,value in dict(litres=item['incoming_litres'],milk_sale_litres=item['outgoing_litres'],milk_purchase=raw,milk_revenue=revenue,
                milk_cost=milk_cost,custom_rule_adjustment=c['custom_rule_adjustment'],milk_margin=spread,feed_revenue=c['feed_revenue'],feed_cost=c['feed_cost'],
                feed_margin=feed_margin,expenses=c['expenses'],annual_bonus=c['bonus'],
                scheduled_bonus=c['scheduled_bonus'],difference=c['difference'],
                immediate_bakshis=c['immediate_bakshis'],deferred_bakshis=c['deferred_bakshis'],
                deferred_settled=c['deferred_settled'],scheduled_deferred_settled=c['scheduled_deferred_settled'],
                bonus_payout_variance=c['bonus']-c['deferred_settled'],
                anamat_due=c['anamat_due'],anamat_collected=c['anamat_collected'],
                estimated_surplus=net,pending_prices=pending,milk_dispatch_count=count).items():
            totals[k]+=value
        rows.append(dict(date=day.isoformat(),milk_purchase=str(raw),milk_revenue=str(revenue),
            milk_purchase_litres=str(item['incoming_litres']),milk_sale_litres=str(item['outgoing_litres']),
            milk_active=active,feed_revenue=str(c['feed_revenue']),feed_cost=str(c['feed_cost']),
            milk_margin=str(spread) if ready else None, annual_bonus=str(c['bonus']),
            scheduled_bonus=str(c['scheduled_bonus']),feed_margin=str(feed_margin),
            immediate_bakshis=str(c['immediate_bakshis']),deferred_bakshis=str(c['deferred_bakshis']),
            deferred_settled=str(c['deferred_settled']),anamat_due=str(c['anamat_due']),
            expenses=str(c['expenses']),difference=str(c['difference']),
            estimated_surplus=str(net) if valid and not pending_rule and (count or not item['incoming_litres']) else None,
            custom_rule_adjustment=str(c['custom_rule_adjustment']),custom_rules_pending=pending_rule,
            pending_prices=pending, pending_purchase_count=item['pending_purchase'],
            pending_sales_count=item['pending_sales'], milk_approval_complete=ready, milk_dispatch_count=count))
        day+=timedelta(days=1)
    complete=bool(totals['milk_dispatch_count']) and not incomplete_days and not totals['pending_prices'] and not issues
    result={k:str(val) for k,val in totals.items()}
    # Reporting-only fields. Do not turn unreviewed milk or missing prices into a
    # profit/loss figure. Feed sales have their own captured cost and stay visible.
    # With no milk activity, the recorded feed/expense result is still meaningful.
    milk_status=('REVIEW_PENDING' if incomplete_days or totals['pending_prices'] else
                 'ADJUSTMENTS_PENDING' if issues else 'READY' if complete else 'NO_ACTIVITY')
    report_net=(result['estimated_surplus'] if not pending_rules and not issues and
                (complete or not milk_active_days) else None)
    result.update(start=start.isoformat(),end=end.isoformat(),daily=rows,complete=complete,
        milk_status=milk_status,milk_active_days=milk_active_days,milk_approved_days=approved_days,
        pending_purchase_count=pending_purchases,pending_sales_count=pending_sales,
        report_net=report_net,
        milk_profit_after_adjustments=(str(cash(totals['milk_revenue']-totals['milk_cost']))
            if complete and not pending_rules else None),
        milk_dispatch_count=int(totals['milk_dispatch_count']),pending_prices=int(totals['pending_prices']),
        milk_margin=result['milk_margin'] if complete else None,
        incomplete_milk_days=incomplete_days,
        estimated_surplus=result['estimated_surplus'] if complete and not pending_rules else None,
        custom_rules_pending_days=pending_rules,
        milk_cost=None if incomplete_days or totals['pending_prices'] or issues or pending_rules else result['milk_cost'],
        settlement_issues=issues,
        note='Approve milk purchase and sale for matching shifts.' if incomplete_days else
            'Configured rule cost is available after settlement; approved collection margin is provisional.' if pending_rules else
            'Review pending rates or bonus adjustments.' if totals['pending_prices'] or issues else
            'Estimated operating surplus, not audited profit. Enter all sales and expenses.' if complete else
            'Add milk dispatch/sales to calculate margin.')
    return result
