"""v487 register receipt lifecycle using an isolated database."""
import unittest
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import (Base, Dairy, DairyCenter, CenterCollector, CenterFarmer,
                        Customer, FeedProduct, FeedSale, FeedSaleItem, LedgerEntry,
                        V3Notification, V3OutboxEvent)
from app.routes import register_tools as reg
from app.routes.feed_inventory import create_feed_sale
from app.routes.centers import collector_feed_sale, collector_feed_sales_batch, CollectorFeedBatchIn
from app.routes.term_ledger import feed_ledger
from app.schemas import FeedSaleIn
from app.services.platform_remittance import india_today


class FeedRegisterTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.day = india_today()
        self.owner = NS(dairy=NS(id=1), user=NS(id=1), membership=NS(role='OWNER'))
        self.collector = NS(dairy=NS(id=1), user=NS(id=2), membership=NS(role='COLLECTOR'))
        self.db.add_all([
            Dairy(id=1, name='Test', dairy_code='V487'),
            Dairy(id=2, name='Other', dairy_code='V487B'),
            DairyCenter(id=1, dairy_id=1, name='Centre A', code='A'),
            DairyCenter(id=2, dairy_id=1, name='Centre B', code='B'),
            CenterCollector(dairy_id=1, center_id=1, user_id=2),
            Customer(id=1, dairy_id=1, center_id=1, code='1', name='A'),
            Customer(id=2, dairy_id=1, center_id=2, code='2', name='B'),
            CenterFarmer(dairy_id=1, center_id=1, farmer_id=1),
            CenterFarmer(dairy_id=1, center_id=2, farmer_id=2),
            FeedProduct(id=1, dairy_id=1, product_code='F', product_name='Kandi',
                        unit='BAG', selling_price=Decimal('200'), stock_quantity=Decimal('10'),
                        purchase_price=Decimal('100'), average_cost=Decimal('100')),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def body(self, key, farmer=1, day=None):
        return FeedSaleIn(customer_id=farmer, sale_date=day or self.day,
                          idempotency_key=key, items=[{'product_id':1, 'quantity':'2'}])

    def send(self, **kwargs):
        return reg.send_feed_receipts(reg.FeedNoticeSelection(start=self.day,end=self.day,**kwargs),self.owner,self.db)

    def history(self, **kwargs):
        return reg.collector_feed_history(self.collector,self.day-timedelta(days=2),self.day,
                                          limit=100,offset=0,db=self.db,**kwargs)

    def test_owner_and_collector_save_then_send_once(self):
        first=create_feed_sale(self.body('owner-unique-1'),self.owner,self.db)
        second=collector_feed_sale(self.body('collector-unique-2'),self.collector,self.db)
        replay=collector_feed_sale(self.body('collector-unique-2'),self.collector,self.db)
        self.assertFalse(replay['created'])
        self.assertEqual(self.db.query(V3Notification).count(),0)
        self.assertEqual(self.db.query(FeedSale).count(),2)
        ledger=feed_ledger(self.owner,self.day,self.day,q='',sort='desc',limit=80,offset=0,db=self.db)
        self.assertEqual(ledger['pending_count'],2)
        self.assertEqual(self.send(sale_id=first['sale']['id'])['sent'],1)
        self.assertEqual(self.send()['sent'],1)
        self.assertEqual(self.send()['sent'],0)
        self.assertEqual(self.db.query(V3Notification).count(),2)
        self.assertEqual(self.db.query(V3OutboxEvent).count(),2)
        self.assertEqual(self.db.get(FeedSale, second['sale_id']).notice_state,'SENT')
        self.assertEqual(self.db.get(FeedProduct,1).stock_quantity,Decimal('6'))

    def test_collector_own_pending_delete_and_stock_restore(self):
        sale=collector_feed_sale(self.body('collector-delete-1'),self.collector,self.db)
        other=create_feed_sale(self.body('owner-delete-2'),self.owner,self.db)
        body=reg.DeleteFeedReceipt(expected_farmer_id=1,expected_sale_total='400')
        self.assertTrue(next(r for r in self.history()['rows'] if r['id']==sale['sale_id'])['can_delete'])
        with self.assertRaises(HTTPException) as forbidden:
            reg.delete_pending_feed(other['sale']['id'],body,self.collector,self.db)
        self.assertEqual(forbidden.exception.status_code,403);self.db.rollback()
        result=reg.delete_pending_feed(sale['sale_id'],body,self.collector,self.db)
        self.assertTrue(result['voided']);self.assertFalse(result['farmer_notified'])
        self.assertEqual(self.db.get(FeedProduct,1).stock_quantity,Decimal('8'))
        self.assertEqual(sum(x.amount for x in self.db.query(LedgerEntry).all()),Decimal('-400'))
        self.assertEqual(self.db.query(V3Notification).count(),0)
        self.assertEqual(self.send()['sent'],1)
        with self.assertRaises(HTTPException) as sent:
            reg.delete_pending_feed(other['sale']['id'],body,self.owner,self.db)
        self.assertEqual(sent.exception.status_code,409)

    def test_all_farmer_history_uses_stored_totals_and_keeps_center_scope(self):
        old=FeedSale(dairy_id=1,customer_id=1,sale_date=self.day-timedelta(days=90),
                     total_amount=Decimal('400.01'),idempotency_key='history-old',
                     payload_hash='legacy',created_by=1)
        old.items=[FeedSaleItem(dairy_id=1,product_id=1,quantity=Decimal('2'),
                               selling_price=Decimal('200.00'),purchase_cost=Decimal('100'),
                               line_total=Decimal('400.01'))]
        self.db.add(old)
        self.db.commit()
        current=feed_ledger(self.owner,self.day,self.day,q='',farmer_id=1,sort='desc',limit=80,offset=0,db=self.db)
        self.assertEqual(current['rows'],[])
        full=feed_ledger(self.owner,self.day,self.day,q='',farmer_id=1,sort='desc',limit=80,offset=0,db=self.db,all_history=True)
        self.assertEqual(full['count'],1)
        self.assertEqual(Decimal(full['total']),Decimal('400.01'))
        self.assertEqual(self.history(farmer_id=1,all_history=True)['rows'][0]['id'],old.id)
        with self.assertRaises(HTTPException):
            self.history(farmer_id=2,all_history=True)
        with self.assertRaises(HTTPException):
            self.history(all_history=True)
        self.assertEqual(self.db.query(V3Notification).count(),0)

    def test_batch_history_scope_and_old_sales(self):
        old=FeedSale(dairy_id=1,customer_id=1,sale_date=self.day,
                     total_amount=Decimal('0'),idempotency_key='old',payload_hash='legacy',created_by=1)
        self.db.add(old);self.db.commit()
        other=create_feed_sale(self.body('other-centre-1',2),self.owner,self.db)
        req=self.body('collector-batch-1',day=self.day-timedelta(days=1))
        batch=collector_feed_sales_batch(CollectorFeedBatchIn(sales=[req]),self.collector,self.db)
        self.assertEqual(batch['results'][0]['state'],'confirmed')
        self.assertEqual(self.db.query(V3Notification).count(),0)
        rows=self.history()['rows']
        self.assertNotIn(other['sale']['id'],{r['id'] for r in rows})
        self.assertEqual(self.history(farmer_id=1)['rows'][0]['farmer_id'],1)
        self.assertEqual(self.db.get(FeedSale,old.id).notice_state,'SENT')
        self.assertEqual(self.send()['sent'],1) # current day only; old receipt not re-sent
        with self.assertRaises(HTTPException):
            self.history(farmer_id=2)


if __name__ == '__main__':
    unittest.main()
