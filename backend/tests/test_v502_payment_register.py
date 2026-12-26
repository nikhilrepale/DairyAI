"""Read-only preview contract, tenant isolation and immutable payout files."""
from datetime import date
from decimal import Decimal as D
from io import BytesIO
import csv
import pytest
from cryptography.fernet import Fernet
from fastapi import Response, HTTPException
from openpyxl import load_workbook
from test_v495_documents_and_kapat import fx, v3, START, END
from test_v501_payouts import account, profile
from app.models import Dairy, Customer, BankPayoutBatch, BankPayoutRow
from app.routes.experience import DateRange, finalize_billing
from app.routes import payouts as p
from app.services.payout_files import default_template, preview_columns, preview_cells, make_file

@pytest.mark.parametrize('bank', ['ICICI','AXIS','SBI','HDFC'])
def test_preview_matches_file_with_masked_accounts(bank):
    t=default_template(bank)
    row=dict(debit_account='000011112222',name='Test Payee',account='000033334444',
             ifsc='SBIN0001234',amount=D('120000.15'),mobile='9999912345',
             payment_mode='RTGS',reference='DAEXAMPLE123',code='10')
    day=date(2026,12,25)
    _,data=make_file(bank,t,[row],day,1)
    if bank=='ICICI':
        wb=load_workbook(BytesIO(data),read_only=True);lines=list(wb.active.values);wb.close()
    else:lines=list(csv.reader(data.decode().splitlines()))
    cols=preview_columns(t);cells=preview_cells(t,row,day)
    assert [c[0] for c in cols]==list(lines[0])
    for (_,field),preview,actual in zip(cols,cells,lines[1]):
        if field in ('account','debit_account','mobile'):
            assert preview.endswith(str(actual)[-4:]) and preview!=actual
        else:assert preview.strip()==str(actual or '').strip()
    assert '000033334444' not in str(cells) and '9999912345' not in str(cells)

def test_draft_masking_search_and_frozen_records(fx, monkeypatch):
    db,ctx,f=fx
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    ctx.dairy.bank_details_encrypted=account('Dairy','000011112222','ICIC0001234')
    f.bank_details_encrypted=account('Original farmer','000033334444','SBIN0001234')
    f.payout_method='BANK'
    other=Dairy(name='Other',dairy_code='V502OTHER');db.add(other);db.flush()
    stranger=Customer(dairy_id=other.id,code='10',name='Other',bank_details_encrypted=account('Other','000055556666','SBIN0001234'))
    db.add(stranger);db.flush()
    res=Response();draft=p.draft_columns('FARMER',ctx,res,ids=f'{f.id},{stranger.id}',db=db)
    assert res.headers['cache-control']=='no-store'
    assert set(draft['rows'])=={str(f.id)}
    assert '000033334444' not in str(draft)
    assert db.query(BankPayoutBatch).count()==0
    with pytest.raises(HTTPException):p.draft_columns('FARMER',ctx,Response(),ids='x',db=db)
    v3(db,ctx,f,litres='250')
    sid=finalize_billing(DateRange(start=START,end=END),ctx,db)['period_id']
    profile(db,ctx)
    full=p.review('FARMER',sid,ctx,Response(),page=0,size=25,db=db)
    no_match=p.review('FARMER',sid,ctx,Response(),page=0,size=25,q='nevermatches',db=db)
    assert no_match['matched_count']==0 and no_match['digest']==full['digest'] and no_match['count']==full['count']
    batch=p.create('FARMER',sid,p.CreateIn(payment_date=p.india_today(),digest=full['digest']),ctx,db)
    snapshot=p.get_batch(batch['id'],ctx,Response(),page=0,size=25,db=db)
    assert snapshot['row_count']==1 and snapshot['rows'][0]['reference'] in snapshot['rows'][0]['file_cells']
    assert '000033334444' not in str(snapshot)
    f.bank_details_encrypted=account('Changed farmer','000077778888','SBIN0001234');db.commit()
    reread=p.get_batch(batch['id'],ctx,Response(),page=0,size=25,db=db)
    assert reread['rows'][0]['file_cells']==snapshot['rows'][0]['file_cells']
    assert p.get_batch(batch['id'],ctx,Response(),page=0,size=25,q='nevermatches',db=db)['rows']==[]
    assert db.query(BankPayoutRow).one().status=='GENERATED'
