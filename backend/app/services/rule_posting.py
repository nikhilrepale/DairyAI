"""Translate a frozen rule outcome into immutable account/settlement entries."""
from .business_rules import cash, ZERO
from ..models import DairyRuleAccountEvent, DairyRuleRelease

def post_rule_results(db, did, bill, item, end, queue):
    fid = bill.customer_id
    def entry(key,kind,amount):
        amount=cash(amount)
        if amount>ZERO:
            db.add(DairyRuleAccountEvent(dairy_id=did,farmer_id=fid,rule_key=key,bill_id=bill.id,
                event_date=end,kind=kind,amount=amount,reference=f'{bill.id}:{key}:{kind}'))
    def ledger(key,kind,amount,label):
        amount=cash(amount)
        if amount:
            queue(fid,kind,amount,label[:255],f'bill-{bill.id}-{key}-{kind}'[:80],end)
    delta=cash(item.get('custom_rate_delta'))
    if delta: ledger('rate','rule_rate_adjustment',delta,'Configured milk rate adjustment')
    for cat,info in item.get('recovery',{}).get('categories',{}).items():
        if not cat.startswith('rule:'): continue
        m=info['rule_meta']; key=m['rule_key']; amount=cash(info['recovered'])
        if not amount: continue
        kind=m['kind']
        event={'RECOVERY':'DEBT_RECOVERED','RESERVE':'RESERVE_HELD'}.get(kind,'COLLECTED')
        entry(key,event,amount)
        ledger(key,'rule_deduction',-amount,m['label'])
    for row in item.get('custom_rule_deferred',[]):
        key=row['rule_key']; amount=cash(row['amount'])
        entry(key,'RESERVE_HELD',amount)
        # GROSS mode already removed the premium from regular milk amounts.
        # BASE mode earns and immediately reserves the separate premium.
        base_credit=cash(row.get('base_credit'))
        if base_credit:
            ledger(key,'rule_deferred_credit',base_credit,row['name'])
            ledger(key,'rule_deferred_held',-base_credit,row['name'])
    for row in item.get('custom_rule_credits',[]):
        key=row['rule_key']; amount=cash(row['amount'])
        ledger(key,'rule_release' if row['kind']=='RELEASE' else 'rule_credit',amount,row['label'])
        if row['kind']=='RELEASE':
            draft=db.query(DairyRuleRelease).filter_by(id=row['release_id'],dairy_id=did,farmer_id=fid,posted_bill_id=None).first()
            if not draft or cash(draft.amount)!=amount:
                raise ValueError('Reserve distribution changed before finalization')
            draft.posted_bill_id=bill.id
            entry(key,'RESERVE_RELEASED',amount)
