"""Read-only projection of immutable settlement snapshots for all bill renderers."""
from decimal import Decimal
from datetime import date, timedelta

ZERO = Decimal("0")


def dec(value):
    return Decimal(str(value if value is not None and value != '' else 0))


def display_date(value):
    return date.fromisoformat(str(value)).strftime('%d-%m-%Y')


def farmer_milk_line(line):
    """Read-only farmer representation of a frozen gross valuation.

    Diwali money is not regular-bill milk earnings. Subtract the stored
    withholding from the stored amount exactly once, never a live rate.
    """
    result=dict(line)
    held=dec(result.pop('bakshis_withheld',0))
    premium=result.pop('bakshis_rate',None)
    if held:
        qty=dec(result.get('litres'))
        if qty<=ZERO:
            raise ValueError('Invalid frozen milk quantity')
        result['amount']=str(dec(result.get('amount'))-held)
        # Old snapshots may lack the full premium. Derive only from their
        # frozen cash amount and quantity, never current configuration.
        result['rate']=str(dec(result.get('rate'))-(dec(premium) if premium is not None else held/qty))
    for key in ('bakshis_mode','bakshis_rate_adjustment','modern_deferred','chart_id'):
        result.pop(key,None)
    return result


def farmer_bill(snapshot):
    """Project a farmer receipt; never alter its original payable or ledger."""
    b=dict(snapshot or {})
    held=dec(b.get('bakshis_withheld'))
    b['milk_lines']=[farmer_milk_line(r) for r in b.get('milk_lines',[])]
    if held:
        for key in ('milk_amount','total_earnings','total_deductions'):
            if b.get(key) is not None:b[key]=str(dec(b[key])-held)
    for k in ('bakshis_withheld','bakshis_deferred_current','bakshis_available','bakshis_balance',
              'bakshis_cards','bakshis_notes','bill_breakdown','farmer_receipt','custom_rule_deferred','custom_rule_applications','custom_rate_delta'):
        b.pop(k,None)
    # Rebuild from displayed figures, leaving final payable unchanged.
    b['bill_breakdown']=farmer_deduction_display(bill_breakdown(b))
    return b


def farmer_deduction_display(detail):
    """Group interest with other deductions in the receipt only.

    Internal recovery categories, frozen amounts and advance history still
    itemize interest. Never change the payable, recovered or outstanding total.
    """
    rows = detail['finance_deductions']
    def interest(row):
        return row.get('category') == 'advance_interest' or row['label'] in ('उचल व्याज','उचलीचे व्याज','अॅडव्हान्स व्याज','अॅडव्हान्सचे व्याज')
    if not any(interest(row) for row in rows):
        return detail
    def grouped(row):
        return interest(row) or row.get('category') == 'other' or row['label'] == 'इतर कपात'
    combined = [r for r in rows if grouped(r)]
    labels = {r['label'] for r in combined}
    other = {'label':'इतर कपात','category':'other',
             **{k:str(sum((dec(r.get(k)) for r in combined),ZERO)) for k in ('due','recovered','outstanding','previous_due')},
             'show_zero':any(r.get('show_zero') for r in combined)}
    detail['finance_deductions'] = [r for r in rows if not grouped(r)] + [other]
    deductions = detail['deductions']
    value = sum((dec(v) for label,v in deductions if label in labels),ZERO)
    detail['deductions'] = [[label,v] for label,v in deductions if label not in labels]
    if value:
        detail['deductions'].append(['इतर कपात',str(value)])
    detail['receipt_rows'] = receipt_summary(detail)
    return detail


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


def short_number(value):
    text = format(dec(value), 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def feed_register(b):
    """Immutable sale itemization, including incomplete historical snapshots."""
    rows = []
    for line in sorted(b.get('feed_lines') or [], key=lambda r: str(r.get('date') or '')):
        items = line.get('items') or []
        for item in items:
            rows.append({'date':line.get('date'), 'product':item.get('product') or 'पशुखाद्य',
                         'quantity':item.get('quantity'), 'unit':item.get('unit') or '',
                         'amount':str(dec(item.get('amount')))})
        gap = dec(line.get('amount')) - sum((dec(i.get('amount')) for i in items), ZERO)
        if not items or gap:
            rows.append({'date':line.get('date'), 'product':'तपशील उपलब्ध नाही',
                         'amount':str(gap)})
    gap = dec(b.get('feed_purchase_amount', b.get('feed_amount'))) - sum((dec(r['amount']) for r in rows), ZERO)
    if gap:
        rows.append({'date':None,'product':'तपशील उपलब्ध नाही','amount':str(gap)})
    return rows


def deduction_parts(b):
    """Split the historical aggregate without assuming unrecorded prior debt."""
    if (b.get('recovery') or {}).get('version') == 458:
        cats = b['recovery']['categories']
        return dec(cats['legacy']['recovered']), dec(cats['other']['recovered']), False
    difference = max(ZERO, -dec(b.get('difference_amount')))
    carry = dec(b.get('opening_carry_forward'))
    combined = dec(b.get('other_deductions', carry + difference))
    residual = combined - carry - difference
    return carry, residual, b.get('opening_carry_forward') is None and bool(residual)


def bakshis_cards(b):
    """Explain only frozen pricing facts. Never recompute or change bill totals."""
    from decimal import ROUND_HALF_UP
    lines = b.get('milk_lines') or []
    def total_litres(rows):
        return sum((dec(r.get('litres')) for r in rows), ZERO)
    def fmt(value):
        # Preserve up to the stored four-decimal precision; at least two decimals.
        whole, _, fraction = short_number(value).partition('.')
        return '₹'+whole+'.'+fraction.ljust(2,'0')
    def common_rate(rows):
        if not rows or any(r.get('rate') is None for r in rows):
            return None
        values = {dec(r['rate']) for r in rows}
        return next(iter(values)) if len(values)==1 else None

    cards=[]
    immediate=[r for r in lines if r.get('bakshis_mode')=='IMMEDIATE' and
               (r.get('bakshis_rate') is None or dec(r['bakshis_rate'])>0)]
    pending=[r for r in lines if r.get('bakshis_mode')=='IMMEDIATE' and
             r.get('bakshis_rate') is not None and dec(r['bakshis_rate'])==0]
    deferred=[r for r in lines if r.get('bakshis_mode')=='DEFERRED' and not dec(r.get('bakshis_withheld'))]
    if immediate:
        rate=common_rate(immediate)
        known=all(r.get('bakshis_rate') is not None and dec(r['bakshis_rate'])>0 for r in immediate)
        premiums={dec(r['bakshis_rate']) for r in immediate} if known else set()
        premium=next(iter(premiums)) if len(premiums)==1 else None
        formula=fmt(rate-premium)+' + '+fmt(premium)+' = '+fmt(rate)+'/लि.' if rate is not None and premium is not None and rate>=premium else 'दूध नोंदीतील दरात बक्षीस समाविष्ट'
        detail=[short_number(total_litres(immediate))+' लि. · '+(fmt(premium)+'/लि. बक्षीस दूध दरात समाविष्ट' if premium is not None else 'बक्षीस दूध दरात समाविष्ट')]
        if known:
            amount=sum(((dec(r['litres'])*dec(r['bakshis_rate'])).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) for r in immediate),ZERO)
            detail.append(fmt(amount)+' वेगळी जमा नाही')
        cards.append({'kind':'IMMEDIATE','title':'नियमित बिलात बक्षीस','formula':formula,'detail':detail})
    if pending:
        cards.append({'kind':'PENDING','title':'नियमित बिल · बक्षीस दर सेट नाही',
                      'formula':'या दूध नोंदींना बक्षीस जोडलेले नाही',
                      'detail':[short_number(total_litres(pending))+' लि. · मूळ दूध दर लागू']})
    if deferred:
        rate=common_rate(deferred)
        cards.append({'kind':'DEFERRED','title':'दिवाळीला बक्षीस',
                      'formula':'मूळ दूध दर '+fmt(rate)+'/लि.' if rate is not None else 'दूध नोंदीतील मूळ दर लागू',
                      'detail':['या दूध दरात बक्षीस समाविष्ट नाही',short_number(total_litres(deferred))+' लि. पात्र दूध · दिवाळीला स्वतंत्र वाटप']})
    if dec(b.get('bakshis_withheld')):
        cards.append({'kind':'LEGACY','title':'जुने राखीव बक्षीस','formula':'',
                      'detail':['कपातीच्या तपशिलात दाखवले आहे']})
    return cards


def bakshis_notes(b):
    # Plain text for PDF, print and sharing; same facts as the on-screen cards.
    return [' · '.join([c['title']]+([c['formula']] if c['formula'] else [])+c['detail']) for c in bakshis_cards(b)]


def bill_breakdown(b):
    """Keep recorded totals authoritative; expose unexplained itemization gaps.
    Historical snapshots are not rewritten or recomputed as new settlements.
    """
    diff = dec(b.get('difference_amount'))
    special = dec(b.get('special_bonus'))
    year_end = b.get('year_end_bonus')
    if year_end is None:
        year_end = dec(b.get('annual_rebate', b.get('rebate_amount'))) - special
    carry, other, unknown = deduction_parts(b)
    recovery = b.get('recovery') or {}
    modern = recovery.get('version') == 458
    credits = [('दूध रक्कम', b.get('milk_amount')), ('दर फरक जमा', max(ZERO, diff)),
               ('बक्षीस', year_end), ('विशेष बक्षीस', special),
               ('अनामत वितरण', b.get('anamat_distribution')), ('इतर जमा', b.get('other_earnings'))]
    debits = [('लिटर घट ('+short_number(b.get('ghasara_litres'))+' लि.)', b.get('ghasara_amount')),
              ('अनामत कपात', b.get('anamat_amount')), ('अॅडव्हान्स हप्ता', b.get('advance_principal')),
              ('अॅडव्हान्स व्याज', b.get('advance_interest')),
              ('ॲप शुल्क', b.get('platform_fee_collected', b.get('application_charges'))),
              ('पशुखाद्य', b.get('feed_amount')), ('मागील बाकी', carry),
              ('दर फरक कपात', max(ZERO, -diff)),
              ('व्यवस्थापन / इंधन खर्च', b.get('management_deduction')),
              ('जुनी कपात (तपशील उपलब्ध नाही)' if unknown else 'इतर कपात', other)]
    credits.extend((r['label'],r['amount']) for r in sorted(b.get('custom_rule_credits',[]),key=lambda r:r.get('order',100)))
    presentation=b.get('presentation') or {}
    settings=presentation.get('standard',{})
    finance_deductions = []
    if modern:
        from .recovery import LABELS
        for category in recovery['priority']:
            item = recovery['categories'][category]
            custom=item.get('rule_meta') if category.startswith('rule:') else None
            label = custom['label'] if custom else ('अॅडव्हान्स व्याज' if category == 'advance_interest' else LABELS[category])
            display=settings.get(category,{})
            if display.get('label'): label=display['label']
            if custom and custom.get('kind')=='RECOVERY':
                due=dec(item['new_due'])+dec(item['old_due'])
                if due or dec(item['outstanding']) or custom.get('show_zero'):
                    finance_deductions.append({'label':label,'due':str(due),'recovered':item['recovered'],
                        'outstanding':item['outstanding'],'category':category,'show_zero':custom.get('show_zero',False),
                        'display_order':custom.get('order',100)})
                continue
            if category == 'advance_principal':
                due = dec(item['old_due'])+dec(item['new_due'])
                if due or dec(item['outstanding']) or display.get('show_zero'):
                    finance_deductions.append({'label':label,'due':str(due),
                        'previous_due':item['old_due'], 'recovered':item['recovered'],
                        'outstanding':item['outstanding'], 'category':category,'show_zero':display.get('show_zero',False),'display_order':display.get('order',100)})
                continue
            for origin in ('old','new'):
                due = dec(item[origin+'_due'])
                if not due and not (origin=='new' and (custom or display).get('show_zero')):
                    continue
                row_label = ('मागील '+label+' बाकी') if origin=='old' and category!='legacy' else label
                if category=='anamat' and origin=='new' and display.get('display','DETAIL')=='DETAIL':
                    rates={dec(r['rate']) for r in b.get('anamat_rate_details',[])}
                    if len(rates)==1:
                        row_label += ' ('+short_number(next(iter(rates)))+' ₹/लि.)'
                if category=='ghasara' and origin=='new' and display.get('display','DETAIL')=='DETAIL':
                    row_label += ' ('+short_number(b.get('ghasara_litres'))+' लि.)'
                finance_deductions.append({'label':row_label, 'due':str(due),
                    'recovered':item[origin+'_recovered'],'outstanding':item[origin+'_remaining'],
                    'category':category,'show_zero':(custom or display).get('show_zero',False),
                    'display_order':(custom or display).get('order',100)})
        if presentation or any(r['category'].startswith('rule:') for r in finance_deductions):
            finance_deductions.sort(key=lambda r:r.get('display_order',settings.get(r['category'],{}).get('order',100)))
        debits = [(r['label'],r['recovered']) for r in finance_deductions]
        unknown = False
    if dec(b.get('bakshis_withheld')):
        debits.append(('दिवाळी बक्षीस राखीव',b['bakshis_withheld']))
    zero_credits={r['label'] for r in b.get('custom_rule_credits',[]) if r.get('show_zero')}
    credits = [(label, dec(value)) for label, value in credits if dec(value) or label in zero_credits]
    debits = [(label, dec(value)) for label, value in debits if dec(value)]
    computed_credit = sum((value for _, value in credits), ZERO)
    computed_debit = sum((value for _, value in debits), ZERO)
    credit_total = dec(b['total_earnings']) if b.get('total_earnings') is not None else computed_credit
    debit_total = dec(b['total_deductions']) if b.get('total_deductions') is not None else computed_debit
    payable = dec(b.get('final_payable', b.get('payable')))
    milk_anamat = dec(recovery['categories']['anamat']['new_recovered']) if modern else dec(b.get('anamat_amount'))
    breakdown = {
        'version': 458 if modern else 448, 'legacy_unknown_deduction': unknown,
        'credits': [[label, str(value)] for label, value in credits],
        'deductions': [[label, str(value)] for label, value in debits],
        'total_earnings': str(credit_total), 'total_deductions': str(debit_total),
        'credit_detail_difference': str(credit_total-computed_credit),
        'deduction_detail_difference': str(debit_total-computed_debit),
        'feed_register': feed_register(b),
        'bakshis_notes': [],
        'bakshis_cards': [],
        'milk_summary_visible':bool(dec(b.get('bakshis_withheld'))),
        'milk_net': str(dec(b.get('milk_amount'))-milk_anamat-dec(b.get('bakshis_withheld'))),
        'milk_deductions': str(milk_anamat+dec(b.get('bakshis_withheld'))),
        'payable': str(payable), 'net_difference': str(payable-(credit_total-debit_total)),
    }

    if modern:
        outstanding = dec(recovery['total_outstanding'])
        recovered_sum = sum((dec(r['recovered']) for r in finance_deductions), ZERO)
        outstanding_sum = sum((dec(r['outstanding']) for r in finance_deductions), ZERO)
        # The finalization gate also checks the outstanding column and payout.
        breakdown['outstanding_detail_difference'] = str(outstanding-outstanding_sum)
        breakdown['recovery_detail_difference'] = str(dec(recovery['total_recovered'])-recovered_sum)
    else:
        # Historical amounts remain unchanged; do not infer an unpaid category.
        loan = dec(b.get('advance_outstanding_after', b.get('advance_outstanding')))
        legacy_due = max(ZERO, dec(b.get('carry_forward')), -payable)
        outstanding = loan + legacy_due
        for label, value in debits:
            loan_balance = loan if label=='अॅडव्हान्स हप्ता' else ZERO
            finance_deductions.append({'label':label, 'due':str(value), 'recovered':str(value), 'outstanding':str(loan_balance)})
            if loan_balance:
                loan = ZERO
        if loan:
            finance_deductions.append({'label':'अॅडव्हान्स बाकी','due':'0','recovered':'0','outstanding':str(loan)})
        if legacy_due:
            finance_deductions.append({'label':'बिलाची बाकी (जुना तपशील)','due':'0','recovered':'0','outstanding':str(legacy_due)})
    if modern and dec(b.get('bakshis_withheld')):
        withheld = str(dec(b['bakshis_withheld']))
        finance_deductions.append({'label':'दिवाळी बक्षीस राखीव', 'due':withheld, 'recovered':withheld,'outstanding':'0','category':'bakshis_withheld'})
    breakdown['finance_deductions'] = finance_deductions
    breakdown['total_outstanding'] = str(outstanding)
    breakdown['receipt_rows'] = receipt_summary(breakdown)
    return breakdown


def recovery_row_label(row):
    """Human-readable detail used by PDF and UI; amount column is actual recovery."""
    label = row['label']
    due, recovered = dec(row['due']), dec(row['recovered'])
    if due != recovered:
        label += ' - देय ₹'+short_number(due)
    if dec(row.get('previous_due')):
        label += ' (मागील ₹'+short_number(row['previous_due'])+')'
    return label


def receipt_summary(b):
    rows = []
    for key, total, gap, title, gap_title, kind in (
        ('credits','total_earnings','credit_detail_difference','एकूण जमा','जमा तपशीलातील फरक','credit'),
        ('deductions','total_deductions','deduction_detail_difference','एकूण कपात','कपात तपशीलातील फरक','deduction'),
    ):
        items = b[key]
        for label, value in items:
            if kind == 'deduction' and not label.endswith('कपात'):
                label += ' कपात'
            elif kind == 'credit' and label not in ('बक्षीस','विशेष बक्षीस') and not label.endswith(('जमा','रक्कम')):
                label += ' जमा'
            rows.append({'label':label,'value':value,'kind':kind})
        if len(items) != 1 or dec(b[gap]):
            rows.append({'label':title,'value':b[total],'kind':'total'})
    payable = dec(b['payable'])
    label = ('डेअरीला द्यायची रक्कम' if payable < 0 else
             'तुम्हाला मिळणारी रक्कम' if payable > 0 or b['version']==458 else 'हिशोब शून्य')
    rows.append({'label':label,'value':str(abs(payable)),
                 'kind':'owed' if payable<0 else 'payable'})
    return rows


MONTHS = ('जानेवारी','फेब्रुवारी','मार्च','एप्रिल','मे','जून',
          'जुलै','ऑगस्ट','सप्टेंबर','ऑक्टोबर','नोव्हेंबर','डिसेंबर')


def period_label(start, end):
    first, last = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    if (first.year, first.month) == (last.year, last.month):
        return f'{first.day:02d}–{last.day:02d} {MONTHS[last.month-1]} {last.year}'
    return f'{display_date(first)} — {display_date(last)}'
