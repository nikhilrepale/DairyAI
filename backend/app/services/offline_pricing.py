"""Bounded, tenant-scoped current-rate projection for advisory offline quotes.
The normal save/approve/settle endpoints remain the only accounting authority.
"""
import json
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from fastapi import HTTPException

from ..models import (Customer, DairyBakshisRule, FarmerBakshisRule,
                      FarmerAnamatRule, FarmerMasterProfile)
from .bakshis import quote
from .kapat import KapatBook, managed_anamat
from .platform_remittance import india_today
from .rate_charts import RateChartService, RateChartError
from .settlements import term_for

MAX_BYTES = 2 * 1024 * 1024
SCALE = Decimal(10000)


def ticks(value):
    if value is None:
        return None
    n = Decimal(value) * SCALE
    if n != n.to_integral_value() or abs(n) > 9007199254740991:
        raise ValueError('Unsupported offline rate precision')
    return int(n)


def frozen_basis(valuation):
    if valuation is None or not getattr(valuation, 'rate_chart_id', None):
        return None
    bonus = valuation.bakshis_rate or Decimal(0)
    adjustment = valuation.bakshis_rate_adjustment
    defer = valuation.bakshis_mode == 'DEFERRED' and (
        adjustment is None or (valuation.bakshis_withheld or Decimal(0)) > 0)
    try:
        return {'chart_id': valuation.rate_chart_id, 'adjustment': ticks(
            adjustment if adjustment is not None else bonus if valuation.bakshis_added_to_chart else 0),
            'withheld': ticks(bonus if defer else 0)}
    except ValueError:
        return None


def chart_payload(chart, adjustment=0, withheld=0):
    fats = sorted({ticks(e.fat_value) for e in chart.entries if e.fat_value is not None})
    snfs = sorted({ticks(e.snf_value) for e in chart.entries if e.snf_value is not None})
    cells = {(ticks(e.fat_value), ticks(e.snf_value)): ticks(e.rate)
             for e in chart.entries}
    def shown(value):
        return None if value is None or value+adjustment-withheld < 0 else value+adjustment-withheld
    return dict(id=chart.id, version=chart.version, milk_type=chart.milk_type,
                purpose=chart.purpose, chart_type=chart.chart_type, match_policy=chart.match_policy,
                effective_from=str(chart.effective_from), effective_to=str(chart.effective_to) if chart.effective_to else None,
                fixed_rate=shown(ticks(chart.fixed_rate)), fat_increment=ticks(chart.fat_increment),
                snf_increment=ticks(chart.snf_increment), fats=fats, snfs=snfs,
                rates=[shown(cells.get((f,s))) for f in fats for s in (snfs or [None])])


def rule_intervals(db, did, ids, start, end):
    ids = set(ids)
    def indexed(model):
        result = defaultdict(list)
        for row in db.query(model).filter_by(dairy_id=did).filter(model.farmer_id.in_(ids)).order_by(model.effective_from,model.id):
            if row.farmer_id in ids:
                result[row.farmer_id].append(row)
        return result
    policies = db.query(DairyBakshisRule).filter_by(dairy_id=did).order_by(DairyBakshisRule.effective_from,DairyBakshisRule.id).all()
    farmers, agreements = indexed(FarmerBakshisRule), indexed(FarmerAnamatRule)
    profiles = {r.farmer_id:r for r in db.query(FarmerMasterProfile).filter_by(dairy_id=did).filter(FarmerMasterProfile.farmer_id.in_(ids))}
    book = KapatBook(db,did)
    result = {str(fid):[] for fid in ids}
    day = start
    while day <= end:
        spec = book.at(day)
        policy = next((r for r in reversed(policies) if r.effective_from <= day),None)
        for fid in ids:
            rule = next((r for r in reversed(farmers[fid]) if r.effective_from <= day),None)
            anamat = managed_anamat(spec,day,agreements[fid],profiles.get(fid),carry=book.carries(fid,day),milk_type='cow') if spec and spec.bonus_mode=='AUTO_ANAMAT' and 'bonus' not in spec.legacy_passthrough else Decimal(0)
            entry = SimpleNamespace(dairy_id=did,farmer_id=fid,collection_date=day,milk_type='cow')
            try:
                _, _, meta = quote(db,entry,Decimal('100000000'),Decimal(1),
                                  rules=(policy,rule),managed_rules=(spec,anamat))
                pair = [ticks(meta['bakshis_rate_adjustment']), ticks(meta['bakshis_rate'] if meta['bakshis_mode']=='DEFERRED' else 0)]
            except (ValueError, ArithmeticError):
                pair = [None,None]
            intervals = result[str(fid)]
            if not intervals or intervals[-1][1:] != pair:
                intervals.append([str(day),*pair])
        day += timedelta(days=1)
    return result


def make_bundle(db, did, uid, farmer_ids, *, farmer=False, today=None):
    today = today or india_today()
    start, end = term_for(today,db,did)
    ids = list(farmer_ids)
    if len(ids)>20000:
        raise HTTPException(413,'Current pricing data exceeds offline cache capacity; use online validation')
    rules = rule_intervals(db,did,ids,start,end)
    service = RateChartService(db,did,uid)
    charts = []
    for purpose in (['PURCHASE'] if farmer else ['PURCHASE','SALE']):
        for kind in ('cow','buffalo'):
            try:
                chart = service.get_active_chart(kind,today,purpose)
            except RateChartError:
                continue
            adjustment = withheld = 0
            if farmer and kind == 'cow':
                _, adjustment, withheld = next(r for r in reversed(rules[str(ids[0])]) if r[0]<=str(today))
                if adjustment is None or withheld is None:
                    continue
            try:
                charts.append(chart_payload(chart,adjustment,withheld))
            except ValueError:
                continue
    result = {'schema':1,'as_of':str(today),'valid_from':str(start),'valid_until':str(end),'charts':charts}
    if not farmer:
        result['rules'] = rules
    else:
        from .rate_notices import current_benchmark
        profile = db.query(FarmerMasterProfile).filter_by(dairy_id=did,farmer_id=ids[0]).first()
        result['benchmark'] = current_benchmark(db,did,ids[0],profile.milk_category if profile else 'COW1',today)
    if len(json.dumps(result,separators=(',',':')).encode()) > MAX_BYTES:
        raise HTTPException(413,'Current pricing data exceeds offline cache capacity; use online validation')
    return result
