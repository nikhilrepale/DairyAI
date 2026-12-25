"""Tracked payouts: synthetic bank mappings, immutable accounting, safe reconciliation."""
from datetime import date
from decimal import Decimal as D
from io import BytesIO
from types import SimpleNamespace
import csv
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException, Response
from openpyxl import load_workbook
from test_v495_documents_and_kapat import fx, v3, START, END
from app.models import (BankPayoutBatch, BankPayoutRow, CustomerBill, Customer, Dairy,
                        DairyWorker, SalaryRun, SalaryLine, V3Notification)
from app.routes.experience import DateRange, finalize_billing
from app.routes import payouts as p
from app.services.banking import validate_details, encrypt_details, ICICI_HEADERS
from app.services.payout_files import default_template, validate_template, make_file, report_rows

def account(name, n, ifsc):
    return encrypt_details(validate_details(dict(beneficiary_name=name,account_number=n,
        confirm_account_number=n,ifsc=ifsc,payment_mode='RTGS')))

def profile(db,ctx,bank='ICICI',enabled=True):
    return p.admin_save_profile(ctx.dairy.id,p.ProfileIn(bank=bank,enabled=enabled,
        template=default_template(bank),verified=True,validation_note='Synthetic test only'),ctx.user,db)

def test_formats_and_reports():
    for bank in ('ICICI','AXIS','SBI','HDFC'):
        t=validate_template(bank,default_template(bank))
        if bank=='HDFC':t=validate_template(bank,{**t,'format':'TXT','delimiter':'|','header':False})
        if bank=='SBI':t=validate_template(bank,{**t,'format':'XLSX'})
        rows=[dict(debit_account='0000123456',name='Example Beneficiary',account='0000789012',
            ifsc='SBIN0001234',amount=D('120000.15'),reference='DA1234567890AB',payment_mode='RTGS')]
        name,data=make_file(bank,t,rows,date(2026,12,25),42)
        if t['format'] in ('ICICI','XLSX'):
            wb=load_workbook(BytesIO(data),read_only=True)
            cells=list(wb.active.values);wb.close()
            if bank=='ICICI':assert tuple(cells[0])==ICICI_HEADERS
            assert '0000789012' in cells[1] and 'NEFT' in cells[1] and 'DA1234567890AB' in cells[1]
        else:
            assert b'0000789012' in data and b'NEFT' in data and b'DA1234567890AB' in data
        report=b'Reference,Amount,Status,UTR,Reason\nDA1234567890AB,120000.15,SUCCESS,UTR01234,\n'
        assert report_rows(report,'report.csv',t)[0]['state']=='PAID'
        assert report_rows(report.replace(b'SUCCESS',b'UNKNOWN'),'report.csv',t)[0]['state']=='PENDING'
        with pytest.raises(ValueError):report_rows(report.replace(b'UTR01234',b''),'report.csv',t)
        with pytest.raises(ValueError):report_rows(report+report.splitlines()[1]+b'\n','report.csv',t)

def test_farmer_payment_lifecycle_is_separate(fx,monkeypatch):
    db,ctx,f=fx
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    ctx.membership=SimpleNamespace(role='OWNER')
    ctx.dairy.bank_details_encrypted=account('Dairy','0000123456789','ICIC0001234')
    f.payout_method='BANK';f.bank_details_encrypted=account('Farmer','0000999888777','SBIN0001234')
    second=Customer(dairy_id=ctx.dairy.id,code='4',name='Second',payout_method='BANK',
        bank_details_encrypted=account('Second','0000123555666','HDFC0001234'))
    db.add(second);db.flush()
    v3(db,ctx,f,litres='250');v3(db,ctx,second,litres='3000')
    final=finalize_billing(DateRange(start=START,end=END),ctx,db)
    sid=final['period_id']; before=[(b.id,b.payable) for b in db.query(CustomerBill).order_by(CustomerBill.id)]
    assert not p.review('FARMER',sid,ctx,Response(),page=0,size=25,db=db)['managed']
    profile(db,ctx)
    preview=p.review('FARMER',sid,ctx,Response(),page=0,size=25,db=db)
    assert preview['can_create'] and preview['count']==2
    assert '0000999888777' not in str(preview)
    create=p.CreateIn(payment_date=p.india_today(),digest=preview['digest'])
    b=p.create('FARMER',sid,create,ctx,db)
    assert b['status']=='AWAITING_BANK_UPLOAD'
    assert p.create('FARMER',sid,create,ctx,db)['id']==b['id']
    with pytest.raises(HTTPException):p.guard_legacy(db,ctx.dairy.id,'FARMER',sid)
    file=p.download(b['id'],ctx,db).body
    assert p.download(b['id'],ctx,db).body==file
    assert p.submitted(b['id'],ctx,db)['status']=='AWAITING_RESULT'
    with pytest.raises(HTTPException):p.download(b['id'],ctx,db)
    rows=db.query(BankPayoutRow).order_by(BankPayoutRow.id).all()
    a,z=rows
    def report(amount):
        return ('Reference,Amount,Status,UTR,Reason\n'+f'{a.reference},{amount},SUCCESS,UTR01234,\n'+
                f'{z.reference},{z.amount},FAILED,,Account rejected\n').encode()
    with pytest.raises(HTTPException):p._reconcile(db,ctx,b['id'],report(a.amount+1),'report.csv')
    db.rollback()
    out=p._reconcile(db,ctx,b['id'],report(a.amount),'report.csv')
    assert out['paid_amount']==str(a.amount) and out['retry_count']==1
    assert p._reconcile(db,ctx,b['id'],report(a.amount),'report.csv')['updated']==0
    assert db.query(V3Notification).filter_by(kind='BANK_PAYOUT_PAID').count()==1
    retry=p.retry(b['id'],p.RetryIn(payment_date=p.india_today(),confirm=True),ctx,db)
    assert retry['count']==1 and retry['total']==str(z.amount)
    assert p.retry(b['id'],p.RetryIn(payment_date=p.india_today(),confirm=True),ctx,db)['id']==retry['id']
    assert len(db.query(BankPayoutBatch).all())==2
    assert [(x.id,x.payable) for x in db.query(CustomerBill).order_by(CustomerBill.id)]==before
    assert b'UTR01234' in p.audit_csv(b['id'],ctx,db).body
    other=Dairy(name='Other dairy',dairy_code='PAYOUTOTHER');db.add(other);db.flush()
    with pytest.raises(HTTPException) as exc:p.get_batch(b['id'],SimpleNamespace(dairy=other),Response(),page=0,size=25,status='ALL',db=db)
    assert exc.value.status_code==404

def test_payroll_and_owner_confirmation_not_bank_proof(fx,monkeypatch):
    db,ctx,_=fx;monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    debit=account('Dairy','00001234567','UTIB0001234')
    dest=account('Worker','00007890123','SBIN0001234')
    w=DairyWorker(dairy_id=ctx.dairy.id,employee_code='1',full_name='Worker',monthly_salary=D('10000'))
    db.add(w);db.flush()
    r=SalaryRun(dairy_id=ctx.dairy.id,year=2026,month=12,status='FINALIZED',payment_date=p.india_today(),
        debit_snapshot_encrypted=debit,created_by=ctx.user.id)
    db.add(r);db.flush()
    db.add(SalaryLine(dairy_id=ctx.dairy.id,run_id=r.id,worker_id=w.id,worker_name_snapshot='Worker',worker_code_snapshot='1',
        role_snapshot='WORKER',base_salary=D('10000'),net_salary=D('10000'),bank_snapshot_encrypted=dest))
    db.commit();profile(db,ctx,'AXIS')
    pre=p.review('SALARY',r.id,ctx,Response(),page=0,size=25,db=db)
    b=p.create('SALARY',r.id,p.CreateIn(payment_date=p.india_today(),digest=pre['digest']),ctx,db)
    p.download(b['id'],ctx,db);p.submitted(b['id'],ctx,db)
    with pytest.raises(HTTPException):p.attest(b['id'],p.AttestIn(),ctx,db)
    out=p.attest(b['id'],p.AttestIn(confirm=True),ctx,db)
    assert out['status']=='OWNER_CONFIRMED' and D(out['paid_amount'])==0
    with pytest.raises(HTTPException):p.retry(b['id'],p.RetryIn(payment_date=p.india_today(),confirm=True),ctx,db)

def test_profile_requires_verified_and_disabled_blocks_legacy(fx):
    db,ctx,_=fx
    with pytest.raises(HTTPException) as exc:
        p.admin_save_profile(ctx.dairy.id,p.ProfileIn(bank='SBI',enabled=True,template=default_template('SBI')),ctx.user,db)
    assert exc.value.status_code==422
    profile(db,ctx,'SBI',enabled=False)
    assert p.review('FARMER',1,ctx,Response(),page=0,size=25,db=db)['enabled'] is False
    with pytest.raises(HTTPException):p.guard_legacy(db,ctx.dairy.id,'FARMER',1)
