"""Predictable finance calculations. No LLM arithmetic and no client-supplied totals."""
from __future__ import annotations
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import func
from collections import defaultdict
from sqlalchemy.orm import Session, selectinload
from ..models import (Customer, ScanBatch, ScanRow, FeedSale, LedgerEntry,
    Dairy, DairyFinancialPolicy, Advance, AnamatEntry, CustomerBill, BillingPeriod,
    FeedSaleItem, MilkDispatch, OperatingExpense, DairyCenter, FarmerMasterProfile)
from .amount_words import marathi_rupees
from .recovery import allocate, priority_order, previous_lots
from fastapi import HTTPException

CENT = Decimal('0.01')
ZERO = Decimal('0.00')
def dec(v): return Decimal(str(v or 0))
def cash(v): return dec(v).quantize(CENT, rounding=ROUND_HALF_UP)
def iso(d): return d.isoformat()

def term_for(day: date) -> tuple[date, date]:
    last = monthrange(day.year, day.month)[1]
    start = 1 if day.day <= 10 else 11 if day.day <= 20 else 21
    end = 10 if start == 1 else 20 if start == 11 else last
    return date(day.year, day.month, start), date(day.year, day.month, end)

class SettlementIssue(HTTPException):
    """An expected farmer-specific financial conflict, not a programming/DB error."""
    def __init__(self, kind, customer, center_name, message, **details):
        self.issue = dict(kind=kind, customer_id=customer.id, code=customer.code,
                          name=customer.name, center_name=center_name, message=message, **details)
        super().__init__(409, self.issue)


class SettlementService:
    def __init__(self, db: Session, dairy_id: int):
        self.db, self.dairy_id = db, dairy_id
        self._term_adjustments = {}
        self._milk_reconciliations = {}
        self._centers = None
        self._policies = {}
        self._batch = None
        self._recovery_priority = None
        self._ignore_distribution = False

    def recovery_priority(self):
        if self._recovery_priority is None:
            stored = self.db.query(Dairy.recovery_priority).filter_by(id=self.dairy_id).scalar()
            self._recovery_priority = priority_order(stored)
        return self._recovery_priority

    def _center_name(self, center_id):
        if self._centers is None:
            self._centers = {c.id:c.name for c in self.db.query(DairyCenter).filter_by(
                dairy_id=self.dairy_id).all()}
        return self._centers.get(center_id, '')

    def reconciliation(self, start: date, end: date):
        key = (start, end)
        if key not in self._milk_reconciliations:
            from .milk_reconciliation import MilkReconciliation
            self._milk_reconciliations[key] = MilkReconciliation(
                self.db, self.dairy_id, start, end)
        return self._milk_reconciliations[key]

    def policy(self, day):
        if day in self._policies:
            return self._policies[day]
        self._policies[day] = self.db.query(DairyFinancialPolicy).filter(
            DairyFinancialPolicy.dairy_id == self.dairy_id,
            DairyFinancialPolicy.effective_from <= day,
            (DairyFinancialPolicy.effective_to.is_(None) | (DairyFinancialPolicy.effective_to >= day)),
        ).order_by(DairyFinancialPolicy.effective_from.desc()).first()

        return self._policies[day]

    def _anamat_for_lines(self, profile, milk_lines):
        """One shared calculation; round each milk line exactly as the bill does."""
        anamat = ZERO
        anamat_rate_details = []
        for row in milk_lines:
            row_day = date.fromisoformat(row['date'])
            row_policy = self.policy(row_day)
            farmer_rate = dec(profile.bachat_per_litre) if profile else ZERO
            effective_from = profile.financial_effective_from if profile else None
            if farmer_rate > ZERO and (effective_from is None or effective_from <= row_day):
                rate = farmer_rate
            elif not row_policy or not row_policy.anamat_enabled:
                rate = ZERO
            elif row['milk_type'] == 'cow' and row_policy.anamat_cow_rate is not None:
                rate = row_policy.anamat_cow_rate
            elif row['milk_type'] == 'buffalo' and row_policy.anamat_buffalo_rate is not None:
                rate = row_policy.anamat_buffalo_rate
            else:
                rate = row_policy.anamat_rate
            line_amount = cash(dec(row['litres']) * dec(rate))
            anamat += line_amount
            anamat_rate_details.append({'date':row['date'],'rate':str(cash(dec(rate))),
                                        'litres':str(dec(row['litres'])),'amount':str(line_amount)})
        anamat = cash(anamat)
        return anamat, anamat_rate_details

    def available_anamat(self, start, end):
        """Project funded savings, excluding the proposed distribution itself."""
        self._ignore_distribution = True
        try:
            return {b['customer_id']: max(ZERO, cash(b['anamat_balance']))
                    for b in self.term_preview(start, end, include_inactive=True, isolate_issues=True)['bills']}
        finally:
            self._ignore_distribution = False

    def customer_preview(self, customer: Customer, start: date, end: date):
        # Only approved entries contribute. Use frozen per-row amounts and rates.
        milk_rows = self._batch["milk_rows"].get(customer.id, []) if self._batch is not None else self.db.query(ScanRow).join(ScanBatch).filter(
            ScanRow.dairy_id == self.dairy_id, ScanRow.customer_id == customer.id,
            ScanRow.approved.is_(True), ScanBatch.kind.in_(['milk','MILK_REGISTER']),
            ScanRow.collection_date.between(start, end)).order_by(ScanRow.collection_date, ScanRow.id).all()
        milk_lines = [{
            'date': iso(r.collection_date), 'litres': str(dec(r.quantity)), 'fat': r.fat,
            'snf': r.snf, 'milk_type': r.milk_type, 'session': r.session,
            'rate': str(dec(r.rate_per_litre)), 'amount': str(cash(r.calculated_amount)),
            'scan_row_id': r.id, 'v3_collection_id': None,
            'chart_id': r.rate_chart_id, 'source': 'V2',
        } for r in milk_rows]
        milk_lines.extend(self.reconciliation(start, end).lines_by_farmer.get(customer.id, []))
        milk_lines.sort(key=lambda r: (r['date'], str(r['session']), str(r['milk_type'])))
        litres = sum((dec(r['litres']) for r in milk_lines), Decimal(0))
        milk = sum((cash(r['amount']) for r in milk_lines), ZERO)
        feed_sales = self._batch["feed_sales"].get(customer.id, []) if self._batch is not None else self.db.query(FeedSale).options(selectinload(FeedSale.items).joinedload(FeedSaleItem.product)).filter(
            FeedSale.dairy_id == self.dairy_id, FeedSale.customer_id == customer.id,
            FeedSale.sale_date.between(start,end), FeedSale.voided_at.is_(None)).all()
        feed = sum((cash(s.total_amount) for s in feed_sales), ZERO)
        feed_lines = [{'date':iso(s.sale_date),'sale_id':s.id,'amount':str(cash(s.total_amount)), 'items':[{'product':i.product.product_name if i.product else 'पशुखाद्य', 'quantity':str(i.quantity), 'unit':i.product.unit if i.product else '', 'amount':str(cash(i.line_total))} for i in s.items]} for s in feed_sales]
        # Legacy manual feed purchases are debits without FeedSale.
        manual_feed = self._batch["manual_feed"].get(customer.id, []) if self._batch is not None else self.db.query(LedgerEntry).filter(
            LedgerEntry.dairy_id==self.dairy_id, LedgerEntry.customer_id==customer.id,
            LedgerEntry.entry_type=='feed_debit', LedgerEntry.entry_date.between(start,end),
            ~LedgerEntry.reference.like('feed-sale-%')).all()
        feed += sum((-cash(e.amount) for e in manual_feed), ZERO)
        feed_lines.extend({'date':iso(e.entry_date),'reference':e.reference,'amount':str(-cash(e.amount))} for e in manual_feed)
        policy = self.policy(end)
        profile = self._batch["profiles"].get(customer.id) if self._batch is not None else self.db.query(FarmerMasterProfile).filter_by(
            dairy_id=self.dairy_id, farmer_id=customer.id).first()
        anamat, anamat_rate_details = self._anamat_for_lines(profile, milk_lines)
        anamat_rate = cash(anamat / litres) if litres > ZERO else ZERO

        advances = self._batch["advances"].get(customer.id, []) if self._batch is not None else self.db.query(Advance).filter(
            Advance.dairy_id == self.dairy_id, Advance.customer_id == customer.id,
            Advance.advance_date <= end, Advance.outstanding > 0).order_by(Advance.advance_date, Advance.id).all()
        planned=[]
        annual = dec(policy.annual_interest_rate) if policy and policy.interest_enabled else ZERO
        duration=Decimal((end-start).days+1)
        basis=Decimal(360 if policy and policy.day_count_convention == 'ACTUAL_360' else 365)
        for adv in advances:
            installment = min(cash(adv.outstanding), cash(adv.installment))
            # New advances only accrue from their actual issue date.
            effective_days=Decimal(max(0,(end-max(start,adv.advance_date)).days+1))
            interest_basis = dec(adv.principal if policy and policy.interest_method=='SIMPLE' else adv.outstanding)
            if adv.term_interest_rate is not None:
                # Explicit percentage per 10-day billing term. Prorate mid-term advances.
                interest = cash(interest_basis * dec(adv.term_interest_rate) / Decimal(100)
                                * effective_days / duration)
            else:
                interest = cash(interest_basis * annual / Decimal(100) * effective_days / basis)
            planned.append({'advance_id':adv.id,'installment':str(installment),
                            'interest':str(interest),'opening_principal':str(cash(adv.outstanding))})
        # Recover only the unpaid lots from the latest finalized snapshot.
        previous = self._batch["previous"].get(customer.id) if self._batch is not None else self.db.query(CustomerBill).join(BillingPeriod).filter(
            CustomerBill.dairy_id==self.dairy_id,CustomerBill.customer_id==customer.id,
            BillingPeriod.status=='FINALIZED',BillingPeriod.end_date < start
        ).order_by(BillingPeriod.end_date.desc(), CustomerBill.id.desc()).first()
        prior = previous.snapshot if previous else None
        opening_carry = sum((cash(lot['amount']) for lot in previous_lots(prior)), ZERO)
        management_deduction = cash(policy.management_deduction) if policy and litres > ZERO else ZERO
        # The same configuration is prefetched once per requested term, not once per farmer.
        key=(start,end)
        if key not in self._term_adjustments:
            from .finance_v39 import TermAdjustments
            self._term_adjustments[key]=TermAdjustments(self.db,self.dairy_id,start,end)
        from .settlement_credits import credit_values
        credit_rows = self._batch["credits"].get(customer.id, []) if self._batch is not None else None
        if self._ignore_distribution:
            if credit_rows is None:
                from .settlement_credits import drafts
                credit_rows = [r for r in drafts(self.db,self.dairy_id,start,end) if r.customer_id==customer.id]
            credit_rows = [r for r in credit_rows if r.kind != 'ANAMAT']
        distribution, scheduled_rebate = credit_values(self.db,self.dairy_id,customer.id,start,end,rows=credit_rows)
        ghasara_litres, ghasara_amount, ghasara_rules = self._term_adjustments[key].ghasara(customer.id,milk_lines)
        additional=self._term_adjustments[key].for_farmer(
            customer.id, milk_lines, milk+distribution+scheduled_rebate, litres)
        additional['annual_rebate']=str(cash(dec(additional['annual_rebate'])+scheduled_rebate))
        additional['year_end_bonus']=str(cash(dec(additional['year_end_bonus'])+scheduled_rebate))
        difference_amount = dec(additional['difference_amount'])
        rebate_amount = dec(additional['annual_rebate'])
        positive_difference = cash(max(ZERO, difference_amount))
        difference_deduction = cash(max(ZERO, -difference_amount))
        total_earnings = cash(milk + positive_difference + rebate_amount + distribution)
        current = {'feed': feed, 'anamat': anamat, 'management': management_deduction,
                   'ghasara': ghasara_amount, 'rate_difference': difference_deduction,
                   'platform_fee': additional['platform_fee_due']}
        try:
            recovery = allocate(total_earnings, current, prior, planned, self.recovery_priority(), end)
        except ValueError as exc:
            raise SettlementIssue('RECOVERY_REVIEW', customer, self._center_name(customer.center_id), str(exc)) from exc
        repayments = recovery['repayments']
        categories = recovery['categories']
        def recovered(category):
            return cash(categories[category]['recovered'])
        advance_outstanding_before = sum((dec(r['opening_principal']) for r in repayments), ZERO)
        advance_outstanding_after = cash(categories['advance_principal']['outstanding'])
        principal_total = recovered('advance_principal')
        interest_total = recovered('advance_interest')
        anamat_collected = recovered('anamat')
        application_charges = recovered('platform_fee')
        other_deductions = recovered('rate_difference') + recovered('legacy') + recovered('other')
        total_deductions = cash(recovery['total_recovered'])
        payout = cash(recovery['payout'])
        additional.update(platform_fee_due=str(cash(categories['platform_fee']['old_due'])+cash(categories['platform_fee']['new_due'])),
                          platform_fee_collected=str(application_charges),
                          platform_fee_uncollected=categories['platform_fee']['outstanding'],
                          payable=str(payout), payout=str(payout), carry_forward=recovery['total_overdue'])
        accumulated = self._batch["balances"].get(customer.id, ZERO) if self._batch is not None else self.db.query(func.coalesce(func.sum(AnamatEntry.amount),0)).filter(
            AnamatEntry.dairy_id == self.dairy_id, AnamatEntry.customer_id == customer.id, AnamatEntry.entry_date <= end).scalar()
        if distribution:
            # Do not let a distribution finance its own savings deposit.
            without_distribution = allocate(total_earnings-distribution, current, prior, planned, self.recovery_priority(), end)
            funded = max(ZERO, cash(accumulated) + cash(without_distribution['categories']['anamat']['recovered']))
            if distribution > funded:
                raise SettlementIssue('ANAMAT_SHORTFALL', customer, self._center_name(customer.center_id),
                    'Anamat distribution exceeds actually funded savings; review distribution or recovery priority',
                    requested=str(distribution), available=str(funded), shortfall=str(cash(distribution-funded)))
        difference_lines = additional.get('difference_lines') or []
        if litres > ZERO and difference_lines:
            weighted_difference = sum((dec(line.get('per_litre',0)) * dec(next((r['litres'] for r in milk_lines if r['scan_row_id'] == line.get('scan_row_id')),0)) for line in difference_lines),ZERO)
            difference_rate = cash(weighted_difference / litres)
        else:
            difference_rate = ZERO

        return {
            'customer_id':customer.id, 'code':customer.code,'name':customer.name,
            'center_id':customer.center_id, 'center_name':self._center_name(customer.center_id),
            'payout_method': customer.payout_method,
            'phone':customer.phone,'start':iso(start),'end':iso(end),
            'litres':str(litres),'eligible_milk_litres':str(litres),'milk_amount':str(cash(milk)), 'milk_lines':milk_lines,
            'anamat_rate':str(anamat_rate),'anamat_amount':str(anamat_collected),'anamat_due_current':str(anamat),'anamat_rate_details':anamat_rate_details,
            'management_deduction':str(recovered('management')),
            'ghasara_litres':str(ghasara_litres),'ghasara_amount':str(recovered('ghasara')),'ghasara_due_current':str(ghasara_amount),'ghasara_rules':ghasara_rules,
            'difference_rate':str(difference_rate),
            'difference_amount':str(difference_amount),'rebate_amount':str(rebate_amount),
            'anamat_distribution':str(distribution),'scheduled_rebate':str(scheduled_rebate),'other_earnings':str(ZERO),'feed_amount':str(recovered('feed')),'feed_purchase_amount':str(cash(feed)),'feed_lines':feed_lines,
            'feed_deduction':str(recovered('feed')),
            'advance_principal':str(cash(principal_total)),'advance_installment':str(cash(principal_total)),
            'advance_interest':str(cash(interest_total)),
            'application_charges':str(application_charges),'other_deductions':str(other_deductions),
            'total_earnings':str(total_earnings),'total_deductions':str(total_deductions),
            'final_payable':str(cash(dec(additional['payable']))),
            'payable_in_words':marathi_rupees(cash(dec(additional['payable']))),
            'advance_outstanding_before':str(cash(advance_outstanding_before)),
            'advance_outstanding_after':str(cash(advance_outstanding_after)),
            'advance_outstanding':str(cash(advance_outstanding_after)),
            'repayments':repayments,'anamat_balance':str(cash(dec(accumulated)+anamat_collected-distribution)),
            'recovery':recovery,'outstanding_total':recovery['total_outstanding'],
            'rate_difference_recovered':str(recovered('rate_difference')),
            'opening_carry_forward':str(opening_carry),
            **additional,
            'has_activity':bool(milk_lines or feed_lines or advances or opening_carry or dec(additional['annual_rebate']) or distribution),
            'policy_version':policy.version if policy else None,
            'needs_attention':(len(milk_lines)==0 and bool(feed_lines))
        }

    def _prefetch(self, start, end):
        data = {}
        def group(name, rows, key):
            grouped = defaultdict(list)
            for row in rows:
                grouped[getattr(row, key)].append(row)
            data[name] = grouped
        group("milk_rows", self.db.query(ScanRow).join(ScanBatch).filter(
            ScanRow.dairy_id == self.dairy_id,
            ScanRow.approved.is_(True), ScanBatch.kind.in_(['milk','MILK_REGISTER']),
            ScanRow.collection_date.between(start, end)).order_by(ScanRow.collection_date, ScanRow.id).all(), "customer_id")
        group("feed_sales", self.db.query(FeedSale).options(selectinload(FeedSale.items).joinedload(FeedSaleItem.product)).filter(
            FeedSale.dairy_id == self.dairy_id,
            FeedSale.sale_date.between(start,end), FeedSale.voided_at.is_(None)).all(), "customer_id")
        group("manual_feed", self.db.query(LedgerEntry).filter(
            LedgerEntry.dairy_id==self.dairy_id,
            LedgerEntry.entry_type=='feed_debit', LedgerEntry.entry_date.between(start,end),
            ~LedgerEntry.reference.like('feed-sale-%')).all(), "customer_id")
        group("advances", self.db.query(Advance).filter(
            Advance.dairy_id == self.dairy_id,
            Advance.advance_date <= end, Advance.outstanding > 0).order_by(Advance.advance_date, Advance.id).all(), "customer_id")
        data['profiles'] = {r.farmer_id:r for r in self.db.query(FarmerMasterProfile).filter_by(dairy_id=self.dairy_id).all()}
        ranked = self.db.query(CustomerBill.id.label('bill_id'), func.row_number().over(
            partition_by=CustomerBill.customer_id, order_by=(BillingPeriod.end_date.desc(), CustomerBill.id.desc())).label('rn')).join(BillingPeriod).filter(
            CustomerBill.dairy_id==self.dairy_id, BillingPeriod.status=='FINALIZED', BillingPeriod.end_date<start).subquery()
        data['previous'] = {r.customer_id:r for r in self.db.query(CustomerBill).join(ranked, CustomerBill.id==ranked.c.bill_id).filter(ranked.c.rn==1).all()}
        data['balances'] = dict(self.db.query(AnamatEntry.customer_id, func.sum(AnamatEntry.amount)).filter(
            AnamatEntry.dairy_id==self.dairy_id, AnamatEntry.entry_date<=end).group_by(AnamatEntry.customer_id).all())
        from .settlement_credits import drafts
        group('credits', drafts(self.db,self.dairy_id,start,end), 'customer_id')
        return data

    def term_preview(self, start:date, end:date, *, include_inactive=False, isolate_issues=False):
        # Include recently inactive farmers with historical/financial activity.
        # An inactive farmer must not lose their earned settlement.
        customers=self.db.query(Customer).filter_by(dairy_id=self.dairy_id).order_by(Customer.code).all()
        bills=[]
        issues=[]
        self._batch = self._prefetch(start,end)
        try:
            for c in customers:
                try:
                    bill=self.customer_preview(c,start,end)
                except SettlementIssue as exc:
                    if not isolate_issues:
                        raise
                    issues.append(exc.issue)
                    continue
                if include_inactive or c.active or bill['has_activity']:
                    bills.append(bill)
        finally:
            self._batch = None
        if (start,end) not in self._term_adjustments:
            from .finance_v39 import TermAdjustments
            self._term_adjustments[(start,end)]=TermAdjustments(self.db,self.dairy_id,start,end)
        return {'start':iso(start),'end':iso(end),'bills':bills,'settlement_issues':issues,'totals_partial':bool(issues),
            **self.reconciliation(start,end).details(),
            'totals':{key:str(sum((dec(b[key]) for b in bills),ZERO)) for key in
              ('litres','milk_amount','feed_amount','advance_principal','advance_interest','anamat_amount',
               'difference_amount','annual_rebate','year_end_bonus','special_bonus','platform_fee_due','platform_fee_collected',
               'management_deduction','ghasara_amount','ghasara_litres',
               'platform_fee_uncollected','payable')},
            'bill_count':len(bills),
            'owner_subscription_due':str(self._term_adjustments[(start,end)].owner_subscription)}

    def milk_summary(self,start:date,end:date):
        rows=self.db.query(ScanRow,Customer).join(ScanBatch,ScanBatch.id==ScanRow.batch_id).join(Customer,Customer.id==ScanRow.customer_id).filter(
            ScanRow.dairy_id==self.dairy_id,ScanRow.approved.is_(True),
            ScanBatch.kind.in_(['milk','MILK_REGISTER']),
            ScanRow.collection_date.between(start,end)).order_by(ScanRow.collection_date.desc(),Customer.code).all()
        results=[{ 'id':r.id,'source':'V2','date':iso(r.collection_date),'customer_id':c.id,'code':c.code,
            'name':c.name,'quantity':r.quantity,'fat':r.fat,'snf':r.snf,'session':r.session,
            'milk_type':r.milk_type,'rate':str(dec(r.rate_per_litre)),
            'amount':str(cash(r.calculated_amount)),'chart_id':r.rate_chart_id,'version':r.version} for r,c in rows]
        rec=self.reconciliation(start,end)
        if rec.lines_by_farmer:
            farmers={c.id:c for c in self.db.query(Customer).filter(
                Customer.dairy_id==self.dairy_id,
                Customer.id.in_(list(rec.lines_by_farmer))).all()}
            for fid,lines in rec.lines_by_farmer.items():
                farmer=farmers.get(fid)
                if farmer is None:continue
                for item in lines:
                    results.append({"id":item["v3_collection_id"],"source":"V3",
                        "date":item["date"],"customer_id":fid,"code":farmer.code,
                        "name":farmer.name,"quantity":item["litres"],
                        "fat":item["fat"],"snf":item["snf"],"session":item["session"],
                        "milk_type":item["milk_type"],"rate":item["rate"],
                        "amount":item["amount"],"chart_id":item["chart_id"]})
        return sorted(results,key=lambda r:(r['date'],str(r['code'])),reverse=True)

    def business_report(self,start,end):
        preview=self.term_preview(start,end,isolate_issues=True)
        partial=preview['totals_partial']
        # Per-litre differences and annual rebates change the dairy's milk procurement cost.
        # Platform fees are a split of that cost, NOT an additional expense.
        milk_cost=(dec(preview['totals']['milk_amount'])+dec(preview['totals'].get('difference_amount'))
                   +dec(preview['totals'].get('annual_rebate')))
        sales=self.db.query(MilkDispatch).filter(MilkDispatch.dairy_id==self.dairy_id, MilkDispatch.voided_at.is_(None), MilkDispatch.dispatch_date.between(start,end)).all()
        expenses=self.db.query(OperatingExpense).filter(OperatingExpense.dairy_id==self.dairy_id,OperatingExpense.expense_date.between(start,end)).all()
        feed_items=self.db.query(FeedSaleItem).join(FeedSale).filter(
            FeedSale.dairy_id==self.dairy_id,FeedSale.sale_date.between(start,end),
            FeedSale.voided_at.is_(None)).all()
        feed_rev=sum((dec(x.line_total) for x in feed_items),ZERO)
        feed_cost=sum((cash(dec(x.quantity)*dec(x.purchase_cost)) for x in feed_items),ZERO)
        milk_revenue=sum((cash(x.amount) for x in sales),ZERO)
        other_cost=sum((cash(x.amount) for x in expenses),ZERO)
        other_cost+=dec(preview.get('owner_subscription_due',0))
        return {'start':iso(start),'end':iso(end),'litres':None if partial else preview['totals']['litres'],
            'milk_cost':None if partial else str(milk_cost),'milk_revenue':str(milk_revenue),
            'feed_revenue':str(feed_rev),'feed_cost':str(feed_cost),
            'feed_margin':str(cash(feed_rev-feed_cost)), 'expenses':str(other_cost),
            'estimated_surplus':str(cash(milk_revenue-milk_cost+feed_rev-feed_cost-other_cost)) if sales and not partial else None,
            'settlement_issues':preview['settlement_issues'],
            'complete':bool(sales) and not partial,'milk_dispatch_count':len(sales),
            'note':'Resolve the settlement issues before calculating surplus.' if partial else 'Estimated operating surplus, not audited profit. Enter all sales and expenses.' if sales else 'Add milk dispatch/sales to calculate margin.'}
