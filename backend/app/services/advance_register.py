"""Cash loan register. Loan principal is separate from milk-settlement payable."""
from datetime import date, timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func
from ..models import (Advance, AdvanceCashRepayment, AdvanceRepayment, BillingPeriod,
                      Customer, CustomerBill, Dairy, FarmerMasterProfile, LedgerEntry,
                      V3Notification, V3OutboxEvent)
from .audit import record_audit
from .feed_inventory import payload_fingerprint
from .ledger import LedgerService
from .platform_remittance import india_today
from .settlements import term_for
from .kapat import interest_display, at
from .farmer_term_kapat import effective

ZERO = Decimal("0.00")


def lock_dairy(db, did):
    db.query(Dairy).filter_by(id=did).with_for_update().one()


def last_final(db, did):
    return db.query(func.max(BillingPeriod.end_date)).filter_by(
        dairy_id=did, status="FINALIZED").scalar()


def check_day(db, did, day, *, cash_payment=False):
    last = last_final(db, did)
    if day > india_today() or (last and day <= last):
        raise HTTPException(409, "Choose a date in an open billing period (not a future date).")
    if cash_payment and last and day > term_for(last + timedelta(days=1),db,did)[1]:
        raise HTTPException(409, "Finalize the previous billing term before recording this repayment.")
    return last


def check_close(db, did, end):
    # A later cash receipt has already reduced live loan balances. Never freeze
    # an earlier bill using that reduced balance. Finalized snapshots are exempt.
    later = db.query(AdvanceCashRepayment.allocations).filter(
        AdvanceCashRepayment.dairy_id == did, AdvanceCashRepayment.paid_on > end
    ).all()
    affected = {item["advance_id"] for row in later for item in row.allocations}
    if affected:
        # Chunk bounded IN queries, including on SQLite used for development.
        ids = sorted(affected)
        for i in range(0, len(ids), 400):
            if db.query(Advance.id).filter(Advance.dairy_id == did,
                    Advance.id.in_(ids[i:i+400]), Advance.advance_date <= end).first():
                raise HTTPException(409, "A later cash advance repayment affects this period. Close the term including the repayment.")


def farmer(db, did, fid, *, lock=False):
    q = db.query(Customer).filter_by(dairy_id=did, id=fid, active=True)
    f = (q.with_for_update() if lock else q).first()
    if not f:
        raise HTTPException(404, "Farmer not found")
    return f


def loans(db, did, fid, day=None):
    q = db.query(Advance).filter_by(dairy_id=did, customer_id=fid)
    if day is not None:
        q = q.filter(Advance.advance_date <= day)
    return q.order_by(Advance.advance_date, Advance.id).all()


def quote(db, did, fid, day):
    farmer(db, did, fid)
    start = term_for(day,db,did)[0]
    last = last_final(db, did)
    if last and start <= last < day:
        start = last + timedelta(days=1)
    rate = interest_display(db, did, start)
    managed = at(db, did, start)
    override = effective(db, did, fid, start)
    if override and override.annual_interest_rate is not None and (managed is None or managed.has('interest')):
        rate = {"rate": str(override.annual_interest_rate), "basis": "ANNUAL", "enabled": True}
    elif not (override and override.use_dairy_interest) and not (
            managed and managed.has('interest') and managed.interest_basis == 'ANNUAL'):
        profile = db.query(FarmerMasterProfile).filter_by(dairy_id=did, farmer_id=fid).first()
        if profile and profile.term_interest_rate is not None and (
                profile.financial_effective_from is None or profile.financial_effective_from <= day):
            if managed is None or managed.has('interest'):
                rate = {"rate": str(profile.term_interest_rate), "basis": "PER_TERM", "enabled": True}
    return {"interest": rate, "outstanding": str(sum((x.outstanding for x in loans(db, did, fid, day)), ZERO))}


def notify(db, did, fid, kind, title, message):
    n = V3Notification(dairy_id=did, farmer_id=fid, kind=kind, title=title, message=message)
    db.add(n)
    db.flush()
    db.add(V3OutboxEvent(dairy_id=did, notification_id=n.id, event_type=kind))


def allocate(eligible, amount):
    if amount > sum((a.outstanding for a in eligible), ZERO):
        raise HTTPException(409, "Repayment exceeds outstanding principal for this date.")
    left = amount
    items = []
    for a in eligible:
        take = min(left, a.outstanding)
        if take:
            a.outstanding -= take
            items.append({"advance_id": a.id, "amount": str(take)})
            left -= take
        if not left:
            break
    return items


def receive(db, did, uid, body):
    lock_dairy(db, did)
    fingerprint = payload_fingerprint(body.model_dump(mode="json"))
    old = db.query(AdvanceCashRepayment).filter_by(dairy_id=did, request_id=body.request_id).first()
    if old:
        if old.payload_hash != fingerprint:
            raise HTTPException(409, "Request already used with different values")
        return {"id": old.id, "created": False}
    check_day(db, did, body.paid_on, cash_payment=True)
    farmer(db, did, body.customer_id, lock=True)
    eligible = loans(db, did, body.customer_id, body.paid_on)
    # Backdated cash payments must not reshuffle a later recorded distribution.
    if db.query(AdvanceCashRepayment.id).filter(
        AdvanceCashRepayment.dairy_id == did, AdvanceCashRepayment.customer_id == body.customer_id,
        AdvanceCashRepayment.paid_on > body.paid_on).first():
        raise HTTPException(409, "A later repayment exists for this farmer. Record payments in date order.")
    allocations = allocate(eligible, body.amount)
    row = AdvanceCashRepayment(dairy_id=did, customer_id=body.customer_id, paid_on=body.paid_on,
        amount=body.amount, allocations=allocations, request_id=body.request_id,
        payload_hash=fingerprint, created_by=uid)
    db.add(row)
    db.flush()
    LedgerService(db, did).post(body.customer_id, "advance_repayment", body.amount,
        f"Cash advance repayment #{row.id}", "advance-cash-" + body.request_id, body.paid_on)
    record_audit(db, did, uid, "advance_cash_repayment", "advance_cash_repayment", row.id,
        {"amount": str(body.amount), "allocations": allocations})
    balance = sum((a.outstanding for a in loans(db, did, body.customer_id)), ZERO)
    notify(db, did, body.customer_id, "ADVANCE_REPAID", "अॅडव्हान्स परतफेड जमा",
        f"{body.paid_on:%d/%m/%Y} रोजी ₹{body.amount:,.2f} अॅडव्हान्स परतफेड जमा. एकूण बाकी ₹{balance:,.2f}.")
    db.commit()
    return {"id": row.id, "created": True, "outstanding": str(balance)}


def correct(db, did, uid, kind, ident, body):
    lock_dairy(db, did)
    signature = payload_fingerprint({"kind": kind, "id": ident, **body.model_dump(mode="json")})
    reference = "advance-fix-" + body.request_id
    old = db.query(LedgerEntry).filter_by(dairy_id=did, reference=reference).first()
    if old:
        if old.description != signature:
            raise HTTPException(409, "Correction request already used")
        return {"id": ident, "created": False}
    model = Advance if kind == "issue" else AdvanceCashRepayment
    row = db.query(model).filter_by(dairy_id=did, id=ident).first()
    if not row:
        raise HTTPException(404, "Entry not found")
    day = row.advance_date if kind == "issue" else row.paid_on
    check_day(db, did, day, cash_payment=(kind == "repay"))
    farmer(db, did, row.customer_id, lock=True)
    before = row.principal if kind == "issue" else row.amount
    if before != body.expected_amount or (kind == 'issue' and body.expected_installment != row.installment):
        raise HTTPException(409, "Entry changed. Refresh before correcting.")
    if kind == "issue":
        repaid = row.principal - row.outstanding
        if body.amount < repaid:
            raise HTTPException(409, "Corrected principal cannot be less than repayments already recorded.")
        row.outstanding += body.amount - before
        row.principal = body.amount
        if body.installment is not None:
            row.installment = body.installment
        delta = before - body.amount
        entry_type = "advance_disbursed"
    else:
        if body.installment is not None or body.expected_installment is not None:
            raise HTTPException(422, 'Repayment has no installment field')
        eligible = loans(db, did, row.customer_id, day)
        lookup = {a.id: a for a in eligible}
        for a in row.allocations:
            loan = lookup.get(a["advance_id"])
            if loan is None:
                raise HTTPException(409, "Original allocation unavailable")
            loan.outstanding += Decimal(a["amount"])
        row.allocations = allocate(eligible, body.amount)
        row.amount = body.amount
        delta = body.amount - before
        entry_type = "advance_repayment"
    LedgerService(db, did).post(row.customer_id, entry_type, delta, signature, reference, day)
    record_audit(db, did, uid, "advance_register_corrected", kind, ident,
        {"before": str(before), "after": str(body.amount), "installment": str(body.installment)})
    balance = sum((a.outstanding for a in loans(db, did, row.customer_id)), ZERO)
    notify(db, did, row.customer_id, "ADVANCE_CORRECTED", "अॅडव्हान्स नोंद दुरुस्ती",
        f"{day:%d/%m/%Y} ची नोंद ₹{before:,.2f} वरून ₹{body.amount:,.2f} दुरुस्त केली. बाकी ₹{balance:,.2f}.")
    db.commit()
    return {"id": ident, "created": True, "outstanding": str(balance)}


def register(db, did, start, end, fid=None):
    last = last_final(db, did)
    a = db.query(Advance).filter(Advance.dairy_id == did, Advance.advance_date.between(start, end))
    p = db.query(AdvanceCashRepayment).filter(
        AdvanceCashRepayment.dairy_id == did, AdvanceCashRepayment.paid_on.between(start, end))
    b = db.query(AdvanceRepayment, Advance.customer_id, BillingPeriod.end_date).join(
        Advance, Advance.id == AdvanceRepayment.advance_id).join(
        CustomerBill, CustomerBill.id == AdvanceRepayment.bill_id).join(
        BillingPeriod, BillingPeriod.id == CustomerBill.period_id).filter(
        AdvanceRepayment.dairy_id == did, Advance.dairy_id == did, CustomerBill.dairy_id == did,
        BillingPeriod.dairy_id == did, BillingPeriod.status == "FINALIZED",
        BillingPeriod.end_date.between(start, end))
    if fid:
        farmer(db, did, fid)
        a = a.filter(Advance.customer_id == fid)
        p = p.filter(AdvanceCashRepayment.customer_id == fid)
        b = b.filter(Advance.customer_id == fid)
    rows = [{"id": x.id, "kind": "issue", "customer_id": x.customer_id,
        "date": str(x.advance_date), "amount": str(x.principal), "installment": str(x.installment),
        "editable": not last or x.advance_date > last} for x in a.all()]
    rows += [{"id": x.id, "kind": "repay", "customer_id": x.customer_id, "date": str(x.paid_on),
        "amount": str(x.amount), "editable": not last or x.paid_on > last} for x in p.all()]
    rows += [{"id": x.id, "kind": "bill", "customer_id": customer_id, "date": str(day),
        "amount": str(x.amount), "editable": False} for x, customer_id, day in b.all() if x.amount > 0]
    balance = db.query(func.coalesce(func.sum(Advance.outstanding), 0)).filter(Advance.dairy_id == did)
    if fid:
        balance = balance.filter(Advance.customer_id == fid)
    return {"rows": sorted(rows, key=lambda x: (x["date"], x["id"]), reverse=True),
            "outstanding": str(balance.scalar()), "last_finalized": str(last) if last else None}
