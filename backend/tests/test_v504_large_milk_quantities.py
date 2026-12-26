"""A large positive reading is a warning, never a billing cap."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from app.schemas import MilkEntryCalculationIn, ScanRowEdit
from app.services.quantity_alerts import warning_for
from app.services.rate_charts import RateChartService, MilkRateCalculationService, RateChartError

DAY=date(2026,12,25)
def test_large_quantities_valid_with_advisory():
    assert ScanRowEdit(quantity=250).quantity==250
    for invalid in (0,-1,float('inf'),float('nan')):
        with pytest.raises(ValidationError): ScanRowEdit(quantity=invalid)
    for litres in ('201','1250.125'):
        q=MilkEntryCalculationIn(milk_type='cow',quantity=litres,fat='3.5',snf='8.5',collection_date=DAY)
        assert q.quantity==D(litres)
        assert warning_for(None,q.quantity)['warning']
        assert not warning_for(None,q.quantity)['blocking']
    assert not warning_for(D('12'),D('12'))['warning']
    assert warning_for(D('12'),D('25'))['warning']

def test_large_milk_entries_keep_the_same_rate_and_amount(monkeypatch):
    chart=SimpleNamespace(id=1,version=1,name='Fixed',chart_type='FIXED_RATE',
                          fixed_rate=D('42'),match_policy='EXACT',milk_type='cow')
    monkeypatch.setattr(RateChartService,'get_active_chart',lambda *_:chart)
    svc=MilkRateCalculationService(None,1)
    result=svc.calculate('cow',D('3.5'),D('8.5'),D('250'),DAY)
    assert result['calculation_status']=='CALCULATED'
    assert D(result['rate_per_litre'])==42 and D(result['total_amount'])==10500
    assert result['warnings']
    invalid=svc.calculate('cow',D('3.5'),D('8.5'),D('0'),DAY)
    assert invalid['calculation_status']=='NEEDS_REVIEW'
    with pytest.raises(RateChartError): RateChartService(None,1,1).calculate(chart,D('Infinity'),D('3.5'),D('8.5'))
