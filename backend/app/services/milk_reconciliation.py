"""One term-scoped source of truth for approved milk across V2 and V3.

V3 must be individually owner-approved, immutable-priced and SENT before it can
become payable. Never copy V3 into ScanRow: doing so can double count milk and
replay financial effects. This reader builds deterministic snapshot lines only.
"""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from sqlalchemy import and_, or_
from sqlalchemy.orm import selectinload
from .rate_charts import RateChartService, RateChartError
from ..models import (Customer, ScanBatch, ScanRow, V3MilkCollection,
                      V3MilkQualityTest, V3MilkValuation, MilkRateChart)

CENT = Decimal('0.01')

def _decimal(value):
    value = Decimal(str(value))
    if not value.is_finite():
        raise InvalidOperation('Not a finite number')
    return value

def _key(farmer_id, day, shift, milk_type):
    return (int(farmer_id), day, str(shift or '').strip().lower(),
            str(milk_type or '').strip().lower())

class MilkReconciliation:
    def __init__(self, db, dairy_id, start, end):
        self.lines_by_farmer = defaultdict(list)
        self.issues = []
        self.included_count = 0
        self.v3_count = 0
        # The legacy approved milk key map is intentionally scoped to the same
        # dairy/date and independently preloaded once, not once per farmer.
        legacy = (db.query(ScanRow.customer_id, ScanRow.collection_date,
                           ScanRow.session, ScanRow.milk_type)
                  .join(ScanBatch, and_(ScanBatch.id == ScanRow.batch_id,
                                        ScanBatch.dairy_id == dairy_id))
                  .filter(ScanRow.dairy_id == dairy_id, ScanRow.approved.is_(True),
                          ScanBatch.kind.in_(['milk', 'MILK_REGISTER']),
                          ScanRow.collection_date.between(start, end)).all())
        existing = {_key(*row) for row in legacy}
        # An approved legacy row with no shift/type cannot safely be matched
        # to an exact V3 slot. Treat it as a possible duplicate for that farmer
        # and day; require owner reconciliation before payout.
        ambiguous = {(int(fid), day) for fid,day,session,milk_type in legacy
                     if session is None or milk_type is None}
        records = (db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation)
                   .outerjoin(Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                                             Customer.dairy_id == dairy_id))
                   .outerjoin(V3MilkQualityTest,
                              and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                   V3MilkQualityTest.dairy_id == dairy_id))
                   .outerjoin(V3MilkValuation,
                              and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                   V3MilkValuation.dairy_id == dairy_id))
                   .filter(V3MilkCollection.dairy_id == dairy_id,
                           V3MilkCollection.collection_date.between(start, end),
                           V3MilkCollection.settled_bill_id.is_(None))
                   .order_by(V3MilkCollection.collection_date, V3MilkCollection.id).all())
        legacy_bonus=db.query(ScanRow).join(ScanBatch).filter(
            ScanRow.dairy_id==dairy_id, ScanBatch.dairy_id==dairy_id, ScanRow.approved.is_(True),
            ScanBatch.kind.in_(['milk','MILK_REGISTER']), ScanRow.collection_date.between(start,end),
            ScanRow.settled_bill_id.is_(None), or_(ScanRow.bakshis_rate_adjustment!=0, ScanRow.bakshis_withheld>0)).all()
        self.invalid_legacy_ids=set()
        chart_ids={v.rate_chart_id for _,_,_,v in records if v is not None}|{r.rate_chart_id for r in legacy_bonus}
        charts={c.id:c for c in db.query(MilkRateChart).options(selectinload(MilkRateChart.entries)).filter(
            MilkRateChart.dairy_id == dairy_id, MilkRateChart.purpose == 'PURCHASE',
            MilkRateChart.id.in_(chart_ids)).all()}
        allowed_charts = set(charts)
        for r in legacy_bonus:
            try:
                rate = RateChartService._rate_for_chart(charts[r.rate_chart_id],r.fat,r.snf)+_decimal(r.bakshis_rate_adjustment)
                good = rate == _decimal(r.rate_per_litre) and (rate*_decimal(r.quantity)).quantize(CENT,rounding=ROUND_HALF_UP)==_decimal(r.calculated_amount)
                if r.bakshis_withheld:
                    good = good and r.bakshis_mode=='DEFERRED' and _decimal(r.bakshis_withheld)==(_decimal(r.quantity)*_decimal(r.bakshis_rate)).quantize(CENT,rounding=ROUND_HALF_UP) and _decimal(r.bakshis_withheld)<=_decimal(r.calculated_amount)
            except (KeyError, RateChartError, InvalidOperation, TypeError, ValueError):
                good=False
            if not good:
                self.invalid_legacy_ids.add(r.id)
                self.issues.append({'collection_id':None,'scan_row_id':r.id,'farmer_id':r.customer_id,
                    'farmer_name':'','date':r.collection_date.isoformat(),'shift':r.session,'reason':'RATE_MISMATCH'})
        for row, farmer, test, valuation in records:
            self.v3_count += 1
            issue = None
            if farmer is None:
                issue = 'UNKNOWN_FARMER'
            elif (_key(row.farmer_id, row.collection_date, row.shift, row.milk_type) in existing
                  or (int(row.farmer_id), row.collection_date) in ambiguous):
                issue = 'DUPLICATE_V2_V3'
            elif row.state != 'PRICED' or test is None or valuation is None:
                issue = 'NEEDS_APPROVAL'
            elif row.delivery_state != 'SENT' or row.pending_review:
                issue = 'NEEDS_SENDING'
            elif valuation.quality_test_id != test.id or valuation.rate_chart_id not in allowed_charts:
                issue = 'INVALID_VALUATION'
            else:
                try:
                    qty = _decimal(row.quantity_litres)
                    rate = _decimal(valuation.rate_per_litre)
                    amount = _decimal(valuation.amount)
                    fat = _decimal(test.fat)
                    snf = _decimal(test.snf)
                    if (qty <= 0 or rate < 0 or amount < 0 or fat <= 0 or snf <= 0
                            or (qty * rate).quantize(CENT, rounding=ROUND_HALF_UP) != amount):
                        issue = 'INVALID_VALUATION'
                    # Modern non-zero bonus metadata must match the original
                    # chart, not merely amount = stored rate × quantity.
                    elif valuation.bakshis_rate_adjustment or (valuation.bakshis_withheld and valuation.bakshis_rate_adjustment is not None):
                        base=RateChartService._rate_for_chart(charts[valuation.rate_chart_id],fat,snf)
                        if rate != base + _decimal(valuation.bakshis_rate_adjustment):
                            issue = 'RATE_MISMATCH'
                    if not issue and valuation.bakshis_withheld and (valuation.bakshis_mode!='DEFERRED' or _decimal(valuation.bakshis_withheld)>(amount) or _decimal(valuation.bakshis_withheld)!=(qty*_decimal(valuation.bakshis_rate)).quantize(CENT,rounding=ROUND_HALF_UP)):
                        issue = 'INVALID_VALUATION'
                except (RateChartError, InvalidOperation, TypeError, ValueError):
                    issue = 'INVALID_VALUATION'
            if issue:
                self.issues.append({
                    'collection_id': row.id, 'farmer_id': row.farmer_id,
                    'farmer_name': farmer.name if farmer else '',
                    'date': row.collection_date.isoformat(), 'shift': row.shift,
                    'reason': issue,
                })
                continue
            self.lines_by_farmer[row.farmer_id].append({
                'date': row.collection_date.isoformat(), 'litres': str(qty),
                'fat': str(fat), 'snf': str(snf), 'milk_type': row.milk_type,
                'session': row.shift, 'rate': str(rate), 'amount': str(amount),
                'scan_row_id': None, 'v3_collection_id': row.id,
                'chart_id': valuation.rate_chart_id, 'source': 'V3',
                'bakshis_mode': valuation.bakshis_mode,
                'bakshis_rate_adjustment': str(valuation.bakshis_rate_adjustment) if valuation.bakshis_rate_adjustment is not None else None,
                'modern_deferred': bool(valuation.bakshis_withheld and valuation.bakshis_rate_adjustment is not None),
                'bakshis_rate': str(valuation.bakshis_rate) if valuation.bakshis_rate is not None else None,
                **({'bakshis_withheld':str(valuation.bakshis_withheld)} if valuation.bakshis_withheld else {}),
            })
            self.included_count += 1

    @property
    def blocked_count(self):
        return len(self.issues)

    def details(self):
        counts = {reason: 0 for reason in (
            'NEEDS_APPROVAL', 'NEEDS_SENDING', 'DUPLICATE_V2_V3',
            'INVALID_VALUATION', 'UNKNOWN_FARMER', 'RATE_MISMATCH')}
        for issue in self.issues:
            counts[issue['reason']] = counts.get(issue['reason'], 0) + 1
        return {'unreconciled_v3_count': self.blocked_count,
                'v3_included_count': self.included_count,
                'v3_total_count': self.v3_count,
                'v3_issue_counts': counts,
                'v3_issues': self.issues[:20]}
