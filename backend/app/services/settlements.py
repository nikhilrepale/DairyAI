"""Predictable finance calculations. No LLM arithmetic and no client-supplied totals."""
from __future__ import annotations
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import func, or_
from collections import defaultdict
from sqlalchemy.orm import Session, selectinload
from ..models import (Customer, ScanBatch, ScanRow, FeedSale, LedgerEntry,
    Dairy, DairyFinancialPolicy, Advance, AnamatEntry, CustomerBill, BillingPeriod,
    FeedSaleItem, MilkDispatch, OperatingExpense, DairyCenter, FarmerMasterProfile, FarmerAnamatRule, FarmerTermKapat)
from .amount_words import marathi_rupees
from .business_rules import custom_presentation
from .recovery import allocate, priority_order, previous_lots
from fastapi import HTTPException

CENT = Decimal('0.01')
ZERO = Decimal('0.00')
def dec(v): return Decimal(str(v or 0))
def cash(v): return dec(v).quantize(CENT, rounding=ROUND_HALF_UP)
def iso(d): return d.isoformat()

def billing_cycle(db, did):
    from ..models import DairyRuleAccess
    access = db.get(DairyRuleAccess, did)
    return (access.onboarding or {}).get('billing_cycle','TEN_DAY') if access else 'TEN_DAY'


def term_for(day: date, db=None, did=None, *, cycle=None) -> tuple[date, date]:
    """Calendar cadence belongs to the dairy, not its payment date."""
    cycle = cycle or (billing_cycle(db,did) if db is not None and did is not None else 'TEN_DAY')
    last = monthrange(day.year, day.month)[1]
    if cycle == 'MONTHLY':
        start,end=1,last
    elif cycle == 'HALF_MONTH':
        start,end=(1,15) if day.day<=15 else (16,last)
    else:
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
        self._anamat_rules = None
        self._segment_cache = {}
        self._dairy_name = None
        self._rule_books = {}
        self._deduction_limits = {}
        self._deduction_proposals = {}
        from .kapat import KapatBook
        self._kapat = KapatBook(db,dairy_id)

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

    def _prepare_milk_lines(self, customer, milk_lines):
        return milk_lines

    def _difference_override(self, farmer_id):
        return None

    def _anamat_override(self, farmer_id):
        return None

    def _anamat_for_lines(self, profile, milk_lines, farmer_id=None, configured=None):
        """One shared calculation; round each milk line exactly as the bill does."""
        anamat = ZERO
        anamat_rate_details = []
        if farmer_id is None and profile:
            farmer_id = profile.farmer_id
        if self._anamat_rules is None:
            self._anamat_rules = defaultdict(list)
            for rule in self.db.query(FarmerAnamatRule).filter_by(dairy_id=self.dairy_id).order_by(FarmerAnamatRule.effective_from).all():
                self._anamat_rules[rule.farmer_id].append(rule)
        agreements = self._anamat_rules[farmer_id]
        override = self._anamat_override(farmer_id)
        for idx, row in enumerate(milk_lines):
            row_day = date.fromisoformat(row['date'])
            row_policy = self.policy(row_day)
            managed = self._kapat.at(row_day)
            if override is not None:
                rate = override
            elif managed is not None and 'anamat' not in managed.legacy_passthrough:
                from .kapat import managed_anamat
                rate = managed_anamat(managed,row_day,agreements,profile,carry=self._kapat.carries(farmer_id,row_day),milk_type=row['milk_type'])
            else:
                from .kapat_migration import legacy_anamat
                rate = legacy_anamat(row_policy,agreements,profile,row_day,row['milk_type'])
            custom=(configured or {}).get(idx)
            basis=dec(row['litres'])
            if custom is not None and override is None:
                rate=dec(custom['rate'])
                if custom['basis']=='BILLABLE': basis=dec(row.get('billable_litres',basis))
            line_amount = cash(basis * dec(rate))
            anamat += line_amount
            anamat_rate_details.append({'date':row['date'],'rate':str(dec(rate)),
                                        'litres':str(basis),'amount':str(line_amount),
                                        **({'rule_key':custom['rule_key'],'revision':custom['revision']} if custom is not None and override is None else {})})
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
            ScanRow.approved.is_(True), ScanRow.settled_bill_id.is_(None), ScanBatch.kind.in_(['milk','MILK_REGISTER']),
            ScanRow.collection_date.between(start, end)).order_by(ScanRow.collection_date, ScanRow.id).all()
        reconciliation=self.reconciliation(start,end)
        milk_lines = [{
            'date': iso(r.collection_date), 'litres': str(dec(r.quantity)), 'fat': r.fat,
            'snf': r.snf, 'milk_type': r.milk_type, 'session': r.session,
            'rate': str(dec(r.rate_per_litre)), 'amount': str(cash(r.calculated_amount)),
            'scan_row_id': r.id, 'v3_collection_id': None,
            'chart_id': r.rate_chart_id, 'source': 'V2',
            'bakshis_mode': r.bakshis_mode,
            'bakshis_withheld':str(dec(r.bakshis_withheld)),
            'modern_deferred':bool(r.bakshis_withheld),
            # Legacy scans have a signed adjustment, not the full rule rate.
            'bakshis_rate': str(r.bakshis_rate) if r.bakshis_rate is not None else (str(r.bakshis_rate_adjustment) if r.bakshis_mode=='IMMEDIATE' and r.bakshis_rate_adjustment and r.bakshis_rate_adjustment>0 else None),
        } for r in milk_rows if r.id not in reconciliation.invalid_legacy_ids]
        milk_lines.extend(dict(line) for line in reconciliation.lines_by_farmer.get(customer.id, []))
        milk_lines = self._prepare_milk_lines(customer,milk_lines)
        milk_lines.sort(key=lambda r: (r['date'], str(r['session']), str(r['milk_type'])))
        previous = self._batch["previous"].get(customer.id) if self._batch is not None else self.db.query(CustomerBill).join(BillingPeriod).filter(
            CustomerBill.dairy_id==self.dairy_id,CustomerBill.customer_id==customer.id,
            BillingPeriod.status=='FINALIZED',BillingPeriod.end_date < start
        ).order_by(BillingPeriod.end_date.desc(), CustomerBill.id.desc()).first()
        prior = previous.snapshot if previous else None
        key=(start,end)
        if key not in self._rule_books:
            from .business_rules import RuleBook
            self._rule_books[key]=RuleBook(self.db,self.dairy_id,start,end)
        book=self._rule_books[key]
        try:
            custom=book.evaluate(customer,milk_lines,previous_lots(prior))
        except ValueError as exc:
            raise SettlementIssue('RULE_REVIEW',customer,self._center_name(customer.center_id),str(exc)) from exc
        if book.versions:
            milk_lines=custom.lines
        litres = sum((dec(r['litres']) for r in milk_lines), Decimal(0))
        milk = sum((cash(r['amount']) for r in milk_lines), ZERO)
        bakshis_held = sum((cash(r.get('bakshis_withheld',0)) for r in milk_lines), ZERO)
        deferred_held = sum((cash(r.get('bakshis_withheld',0)) for r in milk_lines if r.get('modern_deferred')), ZERO)
        feed_sales = self._batch["feed_sales"].get(customer.id, []) if self._batch is not None else self.db.query(FeedSale).options(selectinload(FeedSale.items).joinedload(FeedSaleItem.product)).filter(
            FeedSale.dairy_id == self.dairy_id, FeedSale.customer_id == customer.id,
            FeedSale.sale_date.between(start,end), FeedSale.voided_at.is_(None), or_(FeedSale.payment_mode=="BILL", FeedSale.bill_amount>0)).all()
        feed = sum((cash(s.bill_amount) for s in feed_sales), ZERO)
        from .feed_inventory import payment_line_payload
        feed_lines = [{'date':iso(s.sale_date),'sale_id':s.id,'amount':str(cash(s.bill_amount)), 'items':[{'product':i.product.product_name if i.product else 'पशुखाद्य', 'quantity':str(i.quantity), 'unit':i.product.unit if i.product else '', 'amount':payment_line_payload(s,i)['line_bill_amount']} for i in s.items]} for s in feed_sales]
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
        anamat, anamat_rate_details = self._anamat_for_lines(profile, milk_lines, customer.id, custom.anamat)
        for line, detail in zip(milk_lines,anamat_rate_details):
            line['anamat_due']=detail['amount']
        anamat_basis=sum((dec(r['litres']) for r in anamat_rate_details),ZERO)
        anamat_rate = cash(anamat / anamat_basis) if anamat_basis > ZERO else ZERO

        from .billing_segments import segment_info, prior_segment_litres, is_early_segment
        key=(start,end)
        if key not in self._segment_cache:
            info=segment_info(self.db,self.dairy_id,start,end)
            # Early current terms and remainders use calendar duration. Historical
            # custom periods without an earlier split retain legacy behavior.
            from .platform_remittance import india_today
            split=bool(info and (info[2] or is_early_segment(self.db,self.dairy_id,start,end)))
            self._segment_cache[key]=(info if split else None, prior_segment_litres(self.db,self.dairy_id,start,info[2]) if split else {})
        segment, earlier_litres=self._segment_cache[key]
        early=bool(segment and end<segment[1])
        term_litres=litres+earlier_litres.get(customer.id,ZERO)
        advances = self._batch["advances"].get(customer.id, []) if self._batch is not None else self.db.query(Advance).filter(
            Advance.dairy_id == self.dairy_id, Advance.customer_id == customer.id,
            Advance.advance_date <= end, Advance.outstanding > 0).order_by(Advance.advance_date, Advance.id).all()
        planned=[]
        annual = dec(policy.annual_interest_rate) if policy and policy.interest_enabled else ZERO
        duration=Decimal((segment[1]-segment[0]).days+1 if segment else (end-start).days+1)
        basis=Decimal(360 if policy and policy.day_count_convention == 'ACTUAL_360' else 365)
        managed = self._kapat.at(start)
        from .farmer_term_kapat import effective
        owner_terms=self._batch['owner_terms'].get(customer.id) if self._batch is not None else effective(self.db,self.dairy_id,customer.id,start)
        remaining_installment=owner_terms.installment_total if owner_terms else None
        for adv in advances:
            installment = ZERO if early else min(cash(adv.outstanding), cash(adv.installment))
            if remaining_installment is not None and not early:
                installment=min(cash(adv.outstanding),cash(remaining_installment))
                remaining_installment-=installment
            # New advances only accrue from their actual issue date.
            effective_days=Decimal(max(0,(end-max(start,adv.advance_date)).days+1))
            interest_basis = dec(adv.principal if policy and policy.interest_method=='SIMPLE' else adv.outstanding)
            if adv.term_interest_rate is not None:
                # Explicit percentage per 10-day billing term. Prorate mid-term advances.
                interest = cash(interest_basis * dec(adv.term_interest_rate) / Decimal(100)
                                * effective_days / duration)
            else:
                interest = cash(interest_basis * annual / Decimal(100) * effective_days / basis)
            if managed is not None:
                from .kapat import interest_for
                if not managed.has('advance'):
                    installment = ZERO
                interest = cash(interest_for(managed, principal=dec(adv.principal),
                    outstanding=dec(adv.outstanding),
                    override=dec(adv.term_interest_rate) if adv.term_interest_rate is not None else None,
                    days=effective_days,duration=duration))
            if owner_terms and (owner_terms.annual_interest_rate is not None or owner_terms.use_dairy_interest):
                if managed is not None and not managed.has('interest'):
                    interest=ZERO
                elif owner_terms.annual_interest_rate is not None:
                    method=managed.interest_method if managed else (policy.interest_method if policy else 'REDUCING_BALANCE')
                    year_days=Decimal(360 if (managed.day_count if managed else (policy.day_count_convention if policy else 'ACTUAL_365'))=='ACTUAL_360' else 365)
                    interest=cash(dec(adv.principal if method=='SIMPLE' else adv.outstanding)*owner_terms.annual_interest_rate/100*effective_days/year_days)
                elif managed is not None:
                    interest=cash(interest_for(managed,principal=dec(adv.principal),outstanding=dec(adv.outstanding),override=None,days=effective_days,duration=duration))
                else:
                    interest=cash(interest_basis*annual/100*effective_days/basis)
            planned.append({'advance_id':adv.id,'installment':str(installment),
                            'interest':str(interest),'opening_principal':str(cash(adv.outstanding))})
        # Explicit caps apply to both prior and current obligations. They never
        # mutate the permanent loan installment or the opening debt.
        from .term_deductions import read_limits, boost_installments, default_advance_due
        if start not in self._deduction_limits:
            self._deduction_limits[start] = read_limits(self.db,self.dairy_id,start)[0]
        proposed = self._deduction_proposals.get(customer.id,
            self._deduction_limits[start].get(customer.id, {}))
        limits = {category: cash(proposed[key]) for key, category in
            (('feed','feed'),('advance','advance_principal')) if proposed.get(key) is not None}
        advance_allowed = not early and (managed is None or managed.has('advance'))
        worksheet = getattr(self, '_worksheet_projection', False)
        if worksheet:
            worksheet_default_due = default_advance_due(planned, prior)
        if advance_allowed and 'advance_principal' in limits:
            boost_installments(planned, prior, limits['advance_principal'])
        # Recover only the unpaid lots from the latest finalized snapshot.
        opening_carry = sum((cash(lot['amount']) for lot in previous_lots(prior)), ZERO)
        management_deduction = cash(policy.management_deduction) if policy and term_litres > ZERO and not early else ZERO
        # The same configuration is prefetched once per requested term, not once per farmer.
        key=(start,end)
        if key not in self._term_adjustments:
            from .finance_v39 import TermAdjustments
            self._term_adjustments[key]=TermAdjustments(self.db,self.dairy_id,start,end)
        from .settlement_credits import credit_values, RebateBalanceChanged
        credit_rows = self._batch["credits"].get(customer.id, []) if self._batch is not None else None
        if self._ignore_distribution:
            if credit_rows is None:
                from .settlement_credits import drafts
                credit_rows = [r for r in drafts(self.db,self.dairy_id,start,end) if r.customer_id==customer.id]
            credit_rows = [r for r in credit_rows if r.kind!='ANAMAT' and not (r.kind in ('BAKSHIS','BAKSHIS_EX') and getattr(r,'source_start',None) is not None)]
        try:
            distribution, scheduled_rebate = credit_values(self.db,self.dairy_id,customer.id,start,end,rows=credit_rows)
        except RebateBalanceChanged as exc:
            raise SettlementIssue('REBATE_CHANGED',customer,self._center_name(customer.center_id),str(exc)) from exc
        from .bakshis import reserve_balances
        if credit_rows is None:
            from .settlement_credits import drafts
            credit_rows = [r for r in drafts(self.db,self.dairy_id,start,end) if r.customer_id==customer.id]
        prior_reserve = (self._batch["bakshis_balances"] if self._batch is not None else reserve_balances(self.db,self.dairy_id,start)).get(customer.id,ZERO)
        available_bakshis = max(ZERO,cash(prior_reserve + bakshis_held - deferred_held))
        bakshis_release = next((cash(r.value) for r in credit_rows if r.kind=='BAKSHIS'), ZERO)
        if bakshis_release > available_bakshis:
            raise SettlementIssue('BAKSHIS_SHORTFALL',customer,self._center_name(customer.center_id),
                'Deferred bonus balance changed; review distribution', requested=str(bakshis_release), available=str(available_bakshis))
        from .combined_distribution import validate_selected
        try:
            _,exact_bonus,distribution_source=validate_selected(self.db,self.dairy_id,customer.id,start,credit_rows)
        except (ValueError,HTTPException) as exc:
            raise SettlementIssue('DISTRIBUTION_CHANGED',customer,self._center_name(customer.center_id),
                'Accumulated balance changed; review combined distribution again') from exc
        scheduled_rebate += bakshis_release+exact_bonus
        ghasara_litres, ghasara_amount, ghasara_rules = self._term_adjustments[key].ghasara(customer.id,milk_lines)
        if ghasara_litres and any(v.get('kind')=='QUANTITY' and dec(v.get('quantity')) for v in custom.deductions.values()):
            raise SettlementIssue('RULE_REVIEW',customer,self._center_name(customer.center_id),
                'Both legacy litre deduction and a configured quantity rule apply. Disable one before settlement.')
        additional=self._term_adjustments[key].for_farmer(
            customer.id, milk_lines, milk+distribution+scheduled_rebate, litres,
            difference_override=self._difference_override(customer.id),
            fee_litres=ZERO if early else term_litres)
        additional['annual_rebate']=str(cash(dec(additional['annual_rebate'])+scheduled_rebate))
        additional['year_end_bonus']=str(cash(dec(additional['year_end_bonus'])+scheduled_rebate))
        difference_amount = dec(additional['difference_amount'])
        rebate_amount = dec(additional['annual_rebate'])
        positive_difference = cash(max(ZERO, difference_amount))
        difference_deduction = cash(max(ZERO, -difference_amount))
        custom_credits=sum((cash(v['amount']) for v in custom.credits.values()),ZERO)
        total_earnings = cash(milk + positive_difference + rebate_amount + distribution + custom_credits)
        current = {'feed': feed, 'anamat': anamat, 'management': management_deduction,
                   'ghasara': ghasara_amount, 'rate_difference': difference_deduction,
                   'platform_fee': additional['platform_fee_due']}
        current.update({k:v['amount'] for k,v in custom.deductions.items()})
        try:
            recovery = allocate(total_earnings-bakshis_held, current, prior, planned, self.recovery_priority(), end,
                                dynamic=custom.deductions, limits=limits)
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
        custom_recovered=sum((cash(v['recovered']) for k,v in categories.items() if k.startswith('rule:')),ZERO)
        total_deductions = cash(recovery['total_recovered']) + bakshis_held
        payout = cash(recovery['payout'])
        additional.update(platform_fee_due=str(cash(categories['platform_fee']['old_due'])+cash(categories['platform_fee']['new_due'])),
                          platform_fee_collected=str(application_charges),
                          platform_fee_uncollected=categories['platform_fee']['outstanding'],
                          payable=str(payout), payout=str(payout), carry_forward=recovery['total_overdue'])
        accumulated = self._batch["balances"].get(customer.id, ZERO) if self._batch is not None else self.db.query(func.coalesce(func.sum(AnamatEntry.amount),0)).filter(
            AnamatEntry.dairy_id == self.dairy_id, AnamatEntry.customer_id == customer.id, AnamatEntry.entry_date <= end).scalar()
        if distribution:
            # Do not let a distribution finance its own savings deposit.
            without_distribution = allocate(total_earnings-distribution-bakshis_held, current, prior, planned, self.recovery_priority(), end, dynamic=custom.deductions, limits=limits)
            funded = max(ZERO, cash(accumulated) + cash(without_distribution['categories']['anamat']['recovered']))
            if distribution > funded:
                raise SettlementIssue('ANAMAT_SHORTFALL', customer, self._center_name(customer.center_id),
                    'Anamat distribution exceeds actually funded savings; review distribution or recovery priority',
                    requested=str(distribution), available=str(funded), shortfall=str(cash(distribution-funded)))
        difference_lines = additional.get('difference_lines') or []
        if litres > ZERO and difference_lines:
            weighted_difference = sum((dec(line.get('per_litre',0)) * dec(line.get('litres')) for line in difference_lines),ZERO)
            difference_rate = cash(weighted_difference / litres)
        else:
            difference_rate = ZERO

        if self._dairy_name is None:
            self._dairy_name = self.db.query(Dairy.name).filter_by(id=self.dairy_id).scalar()
        return {
            'customer_id':customer.id, 'code':customer.code,'name':customer.name,
            'center_id':customer.center_id, 'center_name':self._center_name(customer.center_id),
            'dairy_name':self._dairy_name,
            'payout_method': customer.payout_method,
            'phone':customer.phone,'start':iso(start),'end':iso(end),
            'litres':str(litres),'eligible_milk_litres':str(litres),
            **({'billable_litres':str(custom.billable_litres), 'custom_rule_credits':list(custom.credits.values()),
                'custom_rule_deferred':list(custom.deferred.values()),'custom_rate_delta':str(custom.rate_delta),
                'custom_rule_applications':custom.applications, 'custom_rule_recovered':str(custom_recovered),
                'custom_rule_credit_total':str(custom_credits),
                'custom_rule_outstanding':str(sum((dec(v['outstanding']) for k,v in categories.items() if k.startswith('rule:')),ZERO)),
                'presentation':custom_presentation(book.presentation,custom)} if book.versions or book.presentation or custom_recovered else {}),
            'milk_amount':str(cash(milk)), 'milk_lines':milk_lines,
            'anamat_rate':str(anamat_rate),'anamat_amount':str(anamat_collected),'anamat_due_current':str(anamat),'anamat_rate_details':anamat_rate_details,
            'management_deduction':str(recovered('management')),
            'ghasara_litres':str(ghasara_litres),'ghasara_amount':str(recovered('ghasara')),'ghasara_due_current':str(ghasara_amount),'ghasara_rules':ghasara_rules,
            'difference_rate':str(difference_rate),
            'difference_amount':str(difference_amount),'rebate_amount':str(rebate_amount),
            'anamat_distribution':str(distribution),'scheduled_rebate':str(scheduled_rebate-bakshis_release-exact_bonus),'bakshis_exact':str(exact_bonus),
            **({'distribution_source':distribution_source} if distribution_source else {}),
            'bakshis_withheld':str(bakshis_held),'bakshis_deferred_current':str(deferred_held),'bakshis_release':str(bakshis_release),'bakshis_available':str(available_bakshis),'bakshis_balance':str(available_bakshis-bakshis_release),'other_earnings':str(ZERO),'feed_amount':str(recovered('feed')),'feed_purchase_amount':str(cash(feed)),'feed_lines':feed_lines,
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
            'term_deduction_limits':proposed,'term_advance_override_allowed':advance_allowed,
            **({'term_default_advance_due':str(worksheet_default_due)} if worksheet else {}),
            'rate_difference_recovered':str(recovered('rate_difference')),
            'opening_carry_forward':str(opening_carry),
            **additional,
            'has_activity':bool(milk_lines or feed_lines or advances or opening_carry or dec(additional['annual_rebate']) or distribution or custom_credits or custom_recovered or any(k.startswith('rule:') and dec(v['outstanding']) for k,v in categories.items()) or (not early and earlier_litres.get(customer.id,ZERO) and (management_deduction or dec(additional['platform_fee_due'])))),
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
            ScanRow.approved.is_(True), ScanRow.settled_bill_id.is_(None), ScanBatch.kind.in_(['milk','MILK_REGISTER']),
            ScanRow.collection_date.between(start, end)).order_by(ScanRow.collection_date, ScanRow.id).all(), "customer_id")
        group("feed_sales", self.db.query(FeedSale).options(selectinload(FeedSale.items).joinedload(FeedSaleItem.product)).filter(
            FeedSale.dairy_id == self.dairy_id,
            FeedSale.sale_date.between(start,end), FeedSale.voided_at.is_(None), or_(FeedSale.payment_mode=="BILL", FeedSale.bill_amount>0)).all(), "customer_id")
        group("manual_feed", self.db.query(LedgerEntry).filter(
            LedgerEntry.dairy_id==self.dairy_id,
            LedgerEntry.entry_type=='feed_debit', LedgerEntry.entry_date.between(start,end),
            ~LedgerEntry.reference.like('feed-sale-%')).all(), "customer_id")
        group("advances", self.db.query(Advance).filter(
            Advance.dairy_id == self.dairy_id,
            Advance.advance_date <= end, Advance.outstanding > 0).order_by(Advance.advance_date, Advance.id).all(), "customer_id")
        data['owner_terms']={}
        for row in self.db.query(FarmerTermKapat).filter_by(dairy_id=self.dairy_id).filter(
                FarmerTermKapat.effective_from<=start).order_by(FarmerTermKapat.effective_from).all():
            data['owner_terms'][row.farmer_id]=row
        data['profiles'] = {r.farmer_id:r for r in self.db.query(FarmerMasterProfile).filter_by(dairy_id=self.dairy_id).all()}
        ranked = self.db.query(CustomerBill.id.label('bill_id'), func.row_number().over(
            partition_by=CustomerBill.customer_id, order_by=(BillingPeriod.end_date.desc(), CustomerBill.id.desc())).label('rn')).join(BillingPeriod).filter(
            CustomerBill.dairy_id==self.dairy_id, BillingPeriod.status=='FINALIZED', BillingPeriod.end_date<start).subquery()
        data['previous'] = {r.customer_id:r for r in self.db.query(CustomerBill).join(ranked, CustomerBill.id==ranked.c.bill_id).filter(ranked.c.rn==1).all()}
        data['balances'] = dict(self.db.query(AnamatEntry.customer_id, func.sum(AnamatEntry.amount)).filter(
            AnamatEntry.dairy_id==self.dairy_id, AnamatEntry.entry_date<=end).group_by(AnamatEntry.customer_id).all())
        from .settlement_credits import drafts
        group('credits', drafts(self.db,self.dairy_id,start,end), 'customer_id')
        from .bakshis import reserve_balances
        data['bakshis_balances'] = reserve_balances(self.db,self.dairy_id,start)
        return data

    def term_preview(self, start:date, end:date, *, include_inactive=False, isolate_issues=False, customer_id=None, project=None):
        # Include recently inactive farmers with historical/financial activity.
        # An inactive farmer must not lose their earned settlement.
        query=self.db.query(Customer).filter_by(dairy_id=self.dairy_id)
        if customer_id is not None:
            query=query.filter(Customer.id==customer_id)
        customers=query.order_by(Customer.code).all()
        bills=[]
        issues=[]
        self._batch = self._prefetch(start,end)
        try:
            for c in customers:
                try:
                    bill=self.customer_preview(c,start,end)
                    if project is not None and (include_inactive or c.active or bill['has_activity']):
                        bill=project(bill,c)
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
               'difference_amount','annual_rebate','year_end_bonus','special_bonus','platform_fee_due','platform_fee_collected','bakshis_withheld','bakshis_release',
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
        from .business_report import operating_report
        return operating_report(self.db,self.dairy_id,start,end)
