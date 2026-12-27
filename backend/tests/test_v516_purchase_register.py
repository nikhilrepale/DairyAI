from decimal import Decimal as D
from datetime import timedelta
import pytest

from test_v513_feed_accounts import fx513, DAY, sell
from app.models import FeedProduct, StockMovement, StockPurchase, FeedDealerPayment, LedgerEntry, V3Notification
from app.services.feed_accounts import create_dealer, accounts, cancel_purchase
from app.services.feed_purchase_register import confirm_batch, receipt_summary, correct_receipt, pay_receipt
from app.services.feed_inventory import FeedInventoryError


def fixtures(db):
    db.add(FeedProduct(id=2,dairy_id=1,product_name='Second',product_code='F2',unit='BAG',
                       stock_quantity=20,purchase_price=50,selling_price=60,average_cost=50))
    d1=create_dealer(db,1,'Dealer A');d2=create_dealer(db,1,'Dealer B')
    other=create_dealer(db,2,'Other dairy')
    db.commit()
    return d1.id,d2.id,other.id


def line(d, product=1, q='5', buy='100', sell='210', day=DAY):
    return dict(dealer_id=d, purchase_date=day, product_id=product, quantity=D(q),
                purchase_rate=D(buy), selling_price=D(sell))


def wire(r):
    return {k:r[k] for k in ('product_id','quantity','purchase_rate','selling_price')}


def test_atomic_multi_dealer_batch_no_payment_and_retry(fx513):
    db=fx513
    a,b,other=fixtures(db)
    rows=[line(a),line(b,2,q='4',buy='50',sell='65')]
    body={'idempotency_key':'batch-516-test','lines':rows}
    out=confirm_batch(db,1,1,body);db.commit()
    assert len(out['receipts'])==2 and all(D(r['paid'])==0 for r in out['receipts'])
    assert [D(r['total']) for r in out['receipts']]==[500,200]
    assert db.get(FeedProduct,1).stock_quantity==105
    assert db.get(FeedProduct,2).stock_quantity==24
    assert db.query(FeedDealerPayment).count()==db.query(LedgerEntry).count()==db.query(V3Notification).count()==0
    assert confirm_batch(db,1,1,body)==out
    db.commit()
    assert db.query(StockPurchase).count()==2
    for bad in [{**body,'lines':rows[:1]}, {'idempotency_key':'foreign-516','lines':[rows[0],line(other,2)]},
                {'idempotency_key':'missing-516','lines':[rows[0],line(b,999)]},
                {'idempotency_key':'duplicate-516','lines':[rows[0],rows[0]]}]:
        with pytest.raises(FeedInventoryError):
            confirm_batch(db,1,1,bad)
        db.rollback()
    assert db.query(StockPurchase).count()==2 and db.get(FeedProduct,1).stock_quantity==105
    with pytest.raises(FeedInventoryError):
        receipt_summary(db,2,out['receipts'][0]['receipt'])


def test_linked_partial_payment_and_inline_correction_keep_original_money(fx513):
    db=fx513;a,b,_=fixtures(db)
    original=line(a)
    out=confirm_batch(db,1,1,{'idempotency_key':'batch-516-correct','lines':[original,line(a,2,q='2',buy='50',sell='60')]})['receipts'][0]
    db.commit();ref=out['receipt'];id1,id2=[r['id'] for r in out['lines']]
    pay={'paid_on':DAY,'amount':D('300'),'method':'UPI','request_key':'pay-516-first'}
    paid=pay_receipt(db,1,1,ref,pay);db.commit()
    assert D(paid['paid'])==300 and D(paid['due'])==300
    assert pay_receipt(db,1,1,ref,pay)==paid
    db.commit()
    assert db.query(FeedDealerPayment).count()==1
    changes={'idempotency_key':'correct-516-test','changes':[
        {'id':id1,'delete':False,'line':wire(line(a,q='3',buy='110',sell='220'))},
        {'id':id2,'delete':True,'line':None}]}
    corrected=correct_receipt(db,1,1,ref,changes);db.commit()
    assert D(corrected['total'])==330 and D(corrected['paid'])==300 and D(corrected['due'])==30
    assert db.get(FeedProduct,1).stock_quantity==103 and db.get(FeedProduct,1).selling_price==220
    assert db.get(FeedProduct,2).stock_quantity==20 and db.get(FeedProduct,2).selling_price==60
    assert db.get(StockPurchase,id1).voided_at and db.get(StockPurchase,id2).voided_at
    assert db.query(FeedDealerPayment).one().purchase_id==id1
    assert correct_receipt(db,1,1,ref,changes)==corrected
    db.commit()
    with pytest.raises(FeedInventoryError):
        pay_receipt(db,1,1,ref,{**pay,'request_key':'too-much-516','amount':D('31')})
    db.rollback()
    final=pay_receipt(db,1,1,ref,{**pay,'request_key':'pay-516-next','amount':D('30')});db.commit()
    assert D(final['due'])==0 and D(final['paid'])==330 and db.query(FeedDealerPayment).count()==2
    assert D(accounts(db,1,DAY,DAY)['dealer_due'])==0
    rid=final['lines'][0]['id']
    # Deliberate cancellation preserves actual money as a supplier credit.
    cancelled=correct_receipt(db,1,1,ref,{'idempotency_key':'void-516-final','changes':[{'id':rid,'delete':True,'line':None}]})
    db.commit()
    assert D(cancelled['credit'])==330 and not cancelled['lines']
    assert db.get(FeedProduct,1).stock_quantity==100 and db.get(FeedProduct,1).selling_price==200
    assert db.query(FeedDealerPayment).count()==2
    assert D(accounts(db,1,DAY,DAY)['dealer_credit'])==330


def test_later_sale_blocks_rewriting_stock_history(fx513):
    db=fx513;a,b,_=fixtures(db)
    r=confirm_batch(db,1,1,{'idempotency_key':'batch-516-sold','lines':[line(a)]})['receipts'][0]
    db.commit();rid=r['lines'][0]['id']
    sell(db,'v516-test-sale',notify=True);db.commit()
    assert not receipt_summary(db,1,r['receipt'])['lines'][0]['editable']
    with pytest.raises(FeedInventoryError,match='Stock or rates changed'):
        correct_receipt(db,1,1,r['receipt'],{'idempotency_key':'bad-correct-516','changes':[{'id':rid,'delete':True,'line':None}]})
    db.rollback()
    with pytest.raises(FeedInventoryError,match='Stock or rates changed'):
        cancel_purchase(db,1,1,rid,'Old cancellation route')
    db.rollback()
    assert db.get(FeedProduct,1).stock_quantity==103
    assert db.get(StockPurchase,rid).voided_at is None
    assert db.query(LedgerEntry).count()==db.query(V3Notification).count()==1


def test_interleaved_dealer_rows_keep_entered_rate_order(fx513):
    db=fx513;a,b,_=fixtures(db)
    rows=[line(a,2,buy='50',sell='60'),line(b,buy='110',sell='220'),line(a,buy='120',sell='240')]
    out=confirm_batch(db,1,1,{'idempotency_key':'interleaved-516','lines':rows})
    db.commit()
    assert len(out['receipts'])==2
    assert db.get(FeedProduct,1).purchase_price==120
    assert db.get(FeedProduct,1).selling_price==240
    assert not out['receipts'][1]['lines'][0]['editable']


def test_date_calendar_receipts_different_dealer_same_day_and_late_payment(fx513):
    from app.services.feed_purchase_register import purchase_calendar
    db=fx513;a,b,other=fixtures(db)
    first=confirm_batch(db,1,1,{'idempotency_key':'day-first-517','lines':[line(a),line(a,2,q='2',buy='50',sell='60')]})['receipts'][0];db.commit()
    second=confirm_batch(db,1,1,{'idempotency_key':'day-second-517','lines':[line(b,q='1')]})['receipts'][0];db.commit()
    assert first['receipt']!=second['receipt']
    pay_receipt(db,1,1,first['receipt'],{'paid_on':DAY,'amount':D('200'),'method':'UPI','request_key':'day-payment-517'});db.commit()
    result=purchase_calendar(db,1,DAY-timedelta(days=3),DAY)
    assert result['count']==2 and D(result['total'])==700 and result['rows'][0]['date']==str(DAY)
    result=purchase_calendar(db,1,DAY,DAY,detail=True)
    receipts={r['receipt']:r for r in result['receipts']}
    assert D(receipts[first['receipt']]['paid'])==200 and D(receipts[first['receipt']]['due'])==400
    assert D(receipts[second['receipt']]['paid'])==0 and D(receipts[second['receipt']]['due'])==100
    assert purchase_calendar(db,2,DAY,DAY,detail=True)['receipts']==[]
    with pytest.raises(FeedInventoryError):
        purchase_calendar(db,1,DAY-timedelta(days=35),DAY)
