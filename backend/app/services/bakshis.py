"""Effective-dated opt-in milk bonus. Valuations freeze the applicable rule."""
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_
from ..models import DairyBakshisRule, FarmerBakshisRule, LedgerEntry
from .settlements import cash, dec, ZERO


def today():
    return datetime.now(ZoneInfo('Asia/Kolkata')).date()


def dairy_rule(db, did, day):
    return db.query(DairyBakshisRule).filter(
        DairyBakshisRule.dairy_id == did, DairyBakshisRule.effective_from <= day
    ).order_by(DairyBakshisRule.effective_from.desc()).first()


def farmer_rule(db, did, fid, day):
    return db.query(FarmerBakshisRule).filter(
        FarmerBakshisRule.dairy_id == did, FarmerBakshisRule.farmer_id == fid,
        FarmerBakshisRule.effective_from <= day
    ).order_by(FarmerBakshisRule.effective_from.desc()).first()


def quote(db, row, chart_rate, litres, valuation=None, *, rules=None, managed=True, managed_rules=None):
    """New milk: gross premium for both opted-in modes, deferred mode withholds it.
    NULL adjustment denotes an existing pre-v473 valuation; preserve its terms.
    """
    adjustment = None
    defer = False
    if valuation is not None:
        mode = valuation.bakshis_mode
        bonus = dec(valuation.bakshis_rate)
        add = bool(valuation.bakshis_added_to_chart)
        adjustment = valuation.bakshis_rate_adjustment
        # Historical V3 reduced-rate rows have no withholding. Keep that basis.
        defer = mode == 'DEFERRED' and (adjustment is None or dec(getattr(valuation, 'bakshis_withheld', None)) > ZERO)
    else:
        dairy = rules[0] if rules is not None else dairy_rule(db, row.dairy_id, row.collection_date)
        cow = row.milk_type == 'cow'
        enabled = bool(dairy and dairy.per_litre > 0 and cow)
        farmer = (rules[1] if rules is not None else farmer_rule(db, row.dairy_id, row.farmer_id, row.collection_date)) if cow else None
        # Freeze an explicitly chosen preference even while the rate is unset.
        # That milk earns the chart rate only, and IMMEDIATE is never made
        # eligible for an annual award by a missing policy.
        mode = farmer.mode if farmer else ('NONE' if cow else None)
        bonus = dec(dairy.per_litre) if enabled and mode in ('IMMEDIATE', 'DEFERRED') else ZERO
        adjustment = ZERO
        if enabled and mode in ('IMMEDIATE', 'DEFERRED') and dairy.chart_basis == 'BASE':
            adjustment = bonus
        elif enabled and mode == 'NONE' and dairy.chart_basis == 'GROSS':
            adjustment = -dec(dairy.per_litre)
        defer = enabled and mode == 'DEFERRED'
        if managed:
            from .kapat import at, anamat_for_farmer
            spec = managed_rules[0] if managed_rules is not None else at(db,row.dairy_id,row.collection_date)
            if spec is not None and cow and 'bonus' not in spec.legacy_passthrough:
                anamat = (managed_rules[1] if managed_rules is not None else
                          anamat_for_farmer(db,row.dairy_id,row.farmer_id,row.collection_date,spec,milk_type=row.milk_type)
                          if spec.bonus_mode == 'AUTO_ANAMAT' else ZERO)
                mode = spec.bonus_choice(anamat, mode)
                premium = spec.bonus_rate if spec.has('bonus') else ZERO
                bonus = premium if mode in ('IMMEDIATE','DEFERRED') else ZERO
                adjustment = bonus if spec.chart_basis == 'BASE' else (-premium if mode == 'NONE' else ZERO)
                defer = mode == 'DEFERRED' and bonus > ZERO
        add = adjustment > ZERO
    rate = dec(chart_rate) + (dec(adjustment) if adjustment is not None else bonus if add else ZERO)
    held = cash(dec(litres) * bonus) if defer else ZERO
    amount = cash(rate * dec(litres))
    if rate < ZERO or held > amount:
        from ..services.rate_charts import RateChartError
        raise RateChartError('Bonus rule is incompatible with the milk rate')
    return rate, amount, dict(bakshis_mode=mode, bakshis_rate=bonus,
                             bakshis_added_to_chart=add, bakshis_withheld=held,
                             bakshis_rate_adjustment=adjustment)


def reserve_balances(db, did, start):
    # Deposits from previously finalized terms only; subtract ALL released
    # amounts (even a later-dated finalized payout), preventing double release.
    rows = db.query(LedgerEntry.customer_id, func.sum(LedgerEntry.amount)).filter(
        LedgerEntry.dairy_id == did,
        or_((LedgerEntry.entry_type == 'bakshis_withheld') & (LedgerEntry.entry_date < start),
            LedgerEntry.entry_type == 'bakshis_release')
    ).group_by(LedgerEntry.customer_id).all()
    return {fid: cash(-amount) for fid, amount in rows}
