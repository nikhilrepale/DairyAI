"""Register-only regression checks. Runs against disposable SQLite, not the dairy DB."""
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as NS

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import (Base, Dairy, DairyCenter, Customer, CenterFarmer, CenterCollector,
                        V3MilkCollection, V3Notification, MilkSyncReceipt, BillingPeriod)
from app.routes import register_tools as reg
from app.services.platform_remittance import india_today


class RegisterToolsTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.day = india_today()
        self.ctx = NS(dairy=NS(id=1), user=NS(id=1), membership=NS(role='OWNER'))
        self.db.add_all([
            Dairy(id=1, name='Test dairy', dairy_code='TEST486'),
            DairyCenter(id=1, dairy_id=1, name='Centre', code='C1'),
            Customer(id=1, dairy_id=1, center_id=1, code='1', name='A'),
            Customer(id=2, dairy_id=1, center_id=1, code='2', name='B'),
            CenterFarmer(dairy_id=1, center_id=1, farmer_id=1),
            CenterFarmer(dairy_id=1, center_id=1, farmer_id=2),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def progress(self, start=None, end=None):
        return reg.progress(self.ctx, start or self.day, end or self.day,
                            shift='morning', center_id=None, farmer_id=None,
                            offset=0, limit=100, db=self.db)

    def milk(self, delivery='CHECK'):
        row = V3MilkCollection(dairy_id=1, center_id=1, farmer_id=1,
            collector_id=1, collection_date=self.day, shift='morning', milk_type='cow',
            quantity_litres=Decimal('5'), collector_fat=Decimal('3.8'),
            collector_snf=Decimal('8.5'), client_request_id='fixture',
            state='RECEIVED', delivery_state=delivery, version=1)
        self.db.add(row)
        self.db.commit()
        return row.id

    def test_v527_home_shift_totals_scope_and_opt_in(self):
        self.milk()
        self.db.add(CenterCollector(dairy_id=1,center_id=1,user_id=1))
        self.db.add(DairyCenter(id=2,dairy_id=1,name='Other',code='C2'))
        self.db.add(Customer(id=3,dairy_id=1,center_id=2,code='3',name='Other'))
        self.db.add(CenterFarmer(dairy_id=1,center_id=2,farmer_id=3))
        for center,farmer,qty,key in [(1,2,7,'v527-evening'),(2,3,99,'v527-other')]:
            self.db.add(V3MilkCollection(dairy_id=1,center_id=center,farmer_id=farmer,
                collector_id=1,collection_date=self.day,shift='evening',milk_type='cow',
                quantity_litres=Decimal(qty),client_request_id=key,state='RECEIVED',delivery_state='CHECK',version=1))
        self.db.commit()
        self.ctx.membership.role='COLLECTOR'
        out=reg.progress(self.ctx,self.day,self.day,shift='morning',center_id=None,farmer_id=None,
                         offset=0,limit=1,db=self.db,home_shifts=True)
        self.assertEqual(out['shift_totals'],{'morning':{'entries':1,'litres':5.0},
                                             'evening':{'entries':1,'litres':7.0}})
        self.assertNotIn('shift_totals',self.progress())

    def test_progress_supply_and_no_milk(self):
        self.assertEqual(self.progress()['remaining'], 2)
        reg.set_supply(2, reg.SupplyIn(effective_from=self.day, status='LEFT'), self.ctx, self.db)
        self.assertEqual(self.progress()['remaining'], 1)
        self.assertEqual(self.progress(self.day-timedelta(days=1), self.day)['remaining'], 3)
        reg.set_no_milk(reg.NoMilkIn(farmer_id=1, date=self.day, shift='morning'), self.ctx, self.db)
        self.assertEqual(self.progress()['no_milk'], 1)
        self.assertEqual(self.progress()['remaining'], 0)
        reg.set_no_milk(reg.NoMilkIn(farmer_id=1, date=self.day, shift='morning', marked=False), self.ctx, self.db)
        self.assertEqual(self.progress()['remaining'], 1)
        self.assertTrue(self.db.get(Customer, 2).active)

    def test_five_completed_days_and_reactivation_do_not_change_farmer_status(self):
        for farmer in self.db.query(Customer).all():
            farmer.created_at=datetime.now(timezone.utc)-timedelta(days=30)
        self.db.commit()
        ident=self.milk()
        milk=self.db.get(V3MilkCollection,ident)
        milk.collection_date=self.day-timedelta(days=5)
        self.db.commit()
        self.assertEqual([r['farmer_id'] for r in self.progress()['missing']],[1])
        milk.collection_date=self.day-timedelta(days=6)
        self.db.commit()
        self.assertEqual(self.progress()['remaining'],0)
        milk.collection_date=self.day
        milk.shift='evening'
        self.db.commit()
        self.assertEqual([r['farmer_id'] for r in self.progress()['missing']],[1])
        self.assertTrue(self.db.get(Customer,1).active)
        self.assertTrue(self.db.get(Customer,2).active)
        self.assertEqual(self.db.query(V3Notification).count(),0)

    def test_scoped_litres_before_message_and_after_delete(self):
        ident = self.milk()
        current = self.progress()
        self.assertEqual(current['entry_count'], 1)
        self.assertEqual(current['total_litres'], 5.0)
        self.db.add(CenterCollector(dairy_id=1,center_id=1,user_id=1))
        self.db.commit()
        collector=NS(dairy=NS(id=1),user=NS(id=1),membership=NS(role='COLLECTOR'))
        scoped=reg.progress(collector,self.day,self.day,shift='morning',center_id=None,farmer_id=None,offset=0,limit=100,db=self.db)
        self.assertEqual((scoped['entry_count'],scoped['total_litres']),(1,5.0))
        evening = reg.progress(self.ctx, self.day, self.day, shift='evening',
                               center_id=1, farmer_id=None, offset=0, limit=100, db=self.db)
        self.assertEqual((evening['entry_count'], evening['total_litres']), (0, 0))
        reg.delete_pending_milk(ident, self.ctx, expected_version=1, db=self.db)
        self.assertEqual(self.progress()['total_litres'], 0)
        self.assertEqual(self.db.query(V3Notification).count(), 0)

    def test_daily_projection_contains_complete_roster_even_with_paged_response(self):
        self.milk()
        result = reg.progress(self.ctx, self.day, self.day, shift='morning',
                              center_id=1, farmer_id=None, offset=0, limit=1,
                              db=self.db, projection=True)
        p = result['projection']
        self.assertEqual(len(p['expected_slots']), 2)
        self.assertEqual(len(p['records']), 1)
        self.assertEqual(p['records'][0]['request_id'], 'fixture')
        self.assertEqual(p['records'][0]['litres'], 5)
        self.assertEqual(result['entry_count'], len(p['records']))
        self.assertEqual(result['remaining'], 1)
        self.assertEqual(len(p['filled_slots']), 1)
        self.assertEqual(self.db.query(V3Notification).count(), 0)

    def test_delete_undo_does_not_send(self):
        ident = self.milk()
        self.assertEqual(self.progress()['completed'], 1)
        with self.assertRaises(HTTPException) as stale:
            reg.delete_pending_milk(ident, self.ctx, expected_version=2, db=self.db)
        self.assertEqual(stale.exception.status_code, 409)
        self.db.rollback()
        result = reg.delete_pending_milk(ident, self.ctx, expected_version=1, db=self.db)
        self.assertIsNone(self.db.get(V3MilkCollection, ident))
        self.assertTrue(self.db.get(MilkSyncReceipt, (1, 'fixture')).result['cancelled'])
        self.assertEqual(self.progress()['remaining'], 2)
        reg.undo_pending_milk(result['undo_token'], self.ctx, self.db)
        self.assertEqual(self.db.get(V3MilkCollection, ident).version, 2)
        self.assertEqual(self.progress()['completed'], 1)
        self.assertEqual(self.db.query(V3Notification).count(), 0)

    def test_sent_record_requires_existing_correction_flow(self):
        ident = self.milk('SENT')
        with self.assertRaises(HTTPException) as sent:
            reg.delete_pending_milk(ident, self.ctx, expected_version=1, db=self.db)
        self.assertEqual(sent.exception.status_code, 409)
        self.db.rollback()
        self.assertIsNotNone(self.db.get(V3MilkCollection, ident))

if __name__ == '__main__':
    unittest.main()
