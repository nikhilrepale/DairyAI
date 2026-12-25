from types import SimpleNamespace
from decimal import Decimal
import pytest
from fastapi import HTTPException
from test_v495_documents_and_kapat import fx, v3, START, END
from app.models import Customer, CustomerBill, Dairy
from app.routes.experience import (bill_preview, draft_bill_detail, finalized_bill_snapshot,
    finalize_billing, DateRange)
from app.services.bill_presentation import farmer_deduction_display
from app.services.pdf_statements import _PagedFlowables, build_farmer_bills_pdf

def test_compact_draft_and_finalized_index_equal_full_values(fx):
    db, ctx, f = fx
    ctx.membership = SimpleNamespace(role='OWNER')
    v3(db,ctx,f)
    second=Customer(dairy_id=ctx.dairy.id,code='4',name='Second farmer',payout_method='CASH')
    db.add(second);db.flush();v3(db,ctx,second,litres='21')
    for finalized in (False,True):
        if finalized:
            result=finalize_billing(DateRange(start=START,end=END),ctx,db)
        full=bill_preview(ctx,START,END,db)
        compact=bill_preview(ctx,START,END,db,compact=True)
        assert compact['status']==full['status']
        assert compact['totals']==full['totals']
        assert compact['bill_count']==2
        assert compact['compact'] is True
        assert compact['settlement_issues']==full['settlement_issues'] if not finalized else True
        for item in compact['bills']:
            assert not {'milk_lines','farmer_receipt','bill_breakdown','recovery','feed_lines'} & item.keys()
            expected=next(b for b in full['bills'] if b['customer_id']==item['customer_id'])
            assert item['payable']==expected['payable']
            selected=(finalized_bill_snapshot(result['period_id'],item['customer_id'],ctx,db) if finalized
                      else draft_bill_detail(ctx,START,END,item['customer_id'],db))
            assert selected['milk_lines']==expected['milk_lines']
            assert selected['bill_breakdown']==expected['bill_breakdown']
        if not finalized:
            assert db.query(CustomerBill).count()==0
    with pytest.raises(HTTPException) as error:
        draft_bill_detail(ctx,START,END,f.id,db)
    assert error.value.status_code==409
    other=Dairy(name='Other Dairy',dairy_code='TESTOTHER')
    db.add(other);db.flush()
    with pytest.raises(HTTPException) as error:
        finalized_bill_snapshot(result['period_id'],f.id,SimpleNamespace(dairy=other),db)
    assert error.value.status_code==404

def test_receipt_interest_group_preserves_recovery_and_outstanding_totals():
    rows=[{'category':'advance_interest','label':'उचल व्याज','due':'25','recovered':'15','outstanding':'10'},
          {'category':'other','label':'इतर कपात','due':'20','recovered':'15','outstanding':'5'},
          {'category':'advance_principal','label':'उचल हप्ता','due':'100','recovered':'100','outstanding':'0'}]
    detail={'finance_deductions':rows,'deductions':[['उचल व्याज','15'],['इतर कपात','15'],['उचल हप्ता','100']],
            'total_outstanding':'15','credits':[['दूध रक्कम','500']],'total_earnings':'500','total_deductions':'130',
            'credit_detail_difference':'0','deduction_detail_difference':'0','payable':'370','version':458}
    shown=farmer_deduction_display(detail)
    other=next(r for r in shown['finance_deductions'] if r['category']=='other')
    assert (other['due'],other['recovered'],other['outstanding'])==('45','30','15')
    assert shown['payable']=='370' and shown['total_deductions']=='130'
    assert sum(Decimal(r['recovered']) for r in shown['finance_deductions'])==130
    assert sum(Decimal(r['outstanding']) for r in shown['finance_deductions'])==15
    assert all('उचल व्याज' not in r['label'] for r in shown['finance_deductions'])

def test_pdf_flowable_queue_is_lazy():
    calls=[]
    def pages():
        for n in range(20):
            calls.append(n);yield [n,n]
    queue=_PagedFlowables(pages())
    assert len(queue)==2 and calls==[0]
    del queue[:]
    assert len(queue)==2 and calls==[0,1]
    del queue[:]
    assert len(queue)==2 and calls==[0,1,2]
