"""The anamat-based bonus policy must use frozen rates, not milk categories."""
from decimal import Decimal as D
from test_v381_billing_v3_reconciliation import fx
from test_v473_annual_bakshis import farmer, valued
from test_v484_gross_deferred import START, END, REST, LAST
from app.models import DairyKapatVersion, FarmerAnamatRule, CustomerBill, MilkBonusAward
from app.services.kapat import KapatSpec
from app.services.settlements import SettlementService
from app.services.bill_presentation import farmer_bill
from app.services.milk_display import farmer_milk_message
from app.routes.experience import (credit_register, save_credit_register, CreditBatch,
    CreditRow, finalize_billing, FinalizeBillingIn)


def test_auto_anamat_receipts_messages_and_single_bulk_payout(fx, monkeypatch):
    db, ctx, _ = fx
    now = [END]
    monkeypatch.setattr('app.services.platform_remittance.india_today', lambda: now[0])
    # Intentionally opposite legacy preferences: the effective dairy rule wins.
    deferred = farmer(db, ctx, '4', 'IMMEDIATE')
    immediate = farmer(db, ctx, '5', 'DEFERRED')
    spec = KapatSpec(enabled=['anamat', 'bonus'], anamat_rate=2, bonus_rate='1.5')
    db.add(DairyKapatVersion(dairy_id=ctx.dairy.id, effective_from=START,
        definition=spec.model_dump(mode='json'), approved_by=ctx.user.id,
        approval_note='Test auto anamat policy'))
    db.add(FarmerAnamatRule(dairy_id=ctx.dairy.id, farmer_id=immediate.id,
        effective_from=START, per_litre=0))
    db.flush()
    for f, mode, expected_rate, expected_amount in (
        (deferred, 'DEFERRED', D(42), D(420)),
        (immediate, 'IMMEDIATE', D('43.5'), D(435)),
    ):
        _, val = valued(db, ctx, f, day=START)
        assert val.bakshis_mode == mode
        message = farmer_milk_message(db, ctx.dairy.id, f.id, START, 'morning', 'cow',
            10, 3.5, 8.5, val.rate_per_litre, val.amount,
            val.bakshis_withheld, val.bakshis_rate)
        assert f'दर: ₹{expected_rate:.2f}' in message
        assert 'बक्षीस' not in message and 'परतावा' not in message
        preview = next(b for b in SettlementService(db, ctx.dairy.id).term_preview(START, END)['bills']
                       if b['customer_id'] == f.id)
        shown = farmer_bill(preview)
        assert D(shown['milk_lines'][0]['rate']) == expected_rate
        assert D(shown['milk_amount']) == expected_amount
        assert 'बक्षीस' not in str(shown['bill_breakdown'])
        assert D(shown['bill_breakdown']['net_difference']) == 0
    db.commit()
    first = finalize_billing(FinalizeBillingIn(start=START, end=END, early_close=True), ctx, db)
    assert {b.customer_id: D(b.payable) for b in db.query(CustomerBill).filter_by(period_id=first['period_id'])
            if b.customer_id in (deferred.id, immediate.id)} == {deferred.id: D(400), immediate.id: D(435)}
    now[0] = LAST
    rows = credit_register('REBATE', REST, LAST, ctx, db)['rows']
    assert [(r['id'], D(r['available'])) for r in rows] == [(deferred.id, D(10))]
    save_credit_register('REBATE', CreditBatch(start=REST, end=LAST, rows=[
        CreditRow(farmer_id=deferred.id, value=D('1.5'), expected_litres=10)]), ctx, db)
    second = finalize_billing(FinalizeBillingIn(start=REST, end=LAST), ctx, db)
    payout = db.query(CustomerBill).filter_by(period_id=second['period_id'], customer_id=deferred.id).one()
    assert D(payout.payable) == 15
    detail = farmer_bill(payout.snapshot)['bill_breakdown']
    assert D(dict(detail['credits'])['बक्षीस']) == 15
    assert any(r['label'] == 'बक्षीस' and D(r['value']) == 15 for r in detail['receipt_rows'])
    assert 'परतावा' not in str(detail)
    assert finalize_billing(FinalizeBillingIn(start=REST, end=LAST), ctx, db)['already_finalized']
    assert db.query(MilkBonusAward).count() == 1


def test_distinct_special_bonus_and_legacy_total():
    bill = farmer_bill(dict(annual_rebate='150', special_bonus='50', payable='150'))
    assert dict(bill['bill_breakdown']['credits']) == {'बक्षीस': '100', 'विशेष बक्षीस': '50'}
    assert D(bill['bill_breakdown']['net_difference']) == 0
