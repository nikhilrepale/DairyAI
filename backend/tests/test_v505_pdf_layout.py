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


def test_two_per_portrait_page_odd_count_and_detailed_farmer():
    for days in (10,11):
        entries=[bill('2026-12-21' if days==11 else '2026-12-01',days,str(i)) for i in range(5)]
        data=build_farmer_bills_pdf('चाचणी डेअरी',entries)
        assert count_pages(data)==3
        box=re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]',data)
        assert box and float(box[1])<float(box[2])
        assert count_pages(build_farmer_bills_pdf('चाचणी डेअरी',entries[:2],compact=False))==2


def test_long_slip_falls_back_without_losing_other_bills():
    entries=[bill('2026-12-01',10,'1'),bill('2026-12-01',10,'2',extra=True),
             bill('2026-12-01',10,'3'),bill('2026-12-01',10,'4')]
    pdf=build_farmer_bills_pdf('चाचणी डेअरी',entries)
    assert count_pages(pdf)>=3 and pdf.rstrip().endswith(b'%%EOF')


