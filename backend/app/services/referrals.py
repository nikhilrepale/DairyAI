"""Referral rewards are effective-dated and never change finalized bills."""
import hashlib
import hmac
from datetime import date
from decimal import Decimal


def code_for(dairy_id):
    from ..security import _jwt_secret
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


def discounted_fee(base, effective, start, end, cycle='TEN_DAY'):
    # Keep the existing ₹100/month reward across configurable calendars.
    from .settlements import term_for
    if not effective or start < effective or (start,end)!=term_for(start,cycle=cycle):
        return base
    if cycle=='MONTHLY':
        discount=Decimal('100')
    elif cycle=='HALF_MONTH':
        discount=Decimal('50')
    else:
        discount=Decimal('33.34' if start.day==21 else '33.33')
    return max(Decimal('0.00'), base-discount)
