"""ICICI preview and Excel download: fictional bank details only."""
import io
from datetime import date, timedelta
from decimal import Decimal
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from test_term_bank_and_camera import client, setup  # noqa: F401 (pytest fixtures)


def _finalize(client, setup):
    auth, farmer, day, _ = setup
    period = client.post('/api/v2/billing/finalize', headers=auth,
                         json={'start': str(day-timedelta(days=1)),
                               'end': str(day+timedelta(days=1))})
    assert period.status_code == 200, period.text
    return auth, farmer, period.json()['period_id']


def _bank_details(name, account, ifsc='ABCD0123456', mode='NEFT'):
    return {'beneficiary_name': name, 'account_number': account,
            'confirm_account_number': account, 'ifsc': ifsc, 'payment_mode': mode}


def test_preview_blocks_incomplete_accounts_and_does_not_expose_number(client, setup):
    auth, farmer, period = _finalize(client, setup)
    response = client.get(f'/api/v2/bank/billing/{period}/preview', headers=auth)
    assert response.status_code == 200
    assert response.json()['eligible'] == 1
    assert response.json()['can_export'] is False
    assert response.json()['preview_rows'] == []
    assert client.put('/api/v2/bank/dairy', headers=auth,
        json=_bank_details('Fictional Dairy', '000000123456')).status_code == 200
    response = client.get(f'/api/v2/bank/billing/{period}/preview', headers=auth)
    assert response.json()['can_export'] is False
    assert response.json()['ready'] == 0
    assert any(x['customer_id'] == farmer for x in response.json()['missing'])
    assert client.post(f'/api/v2/bank/billing/{period}/export', headers=auth).status_code == 409


def test_preview_matches_download_and_masks_accounts(client, setup):
    auth, farmer, period = _finalize(client, setup)
    debit = '000000123456'
    beneficiary = 'N12345000000999'
    assert client.put('/api/v2/bank/dairy', headers=auth,
        json=_bank_details('Fictional Dairy', debit)).status_code == 200
    assert client.put(f'/api/v2/bank/customers/{farmer}', headers=auth,
        json=_bank_details('Fictional Farmer', beneficiary, 'ICIC0000104', 'FT')).status_code == 200
    response = client.get(f'/api/v2/bank/billing/{period}/preview', headers=auth)
    assert response.status_code == 200
    preview = response.json()
    assert preview['can_export'] is True
    assert preview['ready'] == 1
    assert preview['eligible'] == 1
    assert Decimal(preview['total']) == Decimal('400.00')
    assert preview['preview_rows'][0]['customer_id'] == farmer
    assert preview['preview_rows'][0]['debit_account_masked'].endswith('3456')
    assert preview['preview_rows'][0]['beneficiary_account_masked'].endswith('0999')
    assert preview['preview_rows'][0]['mode'] == 'FT'
    assert preview['preview_rows'][0]['amount'] == '400.00'
    assert debit not in response.text
    assert beneficiary not in response.text
    assert preview['preview_rows'][0]['ifsc'] == 'ICIC0000104'
    file = client.post(f'/api/v2/bank/billing/{period}/export?payment_date=2026-10-16',headers=auth)
    assert file.status_code == 200, file.text if file.status_code != 200 else ''
    with ZipFile(io.BytesIO(file.content)) as zipped:
        xml = ET.fromstring(zipped.read('xl/worksheets/sheet1.xml'))
        def cell(ref):
            c = xml.find(f'.//{{*}}c[@r="{ref}"]')
            return c.find('.//{*}t').text
        from app.services.banking import ICICI_HEADERS
        assert [cell(f'{chr(65+i)}1') for i in range(19)] == list(ICICI_HEADERS)
        assert cell('A2') == 'PAB_VENDOR'
        assert cell('B2') == 'FT'
        assert cell('C2') == debit
        assert cell('E2') == beneficiary
        assert cell('G2') == '400.00'
        assert cell('M2') == '16-10-2026'
    assert client.get(f'/api/v2/bank/billing/{period}/preview',headers=auth).json()['exported_before'] is True
    # Downloading logs an export, but does not mark the finalized bill paid.
    from app.database import SessionLocal
    from app.models import BankPaymentExport, CustomerBill
    with SessionLocal() as db:
        assert db.query(BankPaymentExport).filter_by(period_id=period).count() == 1
        bill = db.query(CustomerBill).filter_by(period_id=period, customer_id=farmer).one()
        assert Decimal(str(bill.payable)) == Decimal('400.00')


def test_owner_only_bank_preview(client, setup):
    owner_auth, farmer, period = _finalize(client, setup)
    other = client.post('/api/auth/register', json={'dairy_name':'Unrelated',
        'dairy_code':'UNRELATED-26','name':'Owner Two','email':'unrelated@example.invalid',
        'password':'fictitious-password-999'})
    assert other.status_code == 201
    other_auth={'Authorization':f"Bearer {other.json()['access_token']}"}
    assert client.get(f'/api/v2/bank/billing/{period}/preview',headers=other_auth).status_code == 409
    assert client.post(f'/api/v2/bank/billing/{period}/export',headers=other_auth).status_code == 409
