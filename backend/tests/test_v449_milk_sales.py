"""Sale pricing is isolated from farmer purchases, with historical rate snapshots."""
from datetime import date
from decimal import Decimal

from test_v332_staff_rebate_milk import setup  # noqa: F401
from app.models import (Advance, BillingPeriod, CustomerBill, MilkDispatch,
                        MilkRateChart, ScanBatch, ScanRow, V3MilkCollection)


def chart(c, auth, purpose, rate, expected=None, day='2026-12-01'):
    response = c.put('/api/rate-charts/current', headers=auth, json={
        'name': purpose, 'milk_type': 'cow', 'purpose': purpose,
        'effective_from': day, 'chart_type': 'FAT_SNF_MATRIX',
        'match_policy': 'EXACT_MATCH', 'expected_active_id': expected,
        'entries': [{'fat_value':'3.5','snf_value':'8.5','rate':rate}]})
    assert response.status_code == 200, response.text
    return response.json()['id']


def test_sale_and_purchase_isolation_retry_edit_summary(setup, monkeypatch):
    c, auth, session, fid, uid, did = setup
    day='2026-12-12'
    purchase = chart(c, auth, 'PURCHASE', '40')
    sale = chart(c, auth, 'SALE', '45.5')
    for purpose, expected in [('PURCHASE',purchase),('SALE',sale)]:
        response=c.get('/api/rate-charts/current',params={'milk_type':'cow','on':day,'purpose':purpose},headers=auth)
        assert response.json()['chart']['id']==expected
    default=c.get('/api/rate-charts/current',params={'milk_type':'cow','on':day},headers=auth)
    assert default.json()['chart']['id']==purchase
    body={'dispatch_date':day,'shift':'morning','milk_type':'cow','buyer':'Buyer',
          'litres':'100.5','fat':'3.5','snf':'8.5'}
    preview=c.post('/api/v2/milk-sales/preview',headers=auth,json=body)
    assert preview.status_code==200,preview.text
    assert Decimal(preview.json()['amount'])==Decimal('4572.75')
    create={**body,'expected_chart_id':sale,'request_id':'unique-milk-sale-00001'}
    result=c.post('/api/v2/milk-sales',headers=auth,json=create)
    assert result.status_code==201,result.text
    item=result.json()
    retry=c.post('/api/v2/milk-sales',headers=auth,json={**create,'litres':'100.500'})
    assert retry.json()['id']==item['id']
    assert c.post('/api/v2/milk-sales',headers=auth,json={**create,'litres':'200'}).status_code==409
    # A legitimate second sale on the same shift is allowed.
    assert c.post('/api/v2/milk-sales',headers=auth,json={**create,'request_id':'unique-milk-sale-00002','litres':'10'}).status_code==201
    new_sale=chart(c,auth,'SALE','51',sale,day)
    assert new_sale!=sale
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:date.fromisoformat(day))
    edited={**body,'litres':'110','expected_version':1,'expected_chart_id':sale}
    edited_response=c.put('/api/v2/milk-sales/'+str(item['id']),headers=auth,json=edited)
    assert edited_response.status_code==200,edited_response.text
    assert Decimal(edited_response.json()['amount'])==Decimal('5005')
    assert c.put('/api/v2/milk-sales/'+str(item['id']),headers=auth,json=edited).status_code==409
    with session() as db:
        assert db.get(MilkRateChart,purchase).effective_to is None
        db.add(Advance(dairy_id=did,customer_id=fid,principal=10000,outstanding=8000,installment=500,
                       advance_date=date(2026,11,1),created_by=uid))
        period=BillingPeriod(dairy_id=did,start_date=date(2026,12,1),end_date=date(2026,12,10),status='FINALIZED')
        db.add(period);db.flush()
        db.add(CustomerBill(dairy_id=did,customer_id=fid,period_id=period.id,status='FINALIZED',
            milk_amount=2000,feed_amount=0,advance_principal=500,advance_interest=125,anamat_amount=0,
            payable=1375,snapshot={},created_by=uid))
        batch=ScanBatch(dairy_id=did,kind='milk');db.add(batch);db.flush()
        db.add(ScanRow(dairy_id=did,batch_id=batch.id,customer_id=fid,approved=True,collection_date=date.fromisoformat(day),
                       session='morning',milk_type='cow',quantity=20,calculated_amount=800))
        for shift, qty in [('morning',20),('evening',12.5)]:
            db.add(V3MilkCollection(dairy_id=did,farmer_id=fid,collector_id=uid,collection_date=date.fromisoformat(day),
                    shift=shift,milk_type='cow',quantity_litres=qty,client_request_id='pending-'+shift,state='RECEIVED'))
        db.commit()
    totals=c.get('/api/v2/owner-summary',headers=auth,params={'day':day})
    assert totals.status_code==200,totals.text
    data=totals.json()
    assert Decimal(data['incoming_litres'])==Decimal('20')
    assert data['pending_prices']==1
    assert Decimal(data['incoming_amount'])==800
    assert Decimal(data['outgoing_litres'])==0
    assert Decimal(data['outgoing_amount'])==0
    assert data['pending_sales_count']==2 and data['milk_margin'] is None
    assert Decimal(data['advance_outstanding'])==8000
    assert Decimal(data['month_billed_interest'])==125
    assert len(c.get('/api/v2/milk-sales',headers=auth,params={'day':day}).json()['rows'])==2


def test_missing_selling_rate_no_purchase_fallback(setup):
    c,auth,*_=setup
    chart(c,auth,'PURCHASE','40')
    body={'dispatch_date':'2026-12-12','shift':'evening','milk_type':'cow','buyer':'Buyer',
          'litres':'10','fat':'3.5','snf':'8.5'}
    assert c.post('/api/v2/milk-sales/preview',headers=auth,json=body).status_code==422
