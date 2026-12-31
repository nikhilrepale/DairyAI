"""Read-only loan reconciliation and audited owner bulk agreements.

Outstanding principal comes from the existing loan ledger. Actual repayment
and interest come from immutable bill records; the current term alone can
use the ordinary settlement preview. No balances or notifications are posted
by editing an agreement.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pydantic import BaseModel, Field, model_validator
from fastapi import HTTPException

from ..models import (Advance, AdvanceCashRepayment,
    BillingPeriod, Customer, CustomerBill, FarmerMasterProfile, FarmerTermKapat,
    FarmerMilkDifference, DairyCenter)
from .advance_register import check_close, last_final
from .billing_segments import open_segment
from .farmer_term_kapat import open_day, save_term_changes, TermChanges, replace_dated, refresh_auto_bonus
from .platform_remittance import india_today
from .kapat import at, interest_display
from .settlements import SettlementService, term_for
from .recovery import cash, ZERO
from .feed_inventory import lock_feed_writes, payload_fingerprint
from .audit import record_audit
from .anamat_rules import current_anamat_rate, schedule_anamat


class AgreementChange(BaseModel):
    customer_id: int = Field(gt=0)
    expected: str = Field(min_length=64, max_length=64)
    installment_total: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    annual_interest_rate: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=4)
    anamat: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=3)
    difference: Decimal | None = Field(default=None, ge=-100, le=100, decimal_places=3)

    @model_validator(mode='after')
    def nonempty(self):
        fields = self.model_fields_set - {'customer_id', 'expected'}
        if not fields or any(getattr(self, f) is None for f in fields):
            raise ValueError('Provide changed numeric values')
        return self


class AgreementBatch(BaseModel):
    changes: list[AgreementChange] = Field(min_length=1, max_length=250)

    @model_validator(mode='after')
    def unique(self):
        if len({r.customer_id for r in self.changes}) != len(self.changes):
            raise ValueError('Duplicate farmer')
        return self


def settings(db, did, customers, day, *, full=False, loan_rows=None):
    """A consistent versioned view of owner-changeable values.
    The interest basis is explicit; legacy per-term loans are never silently
    converted. Only selecting an annual override changes that basis.
    """
    ids = {c.id for c in customers}
    if not ids:
        return {}
    if loan_rows is None:
        loan_rows = db.query(Advance).filter(Advance.dairy_id == did,
            Advance.customer_id.in_(ids), Advance.outstanding > 0).all()
    loans = defaultdict(list)
    for row in loan_rows:
        if row.customer_id in ids and row.outstanding > 0:
            loans[row.customer_id].append(row)
    terms = {r.farmer_id: r for r in db.query(FarmerTermKapat).filter(
        FarmerTermKapat.dairy_id == did, FarmerTermKapat.farmer_id.in_(ids),
        FarmerTermKapat.effective_from <= day).order_by(FarmerTermKapat.effective_from)}
    profiles = {r.farmer_id:r for r in db.query(FarmerMasterProfile).filter(
        FarmerMasterProfile.dairy_id == did, FarmerMasterProfile.farmer_id.in_(ids))}
    differences = {}
    if full:
        differences = {r.customer_id:r for r in db.query(FarmerMilkDifference).filter(
            FarmerMilkDifference.dairy_id == did, FarmerMilkDifference.customer_id.in_(ids),
            FarmerMilkDifference.effective_from <= day).order_by(FarmerMilkDifference.effective_from)}
    policy = at(db, did, day)
    rate = interest_display(db, did, day)
    frozen = last_final(db, did)
    editable = day <= india_today() and (not frozen or day > frozen)
    out = {}
    for c in customers:
        term, profile = terms.get(c.id), profiles.get(c.id)
        eligible = loans[c.id]
        owner_rate = term.annual_interest_rate if term else None
        legacy = sorted({str(a.term_interest_rate) for a in eligible if a.term_interest_rate is not None})
        # These are agreement defaults; collected amount is separately projected.
        normal = sum((min(a.installment, a.outstanding) for a in eligible), ZERO)
        installment = term.installment_total if term and term.installment_total is not None else normal
        if owner_rate is not None:
            basis, effective_rate = 'ANNUAL', str(owner_rate)
        elif legacy and not (term and term.use_dairy_interest):
            basis, effective_rate = 'PER_TERM', legacy[0] if len(legacy) == 1 and all(a.term_interest_rate is not None for a in eligible) else None
        else:
            basis, effective_rate = rate['basis'], rate['rate']
        if policy and not policy.has('interest'):
            effective_rate = '0'
        values = {
            'installment_total': str(installment) if not policy or policy.has('advance') else '0',
            'annual_interest_rate': effective_rate if basis == 'ANNUAL' else None,
        }
        allowed = [k for k, rule in [('installment_total','advance'),
            ('annual_interest_rate','interest')] if not policy or policy.has(rule)]
        if full:
            values['anamat'] = str(current_anamat_rate(db,did,c.id,profile))
            values['difference'] = str(differences[c.id].per_litre) if c.id in differences else '0'
            allowed += [k for k in ('anamat','difference') if not policy or policy.has(k)]
        if not editable or not c.active:
            allowed = []
        # The fingerprint covers the contract behind these values, not mutable
        # UI labels. Include profile version to detect concurrent profile saves.
        fingerprint = payload_fingerprint({
            'day': str(day), 'id': c.id, 'profile': profile.version if profile else 1,
            'term': {k:str(getattr(term,k)) for k in ('effective_from','annual_interest_rate','use_dairy_interest','installment_total')} if term else None,
            'loans': [(a.id,str(a.outstanding),str(a.installment),str(a.term_interest_rate)) for a in sorted(eligible,key=lambda a:a.id)],
            'rate': rate, 'policy': str(policy) if policy else None,
            'additional': {k:values[k] for k in ('anamat','difference')} if full else None,
        })
        out[c.id] = {'values': values, 'allowed': allowed, 'expected': fingerprint,
                     'interest_basis': basis, 'interest_rate': effective_rate,
                     'legacy_rates': legacy, 'effective_from': str(day)}
    return out


def save_agreements(db, ctx, batch, *, advance_only=False):
    did = ctx.dairy.id
    if ctx.membership.role != 'OWNER':
        raise HTTPException(403,'Owner permission required')
    lock_feed_writes(db,did)
    day = open_day(db,did)
    ids = {r.customer_id for r in batch.changes}
    people = db.query(Customer).filter(Customer.dairy_id==did,Customer.active.is_(True),
        Customer.id.in_(ids)).with_for_update().all()
    if len(people) != len(ids):
        raise HTTPException(404,'Farmer not found in this dairy')
    opts = settings(db,did,people,day,full=not advance_only)
    for change in batch.changes:
        opt = opts[change.customer_id]
        fields = change.model_fields_set - {'customer_id','expected'}
        if change.expected != opt['expected']:
            raise HTTPException(409,'Farmer agreement changed; reload before editing')
        if not fields <= set(opt['allowed']):
            raise HTTPException(403,'Only permitted active farmer deductions may be changed')
    for change in batch.changes:
        fid = change.customer_id
        fields = change.model_dump(exclude_unset=True,exclude={'customer_id','expected'})
        term_fields = {k:v for k,v in fields.items() if k in ('installment_total','annual_interest_rate')}
        if term_fields:
            save_term_changes(db,ctx,fid,TermChanges(**term_fields),day)
        profile = db.query(FarmerMasterProfile).filter_by(dairy_id=did,farmer_id=fid).with_for_update().first()
        if 'anamat' in fields:
            if not profile:
                profile = FarmerMasterProfile(dairy_id=did,farmer_id=fid,version=1,bachat_per_litre=ZERO)
                db.add(profile)
            schedule_anamat(db,ctx,fid,profile,fields['anamat'],current_term=True,
                            force=True,explicit_open_day=day)
            profile.bachat_per_litre = fields['anamat']
        if 'difference' in fields:
            replace_dated(db,ctx,fid,FarmerMilkDifference,day,
                {'per_litre':fields['difference'],'note':'Current term farmer agreement'},'milk_difference_set')
        if profile:
            profile.version = (profile.version or 1) + 1
        db.flush()
        if 'anamat' in fields:
            refresh_auto_bonus(db,ctx,fid,day)
        record_audit(db,did,ctx.user.id,'farmer_worksheet_agreement','customer',fid,
                    {'effective_from':str(day),'changes':{k:str(v) for k,v in fields.items()}})
    db.commit()
    return {'saved':len(batch.changes),'effective_from':str(day)}


def worksheet(db,did,day,mode='farmer',fid=None):
    today = india_today()
    if day > today:
        raise HTTPException(422,'Choose a non-future date')
    people = db.query(Customer).filter_by(dairy_id=did).order_by(Customer.code,Customer.id).all()
    if fid is not None:
        people = [c for c in people if c.id == fid]
        if not people:
            raise HTTPException(404,'Farmer not found in this dairy')
    centers = {c.id:c.name for c in db.query(DairyCenter).filter_by(dairy_id=did)}
    loans = db.query(Advance).filter_by(dairy_id=did)
    if fid is not None:
        loans = loans.filter(Advance.customer_id==fid)
    loans = loans.all()
    events = defaultdict(list)
    for a in loans:
        events[a.customer_id].append((a.advance_date,'issue',cash(a.principal)))
    payments = db.query(AdvanceCashRepayment).filter_by(dairy_id=did)
    if fid is not None:
        payments = payments.filter_by(customer_id=fid)
    for p in payments:
        events[p.customer_id].append((p.paid_on,'cash',cash(p.amount)))
    periods = db.query(BillingPeriod).filter_by(dairy_id=did,status='FINALIZED').order_by(BillingPeriod.start_date).all()
    period_map = {p.id:p for p in periods}
    actual = defaultdict(list)
    bills = db.query(CustomerBill).join(BillingPeriod,CustomerBill.period_id==BillingPeriod.id).filter(
        CustomerBill.dairy_id==did,BillingPeriod.dairy_id==did,BillingPeriod.status=='FINALIZED')
    if fid is not None:
        bills = bills.filter(CustomerBill.customer_id==fid)
    for b in bills:
        p = period_map[b.period_id]
        events[b.customer_id].append((p.end_date,'bill',cash(b.advance_principal)))
        categories = (b.snapshot or {}).get('recovery',{}).get('categories',{})
        principal = categories.get('advance_principal')
        due = (cash(principal.get('old_due',0))+cash(principal.get('new_due',0))) if principal else None
        actual[b.customer_id].append((p.start_date,p.end_date,cash(b.advance_principal),cash(b.advance_interest),due))
    live = defaultdict(lambda:ZERO)
    for a in loans:
        live[a.customer_id] += cash(a.outstanding)
    # Today's outstanding is authoritative. When legacy records lack matching
    # transaction history, do not fabricate historical opening/closing values.
    def balance(cid, when):
        if when >= today:
            return live[cid]
        v = sum((amount if k=='issue' else -amount for d,k,amount in events[cid] if d<=when),ZERO)
        check = sum((amount if k=='issue' else -amount for d,k,amount in events[cid]),ZERO)
        return v if check==live[cid] and v>=ZERO else None

    current_start,current_end = open_segment(db,did,today)
    last = last_final(db,did)
    projection = {}
    projection_issue = False
    # The ordinary bill engine alone determines recoverable principal/interest.
    if (mode!='term' or term_for(day,db,did)==term_for(today,db,did)) and current_start<=today and (not last or current_start>last):
        try:
            check_close(db,did,current_end)
            svc=SettlementService(db,did)
            def slim(b,c):
                cat=b['recovery']['categories']['advance_principal']
                return {**{k:b[k] for k in ('customer_id','advance_principal','advance_interest','litres','milk_amount',
                  'feed_amount','anamat_amount','difference_amount','annual_rebate','year_end_bonus','special_bonus',
                  'platform_fee_due','platform_fee_collected','bakshis_withheld','bakshis_release','management_deduction',
                  'ghasara_amount','ghasara_litres','platform_fee_uncollected','payable')},
                    'due':cash(cat['old_due'])+cash(cat['new_due']), 'has_activity':b['has_activity']}
            result=svc.term_preview(current_start,current_end,customer_id=fid,isolate_issues=True,project=slim)
            projection={r['customer_id']:r for r in result['bills']}
            projection_issue=result['totals_partial']
        except HTTPException:
            projection_issue=True
    opts=settings(db,did,people,current_start,loan_rows=loans)
    def ident(c):
        return {'customer_id':c.id,'code':c.code,'name':c.name,'center_id':c.center_id,
            'center_name':centers.get(c.center_id,''),'active':c.active,'settings':opts[c.id]}
    def segment(c,a,z):
        cid=c.id;stop=min(z,today)
        issued=sum((n for d,k,n in events[cid] if a<=d<=stop and k=='issue'),ZERO)
        repaid=sum((n for d,k,n in events[cid] if a<=d<=stop and k=='cash'),ZERO)
        bill_rows=[r for r in actual[cid] if a<=r[1]<=z]
        bill=sum((r[2] for r in bill_rows),ZERO)
        interest=sum((r[3] for r in bill_rows),ZERO)
        due=sum((r[4] for r in bill_rows if r[4] is not None),ZERO) if all(r[4] is not None for r in bill_rows) else None
        opening=balance(cid,a-timedelta(days=1))
        closing=balance(cid,stop)
        covered=next((p for p in reversed(periods) if p.start_date<=a and p.end_date>=z),None)
        # Calendar term may be composed of multiple finalized segments.
        cursor=a
        for p in periods:
            if p.start_date<=cursor<=p.end_date:cursor=p.end_date+timedelta(days=1)
        finalized=bool(covered or cursor>z)
        predict=a<=current_start<=z and current_start<=today and not finalized
        forecast=projection.get(cid) if predict else None
        projected=cash(forecast['advance_principal']) if forecast else None
        projected_interest=cash(forecast['advance_interest']) if forecast else None
        def s(v):return None if v is None else str(v)
        return {**ident(c),'start':str(a),'end':str(z),'opening':s(opening),'issued':s(issued),
            'cash_repaid':s(repaid),'bill_repaid':s(bill),'actual_interest':s(interest if finalized or bill_rows else None),
            'actual_due':s(due if finalized or bill_rows else None),'balance':s(closing),
            'projected_repaid':s(projected),'projected_interest':s(projected_interest),
            'projected_due':s(forecast['due'] if forecast else None),
            'projected_balance':s(max(ZERO,closing-projected) if closing is not None and projected is not None else None),
            'status':'FINALIZED' if finalized else 'ESTIMATE' if forecast else 'OPEN',
            'reconciled':opening is not None and closing is not None}

    start,end=term_for(day,db,did)
    if mode=='term':
        rows=[segment(c,start,end) for c in people if c.active or live[c.id] or events[c.id]]
    elif mode=='detail':
        if fid is None:
            raise HTTPException(422,'Choose a farmer')
        c=people[0]
        earliest=min((d for d,_,_ in events[c.id]),default=today)
        rows=[]
        a,z=term_for(today,db,did)
        # No artificial pagination gaps; the window advances backward by term.
        while z>=earliest:
            rows.append(segment(c,a,z))
            a,z=term_for(a-timedelta(days=1),db,did)
    else:
        rows=[]
        for c in people:
            if not c.active and not live[c.id]:
                continue
            forecast=projection.get(c.id)
            rows.append({**ident(c),'balance':str(live[c.id]),
                'projected_repaid':str(cash(forecast['advance_principal'])) if forecast else None,
                'projected_interest':str(cash(forecast['advance_interest'])) if forecast else None,
                'projected_due':str(forecast['due']) if forecast else None})
    return {'mode':mode,'today':str(today),'start':str(start),'end':str(end),
        'open_start':str(current_start),'open_end':str(current_end),'projection_partial':projection_issue,
        'rows':rows}
