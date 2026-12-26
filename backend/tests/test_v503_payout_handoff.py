"""Safe portal handoff and owner/report separation for both payout sources."""
from decimal import Decimal as D
from types import SimpleNamespace
import importlib.util
from pathlib import Path
from cryptography.fernet import Fernet
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, text, inspect
from alembic.migration import MigrationContext
from alembic.operations import Operations
import pytest

from test_v495_documents_and_kapat import fx, v3, START, END
from test_v501_payouts import account, profile
from app.models import BankPayoutRow, Customer, CustomerBill, Dairy, V3Notification
from app.routes import payouts as p
from app.routes.experience import DateRange, finalize_billing
from app.services.payout_files import bank_handoff


@pytest.mark.parametrize('bank,prefix,url', [
    ('ICICI','ICIC','https://nextcbi.icici.bank.in/'),
    ('AXIS','UTIB','https://nfc.axis.bank.in/'),
    ('SBI','SBIN','https://yonobusiness.sbi.bank.in/'),
    ('HDFC','HDFC','https://corpssl.hdfc.bank.in/EnetSSL/'),
])
def test_four_bank_handoff_and_results(fx,monkeypatch,bank,prefix,url):
    db,ctx,f=fx
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    ctx.membership=SimpleNamespace(role='OWNER')
    ctx.dairy.bank_details_encrypted=account('Dairy','0000123456789',prefix+'0001234')
    f.payout_method='BANK';f.bank_details_encrypted=account('Farmer','0000999888777','SBIN0001234')
    second=Customer(dairy_id=ctx.dairy.id,code='4',name='Second',payout_method='BANK',
        bank_details_encrypted=account('Second','0000123555666','HDFC0001234'))
    db.add(second);db.flush()
    v3(db,ctx,f,litres='250');v3(db,ctx,second,litres='3000')
    sid=finalize_billing(DateRange(start=START,end=END),ctx,db)['period_id']
    before=[(b.id,b.payable) for b in db.query(CustomerBill).order_by(CustomerBill.id)]
    profile(db,ctx,bank)
    assert bank_handoff(bank)['portal']==url
    if bank=='HDFC':assert bank_handoff(bank)['alternate_portal']=='https://corporatebanking.hdfc.bank.in/cbx/'
    pre=p.review('FARMER',sid,ctx,Response(),page=0,size=25,db=db)
    assert pre['portal']==url and pre['can_create']
    b=p.create('FARMER',sid,p.CreateIn(payment_date=p.india_today(),digest=pre['digest']),ctx,db)
    bid=b['id']
    assert b['portal']==url and b['status']=='AWAITING_BANK_UPLOAD'
    a,z=db.query(BankPayoutRow).order_by(BankPayoutRow.id).all()
    assert b['paid_amount']=='0.00'
    with pytest.raises(HTTPException):p.owner_outcome(bid,p.OwnerOutcomeIn(row_ids=[a.id],outcome='FAILED',confirm=True),ctx,db)
    file=p.download(bid,ctx,db)
    assert file.headers['cache-control']=='no-store'
    assert p.download(bid,ctx,db).body==file.body
    # Download and portal handoff alone never set paid or submitted.
    b=p.get_batch(bid,ctx,Response(),page=0,size=25,status='ALL',q='',db=db)
    assert b['status']=='AWAITING_BANK_UPLOAD' and b['counts']=={'GENERATED':2}
    p.submitted(bid,ctx,db)
    out=p.owner_outcome(bid,p.OwnerOutcomeIn(row_ids=[a.id],outcome='FAILED',confirm=True),ctx,db)
    assert out['counts']=={'OWNER_FAILED':1,'SUBMITTED':1}
    assert out['retry_count']==0 and D(out['paid_amount'])==0
    assert p.get_batch(bid,ctx,Response(),page=0,size=25,status='OWNER_FAILED',q='',db=db)['rows'][0]['id']==a.id
    assert b'OWNER_FAILED' in p.audit_csv(bid,ctx,db).body
    with pytest.raises(HTTPException):p.retry(bid,p.RetryIn(payment_date=p.india_today(),confirm=True),ctx,db)
    with pytest.raises(HTTPException):p.owner_outcome(bid,p.OwnerOutcomeIn(row_ids=[a.id,z.id+10000],outcome='SUCCESS',confirm=True),ctx,db)
    db.rollback()
    # Confirming remaining payments never hides the owner-flagged exception.
    out=p.attest(bid,p.AttestIn(confirm=True),ctx,db)
    assert out['counts']=={'OWNER_FAILED':1,'OWNER_CONFIRMED':1}
    assert out['status']=='NEEDS_ATTENTION' and D(out['owner_confirmed_amount'])==z.amount
    assert db.query(V3Notification).filter_by(kind='BANK_PAYOUT_PAID').count()==0
    # Only exact bank report evidence enables the FAILED -> retry path.
    report=('Reference,Amount,Status,UTR,Reason\n'+f'{a.reference},{a.amount},FAILED,,Rejected by bank\n'+
            f'{z.reference},{z.amount},SUCCESS,UTR01234,\n').encode()
    out=p._reconcile(db,ctx,bid,report,'result.csv')
    assert out['counts']=={'FAILED':1,'PAID':1} and out['retry_count']==1
    assert a.owner_failed_at is None and D(out['paid_amount'])==z.amount
    assert db.query(V3Notification).filter_by(kind='BANK_PAYOUT_PAID').count()==1
    assert p._reconcile(db,ctx,bid,report,'result.csv')['updated']==0
    with pytest.raises(HTTPException):p.owner_outcome(bid,p.OwnerOutcomeIn(row_ids=[z.id],outcome='FAILED',confirm=True),ctx,db)
    db.rollback()
    other=Dairy(name='Other',dairy_code='OTHER503');db.add(other);db.flush()
    with pytest.raises(HTTPException) as exc:
        p.owner_outcome(bid,p.OwnerOutcomeIn(row_ids=[a.id],outcome='PENDING',confirm=True),SimpleNamespace(dairy=other,user=ctx.user),db)
    assert exc.value.status_code==404
    assert [(x.id,x.payable) for x in db.query(CustomerBill).order_by(CustomerBill.id)]==before


def test_result_report_without_extra_submission_step(fx,monkeypatch):
    db,ctx,f=fx
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    ctx.membership=SimpleNamespace(role='OWNER')
    ctx.dairy.bank_details_encrypted=account('Dairy','0000123456789','ICIC0001234')
    f.payout_method='BANK';f.bank_details_encrypted=account('Farmer','0000999888777','SBIN0001234')
    v3(db,ctx,f,litres='250')
    sid=finalize_billing(DateRange(start=START,end=END),ctx,db)['period_id']
    profile(db,ctx)
    pre=p.review('FARMER',sid,ctx,Response(),page=0,size=25,db=db)
    b=p.create('FARMER',sid,p.CreateIn(payment_date=p.india_today(),digest=pre['digest']),ctx,db)
    a=db.query(BankPayoutRow).one()
    report=f'Reference,Amount,Status,UTR,Reason\n{a.reference},{a.amount},SUCCESS,UTR12345,\n'.encode()
    with pytest.raises(HTTPException):p._reconcile(db,ctx,b['id'],report,'result.csv')
    db.rollback()
    p.download(b['id'],ctx,db)
    # Owner selects the exact bank report; no separate "mark submitted" click needed.
    assert p._reconcile(db,ctx,b['id'],report,'result.csv')['status']=='PAID'


def test_additive_migration_preserves_prior_rows():
    path=Path(__file__).resolve().parents[1]/'migrations/versions/a50300000001_payout_owner_review.py'
    spec=importlib.util.spec_from_file_location('v503_migration',path)
    migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    engine=create_engine('sqlite://')
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE bank_payout_rows (id INTEGER PRIMARY KEY, status TEXT NOT NULL, amount NUMERIC NOT NULL)"))
        conn.execute(text("INSERT INTO bank_payout_rows VALUES (1,'PAID',120000),(2,'FAILED',10000)"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        assert 'owner_failed_at' in {c['name'] for c in inspect(conn).get_columns('bank_payout_rows')}
        assert conn.execute(text("SELECT id,status,amount,owner_failed_at FROM bank_payout_rows ORDER BY id")).all()==[(1,'PAID',120000,None),(2,'FAILED',10000,None)]
