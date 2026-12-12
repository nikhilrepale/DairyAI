"""Referral rewards are effective-dated and never change finalized bills."""
import hashlib
import hmac
from datetime import date
from decimal import Decimal
from ..security import _jwt_secret


def code_for(dairy_id):
    value = str(dairy_id)
    signature = hmac.new(_jwt_secret().encode(), ('referral:'+value).encode(), hashlib.sha256).hexdigest()[:24]
    return value+'-'+signature


def decode_code(code):
    try:
        dairy_id = int(code.split('-')[0])
        if 0 < dairy_id < 2147483648 and hmac.compare_digest(code_for(dairy_id), code):
            return dairy_id
    except (ValueError, TypeError):
        pass
    return None


def next_month(day):
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def discounted_fee(base, effective, start, end):
    # Three canonical settlement terms per month; no reward for arbitrary ranges.
    from calendar import monthrange
    if not effective or start < effective or start.month != end.month or start.year != end.year:
        return base
    terms = {1:10, 11:20, 21:monthrange(start.year,start.month)[1]}
    if terms.get(start.day) != end.day:
        return base
    discount = Decimal('33.34' if start.day == 21 else '33.33')
    return max(Decimal('0.00'), base-discount)
