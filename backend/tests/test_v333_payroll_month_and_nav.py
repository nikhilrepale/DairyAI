"""V3.33: salary *run* eligibility, not bank payment date, determines finalization."""
from datetime import date
from types import SimpleNamespace

from app.routes.payroll import salary_month_status
from test_v332_staff_rebate_milk import setup  # noqa: F401 - existing isolated API fixture


def test_october_salary_complete_but_november_not_complete_on_november_20():
    october=salary_month_status(SimpleNamespace(year=2026, month=10, status='DRAFT'), date(2026,11,20))
    november=salary_month_status(SimpleNamespace(year=2026, month=11, status='DRAFT'), date(2026,11,20))
    assert october == {'period_start':'2026-10-01','period_end':'2026-10-31',
        'server_today':'2026-11-20','can_finalize':True,'earliest_payment_date':'2026-11-01'}
    assert november['can_finalize'] is False
    assert november['period_end']=='2026-11-30'
    assert salary_month_status(SimpleNamespace(year=2026,month=10,status='FINALIZED'), date(2026,11,20))['can_finalize'] is False


def test_year_boundary_last_day_and_first_day():
    run=SimpleNamespace(year=2026, month=12, status='DRAFT')
    assert salary_month_status(run, date(2026,12,31))['can_finalize'] is False
    assert salary_month_status(run, date(2027,1,1))['can_finalize'] is True
    assert salary_month_status(run, date(2027,1,1))['earliest_payment_date']=='2027-01-01'


def test_payroll_api_exposes_period_and_rejects_future_salary_month_even_with_old_payment_date(setup):
    client,auth,*_=setup
    worker={'employee_code':'PAY-1','full_name':'Test Staff','role':'MILK_COLLECTOR',
            'monthly_salary':'12000','active':True}
    assert client.post('/api/v2/payroll/workers',json=worker,headers=auth).status_code==201
    run=client.post('/api/v2/payroll/runs',json={'year':2099,'month':12},headers=auth)
    assert run.status_code==201,run.text
    rid=run.json()['id']
    details=client.get(f'/api/v2/payroll/runs/{rid}',headers=auth)
    assert details.status_code==200,details.text
    d=details.json()
    assert d['period_start']=='2099-12-01' and d['period_end']=='2099-12-31'
    assert d['can_finalize'] is False
    assert d['earliest_payment_date']=='2100-01-01'
    # Changing the payment date cannot move the salary run to an earlier month.
    invalid=client.post(f'/api/v2/payroll/runs/{rid}/finalize',
        json={'payment_date':'2025-10-31'},headers=auth)
    assert invalid.status_code==409
    assert '2099-12' in invalid.json()['detail']
    assert 'payment date does not change the run month' in invalid.json()['detail']
    assert client.get(f'/api/v2/payroll/runs/{rid}/bank.xlsx',headers=auth).status_code==409
