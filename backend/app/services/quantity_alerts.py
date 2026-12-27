"""Advisory milk-volume alerts shared by collector and owner screens.

Compare only the same shift and milk type over the preceding three calendar
*days*. A warning never rejects or modifies a milk collection.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy.orm import Session

from ..models import V3MilkCollection

THRESHOLD_LITRES = Decimal('10.000')


def three_day_baselines(db: Session, dairy_id: int, on, farmer_ids, *, shift=None, with_counts=False):
    ids = sorted({int(fid) for fid in farmer_ids})
    if not ids:
        return {}
    query = db.query(
        V3MilkCollection.farmer_id, V3MilkCollection.milk_type,
        V3MilkCollection.shift, V3MilkCollection.quantity_litres,
    ).filter(
        V3MilkCollection.dairy_id == dairy_id,
        V3MilkCollection.farmer_id.in_(ids),
        V3MilkCollection.delivery_state == 'SENT',
        V3MilkCollection.collection_date >= on - timedelta(days=3),
        V3MilkCollection.collection_date < on,
    )
    if shift is not None:
        query = query.filter(V3MilkCollection.shift == shift)
    values = defaultdict(list)
    for fid, milk_type, row_shift, litres in query.all():
        values[(fid, milk_type, row_shift)].append(Decimal(str(litres)))
    # Any recent reading is sufficient for a non-blocking advisory.
    averages = {key: (sum(v) / len(v)).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
                for key, v in values.items() if v}
    return {key: (avg, len(values[key])) for key, avg in averages.items()} if with_counts else averages


def warning_for(baseline, quantity, sample_count=None):
    if baseline is None:
        return {'warning': Decimal(str(quantity)) > 200, 'reason': 'large_volume' if Decimal(str(quantity)) > 200 else 'insufficient_history', 'sample_count': 0,
                'blocking': False}
    difference = abs(Decimal(str(quantity)) - baseline).quantize(Decimal('0.001'))
    return {'warning': difference >= THRESHOLD_LITRES or Decimal(str(quantity)) > 200,
            'baseline_litres': str(baseline), 'difference_litres': str(difference),
            'sample_count': sample_count, 'blocking': False}
