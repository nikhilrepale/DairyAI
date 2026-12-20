"""Read-only projection of immutable settlement snapshots for all bill renderers."""
from decimal import Decimal
from datetime import date, timedelta

ZERO = Decimal("0")


def dec(value):
    return Decimal(str(value if value is not None and value != '' else 0))


def display_date(value):
    return date.fromisoformat(str(value)).strftime('%d-%m-%Y')


def calendar_days(start, end, lines):
    first, last = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    if last < first or (last - first).days > 366:
        raise ValueError("Invalid bill period")
    days = {(first + timedelta(days=i)).isoformat(): {'morning': [], 'evening': []}
            for i in range((last-first).days+1)}
    for line in lines or []:
        day = str(line.get('date') or '')
        if day not in days:
            raise ValueError("Milk line outside settled period")
        shift = str(line.get('session') or line.get('shift') or '').lower()
        if shift in ('evening', 'pm', 'संध्याकाळ'):
            shift = 'evening'
        elif shift in ('morning', 'am', 'सकाळ'):
            shift = 'morning'
        else:
            raise ValueError("Unknown milk shift")
        days[day][shift].append(line)
    return days


def bill_breakdown(b):
    """Keep recorded totals authoritative; expose unexplained itemization gaps.
    Historical snapshots are not rewritten or recomputed as new settlements.
    """
    diff = dec(b.get('difference_amount'))
    special = dec(b.get('special_bonus'))
    year_end = b.get('year_end_bonus')
    if year_end is None:
        year_end = dec(b.get('annual_rebate', b.get('rebate_amount'))) - special
    other = dec(b.get('other_deductions', dec(b.get('opening_carry_forward')) + max(ZERO, -diff)))
    credits = [('दूध जमा', b.get('milk_amount')), ('दर फरक जमा', max(ZERO, diff)),
               ('वार्षिक परतावा', year_end), ('बक्षीस', special),
               ('अनामत वितरण', b.get('anamat_distribution')), ('इतर जमा', b.get('other_earnings'))]
    debits = [('अनामत', b.get('anamat_amount')),
              ('डिजिटल सेवा शुल्क', b.get('platform_fee_collected', b.get('application_charges'))),
              ('व्यवस्थापन / इंधन खर्च', b.get('management_deduction')),
              ('पशुखाद्य', b.get('feed_amount')), ('उचल हप्ता', b.get('advance_principal')),
              ('उचलीचे व्याज', b.get('advance_interest')), ('दर फरक कपात', max(ZERO, -diff)),
              ('मागील बाकी व इतर कपात', other-max(ZERO, -diff))]
    credits = [(label, dec(value)) for label, value in credits if dec(value)]
    debits = [(label, dec(value)) for label, value in debits if dec(value)]
    computed_credit = sum((value for _, value in credits), ZERO)
    computed_debit = sum((value for _, value in debits), ZERO)
    credit_total = dec(b['total_earnings']) if b.get('total_earnings') is not None else computed_credit
    debit_total = dec(b['total_deductions']) if b.get('total_deductions') is not None else computed_debit
    payable = dec(b.get('final_payable', b.get('payable')))
    return {
        'credits': [[label, str(value)] for label, value in credits],
        'deductions': [[label, str(value)] for label, value in debits],
        'total_earnings': str(credit_total), 'total_deductions': str(debit_total),
        'credit_detail_difference': str(credit_total-computed_credit),
        'deduction_detail_difference': str(debit_total-computed_debit),
        'payable': str(payable), 'net_difference': str(payable-(credit_total-debit_total)),
    }
