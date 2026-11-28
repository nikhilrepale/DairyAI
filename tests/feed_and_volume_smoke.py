"""Offline/online feed-sale and 3-day milk warning regression test; isolated SQLite DB.

Run from project root: python tests/feed_and_volume_smoke.py
"""
import os
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def run():
    with TemporaryDirectory(prefix='dairyai_feed_regression_') as temp:
        os.environ['DATABASE_URL'] = 'sqlite:///' + str(Path(temp) / 'feed.sqlite')
        from app.database import Base, engine, SessionLocal
        from app.models import (Dairy, User, DairyMembership, Customer, DairyCenter, CenterCollector,
                                CenterFarmer, V3MilkCollection, V3FarmerLogin, FeedProduct, FeedSale, FeedSaleItem,
                                V3Notification, V3OutboxEvent)
        from app.schemas import FeedSaleIn
        from app.routes.centers import collector_feed_sale
        from app.routes.collector_sync import quantity_baselines
        from app.routes.ecosystem import notification_entry
        from app.routes.term_ledger import correct_feed, FeedCorrection
        from app.services.quantity_alerts import three_day_baselines, warning_for
        Base.metadata.create_all(engine)
        db = SessionLocal()
        try:
            dairy = Dairy(name='QA Dairy', dairy_code='QA001', active=True)
            owner = User(name='Owner', phone='9999999991', password_hash='not-a-real-hash', active=True)
            collector = User(name='Collector', phone='9999999992', password_hash='not-a-real-hash', active=True)
            farmer_user = User(name='Farmer User', phone='9999999993',password_hash='not-a-real-hash',active=True)
            farmer = Customer(dairy_id=1, code='100', name='Milk Farmer', active=True)
            db.add_all([dairy, owner, collector, farmer_user]); db.flush()
            farmer.dairy_id=dairy.id; db.add(farmer); db.flush()
            db.add_all([DairyMembership(dairy_id=dairy.id, user_id=collector.id,role='COLLECTOR',active=True),
                        DairyMembership(dairy_id=dairy.id, user_id=owner.id,role='OWNER',active=True),
                        DairyMembership(dairy_id=dairy.id, user_id=farmer_user.id,role='FARMER',active=True)])
            db.add(V3FarmerLogin(dairy_id=dairy.id, user_id=farmer_user.id,farmer_id=farmer.id))
            center=DairyCenter(dairy_id=dairy.id,name='Main',code='CENT',active=True);db.add(center);db.flush()
            db.add(CenterCollector(dairy_id=dairy.id,center_id=center.id,user_id=collector.id))
            db.add(CenterFarmer(dairy_id=dairy.id,center_id=center.id,farmer_id=farmer.id))
            prod=FeedProduct(dairy_id=dairy.id,product_name='Cotton seed',product_code='CS1',unit='KG',
                             purchase_price=Decimal('40'),selling_price=Decimal('60'),stock_quantity=Decimal('100'),
                             average_cost=Decimal('40'),low_stock_threshold=Decimal('10'),active=True)
            db.add(prod);db.flush()
            target=date(2026,11,22)
            for delta, quantity in [(3,'8'),(2,'10'),(1,'12')]:
                db.add(V3MilkCollection(dairy_id=dairy.id, center_id=center.id, farmer_id=farmer.id,
                    collector_id=collector.id,collection_date=target-timedelta(days=delta),
                    shift='morning',milk_type='cow',quantity_litres=Decimal(quantity),
                    client_request_id=f'baseline-{delta}',state='RECEIVED',version=1))
            db.commit()
            baseline = three_day_baselines(db,dairy.id,target,[farmer.id],shift='morning')
            average=baseline[(farmer.id,'cow','morning')]
            assert average == Decimal('10.000'),baseline
            assert warning_for(average,Decimal('20.000'))['warning']
            assert warning_for(average,Decimal('19.999'))['warning'] is False
            assert warning_for(average,Decimal('100'))['blocking'] is False
            assert not three_day_baselines(db,dairy.id,target,[farmer.id],shift='evening')
            print('PASS: three previous same-shift days, exact 10L threshold, non-blocking')
            collector_ctx=SimpleNamespace(dairy=dairy,user=collector,membership=SimpleNamespace(role='COLLECTOR'))
            baseline_response=quantity_baselines(collector_ctx,target,'morning',db)
            assert len(baseline_response['baselines'])==1
            assert baseline_response['baselines'][0]['average_litres']=='10.000'
            print('PASS: scoped collector baseline endpoint')
            sale=FeedSaleIn(customer_id=farmer.id,sale_date=target,idempotency_key='feed-qa-once-2026',
                            items=[{'product_id':prod.id,'quantity':'2'}])
            result=collector_feed_sale(sale,collector_ctx,db)
            assert result['created'] is True,result
            assert Decimal(result['total_amount']) == Decimal('120')
            repeat=collector_feed_sale(sale,collector_ctx,db)
            assert repeat['created'] is False, repeat
            assert db.query(FeedSale).count()==1
            assert db.query(V3Notification).count()==1
            assert db.query(V3OutboxEvent).count()==1
            assert db.get(FeedProduct,prod.id).stock_quantity==Decimal('98.000')
            assert db.query(V3Notification).first().farmer_id==farmer.id
            notice=db.query(V3Notification).one()
            farmer_ctx=SimpleNamespace(dairy=dairy,user=farmer_user,membership=SimpleNamespace(role='FARMER'))
            detail=notification_entry(notice.id,farmer_ctx,db)
            assert detail['feed_sale']['items'][0]['quantity']=='2.000'
            assert Decimal(detail['feed_sale']['total_amount'])==Decimal('120')
            print('PASS: authenticated farmer feed notice details')
            print('PASS: collector feed creation, price calculation, exactly-once farmer notification and outbox')
            item=db.query(FeedSaleItem).one();record=db.query(FeedSale).one()
            owner_ctx=SimpleNamespace(dairy=dairy,user=owner,membership=SimpleNamespace(role='OWNER'))
            correction=FeedCorrection(expected_quantity=Decimal('2'),expected_price=Decimal('60'),
                expected_sale_total=Decimal('120'),quantity=Decimal('3'),price=Decimal('60'),
                reason='Fix quantity after checking')
            updated=correct_feed(record.id,item.id,correction,owner_ctx,db)
            assert updated['changed'] is True, updated
            assert db.query(V3Notification).count()==2
            assert db.query(V3OutboxEvent).count()==2
            assert db.get(FeedProduct,prod.id).stock_quantity == Decimal('97.000')
            assert db.query(V3Notification).order_by(V3Notification.id.desc()).first().kind=='FEED_EDITED'
            print('PASS: owner feed correction, stock accounting, farmer notification')
        finally:
            db.close()


if __name__ == '__main__':
    run()
