from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import BankDirectoryBranch
from app.services.bank_catalog import import_catalog, search_catalog, routing_modes, automatic_template, file_records
from app.services.payout_files import default_template, validate_template, make_file, preview_cells
from app.services.banking import ICICI_HEADERS


@pytest.fixture
def db():
    engine = create_engine('sqlite://')
    BankDirectoryBranch.__table__.create(engine)
    with Session(engine) as session:
        yield session


def record(code, name, branch):
    return {'ifsc':code,'bank_name':name,'branch_name':branch}


def test_directory_atomic_and_searchable(db, tmp_path):
    p=tmp_path/'source.csv'
    p.write_text('Bank,Branch,IFSC\nICICI Bank Ltd,Rahuri,ICIC0001234\nBank of Maharashtra,Satral,MAHB0004321\n')
    assert import_catalog(db,file_records(p),'Test fixture')==2
    db.commit()
    assert search_catalog(db,'icici rahuri')['branches']==[record('ICIC0001234','ICICI Bank Ltd','Rahuri')]
    assert search_catalog(db,'MAHB0004321')['branches'][0]['branch_name']=='Satral'
    assert search_catalog(db,'%',0)['branches']==[]
    assert search_catalog(db,'bank',limit=1)['more']
    with pytest.raises(ValueError):
        import_catalog(db,[record('MAHB0004321','Bank A','Test'),record('MAHB0004321','Bank B','Test')],'Invalid')
    assert db.query(BankDirectoryBranch).count()==2


def test_automatic_export_uses_exact_amount_and_identity(db):
    import_catalog(db,[record('ICIC0001234','ICICI Bank Ltd','Source'),
        record('ICIC0005555','ICICI Bank Limited','Destination'),
        record('ICIC0006666','Independent Cooperative Bank','Destination')],'Test')
    source={'ifsc':'ICIC0001234','bank_name':'ICICI Bank'}
    template=validate_template('ICICI',{**default_template('ICICI'),'mode':'AUTO',
        'routing':{'same_bank':True,'rtgs':True,'rtgs_min':200000}})
    rows=[dict(ifsc=code,amount=Decimal(amount),payment_mode='RTGS',name='Example',
        bank_name='ICICI Bank',account='0000123456',debit_account='0000456789',reference='DA1234567')
        for code,amount in [('ICIC0005555','200000'),('ICIC0006666','5000'),
            ('SBIN0005555','199999.99'),('SBIN0005555','200000')]]
    routing_modes(db,'ICICI',source,rows,template)
    assert [r['payment_mode'] for r in rows]==['FT','NEFT','NEFT','RTGS']
    _,payload=make_file('ICICI',template,rows,date(2026,12,30),1)
    wb=load_workbook(BytesIO(payload),read_only=True)
    cells=list(wb.active.values);wb.close()
    assert tuple(cells[0])==ICICI_HEADERS
    assert [r[1] for r in cells[1:]]==['FT','NEFT','NEFT','RTGS']
    assert cells[-1][4]=='0000123456' and cells[-1][6]=='200000.00'
    assert preview_cells(template,rows[-1])[1]=='RTGS'
    assert preview_cells(template,rows[-1])[4].endswith('3456')
    assert automatic_template('AXIS',default_template('AXIS'))['routing']['same_bank'] is False
    with pytest.raises(ValueError):
        validate_template('ICICI',{**template,'routing':{'same_bank':True,'rtgs':True,'rtgs_min':199999}})
    # Original legacy mappings stay frozen; no automatic routing on historical retry.
    old=default_template('ICICI');routing_modes(db,'ICICI',source,rows,old)
    assert rows[0]['payment_mode']=='FT'


def test_absent_catalog_uses_only_confirmed_exact_known_bank_name(db):
    t=automatic_template('ICICI',default_template('ICICI'))
    source={'ifsc':'ICIC0001234','bank_name':'ICICI Bank'}
    rows=[{'ifsc':'ICIC0004444','amount':100,'bank_name':'ICICI Bank'},
          {'ifsc':'ICIC0004444','amount':100,'bank_name':'Other Cooperative'},
          {'ifsc':'ICIC0004444','amount':100}]
    routing_modes(db,'ICICI',source,rows,t)
    assert [r['payment_mode'] for r in rows]==['FT','NEFT','NEFT']
