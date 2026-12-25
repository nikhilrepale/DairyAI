"""v500 ledger, idempotency, tenant scope, notification, and finalized-term protection."""
from datetime import date
from decimal import Decimal as D
from uuid import uuid4
import pytest
from fastapi import HTTPException
from test_v381_billing_v3_reconciliation import fx
from app.models import Advance, AdvanceCashRepayment, BillingPeriod, Customer, Dairy, LedgerEntry, V3Notification, V3OutboxEvent
from app.routes.experience import (AdvanceIn, CashAdvanceIn, AdvanceCorrectionIn,
    issue_register_advance, receive_register_advance, correct_register_advance, advance_register)
from app.services.advance_register import check_close
from app.services.farmer_overview import advance_history
from app.services.ledger import LedgerService

DAY = date(2026, 12, 23)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr('app.services.advance_register.india_today', lambda: date(2026, 12, 25))


def issue(db, ctx, f, amount, day=DAY):
    body = AdvanceIn(request_id=str(uuid4()), customer_id=f.id, principal=amount,
        installment='1000', advance_date=day)
    return issue_register_advance(body, ctx, db), body


def repay(db, ctx, f, amount, day=DAY):
    body = CashAdvanceIn(request_id=str(uuid4()), customer_id=f.id, amount=amount, paid_on=day)
    return receive_register_advance(body, ctx, db), body


def test_cash_payments_ledger_fifo_and_replay(fx):
    db, ctx, f = fx
    did = ctx.dairy.id
    a, origin = issue(db, ctx, f, '2000')
    b, _ = issue(db, ctx, f, '5000')
    assert issue_register_advance(origin, ctx, db)['created'] is False
    p, body = repay(db, ctx, f, '2500')
    assert p['outstanding'] == '4500.00'
    assert receive_register_advance(body, ctx, db)['created'] is False
    assert db.get(Advance, a['id']).outstanding == 0
    assert db.get(Advance, b['id']).outstanding == 4500
    assert db.query(AdvanceCashRepayment).count() == 1
    assert LedgerService(db, did).balance(f.id) == 0
    assert db.query(V3Notification).filter_by(kind='ADVANCE_REPAID').count() == 1
    assert db.query(V3OutboxEvent).filter_by(event_type='ADVANCE_REPAID').count() == 1
    assert db.query(LedgerEntry).count() == 3
    with pytest.raises(HTTPException) as exc:
        receive_register_advance(body.model_copy(update={'amount': D(3000)}), ctx, db)
    assert exc.value.status_code == 409
    db.rollback()
    with pytest.raises(HTTPException) as exc:
        repay(db, ctx, f, '4501')
    assert exc.value.status_code == 409
    db.rollback()
    h = advance_history(db, did, f.id)
    assert D(h['outstanding']) == 4500 and D(h['repaid']) == 2500
    assert h['transactions'][0]['kind'] == 'repay'
    assert D(h['transactions'][0]['balance']) == 4500
    r = advance_register(ctx, DAY, DAY, None, db)
    assert len(r['rows']) == 3 and D(r['outstanding']) == 4500


def test_corrections_and_finalization_lock(fx):
    db, ctx, f = fx
    a, _ = issue(db, ctx, f, '5000')
    p, payment = repay(db, ctx, f, '2000')
    body = AdvanceCorrectionIn(request_id=str(uuid4()), expected_amount='2000', amount='1500')
    result = correct_register_advance('repay', p['id'], body, ctx, db)
    assert D(result['outstanding']) == 3500
    assert correct_register_advance('repay', p['id'], body, ctx, db)['created'] is False
    assert receive_register_advance(payment, ctx, db)['created'] is False
    body = AdvanceCorrectionIn(request_id=str(uuid4()), expected_amount='5000', amount='6000',
        expected_installment='1000', installment='500')
    assert D(correct_register_advance('issue', a['id'], body, ctx, db)['outstanding']) == 4500
    assert db.get(Advance, a['id']).installment == 500
    assert db.query(V3Notification).filter_by(kind='ADVANCE_CORRECTED').count() == 2
    with pytest.raises(HTTPException):
        correct_register_advance('issue', a['id'], body.model_copy(update={'request_id':str(uuid4())}), ctx, db)
    db.rollback()
    db.add(BillingPeriod(dairy_id=ctx.dairy.id,start_date=date(2026,12,21),end_date=DAY,status='FINALIZED'))
    db.commit()
    with pytest.raises(HTTPException):
        correct_register_advance('repay', p['id'], AdvanceCorrectionIn(request_id=str(uuid4()),expected_amount='1500',amount='1000'),ctx,db)
    db.rollback()
    with pytest.raises(HTTPException):
        repay(db, ctx, f, '50')
    db.rollback()
    assert advance_register(ctx, DAY, DAY, None, db)['rows'][0]['editable'] is False


def test_future_cash_does_not_rewrite_earlier_bill(fx):
    db, ctx, f = fx
    issue(db, ctx, f, '5000', date(2026,12,21))
    repay(db, ctx, f, '500', DAY)
    with pytest.raises(HTTPException):
        check_close(db, ctx.dairy.id, date(2026,12,22))
    check_close(db, ctx.dairy.id, DAY)
    other = Dairy(name='Other',dairy_code='V500OTHER')
    db.add(other);db.flush()
    outsider = Customer(dairy_id=other.id, code='1', name='Other')
    db.add(outsider);db.flush()
    with pytest.raises(HTTPException) as exc:
        repay(db, ctx, outsider, '100')
    assert exc.value.status_code == 404
