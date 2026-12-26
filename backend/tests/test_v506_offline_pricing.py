from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Dairy, User, Customer, DairyBakshisRule, FarmerBakshisRule
from app.services.offline_pricing import make_bundle, frozen_basis
from app.services.rate_charts import RateChartService
from app.services.rate_notices import publish_purchase_change
from app.services.bill_presentation import bill_breakdown
from app.models import V3Notification, V3OutboxEvent

DAY=date(2026,12,25)


def test_current_bundle_scoped_projected_and_future_chart_not_early(monkeypatch):
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        d=Dairy(name='Test', dairy_code='V506')
        u=User(name='Owner',email='v506@example.invalid',password_hash='x')
        db.add_all([d,u]);db.flush()
        f=Customer(dairy_id=d.id,code='1',name='A')
        other=Customer(dairy_id=d.id,code='2',name='B')
        db.add_all([f,other]);db.flush()
        db.add_all([DairyBakshisRule(dairy_id=d.id,effective_from=date(2026,12,21),per_litre=D('1.5'),chart_basis='BASE'),
                    FarmerBakshisRule(dairy_id=d.id,farmer_id=f.id,effective_from=date(2026,12,21),mode='DEFERRED')])
        service=RateChartService(db,d.id,u.id)
        def activate(rate, day, previous=None):
            return service.save_and_activate(dict(name='Rate',chart_type='FIXED_RATE',milk_type='cow',purpose='PURCHASE',match_policy='EXACT_MATCH',fixed_rate=D(rate),effective_from=day,effective_to=None,entries=[]),previous)
        old=activate(40,date(2026,12,21))
        new=activate(45,date(2026,12,27),old.id)
        monkeypatch.setattr('app.services.rate_notices.india_today',lambda:DAY)
        publish_purchase_change(service,new,old)
        a=make_bundle(db,d.id,u.id,[f.id],today=DAY)
        assert len(a['charts'])==1 and a['charts'][0]['id']==old.id
        assert a['charts'][0]['effective_to']=='2026-12-26'
        assert a['rules']=={str(f.id):[['2026-12-21',15000,15000]]}
        b=make_bundle(db,d.id,u.id,[f.id],farmer=True,today=DAY)
        assert 'rules' not in b and b['charts'][0]['fixed_rate']==400000
        assert D(b['benchmark']['rate'])==40
        c=make_bundle(db,d.id,u.id,[f.id],today=date(2026,12,27))
        assert c['charts'][0]['id']==new.id and c['charts'][0]['fixed_rate']==450000
        notices=db.query(V3Notification).filter_by(farmer_id=f.id).all()
        assert len(notices)==1 and '₹+5.00' in notices[0].message and '27/12/2026' in notices[0].message
        assert db.query(V3OutboxEvent).count()==2
    engine.dispose()


def test_frozen_basis_and_legacy_shortfall_are_not_rewritten():
    v=SimpleNamespace(rate_chart_id=7,bakshis_mode='DEFERRED',bakshis_rate=D('1.5'),bakshis_rate_adjustment=D('1.5'),bakshis_added_to_chart=True,bakshis_withheld=D('15'))
    assert frozen_basis(v)=={'chart_id':7,'adjustment':15000,'withheld':15000}
    original={'milk_amount':'100','feed_amount':'150','final_payable':'-50','carry_forward':'0','advance_outstanding_after':'200'}
    frozen=dict(original)
    b=bill_breakdown(original)
    assert original==frozen and D(b['payable'])==-50 and D(b['total_outstanding'])==250
