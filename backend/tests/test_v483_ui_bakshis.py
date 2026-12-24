"""v483: preference independent of the dairy's rate and frozen bill explanations."""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from test_v381_billing_v3_reconciliation import fx, START, END
from test_v473_annual_bakshis import valued, farmer
from app.models import DairyBakshisRule, DairyFinancialPolicy, FarmerBakshisRule, MilkRateChart, ScanRow
from app.routes.centers import (
    OwnerFarmerCreate, OwnerFarmerCompleteEdit, owner_create_farmer,
    update_complete_farmer, farmer_profile,
)
from app.routes.experience import ManualMilkIn, manual_milk
from app.services.bill_presentation import bakshis_cards
from app.services.settlements import SettlementService


def bills(db, ctx):
    return {b['customer_id']: b for b in SettlementService(db, ctx.dairy.id)
            .term_preview(START, END)['bills']}


def test_preference_saved_without_rate_and_changes_after_priced_dates(fx, monkeypatch):
    db, ctx, existing = fx
    ctx.membership = SimpleNamespace(role='OWNER')
    monkeypatch.setattr('app.routes.centers.next_profile_financial_date', lambda db, did: START)

    def edit(mode, version):
        return update_complete_farmer(existing.id, OwnerFarmerCompleteEdit(
            name=existing.name, expected_version=version, milk_category='COW1',
            payout_method='CASH', bachat_per_litre=0, bakshis_mode=mode), ctx, db)

    result = edit('IMMEDIATE', 1)
    profile = farmer_profile(existing.id, ctx, db)
    assert profile['bakshis_mode'] == 'IMMEDIATE' and D(profile['bakshis_rate']) == 0
    assert profile['bakshis_effective_from'] == str(START)
    new = owner_create_farmer(OwnerFarmerCreate(name='New Farmer', code='12',
        milk_category='COW1', bachat_per_litre=0, payout_method='CASH',
        bakshis_mode='DEFERRED'), ctx, db)
    assert farmer_profile(new['id'], ctx, db)['bakshis_mode'] == 'DEFERRED'
    _, first = valued(db, ctx, existing)
    assert (first.rate_per_litre, first.amount, first.bakshis_mode, first.bakshis_rate) == (42, 420, 'IMMEDIATE', 0)
    db.commit()
    old_bill = bills(db, ctx)[existing.id]
    assert bakshis_cards(old_bill)[0]['kind'] == 'PENDING'

    edit('DEFERRED', result['version'])
    next_day = START + timedelta(days=1)
    assert farmer_profile(existing.id, ctx, db)['bakshis_effective_from'] == str(next_day)
    assert [r.mode for r in db.query(FarmerBakshisRule).filter_by(farmer_id=existing.id)
            .order_by(FarmerBakshisRule.effective_from)] == ['IMMEDIATE', 'DEFERRED']
    db.add(DairyBakshisRule(dairy_id=ctx.dairy.id, effective_from=next_day,
                           per_litre=D('1.50'), chart_basis='BASE'))
    _, second = valued(db, ctx, existing, day=next_day)
    assert (second.rate_per_litre, second.amount, second.bakshis_mode) == (D('43.50'), 435, 'DEFERRED')
    db.commit()
    bill = bills(db, ctx)[existing.id]
    assert D(bill['milk_amount']) == 855
    assert D(bill['bakshis_withheld']) == 15
    assert {c['kind'] for c in bakshis_cards(bill)} == {'PENDING', 'LEGACY'}
    assert first.bakshis_mode == 'IMMEDIATE' and first.bakshis_rate == 0


@pytest.mark.parametrize('basis,chart_rate', [('BASE', D('42')), ('GROSS', D('43.50'))])
def test_v2_frozen_bill_formula_and_independent_anamat(fx, basis, chart_rate):
    db, ctx, _ = fx
    immediate = farmer(db, ctx, '4', 'IMMEDIATE')
    deferred = farmer(db, ctx, '5', 'DEFERRED')
    chart = db.query(MilkRateChart).one()
    chart.fixed_rate, chart.status = chart_rate, 'ACTIVE'
    policy = DairyBakshisRule(dairy_id=ctx.dairy.id, effective_from=START,
                             per_litre=D('1.50'), chart_basis=basis)
    db.add_all([policy, DairyFinancialPolicy(dairy_id=ctx.dairy.id, version=1,
        effective_from=START, anamat_enabled=True, anamat_rate=D('2'), created_by=ctx.user.id)])
    db.flush()
    for customer, expected in ((immediate, D('43.50')), (deferred, D('43.50'))):
        result = manual_milk(ManualMilkIn(customer_id=customer.id, collection_date=START,
            session='morning', quantity=D('10'), fat=D('3.5'), snf=D('8.5')), ctx, db)
        assert D(result['rate']) == expected
    assert all(r.bakshis_rate == D('1.50') for r in db.query(ScanRow))
    # Future policy must not affect the explanation of priced lines.
    db.add(DairyBakshisRule(dairy_id=ctx.dairy.id, effective_from=START+timedelta(days=1),
                           per_litre=D('9'), chart_basis=basis))
    db.commit()
    by_id = bills(db, ctx)
    daily, annual = by_id[immediate.id], by_id[deferred.id]
    assert D(daily['milk_amount']) == 435 and D(daily['payable']) == 415
    assert D(annual['milk_amount']) == 435 and D(annual['payable']) == 400
    assert D(daily['anamat_amount']) == D(annual['anamat_amount']) == 20
    assert bakshis_cards(daily)[0]['formula'] == '₹42.00 + ₹1.50 = ₹43.50/लि.'
    assert D(annual['bakshis_withheld']) == 15
    from app.services.bill_presentation import bill_breakdown
    assert not bill_breakdown(daily)['bakshis_notes']
    assert not bill_breakdown(annual)['bakshis_notes']
    # Old gross-price records did not snapshot a premium; don't infer one.
    r = db.query(ScanRow).filter_by(customer_id=immediate.id).one()
    r.bakshis_rate = None
    r.bakshis_rate_adjustment = 0
    db.commit()
    assert '₹' not in bakshis_cards(bills(db,ctx)[immediate.id])[0]['formula']
