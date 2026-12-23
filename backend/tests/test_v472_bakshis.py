from datetime import date
from decimal import Decimal as D

from test_v381_billing_v3_reconciliation import fx, v3, START, END
from app.models import (DairyBakshisRule, FarmerBakshisRule, DairyFinancialPolicy,
                        V3MilkValuation, SettlementCreditDraft, LedgerEntry)
from app.services.bakshis import quote
from app.services.settlements import SettlementService
from app.services.bill_presentation import bill_breakdown
from app.routes.experience import finalize_billing, DateRange


def test_reserve_and_release(fx):
    db, ctx, farmer = fx
    did = ctx.dairy.id
    db.add_all([DairyBakshisRule(dairy_id=did, effective_from=START, per_litre=D('1.5'), chart_basis='BASE'),
                FarmerBakshisRule(dairy_id=did, farmer_id=farmer.id, effective_from=START, mode='DEFERRED'),
                DairyFinancialPolicy(dairy_id=did, version=1, effective_from=START, anamat_enabled=True, anamat_rate=D('2'), created_by=ctx.user.id)])
    row = v3(db, ctx, farmer)
    v = db.query(V3MilkValuation).filter_by(collection_id=row.id).one()
    # Old values (including pre-upgrade entries) are frozen.
    rate, amount, meta = quote(db,row,D('42'),D('10'),v)
    assert (rate,amount,meta['bakshis_withheld']) == (D('42'),D('420'),D('0'))
    # Simulate an already-priced v472 reserve, not a newly priced v473 entry.
    v.bakshis_mode='DEFERRED'
    v.bakshis_rate=D('1.5')
    v.bakshis_added_to_chart=True
    v.bakshis_withheld=D('15')
    rate, amount, meta = quote(db,row,D('42'),D('10'),v)
    assert (rate,amount,meta['bakshis_withheld']) == (D('43.5'),D('435'),D('15'))
    v.rate_per_litre, v.amount = rate, amount
    for k, value in meta.items(): setattr(v,k,value)
    db.commit()
    bill = SettlementService(db,did).term_preview(START,END)['bills'][0]
    assert D(bill['payable']) == D('400')
    assert D(bill['anamat_amount']) == D('20')
    assert D(bill['bakshis_withheld']) == D('15')
    breakdown=bill_breakdown(bill)
    for key in ('credit_detail_difference','deduction_detail_difference','net_difference','recovery_detail_difference'):
        assert D(breakdown[key]) == 0
    finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert finalize_billing(DateRange(start=START,end=END),ctx,db)['already_finalized']
    assert db.query(LedgerEntry).filter_by(dairy_id=did,entry_type='bakshis_withheld').one().amount == D('-15')
    start,end=date(2026,12,1),date(2026,12,10)
    db.add(SettlementCreditDraft(dairy_id=did,customer_id=farmer.id,start_date=start,end_date=end,kind='BAKSHIS',value=D('15'),created_by=ctx.user.id))
    db.commit()
    bill=SettlementService(db,did).term_preview(start,end)['bills'][0]
    assert D(bill['payable']) == D('15')
    assert D(bill['bakshis_balance']) == 0
    finalize_billing(DateRange(start=start,end=end),ctx,db)
    assert db.query(LedgerEntry).filter_by(dairy_id=did,entry_type='bakshis_release').one().amount == D('15')


def test_immediate_and_opt_out(fx):
    db,ctx,farmer=fx
    row=v3(db,ctx,farmer)
    assert quote(db,row,D('42'),D('10'))[:2]==(D('42'),D('420'))
    db.add(DairyBakshisRule(dairy_id=ctx.dairy.id,effective_from=START,per_litre=D('1.5'),chart_basis='GROSS'))
    db.add(FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=farmer.id,effective_from=START,mode='IMMEDIATE'))
    db.flush()
    rate,amount,meta=quote(db,row,D('43.5'),D('10'))
    assert (rate,amount,meta['bakshis_withheld'])==(D('43.5'),D('435'),0)


def test_review_correction_keeps_confirmed_original_until_send_and_undo(fx):
    from app.routes.term_ledger import correct_milk, MilkCorrection
    from app.routes.owner_workflow import pending_entries, pending_confirm, PendingBatchIn, discard_review, DiscardReviewIn
    from app.models import V3Notification, V3MilkCollection, MilkSyncReceipt
    from app.routes.ecosystem import collection_json
    db,ctx,farmer=fx
    row=v3(db,ctx,farmer)
    db.commit()
    rid=row.id
    out=correct_milk(rid,MilkCorrection(expected_version=row.version,litres=D('0'),reason='Mistaken milk entry',stage_for_review=True),ctx,db)
    assert out['row']['pending_action']=='DELETE'
    assert row.quantity_litres==D('10')
    assert db.query(V3Notification).count()==0
    assert pending_entries(ctx,START,END,None,80,db)['total_pending']==1
    assert SettlementService(db,ctx.dairy.id).term_preview(START,END)['unreconciled_v3_count']==1
    discard_review(rid,DiscardReviewIn(expected_version=row.version),ctx,db)
    assert row.pending_review is None
    assert row.delivery_state=='SENT'
    correct_milk(rid,MilkCorrection(expected_version=row.version,litres=D('0'),reason='Wrong entry remove',stage_for_review=True),ctx,db)
    confirmed=pending_confirm(PendingBatchIn(entries={rid:row.version}),ctx,db)
    assert confirmed['confirmed_ids']==[rid]
    assert db.get(V3MilkCollection,rid) is None
    assert db.query(V3Notification).filter_by(kind='MILK_CANCELLED').count()==1
    assert db.query(MilkSyncReceipt).count()==1


def test_review_edit_preserves_public_rate_until_confirm(fx):
    from app.models import MilkRateChart, V3Notification
    from app.routes.term_ledger import correct_milk, MilkCorrection
    from app.routes.owner_workflow import pending_confirm, PendingBatchIn
    db,ctx,farmer=fx
    row=v3(db,ctx,farmer)
    db.query(MilkRateChart).one().fixed_rate=D('41')
    db.commit()
    result=correct_milk(row.id,MilkCorrection(expected_version=row.version,litres=D('12'),fat=D('3.5'),snf=D('8.5'),reason='Correct measurement',stage_for_review=True),ctx,db)
    assert result['row']['litres']=='12'
    assert row.quantity_litres==D('10')
    assert db.query(V3MilkValuation).one().amount==D('410')
    assert not db.query(V3Notification).count()
    pending_confirm(PendingBatchIn(entries={row.id:row.version}),ctx,db)
    assert row.quantity_litres==D('12')
    assert db.query(V3MilkValuation).one().amount==D('492')
    assert row.pending_review is None
    assert db.query(V3Notification).count()==1
