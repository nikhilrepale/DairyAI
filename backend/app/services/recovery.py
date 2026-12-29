"""Allocate a term's available credits to real obligations, in owner-defined order.

Unpaid lots keep their original term and category in immutable bill snapshots.
Loan principal lots represent *overdue instalments*, not additional loan debt.
"""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal('0.00')
CENT = Decimal('0.01')
LABELS = {
    'legacy': 'मागील बाकी (जुना तपशील उपलब्ध नाही)',
    'feed': 'पशुखाद्य',
    'advance_interest': 'अॅडव्हान्सचे व्याज',
    'advance_principal': 'अॅडव्हान्स हप्ता',
    'anamat': 'अनामत',
    'ghasara': 'लिटर घट',
    'platform_fee': 'ॲप शुल्क',
    'management': 'व्यवस्थापन खर्च',
    'rate_difference': 'दर फरक कपात',
    'other': 'इतर कपात',
}
DEFAULT_PRIORITY = tuple(LABELS)


def cash(value):
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def priority_order(value):
    if value is None:
        return list(DEFAULT_PRIORITY)
    if not isinstance(value, (list, tuple)) or len(value) != len(DEFAULT_PRIORITY) or set(value) != set(DEFAULT_PRIORITY):
        raise ValueError('Recovery priority must contain every deduction category exactly once')
    return list(value)


def previous_lots(snapshot):
    if not snapshot:
        return []
    if (snapshot.get('recovery') or {}).get('version') == 458:
        return [dict(lot) for lot in snapshot['recovery']['closing_lots']]
    # Legacy bills used a single negative carry. Never guess its category or
    # retroactively reverse the already-posted advance repayments.
    amount = cash(snapshot.get('carry_forward', max(ZERO, -cash(snapshot.get('final_payable', snapshot.get('payable'))))))
    if amount > ZERO:
        return [{'category': 'legacy', 'origin': str(snapshot.get('end') or '1900-01-01'),
                 'amount': str(amount)}]
    return []


def allocate(earnings, current, previous, advances, priority, end, *, dynamic=None, limits=None):
    """Return precise per-category recoveries, closing lots and real loan repayments.

    current: {category: due}; advances: planned instalments/current interest per loan.
    A previous unpaid principal instalment is capped together with the new instalment
    at the actual opening loan principal, which prevents creating phantom debt.
    """
    order = priority_order(priority)
    old = previous_lots(previous)
    dynamic = dict(dynamic or {})
    caps = {key: cash(value) for key, value in (limits or {}).items() if value is not None}
    if any(value < ZERO for value in caps.values()):
        raise ValueError("Negative recovery limit")
    # Carry lots survive a disabled/relabelled rule. Keep their frozen identity.
    for lot in old:
        cat = lot['category']
        if cat.startswith('rule:') and cat not in dynamic:
            dynamic[cat] = dict(lot.get('rule_meta') or {'label':'इतर कपात','kind':'DEDUCTION','rule_key':cat[5:]})
    custom_order=lambda k:(dynamic[k].get('recovery_order',100),k)
    before = sorted((k for k,v in dynamic.items() if v.get('kind')=='QUANTITY'),key=custom_order)
    order = before + order + sorted((k for k in dynamic if k not in before),key=custom_order)
    loan_by_id = {adv['advance_id']: dict(adv) for adv in advances}
    overdue = defaultdict(lambda: ZERO)
    for lot in old:
        if lot['category'] == 'advance_principal':
            overdue[lot['advance_id']] += cash(lot['amount'])
    for loan_id, amount in overdue.items():
        if loan_id not in loan_by_id or amount > cash(loan_by_id[loan_id]['opening_principal']):
            raise ValueError('Overdue loan instalment exceeds outstanding principal; review loan records')
    lots = []
    for lot in old:
        lots.append({**lot, 'previous': True})
    for cat, amount in current.items():
        if cash(amount) < ZERO:
            raise ValueError('Negative deduction needs a correction before settlement')
        if cash(amount):
            lots.append({'category': cat, 'origin': str(end), 'amount': str(cash(amount)), 'previous': False, **({'rule_meta':dynamic[cat]} if cat in dynamic else {})})
    for adv in advances:
        aid = adv['advance_id']
        due = min(cash(adv['installment']), cash(adv['opening_principal']) - overdue[aid])
        for cat, amount in [('advance_principal', due), ('advance_interest', cash(adv['interest']))]:
            if amount:
                lots.append({'category': cat, 'origin': str(end), 'amount': str(amount),
                             'advance_id': aid, 'previous': False})
    lots.sort(key=lambda lot: (order.index(lot['category']), lot['origin'], not lot['previous'], lot.get('advance_id', 0)))
    available = cash(earnings)
    if available < ZERO:
        raise ValueError('Negative gross credits need review')
    totals = defaultdict(lambda: defaultdict(lambda: ZERO))
    principal = defaultdict(lambda: ZERO)
    interest = defaultdict(lambda: ZERO)
    closing = []
    for lot in lots:
        category = lot['category']
        amount = cash(lot['amount'])
        if amount < ZERO:
            raise ValueError('Negative outstanding deduction')
        recovered = min(amount, available, caps.get(category, available))
        if category in caps:
            caps[category] -= recovered
        remaining = amount - recovered
        available -= recovered
        prefix = 'old' if lot['previous'] else 'new'
        totals[category][prefix+'_due'] += amount
        totals[category][prefix+'_recovered'] += recovered
        conf=dynamic.get(category,{})
        if not lot['previous'] and conf.get('shortfall')=='WAIVE':
            totals[category]['waived'] += remaining
            remaining=ZERO
        totals[category][prefix+'_remaining'] += remaining
        if category == 'advance_principal':
            principal[lot['advance_id']] += recovered
        elif category == 'advance_interest':
            interest[lot['advance_id']] += recovered
        if remaining:
            closing.append({k: v for k, v in lot.items() if k != 'previous' and k != 'amount'} |
                           {'amount': str(remaining)})
    repayments = []
    # Include interest recovered for fully repaid loans, without accruing again.
    for aid in sorted(loan_by_id.keys() | interest.keys()):
        opening = cash(loan_by_id.get(aid, {}).get('opening_principal'))
        repayments.append({'advance_id': aid, 'opening_principal': str(opening),
                           'installment': str(principal[aid]), 'interest': str(interest[aid]),
                           'closing_principal': str(opening-principal[aid])})
    loan_outstanding = sum((cash(r['closing_principal']) for r in repayments), ZERO)
    categories = {}
    for cat in order:
        values = totals[cat]
        row = {k: str(values[k]) for k in (
            'old_due','new_due','old_recovered','new_recovered','old_remaining','new_remaining')}
        row['recovered'] = str(values['old_recovered'] + values['new_recovered'])
        row['outstanding'] = str(loan_outstanding if cat=='advance_principal' else
                                 values['old_remaining'] + values['new_remaining'])
        if cat in dynamic:
            conf=dynamic[cat]
            row['rule_meta']=conf
            row['waived']=str(values['waived'])
            if conf.get('kind')=='RECOVERY':
                row['outstanding']=str(max(ZERO,cash(conf.get('debt'))-cash(row['recovered'])))
        categories[cat] = row
    pending = sum((cash(x['amount']) for x in closing), ZERO)
    outstanding = sum((cash(row['outstanding']) for row in categories.values()), ZERO)
    return {'version': 458, 'priority': order, 'categories': categories, 'closing_lots': closing,
            'total_recovered': str(cash(earnings)-available), 'payout': str(available),
            'total_overdue': str(pending), 'total_outstanding': str(outstanding),
            'repayments': repayments}
