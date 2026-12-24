"""Tenant policy evaluation. Pure calculation + a bounded-query SQL adapter.

Rules operate on approved, frozen milk facts at settlement, never on collection
records, notifications, or physical inventory. Money/quantity use Decimal.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from calendar import monthrange
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func

from ..models import (DairyRuleVersion, DairyRuleAssignment, DairyRuleOverride,
                      DairyRuleAccountEvent, DairyRuleRelease, DairyRulePresentation)

ZERO = Decimal('0')
def dec(v):
    return Decimal(str(v if v is not None and v != '' else 0))
def cash(v):
    return dec(v).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
def qty(v):
    return dec(v).quantize(Decimal('.001'), rounding=ROUND_HALF_UP)
def number(v):
    return format(dec(v).normalize(), 'f')

class Condition(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field: Literal['FAT','SNF','LITRES','MONTH']
    op: Literal['GTE','LTE','EQ','BETWEEN'] = 'GTE'
    value: Decimal = Field(ge=0, le=1000000, max_digits=12, decimal_places=4)
    maximum: Decimal | None = Field(default=None, ge=0, le=1000000, max_digits=12, decimal_places=4)

    @model_validator(mode='after')
    def valid(self):
        if self.op == 'BETWEEN' and (self.maximum is None or self.maximum < self.value):
            raise ValueError('Enter an ordered range')
        return self

class Override(BaseModel):
    rule_key:str
    effective_from:date
    mode:Literal['INHERIT','OVERRIDE','EXEMPT']
    amount:Decimal|None=Field(default=None,ge=0,le=1000000)
    payout:Literal['IMMEDIATE','DEFERRED','NONE']|None=None
    base_litres:Decimal|None=Field(default=None,gt=0,le=1000000,max_digits=12,decimal_places=3)
    variant_key:str|None=Field(default=None,max_length=48)

class RuleVariant(BaseModel):
    """A named category local to one policy, never a physical milk species."""
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=100)
    amount: Decimal | None = Field(default=None, ge=0, le=1000000, max_digits=12, decimal_places=4)
    base_litres: Decimal | None = Field(default=None, gt=0, le=1000000, max_digits=12, decimal_places=3)
    payout: Literal['IMMEDIATE','DEFERRED','NONE'] | None = None

class RuleSpec(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=100)
    label: str | None = Field(default=None, max_length=100)
    kind: Literal['QUANTITY','RATE','CREDIT','DEDUCTION','RESERVE','RECOVERY','ANAMAT']
    operator: Literal['RATIO','PER_LITRE','FIXED','PERCENT']
    amount: Decimal = Field(ge=0, le=1000000, max_digits=12, decimal_places=4)
    base_litres: Decimal = Field(default=Decimal("100"), gt=0, le=1000000, max_digits=12, decimal_places=3)
    blocks: bool = False
    # BILL = one actual settlement, including a separately finalized early segment.
    frequency: Literal['ENTRY','BILL','MONTH'] = 'BILL'
    basis: Literal['ACTUAL','BILLABLE'] = 'ACTUAL'
    milk_type: Literal['all','cow','buffalo'] = 'all'
    shift: Literal['all','morning','evening'] = 'all'
    farmer_ids: list[int] = Field(default_factory=list, max_length=5000)
    center_ids: list[int] = Field(default_factory=list, max_length=500)
    group_ids: list[int] = Field(default_factory=list, max_length=500)
    assignment_required: bool = False
    variants: dict[str, RuleVariant] = Field(default_factory=dict, max_length=20)
    default_variant: str | None = None
    conditions: list[Condition] = Field(default_factory=list, max_length=12)
    condition_match: Literal['ALL','ANY'] = 'ALL'
    cap: Decimal | None = Field(default=None, ge=0, le=100000000, max_digits=12, decimal_places=3)
    lifetime_cap: Decimal | None = Field(default=None, ge=0, le=100000000, max_digits=12, decimal_places=2)
    payout: Literal['IMMEDIATE','DEFERRED','NONE'] = 'IMMEDIATE'
    group_modes: dict[int, Literal['IMMEDIATE','DEFERRED','NONE']] = Field(default_factory=dict)
    chart_basis: Literal['BASE','GROSS'] = 'BASE'
    shortfall: Literal['CARRY','WAIVE'] = 'CARRY'
    display: Literal['AMOUNT','DETAIL'] = 'DETAIL'
    recovery_order: int = Field(default=100, ge=0, le=10000)
    display_order: int = Field(default=100, ge=0, le=10000)
    show_zero: bool = False
    allow_override: bool = True
    enabled: bool = True
    distribution_note: str = Field(default='', max_length=100)

    @model_validator(mode='after')
    def valid(self):
        self.name = self.name.strip()
        if not self.name: raise ValueError('Rule name required')
        self.label = (self.label or self.name).strip()
        if not self.label: raise ValueError('Bill label required')
        if self.kind == 'QUANTITY':
            if self.operator != 'RATIO' or self.amount > self.base_litres:
                raise ValueError('Quantity rule needs a ratio from zero to the base litres')
        elif self.operator == 'RATIO':
            raise ValueError('Ratio is a quantity operation')
        if self.kind in ('RATE','ANAMAT') and self.operator != 'PER_LITRE':
            raise ValueError('Rate and Anamat use amount per litre')
        if self.operator == 'PERCENT' and self.amount > 100:
            raise ValueError('Percentage must be at most 100')
        if self.kind in ('RATE','ANAMAT') and (self.amount > 100 or self.cap is not None or self.lifetime_cap is not None):
            raise ValueError('Per-litre rate must be at most 100; use a credit/deduction for capped amounts')
        if self.frequency == 'MONTH' and (self.operator != 'FIXED' or self.conditions):
            raise ValueError('Monthly rules currently support fixed fees at month-end only')
        if self.lifetime_cap is not None and self.kind != 'DEDUCTION':
            raise ValueError('Lifetime cap is for permanent deductions')
        if self.kind != 'RATE' and (self.group_modes or self.chart_basis != 'BASE' or self.payout != 'IMMEDIATE'):
            raise ValueError('Rate payment options are only for rate rules')
        if self.kind == 'QUANTITY' and self.lifetime_cap is not None:
            raise ValueError('Quantity rules cannot have a monetary lifetime cap')
        if self.kind == 'ANAMAT' and self.frequency == 'MONTH':
            raise ValueError('Anamat is calculated per milk line')
        if self.assignment_required and not self.allow_override:
            raise ValueError('Selected farmers require farmer assignments')
        if self.default_variant is not None and self.default_variant not in self.variants:
            raise ValueError('Unknown default farmer type')
        if self.assignment_required and self.default_variant is not None:
            raise ValueError('Selected farmers cannot have an automatic farmer type')
        if self.variants and not self.assignment_required and self.default_variant is None:
            raise ValueError('Choose the default farmer type')
        names=set()
        for key, variant in self.variants.items():
            variant.name=variant.name.strip()
            if not key or len(key)>48 or not variant.name or variant.name.casefold() in names:
                raise ValueError('Farmer types need distinct names and stable keys')
            names.add(variant.name.casefold())
            if variant.base_litres is not None and self.kind!='QUANTITY':
                raise ValueError('Base litres are only for litre deduction')
            if variant.payout is not None and self.kind!='RATE':
                raise ValueError('Payout is only for rate rules')
            # Validate the effective operator/amount, without recursing into variants.
            self.with_values(variant.model_dump(exclude={'name'},exclude_none=True))
        return self

    def with_values(self, values):
        return RuleSpec.model_validate(self.model_dump() | {
            'variants':{}, 'default_variant':None, 'assignment_required':False
        } | values)


def resolve_rule(spec, group, override):
    """Resolve a single farmer's policy identically for settlement and previews.

    Legacy scope remains independent; a type never expands centre, group or
    explicit farmer filters. No assignment means no charge for opt-in rules.
    """
    o=override if spec.allow_override else None
    if o and o.get('mode')=='EXEMPT':
        if spec.assignment_required: return None
        return (spec.with_values({'amount':0}),spec.payout) if spec.kind=='ANAMAT' else None
    opted=bool(o and o.get('mode')=='OVERRIDE')
    if spec.assignment_required and not opted:
        return None
    variant_key=o.get('variant_key') if opted else None
    variant_key=variant_key or spec.default_variant
    if spec.variants and not variant_key:
        raise ValueError('Select a farmer type for this rule')
    payout=spec.group_modes.get(group,spec.payout)
    values={}
    if variant_key:
        variant=spec.variants.get(variant_key)
        if variant is None:
            raise ValueError('Assigned farmer type is no longer available')
        values.update(variant.model_dump(exclude={'name'},exclude_none=True))
    if opted:
        values.update({k:o[k] for k in ('amount','base_litres','payout') if o.get(k) is not None})
    if values:
        spec=spec.with_values(values)
        payout=values.get('payout',payout)
    return spec,payout

@dataclass(frozen=True)
class Version:
    key: str
    revision: int
    effective: date
    spec: RuleSpec

@dataclass
class Evaluation:
    lines: list
    deductions: dict = field(default_factory=dict)
    credits: dict = field(default_factory=dict)
    deferred: dict = field(default_factory=dict)
    anamat: dict = field(default_factory=dict)
    rate_delta: Decimal = ZERO
    applications: list = field(default_factory=list)

    @property
    def billable_litres(self):
        return sum((dec(r.get('billable_litres',r['litres'])) for r in self.lines), ZERO)

def latest(rows, day):
    return next((r for r in reversed(rows) if r.effective_from <= day), None)

def conditions_match(spec, lines):
    if not spec.conditions: return True
    litres = sum((dec(r['litres']) for r in lines), ZERO)
    def matches(c):
        if c.field in ('FAT','SNF'):
            vals = [r for r in lines if r.get(c.field.lower()) is not None]
            if len(vals)!=len(lines) or not litres: return False
            value=sum((dec(r[c.field.lower()])*dec(r['litres']) for r in vals),ZERO)/litres
        elif c.field=='LITRES': value=litres
        else:
            # Month condition is a filter on all included milk dates.
            months={Decimal(date.fromisoformat(r['date']).month) for r in lines}
            return all(compare(c,v) for v in months)
        return compare(c,value)
    return (all if spec.condition_match=='ALL' else any)(matches(c) for c in spec.conditions)

def compare(c, value):
    if c.op=='GTE': return value>=c.value
    if c.op=='LTE': return value<=c.value
    if c.op=='EQ': return value==c.value
    return c.value<=value<=c.maximum

def amount_for(spec, rows):
    litres = sum((dec(r['litres'] if spec.basis=='ACTUAL' else r['billable_litres']) for r in rows),ZERO)
    if spec.operator=='FIXED': return spec.amount
    if spec.operator=='PER_LITRE': return litres*spec.amount
    if spec.operator=='PERCENT':
        base=sum((dec(r['amount'])-dec(r.get('bakshis_withheld')) for r in rows),ZERO)
        if spec.basis=='BILLABLE':
            base=sum(((dec(r['amount'])-dec(r.get('bakshis_withheld')))*dec(r['billable_litres'])/dec(r['litres']) for r in rows),ZERO)
        return base*spec.amount/100
    blocks=litres/spec.base_litres
    return (int(blocks) if spec.blocks else blocks)*spec.amount

def meta(version, spec, *, formula=None, **kw):
    label=spec.label
    if spec.display=='DETAIL' and formula: label += ' ('+formula+')'
    return {'rule_key':version.key,'revision':version.revision,'kind':spec.kind,
            'label':label,'name':spec.name,'order':spec.display_order,'show_zero':spec.show_zero,
            'shortfall':spec.shortfall,'recovery_order':spec.recovery_order,**kw}

def evaluate(lines, versions, *, farmer_id=None, center_id=None, group_at=lambda d:None,
             override_at=lambda k,d:None, balances=None, prior_lots=(), end=None):
    """Deterministic scalar operators; independently extensible result handlers.

    Version/scope chosen for each milk date. Fixed/aggregate rules apply once per
    eligible configuration segment. Quantity reductions are apportioned by raw
    quantity, using residual allocation so their sum is exact to 0.001 L.
    """
    lines=[dict(r, billable_litres=str(dec(r['litres']))) for r in lines]
    ev=Evaluation(lines)
    balances=balances or {}
    if not lines: return ev
    end=end or date.fromisoformat(max(r['date'] for r in lines))
    # Quantity adjustment values use farmer-visible original milk value, not
    # legacy Diwali reserve. Positive RATE adds its rate to this basis if billable.
    quantity_values=[cash(r['amount'])-cash(r.get('bakshis_withheld')) for r in lines]
    grouped=defaultdict(list)
    for v in sorted(versions,key=lambda x:(x.effective,x.revision,x.key)):
        grouped[v.key].append(v)
    jobs=[]
    for key,history in grouped.items():
        selected={}
        for idx,r in enumerate(lines):
            day=date.fromisoformat(r['date'])
            v=next((v for v in reversed(history) if v.effective<=day),None)
            if not v or not v.spec.enabled: continue
            sp=v.spec; group=group_at(day)
            if ((sp.farmer_ids and farmer_id not in sp.farmer_ids) or
                (sp.center_ids and center_id not in sp.center_ids) or
                (sp.group_ids and group not in sp.group_ids) or
                sp.milk_type not in ('all',r['milk_type']) or
                sp.shift not in ('all',r.get('session'))):
                continue
            resolved=resolve_rule(sp,group,override_at(key,day))
            if resolved is None: continue
            sp,payout=resolved
            if sp.kind=='RATE' and payout=='NONE' and sp.chart_basis=='BASE': continue
            if sp.frequency=='MONTH' and end.day != monthrange(end.year,end.month)[1]: continue
            bucket=(v.revision,str(sp.amount),str(sp.base_litres),payout)
            if bucket not in selected: selected[bucket]=(v,sp,payout,[])
            selected[bucket][3].append(idx)
        # Fixed bill/month fees are charged once, using the last applicable
        # configuration in this settlement, not once per configuration change.
        buckets=list(selected.values())
        fixed=[b for b in buckets if b[1].operator=='FIXED' and b[1].frequency!='ENTRY']
        if len(fixed)>1:
            final=max(fixed,key=lambda b:max(b[3]))
            buckets=[b for b in buckets if b not in fixed or b is final]
        for v,sp,payout,indices in buckets:
            # Entry-level conditions vs bill-level weighted/aggregate conditions.
            if sp.frequency=='ENTRY':
                subsets=[[i] for i in indices if conditions_match(sp,[lines[i]])]
            else:
                subsets=[indices] if conditions_match(sp,[lines[i] for i in indices]) else []
            if subsets: jobs.append((v,sp,payout,subsets))
    stage={'QUANTITY':0,'RATE':1,'ANAMAT':2,'CREDIT':3,'DEDUCTION':3,'RESERVE':3,'RECOVERY':3}
    jobs.sort(key=lambda j:(stage[j[1].kind],j[1].recovery_order,j[0].key,j[0].revision))
    reductions=defaultdict(lambda:defaultdict(lambda:ZERO))
    for v,sp,payout,subsets in jobs:
        key='rule:'+v.key
        if sp.kind=='QUANTITY':
            previous_quantity=dec(ev.deductions.get(key,{}).get('quantity'))
            used=ZERO
            for indices in subsets:
                rows=[lines[i] for i in indices]
                available=sum((dec(r['billable_litres']) for r in rows),ZERO)
                amount=min(available,qty(amount_for(sp,rows)))
                if sp.cap is not None: amount=min(amount,max(ZERO,qty(sp.cap-used-previous_quantity)))
                if not amount or not available: continue
                remaining=amount
                for p,i in enumerate(indices):
                    available_i=dec(lines[i]['billable_litres'])
                    take=min(available_i,remaining,qty(amount*available_i/available)) if p<len(indices)-1 else min(available_i,remaining)
                    reductions[key][i]+=take
                    lines[i]['billable_litres']=str(available_i-take)
                    remaining-=take
                # A rounding residual can exceed the last row if that row is tiny.
                for i in indices:
                    if not remaining: break
                    take=min(remaining,dec(lines[i]['billable_litres']))
                    reductions[key][i]+=take
                    lines[i]['billable_litres']=str(dec(lines[i]['billable_litres'])-take)
                    remaining-=take
                used+=amount-remaining
            if used or sp.show_zero:
                used+=previous_quantity
                ev.deductions[key]=meta(v,sp,formula=number(used)+' लि.',quantity=str(used),amount='0',shortfall='WAIVE')
        elif sp.kind=='RATE':
            added=ZERO; held=ZERO
            for indices in subsets:
                for i in indices:
                    r=lines[i]; raw=dec(r['litres']); basis=raw if sp.basis=='ACTUAL' else dec(r['billable_litres'])
                    full=cash(raw*sp.amount)
                    earned=cash(basis*sp.amount)
                    if sp.chart_basis=='GROSS' and payout in ('DEFERRED','NONE'):
                        if full>cash(r['amount'])-cash(r.get('bakshis_withheld')) or sp.amount>dec(r['rate']):
                            raise ValueError('Gross chart premium exceeds milk rate')
                        r['rate']=str(dec(r['rate'])-sp.amount)
                        r['amount']=str(cash(r['amount'])-full)
                        quantity_values[i]-=full
                        added-=full
                        if payout=='DEFERRED': held+=earned
                    elif sp.chart_basis=='BASE' and payout=='IMMEDIATE':
                        r['rate']=str(dec(r['rate'])+sp.amount)
                        r['amount']=str(cash(r['amount'])+full)
                        if sp.basis=='BILLABLE': quantity_values[i]+=full
                        added+=full
                    elif sp.chart_basis=='BASE' and payout=='DEFERRED':
                        held+=earned
            ev.rate_delta+=added
            if held:
                old=ev.deferred.get(key,{}); ev.deferred[key]=meta(v,sp,amount=str(cash(old.get('amount'))+held),
                    base_credit=str(cash(old.get('base_credit'))+(held if sp.chart_basis=='BASE' else ZERO)))
            ev.applications.append(meta(v,sp,amount=str(added),reserve=str(held),payout=payout))
        elif sp.kind=='ANAMAT':
            for indices in subsets:
                for i in indices:
                    if i in ev.anamat: raise ValueError('More than one Anamat rule applies to the same milk entry')
                    ev.anamat[i]={'rate':str(sp.amount),'basis':sp.basis,'rule_key':v.key,'revision':v.revision,
                                  'label':sp.label,'display':sp.display,'order':sp.display_order,'show_zero':sp.show_zero}
        else:
            due=sum((cash(amount_for(sp,[lines[i] for i in inds])) for inds in subsets),ZERO)
            target=ev.credits if sp.kind=='CREDIT' else ev.deductions
            existing=cash(target.get(key,{}).get('amount'))
            if sp.cap is not None: due=min(due,max(ZERO,cash(sp.cap)-existing))
            already=dec(balances.get(v.key,{}).get('collected'))
            if sp.lifetime_cap is not None:
                outstanding=sum((dec(l['amount']) for l in prior_lots if l['category']==key),ZERO)
                due=min(due,max(ZERO,cash(sp.lifetime_cap)-already-outstanding-existing))
            debt=dec(balances.get(v.key,{}).get('debt'))
            if sp.kind=='RECOVERY': due=min(due,max(ZERO,debt-existing))
            formula=(number(sp.amount)+' ₹/लि.' if sp.operator=='PER_LITRE' else number(sp.amount)+'%' if sp.operator=='PERCENT' else None)
            data=meta(v,sp,formula=formula,amount=str(existing+cash(due)))
            if sp.kind=='RECOVERY': data.update(debt=str(debt),shortfall='WAIVE')
            if due or sp.show_zero: target[key]=data
    for key,by_line in reductions.items():
        # Allocate with each entry's actual frozen price, after rate stage.
        value=cash(sum((quantity_values[i]*n/dec(lines[i]['litres']) for i,n in by_line.items()),ZERO))
        ev.deductions[key]['amount']=str(value)
    if any(dec(r['billable_litres'])<0 for r in lines): raise ValueError('Negative payable milk quantity')
    return ev

class RuleBook:
    """Term-scoped adapter; load tenant data only once per service."""
    def __init__(self,db,did,start,end):
        self.db,self.did,self.start,self.end=db,did,start,end
        self.versions=[]
        self.labels={}
        for row in db.query(DairyRuleVersion).filter(DairyRuleVersion.dairy_id==did,
             DairyRuleVersion.status=='ACTIVE',DairyRuleVersion.effective_from<=end).order_by(DairyRuleVersion.effective_from,DairyRuleVersion.revision).all():
            spec=RuleSpec.model_validate(row.definition)
            self.versions.append(Version(row.rule_key,row.revision,row.effective_from,spec))
            self.labels[row.rule_key]=spec
        self.assignments=defaultdict(list); self.overrides=defaultdict(list)
        self.balances=defaultdict(lambda:defaultdict(lambda:defaultdict(lambda:ZERO)))
        self.releases=defaultdict(list)
        self.presentation={}
        if self.versions:
            for row in db.query(DairyRuleAssignment).filter(DairyRuleAssignment.dairy_id==did,
                    DairyRuleAssignment.effective_from<=end).order_by(DairyRuleAssignment.effective_from).all():
                self.assignments[row.farmer_id].append(row)
            for row in db.query(DairyRuleOverride).filter(DairyRuleOverride.dairy_id==did,
                    DairyRuleOverride.effective_from<=end).order_by(DairyRuleOverride.effective_from).all():
                self.overrides[(row.farmer_id,row.rule_key)].append(row)
            # Only posted accounting events, not drafts. Manual obligations can
            # be issued during this term; finalized postings are already frozen.
            for fid,key,kind,value in db.query(DairyRuleAccountEvent.farmer_id,
                  DairyRuleAccountEvent.rule_key,DairyRuleAccountEvent.kind,func.sum(DairyRuleAccountEvent.amount)).filter(
                  DairyRuleAccountEvent.dairy_id==did,DairyRuleAccountEvent.event_date<=end).group_by(
                  DairyRuleAccountEvent.farmer_id,DairyRuleAccountEvent.rule_key,DairyRuleAccountEvent.kind):
                b=self.balances[fid][key]; value=dec(value)
                if kind=='COLLECTED': b['collected']+=value
                elif kind=='DEBT_CREATED': b['debt']+=value
                elif kind=='DEBT_RECOVERED': b['debt']-=value
                elif kind=='RESERVE_HELD': b['reserve']+=value
                elif kind=='RESERVE_RELEASED': b['reserve']-=value
            for r in db.query(DairyRuleRelease).filter_by(dairy_id=did,term_start=start,term_end=end,posted_bill_id=None).all():
                self.releases[r.farmer_id].append(r)
        p=db.query(DairyRulePresentation).filter(DairyRulePresentation.dairy_id==did,
              DairyRulePresentation.effective_from<=end).order_by(DairyRulePresentation.effective_from.desc(),DairyRulePresentation.id.desc()).first()
        self.presentation=p.settings if p else {}

    def evaluate(self,customer,lines,prior_lots=()):
        fid=customer.id
        def group(day):
            row=latest(self.assignments[fid],day)
            return row.group_id if row else None
        def override(key,day):
            row=latest(self.overrides[(fid,key)],day)
            return row.settings if row else None
        ev=evaluate(lines,self.versions,farmer_id=fid,center_id=customer.center_id,
                    group_at=group,override_at=override,balances=self.balances[fid],
                    prior_lots=prior_lots,end=self.end)
        for r in self.releases[fid]:
            if dec(r.amount)>self.balances[fid][r.rule_key]['reserve']:
                raise ValueError('Reserve distribution exceeds posted balance')
            if r.amount:
                spec=self.labels.get(r.rule_key)
                ev.credits['release:'+r.rule_key]={'rule_key':r.rule_key,'label':(spec.label if spec else 'राखीव')+' वाटप',
                    'kind':'RELEASE','amount':str(cash(r.amount)),'release_id':r.id,'order':100}
        # List outstanding equipment debt even if rule is disabled/no milk;
        # do not auto-recover without an applicable rule.
        for key,balance in self.balances[fid].items():
            debt=balance['debt']
            cat='rule:'+key
            if debt>0 and cat not in ev.deductions:
                sp=self.labels.get(key)
                ev.deductions[cat]={'rule_key':key,'kind':'RECOVERY','label':sp.label if sp else 'बाकी वसुली',
                    'amount':'0','debt':str(debt),'shortfall':'WAIVE','order':100}
        return ev

def custom_presentation(settings,ev):
    # A configured Anamat remains the standard funded savings account. Its
    # label is taken from the evaluated policy unless overridden by bill settings.
    standard=dict((settings or {}).get('standard',{}))
    variants=[(v['label'],v['display'],v['order'],v['show_zero']) for v in ev.anamat.values()]
    if variants and len(set(variants))==1 and 'anamat' not in standard:
        label,display,order,show_zero=variants[0]
        standard['anamat']=dict(label=label,display=display,order=order,show_zero=show_zero)
    return {'standard':standard} if standard else {}
