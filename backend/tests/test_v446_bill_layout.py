"""Verify printable pagination and immutable snapshot projection."""
import re
from datetime import date, timedelta
from decimal import Decimal
from app.services.bill_presentation import bill_breakdown, calendar_days
from app.services.pdf_statements import build_farmer_bills_pdf


def count_pages(pdf):
    return len(re.findall(rb'/Type\s*/Page\b', pdf))


def bill(start, days, code='1', extra=False):
    first=date.fromisoformat(start)
    lines=[{'date':str(first+timedelta(days=i)),'session':shift,'milk_type':'cow',
            'litres':'5.125','fat':'3.50','snf':'8.50','rate':'40.00','amount':'205.00'}
           for i in range(days) for shift in ('morning','evening')]
    litres=Decimal('5.125')*days*2
    milk=Decimal('205')*days*2
    snapshot={'code':code,'name':'दिलीप रेपाळे','center_name':'निमभेरे',
              'litres':str(litres),'milk_amount':str(milk),'anamat_amount':'113',
              'feed_amount':'1220','total_earnings':str(milk),'total_deductions':'1333',
              'final_payable':str(milk-1333),'milk_lines':lines}
    if extra:
        # A pathological statement must not be clipped to a half page.
        for i in range(days):
            for j in range(6):
                lines.append(dict(lines[i*2],milk_type='buffalo'))
    return {'start':start,'end':str(first+timedelta(days=days-1)),'snapshot':snapshot}


def test_two_per_landscape_page_odd_count_and_detailed_farmer():
    for days in (10,11):
        entries=[bill('2026-12-21' if days==11 else '2026-12-01',days,str(i)) for i in range(5)]
        data=build_farmer_bills_pdf('चाचणी डेअरी',entries)
        assert count_pages(data)==3
        box=re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]',data)
        assert box and float(box[1])>float(box[2])
        assert count_pages(build_farmer_bills_pdf('चाचणी डेअरी',entries[:2],compact=False))==2


def test_long_slip_falls_back_without_losing_other_bills():
    entries=[bill('2026-12-01',10,'1'),bill('2026-12-01',10,'2',extra=True),
             bill('2026-12-01',10,'3'),bill('2026-12-01',10,'4')]
    pdf=build_farmer_bills_pdf('चाचणी डेअरी',entries)
    assert count_pages(pdf)>=3 and pdf.rstrip().endswith(b'%%EOF')


def test_breakdown_preserves_stored_payable_and_reports_legacy_detail_gaps():
    sample={'milk_amount':'2285.50','anamat_amount':'113','feed_amount':'4040',
            'other_deductions':'2040.50','total_earnings':'2398.50',
            'total_deductions':'6080.50','final_payable':'-3682'}
    b=bill_breakdown(sample)
    assert Decimal(b['credit_detail_difference'])==Decimal('113')
    assert Decimal(b['deduction_detail_difference'])==Decimal('-113')
    assert Decimal(b['net_difference'])==0
    assert Decimal(b['payable'])==Decimal('-3682') and 'bill_breakdown' not in sample
    clean=bill_breakdown(dict(sample,anamat_distribution='113',anamat_amount='0'))
    assert all(Decimal(clean[k])==0 for k in ('credit_detail_difference','deduction_detail_difference','net_difference'))
    assert Decimal(bill_breakdown(dict(sample,final_payable='-4000'))['net_difference'])==Decimal('-318')


def test_day_grid_includes_missing_days_and_multiple_milk_types():
    days=calendar_days('2026-12-01','2026-12-10',[
        {'date':'2026-12-01','session':'morning','milk_type':'cow'},
        {'date':'2026-12-01','session':'morning','milk_type':'buffalo'}])
    assert len(days)==10 and len(days['2026-12-01']['morning'])==2
    assert days['2026-12-10']=={'morning':[],'evening':[]}


def test_v448_distinct_deductions_and_no_synthetic_gap_rows():
    sample={'milk_amount':'4000','difference_amount':'-40','anamat_amount':'80',
            'advance_principal':'500','advance_interest':'25','platform_fee_collected':'2',
            'feed_amount':'1220','opening_carry_forward':'100','other_deductions':'150',
            'ghasara_litres':'1','ghasara_amount':'40','total_earnings':'4000',
            'total_deductions':'2017','final_payable':'1983'}
    b=bill_breakdown(sample)
    deductions=dict(b['deductions'])
    assert Decimal(deductions['मागील बाकी'])==100
    assert Decimal(deductions['दर फरक कपात'])==40
    assert Decimal(deductions['इतर कपात'])==10
    assert Decimal(deductions['ॲप शुल्क'])==2
    assert Decimal(b['deduction_detail_difference'])==0
    old=bill_breakdown(dict(sample,total_earnings='4113',total_deductions='2017',final_payable='2096'))
    assert Decimal(old['credit_detail_difference'])==113
    assert all('तपशीलातील फरक' not in line['label'] for line in old['receipt_rows'])
