"""New accruals only; legacy exports are not retroactively charged."""
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from ..models import PlatformRemittance, BillingPeriod

ZERO = Decimal('0.00')

def india_today():
    return datetime.now(ZoneInfo('Asia/Kolkata')).date()

def cycle_end(day, cycle):
    month = 12 if cycle == 'YEARLY' else day.month
    return date(day.year, month, monthrange(day.year, month)[1])

def accrue(db, period, farmer, owner, cycle):
    if farmer or owner:
        db.add(PlatformRemittance(dairy_id=period.dairy_id, period_id=period.id,
            cycle_end=cycle_end(period.end_date, cycle), farmer_amount=farmer, owner_amount=owner))

def due_rows(db, dairy_id, lock=False):
    q = db.query(PlatformRemittance).filter(PlatformRemittance.dairy_id == dairy_id,
        PlatformRemittance.cycle_end < india_today(), PlatformRemittance.export_id.is_(None),
        PlatformRemittance.paid_at.is_(None)).order_by(PlatformRemittance.id)
    return (q.with_for_update() if lock else q).all()

def total(rows):
    return sum((r.farmer_amount + r.owner_amount for r in rows), ZERO)

def history(db, dairy_id):
    rows = db.query(PlatformRemittance, BillingPeriod).join(BillingPeriod,
        BillingPeriod.id == PlatformRemittance.period_id).filter(
        PlatformRemittance.dairy_id == dairy_id).order_by(BillingPeriod.end_date.desc()).all()
    return [dict(id=r.id, period_start=str(p.start_date), period_end=str(p.end_date),
        cycle_end=str(r.cycle_end), farmer_amount=str(r.farmer_amount), owner_amount=str(r.owner_amount),
        amount=str(r.farmer_amount+r.owner_amount), export_id=r.export_id,
        status='PAID' if r.paid_at else 'EXPORTED' if r.export_id else 'DUE' if r.cycle_end < india_today() else 'ACCRUING',
        paid_at=r.paid_at.isoformat() if r.paid_at else None, payment_reference=r.payment_reference) for r,p in rows]
