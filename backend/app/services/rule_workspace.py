"""Read-only owner workspace projection; no accounting mutations."""
from collections import defaultdict
from ..models import (DairyRuleAccess, DairyRuleVersion, DairyRuleAssignment,
    DairyRuleOverride, FarmerLitreGhasara, Advance, FarmerTermKapat)
from .business_rules import RuleSpec, resolve_rule, latest, number

BASIC = {
    'anamat':'अनामत', 'difference':'फरक', 'interest':'अॅडव्हान्स व्याज',
    'bonus':'बक्षीस', 'quantity':'लिटर घट', 'advance':'अॅडव्हान्स हप्ता',
    'digital':'डिजिटल सेवा शुल्क',
}
DEFAULT_BASIC = ['anamat','difference','interest','bonus','quantity','advance','digital']
DEFAULT_MOBILE = ['anamat','difference','interest']

def preferences(db,did):
    row=db.get(DairyRuleAccess,did)
    data=row.ui_settings if row and row.ui_settings is not None else {}
    return {'basic':data.get('basic',DEFAULT_BASIC), 'mobile':data.get('mobile',DEFAULT_MOBILE)}

def policy_rows(db,did,day):
    active={}
    for row in db.query(DairyRuleVersion).filter_by(dairy_id=did,status='ACTIVE').filter(
            DairyRuleVersion.effective_from<=day).order_by(DairyRuleVersion.effective_from,DairyRuleVersion.revision):
        active[row.rule_key]=row
    return [(row,RuleSpec.model_validate(row.definition)) for row in active.values() if row.definition['enabled']]

def summary(spec,payout):
    a=number(spec.amount)
    if spec.kind=='RATE':
        return {'IMMEDIATE':'नियमित बिल','DEFERRED':'नंतर वाटप','NONE':'लागू नाही'}[payout]+(' · ₹'+a+'/लि.' if payout!='NONE' else '')
    if spec.operator=='RATIO': return a+' / '+number(spec.base_litres)+' लि.'
    if spec.operator=='PER_LITRE': return '₹'+a+'/लि.'
    if spec.operator=='PERCENT': return a+'%'
    return '₹'+a

def directory(db,did,day,items):
    """Only visible-page assignments, in bounded queries; preserve legacy fields."""
    from sqlalchemy import func
    from .kapat import at, managed_anamat, interest_display
    from ..models import FarmerAnamatRule, FarmerMasterProfile, DairyKapatFarmerCarry
    spec=at(db,did,day)
    prefs=preferences(db,did)
    interest=interest_display(db,did,day)
    policies=policy_rows(db,did,day)
    enabled=set(spec.enabled if spec else BASIC)
    columns=[{'key':k,'label':('व्याज' if k=='interest' else BASIC[k]),'mobile_only':k not in enabled} for k in DEFAULT_MOBILE]
    columns.extend({'key':k,'label':BASIC[k]} for k in DEFAULT_BASIC if k in enabled and k not in DEFAULT_MOBILE)
    columns.extend({'key':r.rule_key,'label':sp.name} for r,sp in policies)
    keys={c['key'] for c in columns}
    mobile=DEFAULT_MOBILE
    for c in columns: c['mobile']=c['key'] in mobile
    ids=[i['id'] for i in items]
    if not ids:return columns
    assignments=defaultdict(list); overrides=defaultdict(list); ghat=defaultdict(list)
    if policies:
        for r in db.query(DairyRuleAssignment).filter(DairyRuleAssignment.dairy_id==did,DairyRuleAssignment.farmer_id.in_(ids),DairyRuleAssignment.effective_from<=day).order_by(DairyRuleAssignment.effective_from):
            assignments[r.farmer_id].append(r)
        for r in db.query(DairyRuleOverride).filter(DairyRuleOverride.dairy_id==did,DairyRuleOverride.farmer_id.in_(ids),DairyRuleOverride.effective_from<=day).order_by(DairyRuleOverride.effective_from):
            overrides[(r.farmer_id,r.rule_key)].append(r)
    if 'quantity' in keys:
        for r in db.query(FarmerLitreGhasara).filter(FarmerLitreGhasara.dairy_id==did,FarmerLitreGhasara.customer_id.in_(ids),FarmerLitreGhasara.effective_from<=day).order_by(FarmerLitreGhasara.effective_from):
            ghat[r.customer_id].append(r)
    terms={r.farmer_id:r for r in db.query(FarmerTermKapat).filter(FarmerTermKapat.dairy_id==did,FarmerTermKapat.farmer_id.in_(ids),FarmerTermKapat.effective_from<=day).order_by(FarmerTermKapat.effective_from)}
    advances=dict(db.query(Advance.customer_id,func.sum(Advance.installment)).filter(Advance.dairy_id==did,Advance.customer_id.in_(ids),Advance.outstanding>0).group_by(Advance.customer_id)) if 'advance' in keys else {}
    agreements=defaultdict(list);profiles={}
    carries=defaultdict(list)
    if spec:
        for r in db.query(DairyKapatFarmerCarry).filter(DairyKapatFarmerCarry.dairy_id==did,DairyKapatFarmerCarry.farmer_id.in_(ids),DairyKapatFarmerCarry.effective_from<=day).order_by(DairyKapatFarmerCarry.effective_from):
            carries[r.farmer_id].append(r)
        for r in db.query(FarmerAnamatRule).filter(FarmerAnamatRule.dairy_id==did,FarmerAnamatRule.farmer_id.in_(ids)).order_by(FarmerAnamatRule.effective_from):
            agreements[r.farmer_id].append(r)
        profiles={r.farmer_id:r for r in db.query(FarmerMasterProfile).filter(FarmerMasterProfile.dairy_id==did,FarmerMasterProfile.farmer_id.in_(ids))}
    for item in items:
        fid=item['id']; assignment=latest(assignments[fid],day); gid=assignment.group_id if assignment else None
        q=latest(ghat[fid],day)
        values={'anamat':'₹'+number(item['bachat_per_litre'])+'/लि.',
                'difference':'₹'+number(item['difference_per_litre'])+'/लि.',
                'interest':number(item['term_interest_rate'])+'%/बिल' if item['term_interest_rate'] is not None else number(interest['rate'])+'%/'+('वर्ष' if interest['basis']=='ANNUAL' else 'बिल'),
                'bonus':{'IMMEDIATE':'नियमित बिल','DEFERRED':'दिवाळी','NONE':'लागू नाही'}[item['bakshis_mode']],
                'quantity':number(q.deduction_litres)+' / '+number(q.base_litres)+' लि.' if q and q.deduction_litres else '—',
                'advance':'₹'+number(advances.get(fid,0)), 'digital':'डेअरी नियम'}
        if spec:
            a=managed_anamat(spec,day,agreements[fid],profiles.get(fid),carry=latest(carries[fid],day))
            values['anamat']='₹'+number(a)+'/लि.'
            if item['term_interest_rate'] is None:
                values['interest']=number(spec.interest_rate)+'%'+('/वर्ष' if spec.interest_basis=='ANNUAL' else '/बिल')
            values['bonus']={'IMMEDIATE':'नियमित बिल','DEFERRED':'दिवाळी','NONE':'लागू नाही'}[spec.bonus_choice(a,item['bakshis_mode'])]
            for key in BASIC:
                if not spec.has(key):values[key]='—'
        override=terms.get(fid)
        if override:
            if not spec or spec.has('interest'):
                if override.annual_interest_rate is not None:
                    values['interest']=number(override.annual_interest_rate)+'%/वर्ष'
                elif override.use_dairy_interest:
                    values['interest']=number(interest['rate'])+'%/'+('वर्ष' if interest['basis']=='ANNUAL' else 'बिल')
            if (not spec or spec.has('advance')) and override.installment_total is not None:
                values['advance']='₹'+number(override.installment_total)
        for r,sp in policies:
            scope=(not sp.farmer_ids or fid in sp.farmer_ids) and (not sp.center_ids or item['center_id'] in sp.center_ids) and (not sp.group_ids or gid in sp.group_ids)
            o=latest(overrides[(fid,r.rule_key)],day)
            try: resolved=resolve_rule(sp,gid,o.settings if o else None) if scope else None
            except ValueError: values[r.rule_key]='तपासा';continue
            if not resolved:values[r.rule_key]='लागू नाही';continue
            variant=(o.settings.get('variant_key') if o and o.settings.get('mode')=='OVERRIDE' else None) or sp.default_variant
            prefix=sp.variants[variant].name+' · ' if variant in sp.variants else ''
            values[r.rule_key]=prefix+summary(*resolved)+(' · अटी' if sp.conditions or sp.milk_type!='all' or sp.shift!='all' else '')
        item['rule_values']={k:values[k] for k in keys if k in values}
    return columns
