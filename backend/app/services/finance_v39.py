"""Term-scoped, deterministic financial adjustments. All money uses Decimal.

Approved and sent V3 rows are reconciled with V2 before bills are frozen.
Provider fee collections and owner subscriptions are separate accounts.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from ..models import (AnnualMilkRebate, MilkBonusAward, FarmerMilkDifference, FarmerLitreGhasara, PlatformDairyPricing,
                      PlatformFarmerFee, PlatformConfiguration, Dairy)
from .settlements import cash, dec, ZERO


class InvalidFinancialRule(ValueError):
    pass


def selected_at(rules, day):
    """Return latest effective-dated rule, or None."""
    return next((r for r in reversed(rules) if r.effective_from <= day), None)


class TermAdjustments:
    def __init__(self, db, dairy_id: int, start: date, end: date):
        self.db, self.dairy_id, self.start, self.end = db, dairy_id, start, end
        from .kapat import KapatBook
        self.kapat = KapatBook(db,dairy_id)
        from .billing_segments import segment_info
        segment=segment_info(db,dairy_id,start,end)
        self.fee_start=segment[0] if segment and segment[2] else start
        self.pricing = selected_at(db.query(PlatformDairyPricing).filter(
            PlatformDairyPricing.dairy_id == dairy_id,
            PlatformDairyPricing.effective_from <= self.fee_start,
            PlatformDairyPricing.accepted_at.isnot(None)
        ).order_by(PlatformDairyPricing.effective_from).all(), self.fee_start)
        self.fees = defaultdict(list)
        for rule in db.query(PlatformFarmerFee).filter(
            PlatformFarmerFee.dairy_id == dairy_id,
            PlatformFarmerFee.effective_from <= self.fee_start,
            PlatformFarmerFee.accepted_at.isnot(None)
        ).order_by(PlatformFarmerFee.effective_from).all():
            self.fees[rule.customer_id].append(rule)
        self.differences = defaultdict(list)
        for rule in db.query(FarmerMilkDifference).filter(
            FarmerMilkDifference.dairy_id == dairy_id,
            FarmerMilkDifference.effective_from <= end
        ).order_by(FarmerMilkDifference.effective_from).all():
            self.differences[rule.customer_id].append(rule)
        self.ghasara_rules = defaultdict(list)
        for rule in db.query(FarmerLitreGhasara).filter(
            FarmerLitreGhasara.dairy_id == dairy_id,
            FarmerLitreGhasara.effective_from <= end
        ).order_by(FarmerLitreGhasara.effective_from).all():
            self.ghasara_rules[rule.customer_id].append(rule)
        self.rebates = {r.customer_id: r for r in db.query(AnnualMilkRebate).filter(
            AnnualMilkRebate.dairy_id == dairy_id,
            AnnualMilkRebate.status == 'APPROVED',
            AnnualMilkRebate.payout_start == start,
            AnnualMilkRebate.payout_end == end
        ).all()}

        self.bonus_awards = defaultdict(list)
        for award in db.query(MilkBonusAward).filter(
            MilkBonusAward.dairy_id == dairy_id,
            MilkBonusAward.status == 'APPROVED',
            MilkBonusAward.payout_start == start,
            MilkBonusAward.payout_end == end).all():
            self.bonus_awards[award.customer_id].append(award)

    def difference(self, customer_id, milk_rows, override=None):
        amount = ZERO
        details = []
        rules = self.differences[customer_id]
        for row in milk_rows:
            date_value = date.fromisoformat(row['date'])
            rule = selected_at(rules, date_value)
            per_litre = dec(override) if override is not None else dec(rule.per_litre) if rule else ZERO
            managed = self.kapat.at(date_value)
            if managed is not None and not managed.has('difference'):
                per_litre = ZERO
            difference = cash(dec(row['litres']) * per_litre)
            # A negative differential must not exceed the milk value on a collection.
            if difference < -cash(row['amount']):
                raise InvalidFinancialRule('Farmer per-litre deduction exceeds milk amount; fix the rate')
            amount += difference
            details.append({'date': row['date'], 'scan_row_id': row['scan_row_id'],
                            'per_litre': str(per_litre), 'litres':str(row['litres']), 'v3_collection_id':row.get('v3_collection_id'), 'difference': str(difference)})
        return cash(amount), details

    def ghasara(self, farmer_id, milk_rows):
        """Use each approved delivery's actual rate/value; cash rounding once per bill."""
        from decimal import ROUND_HALF_UP
        litres, amount = ZERO, ZERO
        used = {}
        for line in milk_rows:
            day = date.fromisoformat(line['date'])
            managed = self.kapat.at(day)
            if managed is not None and not managed.has('quantity') and 'quantity' not in managed.legacy_passthrough:
                continue
            rule = selected_at(self.ghasara_rules[farmer_id], day)
            if not rule or not rule.deduction_litres:
                continue
            ratio = dec(rule.deduction_litres) / dec(rule.base_litres)
            litres += dec(line['litres']) * ratio
            amount += dec(line['amount']) * ratio
            used[rule.effective_from] = {'effective_from': str(rule.effective_from),
                'base_litres': str(rule.base_litres), 'deduction_litres': str(rule.deduction_litres)}
        return litres.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP), cash(amount), list(used.values())

    def for_farmer(self, farmer_id, milk_rows, base_payable, litres, *, difference_override=None, fee_litres=None):
        difference, details = self.difference(farmer_id, milk_rows, difference_override)
        rebate = self.rebates.get(farmer_id)
        annual_bonus = cash(rebate.amount_snapshot) if rebate else ZERO
        annual_bonus += sum((cash(a.amount_snapshot) for a in self.bonus_awards[farmer_id]
                             if a.kind == 'YEAR_END'), ZERO)
        special_bonus = sum((cash(a.amount_snapshot) for a in self.bonus_awards[farmer_id]
                             if a.kind == 'SPECIAL'), ZERO)
        total_bonus = cash(annual_bonus + special_bonus)
        before_fee = cash(dec(base_payable) + difference + total_bonus)
        override = selected_at(self.fees[farmer_id], self.fee_start)
        default_fee = self.pricing.farmer_term_fee if self.pricing else ZERO
        if self.pricing and self.pricing.collection_cycle != "LEGACY" and not override:
            default_fee = ZERO  # individual accepted fee rule is required for new plans
        fee_due = cash(override.fee if override else default_fee) if dec(litres if fee_litres is None else fee_litres) > 0 else ZERO
        managed = self.kapat.at(self.fee_start)
        if managed is not None and not managed.has('digital'):
            fee_due = ZERO
        # Never send money to platform that has not actually been withheld from an eligible payout.
        fee_collected = min(fee_due, max(ZERO, before_fee))
        fee_uncollected = cash(fee_due - fee_collected)
        payable = cash(before_fee - fee_collected)
        return {
            'difference_amount': str(difference), 'difference_lines': details,
            'annual_rebate': str(total_bonus), # backward-compatible combined award total
            'year_end_bonus': str(cash(annual_bonus)),
            'special_bonus': str(cash(special_bonus)),
            'bonus_litres': str(sum((dec(a.litres_snapshot) for a in self.bonus_awards[farmer_id]), ZERO)),
            'annual_rebate_id': rebate.id if rebate else None,
            'platform_fee_due': str(fee_due), 'platform_fee_collected': str(fee_collected),
            'platform_fee_uncollected': str(fee_uncollected),
            'payable': str(payable), 'payout': str(max(ZERO, payable)),
            'carry_forward': str(max(ZERO, -payable)),
        }

    @property
    def owner_subscription(self):
        from .billing_segments import is_early_segment
        if is_early_segment(self.db,self.dairy_id,self.start,self.end):
            return ZERO
        if not self.pricing:
            return ZERO
        base = cash(self.pricing.owner_term_fee)
        if self.pricing.collection_cycle == 'LEGACY':
            return base
        from .referrals import discounted_fee
        dairy = self.db.get(Dairy, self.dairy_id)
        from .settlements import billing_cycle
        return discounted_fee(base, dairy.referral_discount_from if dairy else None, self.fee_start, self.end, billing_cycle(self.db,self.dairy_id))


def beneficiary_ready(db):
    row = db.get(PlatformConfiguration, 1)
    return bool(row and row.bank_details_encrypted)
