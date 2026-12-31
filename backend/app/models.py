from sqlalchemy import (
    CheckConstraint, Column, Date, DateTime, Float, ForeignKey, Index, Integer, Boolean, LargeBinary,
    JSON, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy import case
from decimal import Decimal
from sqlalchemy.sql import func
from .database import Base
from sqlalchemy import event, text

class Dairy(Base):
    __tablename__ = "dairies"
    referred_by_dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=True)
    referral_completed_on = Column(Date, nullable=True)
    referral_discount_from = Column(Date, nullable=True)
    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    dairy_code = Column(String(40), nullable=False)
    address = Column(String(255), default="")
    village = Column(String(100), default="")
    phone = Column(String(30), default="")
    preferred_language = Column(String(10), default="en", nullable=False)
    recovery_priority = Column(JSON, nullable=True)
    bank_details_encrypted = Column(Text, nullable=True)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint("dairy_code", name="uq_dairies_dairy_code"),
    )

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    phone = Column(String(30), nullable=True)
    account_kind = Column(String(20), nullable=False, default="OWNER", server_default="OWNER")
    email = Column(String(255), nullable=True)
    password_hash = Column(String(255), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    memberships = relationship("DairyMembership", back_populates="user")
    __table_args__ = (
        UniqueConstraint("phone", "account_kind", name="uq_users_phone_kind"),
        UniqueConstraint("email", name="uq_users_email"),
    )

class DairyMembership(Base):
    __tablename__ = "dairy_memberships"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    user = relationship("User", back_populates="memberships")
    dairy = relationship("Dairy")
    __table_args__ = (
        UniqueConstraint("dairy_id", "user_id", name="uq_dairy_membership_user"),
        CheckConstraint("role IN ('OWNER', 'MANAGER', 'OPERATOR', 'COLLECTOR', 'TESTER', 'FARMER')", name="ck_dairy_membership_role"),
    )

class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    # The roll is unique in one ACTIVE collection centre, not across dairies.
    # The stable primary key remains the identity referenced by all ledgers.
    center_id = Column(Integer, ForeignKey("dairy_centers.id"), nullable=True)
    code = Column(String(30), nullable=False)
    name = Column(String(120), nullable=False, index=True)
    phone = Column(String(20), default="")
    whatsapp_phone = Column(String(20), nullable=True)
    village = Column(String(100), default="")
    bank_details_encrypted = Column(Text, nullable=True)
    # Bank account is optional for farmers receiving cash; defaults protect legacy rows.
    payout_method = Column(String(8), nullable=False, default='BANK', server_default='BANK')
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    ledger = relationship("LedgerEntry", back_populates="customer")
    __table_args__ = (
        Index('ix_customers_dairy_name', 'dairy_id', 'name'),
        CheckConstraint("payout_method IN ('BANK', 'CASH')", name='ck_customer_payout_method'),
        Index('uq_active_customer_center_roll', 'dairy_id', 'center_id', 'code',
              unique=True, postgresql_where=(active.is_(True) & center_id.isnot(None)),
              sqlite_where=(active.is_(True) & center_id.isnot(None))),
        Index('uq_active_customer_unassigned_roll', 'dairy_id', 'code', unique=True,
              postgresql_where=(active.is_(True) & center_id.is_(None)),
              sqlite_where=(active.is_(True) & center_id.is_(None))),
    )


# Mobile farmer onboarding. Tokens and OTP values are never stored in plaintext.
class FarmerInvite(Base):
    __tablename__ = 'farmer_invites'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    recipient_phone = Column(String(10), nullable=True)  # captured when link is generated
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class FarmerOtpChallenge(Base):
    __tablename__ = 'farmer_otp_challenges'
    id = Column(String(36), primary_key=True)
    phone = Column(String(10), nullable=False, index=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    invite_id = Column(Integer, ForeignKey('farmer_invites.id'), nullable=True)
    code_hash = Column(String(64), nullable=False)
    issued_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    consumed_at = Column(DateTime, nullable=True)


class FarmerRefreshSession(Base):
    __tablename__ = 'farmer_refresh_sessions'
    id = Column(Integer, primary_key=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

class RateRule(Base):
    __tablename__ = "rate_rules"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    milk_type = Column(String(20), default="cow")
    fat_min = Column(Float, nullable=False)
    fat_max = Column(Float, nullable=False)
    base_rate = Column(Numeric(10,2), nullable=False)
    per_fat_rate = Column(Numeric(10,2), default=0)
    snf_bonus = Column(Numeric(10,2), default=0)

class MilkRateChart(Base):
    __tablename__ = "milk_rate_charts"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    name = Column(String(120), nullable=False)
    milk_type = Column(String(20), nullable=False)
    purpose = Column(String(12), nullable=False, default="PURCHASE", server_default="PURCHASE")
    chart_type = Column(String(24), nullable=False)
    status = Column(String(12), nullable=False, default="DRAFT")
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)
    fixed_rate = Column(Numeric(12, 4), nullable=True)
    fat_increment = Column(Numeric(8, 4), nullable=True)
    snf_increment = Column(Numeric(8, 4), nullable=True)
    match_policy = Column(String(32), nullable=False, default="EXACT_MATCH")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    entries = relationship(
        "MilkRateChartEntry", back_populates="chart", cascade="all, delete-orphan",
        order_by="MilkRateChartEntry.id",
    )
    __table_args__ = (
        UniqueConstraint("dairy_id", "milk_type", "version", name="uq_milk_rate_chart_version"),
        CheckConstraint("purpose IN ('PURCHASE', 'SALE')", name="ck_milk_rate_chart_purpose"),
        CheckConstraint("milk_type IN ('cow', 'buffalo')", name="ck_milk_rate_chart_type"),
        CheckConstraint(
            "chart_type IN ('FIXED_RATE', 'FAT_ONLY', 'FAT_SNF_MATRIX')",
            name="ck_milk_rate_chart_chart_type",
        ),
        CheckConstraint("status IN ('DRAFT', 'ACTIVE', 'RETIRED')", name="ck_milk_rate_chart_status"),
        CheckConstraint(
            "match_policy IN ('EXACT_MATCH', 'NEAREST_LOWER', 'NEAREST', "
            "'BILINEAR_INTERPOLATION', 'INTERPOLATE')",
            name="ck_milk_rate_chart_policy",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_milk_rate_chart_dates",
        ),
    )

class MilkRateChartEntry(Base):
    __tablename__ = "milk_rate_chart_entries"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    chart_id = Column(Integer, ForeignKey("milk_rate_charts.id"), nullable=False, index=True)
    fat_value = Column(Numeric(8, 4), nullable=True)
    snf_value = Column(Numeric(8, 4), nullable=True)
    rate = Column(Numeric(12, 4), nullable=False)
    chart = relationship("MilkRateChart", back_populates="entries")
    __table_args__ = (
        UniqueConstraint("chart_id", "fat_value", "snf_value", name="uq_milk_rate_chart_entry"),
        CheckConstraint("rate >= 0", name="ck_milk_rate_chart_entry_rate"),
    )

class DairyFinancialPolicy(Base):
    __tablename__ = "dairy_financial_policies"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)
    anamat_enabled = Column(Boolean, nullable=False, default=False)
    anamat_rate = Column(Numeric(12, 4), nullable=False, default=0)
    anamat_cow_rate = Column(Numeric(12, 4), nullable=True)
    anamat_buffalo_rate = Column(Numeric(12, 4), nullable=True)
    management_deduction = Column(Numeric(12, 2), nullable=False, default=0, server_default="0")
    interest_enabled = Column(Boolean, nullable=False, default=False)
    annual_interest_rate = Column(Numeric(8, 4), nullable=False, default=0)
    interest_period = Column(String(24), nullable=False, default="MONTHLY")
    interest_method = Column(String(24), nullable=False, default="SIMPLE")
    day_count_convention = Column(String(16), nullable=False, default="ACTUAL_365")
    billing_term_days = Column(Integer, nullable=False, default=10)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint("dairy_id", "version", name="uq_dairy_financial_policy_version"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_dairy_financial_policy_dates",
        ),
        CheckConstraint(
            "interest_period IN ('MONTHLY', 'PER_BILLING_TERM')",
            name="ck_dairy_financial_policy_interest_period",
        ),
        CheckConstraint(
            "interest_method IN ('SIMPLE', 'REDUCING_BALANCE')",
            name="ck_dairy_financial_policy_interest_method",
        ),
        CheckConstraint(
            "day_count_convention IN ('ACTUAL_365', 'ACTUAL_360')",
            name="ck_dairy_financial_policy_day_count",
        ),
        CheckConstraint(
            "annual_interest_rate >= 0 AND billing_term_days > 0",
            name="ck_dairy_financial_policy_values",
        ),
        CheckConstraint(
            "(anamat_cow_rate IS NULL OR anamat_cow_rate >= 0) AND "
            "(anamat_buffalo_rate IS NULL OR anamat_buffalo_rate >= 0) AND anamat_rate >= 0 "
            "AND management_deduction >= 0",
            name="ck_dairy_financial_policy_anamat",
        ),
    )

class ScanBatch(Base):
    __tablename__ = "scan_batches"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False)
    filename = Column(String(255), default="")
    raw_text = Column(Text, default="")
    image_layout = Column(JSON, nullable=True)
    original_image = Column(LargeBinary, nullable=True)
    image_media_type = Column(String(40), nullable=True)
    status = Column(String(20), default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    rows = relationship("ScanRow", back_populates="batch", cascade="all, delete-orphan")

class ScanRow(Base):
    __tablename__ = "scan_rows"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey("scan_batches.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    extracted_name = Column(String(120), default="")
    extracted_code = Column(String(30), default="")
    quantity = Column(Float, default=0)
    fat = Column(Float, default=0)
    snf = Column(Float, default=0)
    amount = Column(Numeric(10,2), default=0)
    description = Column(String(255), default="")
    confidence = Column(Float, default=0)
    approved = Column(Boolean, default=False)
    original_customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    original_quantity = Column(Numeric(14, 4), nullable=True)
    original_fat = Column(Numeric(8, 4), nullable=True)
    original_snf = Column(Numeric(8, 4), nullable=True)
    extracted_fields = Column(JSON, nullable=False, default=dict)
    field_confidence = Column(JSON, nullable=False, default=dict)
    extraction_warnings = Column(JSON, nullable=False, default=list)
    model_row_confidence = Column(Float, nullable=True)
    duplicate_warning = Column(String(255), nullable=True)
    collection_date = Column(Date, nullable=True)
    session = Column(String(12), nullable=True)
    milk_type = Column(String(20), nullable=True)
    rate_chart_id = Column(Integer, ForeignKey("milk_rate_charts.id"), nullable=True, index=True)
    rate_per_litre = Column(Numeric(12, 4), nullable=True)
    calculated_amount = Column(Numeric(12, 2), nullable=True)
    bakshis_mode = Column(String(12), nullable=True)
    bakshis_rate = Column(Numeric(12,4), nullable=True)  # Frozen premium; NULL for unknown legacy rows.
    bakshis_withheld = Column(Numeric(14,2), nullable=True)  # v484 gross-rate deferred amounts; NULL on historical V2 rows.
    settled_bill_id = Column(Integer, ForeignKey("customer_bills.id"), nullable=True)
    bakshis_rate_adjustment = Column(Numeric(12,4), nullable=True)
    calculation_status = Column(String(24), nullable=False, default="NEEDS_REVIEW")
    calculation_method = Column(String(32), nullable=True)
    calculation_policy = Column(String(32), nullable=True)
    calculation_warnings = Column(JSON, nullable=False, default=list)
    calculated_at = Column(DateTime(timezone=True), nullable=True)
    approval_status = Column(String(24), nullable=False, default="pending")
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    corrected_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    corrected_at = Column(DateTime(timezone=True), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    batch = relationship("ScanBatch", back_populates="rows")
    __table_args__ = (
        CheckConstraint(
            "session IS NULL OR session IN ('morning', 'evening')",
            name="ck_scan_rows_session",
        ),
        CheckConstraint(
            "milk_type IS NULL OR milk_type IN ('cow', 'buffalo')",
            name="ck_scan_rows_milk_type",
        ),
        Index("ix_scan_rows_approval_status", "dairy_id", "approval_status"),
    )
    __mapper_args__ = {"version_id_col": version}

class ScanRowCorrection(Base):
    __tablename__ = "scan_row_corrections"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    row_id = Column(Integer, ForeignKey("scan_rows.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    field_name = Column(String(40), nullable=False)
    original_value = Column(JSON, nullable=True)
    corrected_value = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    entry_type = Column(String(40), nullable=False)
    amount = Column(Numeric(12,2), nullable=False) # signed: credit positive, debit negative
    description = Column(String(255), default="")
    reference = Column(String(80), default="", index=True)
    entry_date = Column(Date, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    customer = relationship("Customer", back_populates="ledger")
    __table_args__ = (UniqueConstraint("dairy_id", "reference", name="uq_ledger_dairy_reference"),)

class InventoryItem(Base):
    __tablename__ = "inventory_items"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    item_code = Column(String(40), nullable=False)
    name = Column(String(160), nullable=False)
    unit = Column(String(30), default="unit", nullable=False)
    quantity = Column(Numeric(12, 3), default=0, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint("dairy_id", "item_code", name="uq_inventory_dairy_code"),)

class FeedProduct(Base):
    __tablename__ = "feed_products"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    product_name = Column(String(160), nullable=False)
    product_code = Column(String(40), nullable=False)
    category = Column(String(80), default="", nullable=False)
    unit = Column(String(10), nullable=False)
    purchase_price = Column(Numeric(12, 2), nullable=False, default=0)
    selling_price = Column(Numeric(12, 2), nullable=False, default=0)
    low_stock_threshold = Column(Numeric(14, 3), nullable=False, default=0)
    stock_quantity = Column(Numeric(14, 3), nullable=False, default=0)
    average_cost = Column(Numeric(12, 2), nullable=False, default=0)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint("dairy_id", "product_code", name="uq_feed_product_dairy_code"),
        CheckConstraint("unit IN ('KG', 'BAG', 'TON', 'LITRE')", name="ck_feed_product_unit"),
        CheckConstraint("purchase_price >= 0 AND selling_price >= 0", name="ck_feed_product_prices"),
        CheckConstraint("low_stock_threshold >= 0", name="ck_feed_product_threshold"),
        CheckConstraint("stock_quantity >= 0", name="ck_feed_product_stock"),
        CheckConstraint("average_cost >= 0", name="ck_feed_product_average_cost"),
    )

class FeedDealer(Base):
    __tablename__ = "feed_dealers"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    name_key = Column(String(640), nullable=False)
    opening_balance = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    opening_date = Column(Date, nullable=True)
    __table_args__ = (UniqueConstraint("dairy_id", "name_key", name="uq_feed_dealer_name"),)


class FeedDealerPayment(Base):
    __tablename__ = "feed_dealer_payments"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("feed_dealers.id"), nullable=False, index=True)
    purchase_id = Column(Integer, ForeignKey("stock_purchases.id"), nullable=True)
    paid_on = Column(Date, nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    method = Column(String(8), nullable=False)
    request_key = Column(String(100), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    __table_args__ = (UniqueConstraint("dairy_id", "request_key", name="uq_feed_dealer_payment_request"),
                      CheckConstraint("amount > 0", name="ck_feed_dealer_payment_positive"))


class StockPurchase(Base):
    __tablename__ = "stock_purchases"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("feed_products.id"), nullable=False, index=True)
    quantity = Column(Numeric(14, 3), nullable=False)
    purchase_rate = Column(Numeric(12, 2), nullable=False)
    supplier = Column(String(160), nullable=False)
    dealer_id = Column(Integer, ForeignKey("feed_dealers.id"), nullable=True)
    voided_at = Column(DateTime(timezone=True), nullable=True)
    voided_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    void_reason = Column(String(200), nullable=True)
    purchase_date = Column(Date, nullable=False)
    invoice_reference = Column(String(100), default="", nullable=False)
    idempotency_key = Column(String(100), nullable=False)
    payload_hash = Column(String(64), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint("dairy_id", "idempotency_key", name="uq_stock_purchase_idempotency"),
        CheckConstraint("quantity > 0 AND purchase_rate >= 0", name="ck_stock_purchase_values"),
    )

class FeedSale(Base):
    __tablename__ = "feed_sales"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    sale_date = Column(Date, nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    idempotency_key = Column(String(100), nullable=False)
    payload_hash = Column(String(64), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Legacy sales and offline requests retain their original deduction semantics.
    payment_mode = Column(String(8), nullable=False, default="BILL", server_default="BILL")
    # NULL preserves the exact meaning of pre-v533 receipts. New receipts store
    # actual immediate money, not the selected payment input.
    received_amount = Column(Numeric(12, 2), nullable=True)
    refunded_on = Column(Date, nullable=True)
    refund_method = Column(String(8), nullable=True)
    # Legacy receipts default to SENT so an upgrade cannot re-send old notices.
    notice_state = Column(String(12), nullable=False, default="SENT", server_default="SENT")
    # A void preserves the original receipt and audit trail. All live reads exclude it.
    voided_at = Column(DateTime(timezone=True), nullable=True)
    voided_by = Column(Integer, ForeignKey("users.id", name="fk_feed_sales_voided_by"), nullable=True)
    void_reason = Column(String(200), nullable=True)
    @hybrid_property
    def paid_amount(self):
        return self.received_amount if self.received_amount is not None else (
            Decimal("0") if self.payment_mode == "BILL" else self.total_amount)

    @paid_amount.expression
    def paid_amount(cls):
        return func.coalesce(cls.received_amount, case(
            (cls.payment_mode == "BILL", 0), else_=cls.total_amount))

    @hybrid_property
    def bill_amount(self):
        return self.total_amount - self.paid_amount

    @bill_amount.expression
    def bill_amount(cls):
        return cls.total_amount - cls.paid_amount

    customer = relationship("Customer")
    items = relationship("FeedSaleItem", back_populates="sale", cascade="all, delete-orphan")
    __table_args__ = (
        UniqueConstraint("dairy_id", "idempotency_key", name="uq_feed_sale_idempotency"),
        CheckConstraint("total_amount >= 0", name="ck_feed_sale_total"),
        Index("ix_feed_sales_dairy_sale_date", "dairy_id", "sale_date"),
    )

class FeedSaleItem(Base):
    __tablename__ = "feed_sale_items"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    sale_id = Column(Integer, ForeignKey("feed_sales.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("feed_products.id"), nullable=False, index=True)
    quantity = Column(Numeric(14, 3), nullable=False)
    selling_price = Column(Numeric(12, 2), nullable=False)
    purchase_cost = Column(Numeric(12, 2), nullable=False)
    line_total = Column(Numeric(12, 2), nullable=False)
    sale = relationship("FeedSale", back_populates="items")
    product = relationship("FeedProduct")
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_feed_sale_item_quantity"),
        CheckConstraint(
            "selling_price >= 0 AND purchase_cost >= 0 AND line_total >= 0",
            name="ck_feed_sale_item_prices",
        ),
    )

class StockAdjustment(Base):
    __tablename__ = "stock_adjustments"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("feed_products.id"), nullable=False, index=True)
    quantity_delta = Column(Numeric(14, 3), nullable=False)
    reason = Column(String(30), nullable=False)
    note = Column(String(255), nullable=False)
    adjustment_date = Column(Date, nullable=False)
    idempotency_key = Column(String(100), nullable=False)
    payload_hash = Column(String(64), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint("dairy_id", "idempotency_key", name="uq_stock_adjustment_idempotency"),
        CheckConstraint(
            "reason IN ('damaged', 'expired', 'physical_correction', "
            "'supplier_return', 'customer_return')",
            name="ck_stock_adjustment_reason",
        ),
        CheckConstraint("quantity_delta != 0", name="ck_stock_adjustment_quantity"),
    )

class StockMovement(Base):
    __tablename__ = "stock_movements"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("feed_products.id"), nullable=False, index=True)
    movement_type = Column(String(30), nullable=False)
    quantity_delta = Column(Numeric(14, 3), nullable=False)
    unit_cost = Column(Numeric(12, 2), nullable=False, default=0)
    reference_type = Column(String(30), nullable=False)
    reference_id = Column(Integer, nullable=False)
    reason = Column(String(30), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    product = relationship("FeedProduct")
    __table_args__ = (
        CheckConstraint("quantity_delta != 0", name="ck_stock_movement_quantity"),
        CheckConstraint(
            "movement_type IN ('purchase', 'sale', 'adjustment', 'opening_balance')",
            name="ck_stock_movement_type",
        ),
        CheckConstraint("unit_cost >= 0", name="ck_stock_movement_cost"),
    )

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey("dairies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(60), nullable=False)
    entity_type = Column(String(60), nullable=False)
    entity_id = Column(String(80), nullable=False)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _immutable_stock_movement(_mapper, _connection, target):
    raise ValueError(f"Stock movements are immutable (movement id {target.id})")


event.listen(StockMovement, "before_update", _immutable_stock_movement)
event.listen(StockMovement, "before_delete", _immutable_stock_movement)

# V2: billing and settlement are append-only records. Milk/stock postings remain in
# the existing ledger; bills snapshot the exact inputs at finalization.
class Advance(Base):
    __tablename__ = 'advances'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    principal = Column(Numeric(12, 2), nullable=False)
    outstanding = Column(Numeric(12, 2), nullable=False)
    installment = Column(Numeric(12, 2), nullable=False)
    advance_date = Column(Date, nullable=False)
    note = Column(String(255), default='', nullable=False)
    term_interest_rate = Column(Numeric(8, 4), nullable=True)  # explicit percent per billing term, not annual
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (CheckConstraint('principal > 0 AND outstanding >= 0 AND installment >= 0', name='ck_advance_amounts'),)

class AdvanceRepayment(Base):
    __tablename__ = 'advance_repayments'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    advance_id = Column(Integer, ForeignKey('advances.id'), nullable=False, index=True)
    bill_id = Column(Integer, ForeignKey('customer_bills.id'), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    interest = Column(Numeric(12, 2), nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('advance_id', 'bill_id', name='uq_advance_bill_repayment'),)

class AdvanceCashRepayment(Base):
    """Direct repayment, distinct from immutable bill deductions."""
    __tablename__ = 'advance_cash_repayments'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    paid_on = Column(Date, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    allocations = Column(JSON, nullable=False)
    request_id = Column(String(64), nullable=False)
    payload_hash = Column(String(64), nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint('dairy_id', 'request_id', name='uq_cash_advance_request'),
        CheckConstraint('amount > 0', name='ck_cash_advance_amount'),
        Index('ix_cash_advance_dairy_date', 'dairy_id', 'paid_on'),
        Index('ix_cash_advance_farmer_date', 'dairy_id', 'customer_id', 'paid_on'),
    )


class AnamatEntry(Base):
    __tablename__ = 'anamat_entries'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    entry_date = Column(Date, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)  # positive withheld/owed; negative payout
    entry_type = Column(String(20), nullable=False)
    reference = Column(String(100), nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('dairy_id', 'reference', name='uq_anamat_reference'),)

class BillingPeriod(Base):
    __tablename__ = 'billing_periods'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    status = Column(String(16), nullable=False, default='DRAFT')
    finalized_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('dairy_id', 'start_date', 'end_date', name='uq_billing_term'), CheckConstraint('end_date >= start_date', name='ck_billing_dates'))

class CustomerBill(Base):
    __tablename__ = 'customer_bills'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    period_id = Column(Integer, ForeignKey('billing_periods.id'), nullable=False)
    status = Column(String(16), nullable=False, default='FINALIZED')
    milk_amount = Column(Numeric(12, 2), nullable=False)
    feed_amount = Column(Numeric(12, 2), nullable=False)
    advance_principal = Column(Numeric(12, 2), nullable=False)
    advance_interest = Column(Numeric(12, 2), nullable=False)
    anamat_amount = Column(Numeric(12, 2), nullable=False)
    payable = Column(Numeric(12, 2), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('dairy_id', 'customer_id', 'period_id', name='uq_customer_term_bill'),)

class MilkSaleBuyer(Base):
    """Dairy-scoped buyer directory; registering a name never creates a sale."""
    __tablename__ = 'milk_sale_buyers'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    name = Column(String(160), nullable=False)
    name_key = Column(String(640), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id', 'name_key', name='uq_milk_sale_buyer_name'),)


class MilkDispatch(Base):
    __tablename__ = 'milk_dispatches'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    dispatch_date = Column(Date, nullable=False)
    litres = Column(Numeric(14, 3), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    buyer = Column(String(160), default='', nullable=False)
    # Nullable quality metadata preserves historical manual dispatches.
    shift = Column(String(8), nullable=True)
    milk_type = Column(String(20), nullable=True)
    fat = Column(Numeric(8, 4), nullable=True)
    snf = Column(Numeric(8, 4), nullable=True)
    rate_per_litre = Column(Numeric(12, 4), nullable=True)
    rate_chart_id = Column(Integer, ForeignKey('milk_rate_charts.id'), nullable=True)
    request_id = Column(String(64), nullable=True)
    request_fingerprint = Column(String(64), nullable=True)
    version = Column(Integer, nullable=False, default=1, server_default='1')
    voided_at = Column(DateTime(timezone=True), nullable=True)
    approval_status = Column(String(12), nullable=False, default='PENDING', server_default='PENDING')
    submitted_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    center_id = Column(Integer, ForeignKey('dairy_centers.id'), nullable=True)
    approved_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    review_note = Column(String(255), nullable=True)
    __table_args__ = (
        CheckConstraint('litres > 0 AND amount >= 0', name='ck_dispatch_values'),
        CheckConstraint("approval_status IN ('PENDING','APPROVED','RETURNED','LEGACY')", name='ck_dispatch_approval'),
        CheckConstraint("shift IS NULL OR shift IN ('morning','evening')", name='ck_dispatch_shift'),
        CheckConstraint("milk_type IS NULL OR milk_type IN ('cow','buffalo')", name='ck_dispatch_milk_type'),
        UniqueConstraint('dairy_id','request_id',name='uq_dispatch_request'),
        Index('ix_dispatch_dairy_day','dairy_id','dispatch_date'),
    )

class OperatingExpense(Base):
    __tablename__ = 'operating_expenses'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    expense_date = Column(Date, nullable=False)
    category = Column(String(60), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    note = Column(String(255), default='', nullable=False)
    __table_args__ = (CheckConstraint('amount > 0', name='ck_expense_amount'),)


class BankPaymentExport(Base):
    """A downloaded file is not proof of payment."""
    __tablename__ = 'bank_payment_exports'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    period_id = Column(Integer, ForeignKey('billing_periods.id'), nullable=False, index=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    beneficiary_count = Column(Integer, nullable=False)
    total_amount = Column(Numeric(14, 2), nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    automatic_routing = Column(Boolean, nullable=True)

class CashBillPayment(Base):
    """Accounting record of cash assumed settled at term finalization.

    The record is an accounting policy assumption, not proof of physical handover.
    """
    __tablename__ = 'cash_bill_payments'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    period_id = Column(Integer, ForeignKey('billing_periods.id'), nullable=False, index=True)
    bill_id = Column(Integer, ForeignKey('customer_bills.id'), nullable=False, unique=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    amount = Column(Numeric(14, 2), nullable=False)
    paid_on = Column(Date, nullable=False)
    note = Column(String(255), nullable=False, default='')
    recorded_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (CheckConstraint('amount > 0', name='ck_cash_bill_positive'),)

# V3 pilot: separate quantity, individual quality testing and immutable valuation.
# Do not merge these with ScanRow until the settlement migration is complete.
class V3MilkCollection(Base):
    __tablename__ = 'v3_milk_collections'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    center_id = Column(Integer, ForeignKey('dairy_centers.id'), nullable=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    collector_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    collection_date = Column(Date, nullable=False)
    shift = Column(String(8), nullable=False)
    milk_type = Column(String(12), nullable=False)
    quantity_litres = Column(Numeric(10, 3), nullable=False)
    # Collector readings are provisional; only owner/tester approval creates a quality test.
    collector_fat = Column(Numeric(6, 3), nullable=True)
    collector_snf = Column(Numeric(6, 3), nullable=True)
    client_request_id = Column(String(64), nullable=False)
    client_payload_sha256 = Column(String(64), nullable=True)  # immutable original CREATE payload
    settled_bill_id = Column(Integer, ForeignKey('customer_bills.id'), nullable=True)
    state = Column(String(20), nullable=False, default='RECEIVED')
    # Proposed owner edits do not replace confirmed farmer-visible values until review.
    pending_review = Column(JSON(none_as_null=True), nullable=True)
    # CHECK: no quality; READY: priced but not announced; SENT: farmer inbox updated.
    delivery_state = Column(String(12), nullable=False, default='CHECK', server_default='CHECK')
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint('dairy_id', 'client_request_id', name='uq_v3_collection_request'),
        UniqueConstraint('dairy_id', 'farmer_id', 'collection_date', 'shift', 'milk_type', name='uq_v3_farmer_shift_milk'),
        Index('idx_v3_farmer_recent', 'dairy_id', 'farmer_id', 'collection_date', 'shift'),
        Index('idx_v3_center_day', 'dairy_id', 'center_id', 'collection_date'),
        Index('idx_v3_dairy_day', 'dairy_id', 'collection_date', 'state'),
        Index('idx_v3_workflow', 'dairy_id', 'delivery_state', 'collection_date', 'center_id', 'shift'),
        Index('idx_v3_pending_only', 'dairy_id', 'id', postgresql_where=text("state = 'RECEIVED' OR (state = 'PRICED' AND delivery_state IN ('READY','CHECK'))"), sqlite_where=text("state = 'RECEIVED' OR (state = 'PRICED' AND delivery_state IN ('READY','CHECK'))")),
        CheckConstraint("shift IN ('morning','evening')", name='ck_v3_collection_shift'),
        CheckConstraint("milk_type IN ('cow','buffalo')", name='ck_v3_collection_milk_type'),
        CheckConstraint('quantity_litres > 0', name='ck_v3_collection_quantity'),
    )

class V3MilkQualityTest(Base):
    __tablename__ = 'v3_quality_tests'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    collection_id = Column(Integer, ForeignKey('v3_milk_collections.id'), nullable=False, unique=True)
    fat = Column(Numeric(6, 3), nullable=False)
    snf = Column(Numeric(6, 3), nullable=False)
    tested_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    approved_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        CheckConstraint('fat > 0 AND fat <= 15 AND snf > 0 AND snf <= 20', name='ck_v3_quality_ranges'),
    )

class V3MilkValuation(Base):
    __tablename__ = 'v3_milk_valuations'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    collection_id = Column(Integer, ForeignKey('v3_milk_collections.id'), nullable=False, unique=True)
    quality_test_id = Column(Integer, ForeignKey('v3_quality_tests.id'), nullable=False, unique=True)
    rate_chart_id = Column(Integer, ForeignKey('milk_rate_charts.id'), nullable=False)
    rate_per_litre = Column(Numeric(12, 4), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    calculated_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    bakshis_mode = Column(String(12), nullable=True)
    bakshis_rate = Column(Numeric(10,4), nullable=True)
    bakshis_added_to_chart = Column(Boolean, nullable=True)
    bakshis_withheld = Column(Numeric(14,2), nullable=True)
    bakshis_rate_adjustment = Column(Numeric(12,4), nullable=True)  # NULL: historical v472 pricing

class DairyBakshisRule(Base):
    __tablename__ = 'dairy_bakshis_rules'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    effective_from = Column(Date, nullable=False)
    per_litre = Column(Numeric(10,4), nullable=False, default=0)
    chart_basis = Column(String(8), nullable=False, default='BASE')
    __table_args__ = (
        UniqueConstraint('dairy_id','effective_from',name='uq_dairy_bakshis_date'),
        CheckConstraint("chart_basis IN ('BASE','GROSS') AND per_litre >= 0", name='ck_dairy_bakshis_rule'),
    )


class FarmerBakshisRule(Base):
    __tablename__ = 'farmer_bakshis_rules'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    effective_from = Column(Date, nullable=False)
    mode = Column(String(12), nullable=False)
    __table_args__ = (
        UniqueConstraint('dairy_id','farmer_id','effective_from',name='uq_farmer_bakshis_date'),
        CheckConstraint("mode IN ('NONE','IMMEDIATE','DEFERRED')", name='ck_farmer_bakshis_mode'),
    )


class V3FarmerLogin(Base):
    __tablename__ = 'v3_farmer_logins'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    __table_args__ = (
        UniqueConstraint('dairy_id', 'user_id', name='uq_v3_farmer_user'),
        UniqueConstraint('dairy_id', 'farmer_id', name='uq_v3_farmer_customer'),
    )

class V3Notification(Base):
    __tablename__ = 'v3_notifications'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    collection_id = Column(Integer, ForeignKey('v3_milk_collections.id'), nullable=True)
    feed_sale_id = Column(Integer, ForeignKey('feed_sales.id'), nullable=True)
    billing_period_id = Column(Integer, ForeignKey('billing_periods.id'), nullable=True, index=True)
    kind = Column(String(32), nullable=False)
    title = Column(String(160), nullable=False)
    message = Column(String(300), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        Index('idx_v3_notifications_farmer', 'dairy_id', 'farmer_id', 'id'),
        UniqueConstraint('collection_id', 'kind', name='uq_v3_collection_notification'),
        CheckConstraint(
            '(collection_id IS NULL OR feed_sale_id IS NULL) AND '
            '(collection_id IS NULL OR billing_period_id IS NULL) AND '
            '(feed_sale_id IS NULL OR billing_period_id IS NULL)',
            name='ck_v3_notice_one_source',
        ),
    )

class V3OutboxEvent(Base):
    __tablename__ = 'v3_outbox_events'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    notification_id = Column(Integer, ForeignKey('v3_notifications.id'), nullable=False, unique=True)
    event_type = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    __table_args__ = (Index('idx_v3_outbox_pending', 'delivered_at', 'id'),)


# Firebase device registrations and per-device delivery receipts. Receipts make
# retries safe when a push succeeds on one phone but fails on another.
class DairyPushToken(Base):
    __tablename__ = 'dairy_push_tokens'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id', ondelete='CASCADE'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    token = Column(String(512), nullable=False, unique=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (Index('ix_dairy_push_farmer', 'dairy_id', 'farmer_id'),)


class DairyPushReceipt(Base):
    __tablename__ = 'dairy_push_delivery_receipts'
    id = Column(Integer, primary_key=True)
    notification_id = Column(Integer, ForeignKey('v3_notifications.id', ondelete='CASCADE'), nullable=False)
    token_id = Column(Integer, ForeignKey('dairy_push_tokens.id', ondelete='CASCADE'), nullable=False)
    sent_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint('notification_id', 'token_id', name='uq_push_notification_token'),)


# V3.1 center assignment and farmer master data. Cow IDs identify individual
# animals; Cow 1/Cow 2/Buffalo are *milk savings categories*, not cattle counts.
class DairyCenter(Base):
    __tablename__ = 'dairy_centers'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    code = Column(String(32), nullable=False)
    name = Column(String(120), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    __table_args__ = (UniqueConstraint('dairy_id', 'code', name='uq_dairy_center_code'),)

class CenterCollector(Base):
    __tablename__ = 'center_collectors'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    center_id = Column(Integer, ForeignKey('dairy_centers.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id', 'user_id', name='uq_collector_single_center'),
                      Index('ix_center_collectors_center','dairy_id','center_id'))

class CenterFarmer(Base):
    __tablename__ = 'center_farmers'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    center_id = Column(Integer, ForeignKey('dairy_centers.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id', 'farmer_id', name='uq_farmer_single_center'),
                      Index('ix_center_farmers_center','dairy_id','center_id','farmer_id'))

class FarmerMasterProfile(Base):
    __tablename__ = 'farmer_master_profiles'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    govt_farmer_id = Column(String(70), nullable=True)
    milk_category = Column(String(12), nullable=False, default='COW1')
    bachat_per_litre = Column(Numeric(10,3), nullable=False, default=0)
    # These columns already exist in migration b49d2a77c233; older model omitted them.
    annual_interest_rate = Column(Numeric(8,4), nullable=True)  # legacy annual override; never interpreted as per-term
    term_interest_rate = Column(Numeric(8,4), nullable=True)  # advance interest percentage per billing term
    financial_effective_from = Column(Date, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    pan_encrypted = Column(Text, nullable=True)
    aadhaar_encrypted = Column(Text, nullable=True)  # Full 12 digits encrypted; never returned to clients.
    aadhaar_last4 = Column(String(4), nullable=True)
    verified = Column(Boolean, nullable=False, default=False)
    __table_args__ = (UniqueConstraint('dairy_id','farmer_id',name='uq_farmer_profile'),
                      CheckConstraint("milk_category IN ('COW1','COW2','BUFFALO')",name='ck_farmer_category'),
                      CheckConstraint('bachat_per_litre >= 0',name='ck_farmer_bachat'))

class FarmerAnamatRule(Base):
    __tablename__ = 'farmer_anamat_rules'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    effective_from = Column(Date, nullable=False)
    per_litre = Column(Numeric(10,3), nullable=False)
    __table_args__ = (
        UniqueConstraint('dairy_id','farmer_id','effective_from',name='uq_farmer_anamat_date'),
        CheckConstraint('per_litre >= 0',name='ck_farmer_anamat_rate'),
    )


class FarmerCowId(Base):
    __tablename__ = 'farmer_cow_ids'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    cow_id = Column(String(70), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','farmer_id','cow_id',name='uq_farmer_cow_id'),)

class DairyBankBranch(Base):
    __tablename__ = 'dairy_bank_branches'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    bank_name = Column(String(120), nullable=False)
    branch_name = Column(String(120), nullable=False, default='')
    ifsc = Column(String(11), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','ifsc',name='uq_dairy_bank_branch_ifsc'),
                      Index('ix_bank_branch_lookup','dairy_id','bank_name','branch_name'))


class BankDirectoryBranch(Base):
    """Shared public bank routing metadata, never tenant account details."""
    __tablename__ = 'bank_directory_branches'
    ifsc = Column(String(11), primary_key=True)
    bank_name = Column(String(120), nullable=False)
    branch_name = Column(String(120), nullable=False)
    bank_key = Column(String(120), nullable=False)
    source = Column(String(255), nullable=False)


class DairyBankDirectoryState(Base):
    __tablename__ = 'dairy_bank_directory_states'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)


# V3.9: platform billing is isolated from tenant membership and from dairy ledger.
class PlatformAdministrator(Base):
    __tablename__ = 'platform_administrators'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, unique=True)
    active = Column(Boolean, nullable=False, default=True)


class PlatformConfiguration(Base):
    __tablename__ = 'platform_configuration'
    id = Column(Integer, primary_key=True)
    bank_details_encrypted = Column(Text, nullable=True)
    updated_by = Column(Integer, ForeignKey('users.id'), nullable=True)


class PlatformDairyPricing(Base):
    __tablename__ = 'platform_dairy_pricing'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    effective_from = Column(Date, nullable=False)
    farmer_term_fee = Column(Numeric(12, 2), nullable=False, default=0)
    owner_term_fee = Column(Numeric(12, 2), nullable=False, default=0)
    collection_cycle = Column(String(10), nullable=False, default='LEGACY', server_default='LEGACY')
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    accepted_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('dairy_id','effective_from', name='uq_platform_dairy_fee_date'),
        CheckConstraint('farmer_term_fee >= 0 AND owner_term_fee >= 0',name='ck_platform_dairy_fees'),)


class PlatformFarmerFee(Base):
    __tablename__ = 'platform_farmer_fees'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    effective_from = Column(Date, nullable=False)
    fee = Column(Numeric(12, 2), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    accepted_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','customer_id','effective_from',name='uq_platform_farmer_fee_date'),
        CheckConstraint('fee >= 0',name='ck_platform_farmer_fee'),)


class FarmerMilkDifference(Base):
    __tablename__ = 'farmer_milk_differences'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    effective_from = Column(Date, nullable=False)
    per_litre = Column(Numeric(10, 4), nullable=False)  # signed: + farmer bonus, - deduction
    note = Column(String(255), nullable=False, default='')
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','customer_id','effective_from',name='uq_farmer_difference_date'),)


class FarmerLitreGhasara(Base):
    """Effective-dated, opt-in milk shrinkage deduction; zero disables it."""
    __tablename__ = 'farmer_litre_ghasara'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    effective_from = Column(Date, nullable=False)
    base_litres = Column(Numeric(10, 3), nullable=False)
    deduction_litres = Column(Numeric(10, 3), nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (
        UniqueConstraint('dairy_id','customer_id','effective_from',name='uq_farmer_ghasara_date'),
        CheckConstraint('base_litres > 0 AND deduction_litres >= 0 AND deduction_litres < base_litres',
                        name='ck_farmer_ghasara_ratio'),
    )


class AnnualMilkRebate(Base):
    __tablename__ = 'annual_milk_rebates'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    per_litre = Column(Numeric(10, 4), nullable=False)
    payout_start = Column(Date, nullable=False)
    payout_end = Column(Date, nullable=False)
    litres_snapshot = Column(Numeric(14, 3), nullable=True)
    amount_snapshot = Column(Numeric(14, 2), nullable=True)
    status = Column(String(12), nullable=False, default='DRAFT')
    approved_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','customer_id','year',name='uq_annual_rebate_once'),
       CheckConstraint('per_litre >= 0',name='ck_annual_rebate_rate'),)


class PlatformFeeAllocation(Base):
    __tablename__ = 'platform_fee_allocations'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    bill_id = Column(Integer, ForeignKey('customer_bills.id'), nullable=False, unique=True)
    period_id = Column(Integer, ForeignKey('billing_periods.id'), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (CheckConstraint('amount > 0',name='ck_platform_fee_allocation_positive'),)


class PlatformSubscriptionInvoice(Base):
    __tablename__ = 'platform_subscription_invoices'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    period_id = Column(Integer, ForeignKey('billing_periods.id'), nullable=False, unique=True)
    amount = Column(Numeric(12, 2), nullable=False)
    status = Column(String(16), nullable=False, default='DUE')
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (CheckConstraint('amount > 0',name='ck_platform_invoice_positive'),)


# V3.13: every approved milk row can fund at most one bonus, regardless of label.
class MilkBonusAward(Base):
    __tablename__ = 'milk_bonus_awards'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    kind = Column(String(16), nullable=False)  # YEAR_END or SPECIAL
    description = Column(String(160), nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    payout_start = Column(Date, nullable=False)
    payout_end = Column(Date, nullable=False)
    per_litre = Column(Numeric(10,4), nullable=False)
    litres_snapshot = Column(Numeric(14,3), nullable=True)
    amount_snapshot = Column(Numeric(14,2), nullable=True)
    deferred_amount_snapshot = Column(Numeric(14,2), nullable=True)  # liability settled by the award; never the payout itself
    status = Column(String(12), nullable=False, default='DRAFT')
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    approved_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        CheckConstraint("kind IN ('YEAR_END','SPECIAL')", name='ck_bonus_kind'),
        CheckConstraint("status IN ('DRAFT','APPROVED')", name='ck_bonus_status'),
        CheckConstraint('per_litre >= 0 AND period_end >= period_start AND payout_end >= payout_start', name='ck_bonus_dates_rate'),
    )


class MilkBonusAllocation(Base):
    __tablename__ = 'milk_bonus_allocations'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    award_id = Column(Integer, ForeignKey('milk_bonus_awards.id'), nullable=False, index=True)
    scan_row_id = Column(Integer, ForeignKey('scan_rows.id'), nullable=False)
    litres_snapshot = Column(Numeric(14,3), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','scan_row_id',name='uq_bonus_milk_once'),
                      CheckConstraint('litres_snapshot > 0',name='ck_bonus_litres_positive'))


class DairyBroadcast(Base):
    __tablename__ = 'dairy_broadcasts'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    message = Column(String(1000), nullable=False)
    center_id = Column(Integer, ForeignKey('dairy_centers.id'), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DairyBroadcastRecipient(Base):
    __tablename__ = 'dairy_broadcast_recipients'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    broadcast_id = Column(Integer, ForeignKey('dairy_broadcasts.id'), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False, index=True)
    __table_args__ = (UniqueConstraint('broadcast_id','farmer_id',name='uq_broadcast_recipient'),)


class CollectorOtpChallenge(Base):
    __tablename__ = 'collector_otp_challenges'
    id = Column(String(64), primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    code_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# V3.32: staff salary is a separate payable. A worker may also link to a farmer,
# but neither payroll nor the salary bank file modifies that farmer's milk ledger.
class DairyWorker(Base):
    __tablename__ = 'dairy_workers'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    employee_code = Column(String(30), nullable=False)
    full_name = Column(String(120), nullable=False)
    role = Column(String(80), nullable=False, default='WORKER')
    phone = Column(String(20), nullable=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=True)
    collector_user_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    monthly_salary = Column(Numeric(12, 2), nullable=False)
    bank_details_encrypted = Column(Text, nullable=True)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','employee_code',name='uq_dairy_worker_code'),
        CheckConstraint('monthly_salary >= 0',name='ck_worker_salary_nonnegative'),)


class SalaryRun(Base):
    __tablename__ = 'salary_runs'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    status = Column(String(12), nullable=False, default='DRAFT')
    payment_date = Column(Date, nullable=True)
    debit_snapshot_encrypted = Column(Text, nullable=True)
    automatic_routing = Column(Boolean, nullable=True)
    finalized_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','year','month',name='uq_salary_month'),
        CheckConstraint('month BETWEEN 1 AND 12',name='ck_salary_month'),
        CheckConstraint("status IN ('DRAFT','FINALIZED')",name='ck_salary_status'),)


class SalaryLine(Base):
    __tablename__ = 'salary_lines'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    run_id = Column(Integer, ForeignKey('salary_runs.id'), nullable=False, index=True)
    worker_id = Column(Integer, ForeignKey('dairy_workers.id'), nullable=False)
    worker_name_snapshot = Column(String(120), nullable=False)
    worker_code_snapshot = Column(String(30), nullable=False)
    role_snapshot = Column(String(80), nullable=False)
    base_salary = Column(Numeric(12,2), nullable=False)
    allowance = Column(Numeric(12,2), nullable=False, default=0)
    deduction = Column(Numeric(12,2), nullable=False, default=0)
    net_salary = Column(Numeric(12,2), nullable=False)
    bank_snapshot_encrypted = Column(Text, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    __table_args__ = (UniqueConstraint('run_id','worker_id',name='uq_salary_run_worker'),
        CheckConstraint('net_salary >= 0 AND deduction >= 0 AND allowance >= 0',name='ck_salary_line_values'),)


# V3 milk can be awarded once, just like an approved legacy ScanRow.
class MilkBonusV3Allocation(Base):
    __tablename__ = 'milk_bonus_v3_allocations'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    award_id = Column(Integer, ForeignKey('milk_bonus_awards.id'), nullable=False, index=True)
    collection_id = Column(Integer, ForeignKey('v3_milk_collections.id'), nullable=False)
    litres_snapshot = Column(Numeric(14,3), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','collection_id',name='uq_bonus_v3_milk_once'),
        CheckConstraint('litres_snapshot > 0',name='ck_bonus_v3_litres'),)


class StaffActivationInvite(Base):
    """One-use, short-lived WhatsApp activation tokens; never store raw token/code."""
    __tablename__ = 'staff_activation_invites'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    role = Column(String(20), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    code_hash = Column(String(64), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


    __table_args__ = (Index('ix_staff_activation_dairy', 'dairy_id'), Index('ix_staff_activation_user', 'user_id'))


class StaffPinState(Base):
    """Database-backed PIN lockout shared by API workers and restarts."""
    __tablename__ = 'staff_pin_states'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, unique=True)
    pin_enabled_at = Column(DateTime(timezone=True), nullable=False)
    failed_attempts = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index('ix_staff_pin_user', 'user_id'),)


class PlatformRemittance(Base):
    __tablename__ = 'platform_remittances'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    period_id = Column(Integer, ForeignKey('billing_periods.id'), nullable=False, unique=True)
    cycle_end = Column(Date, nullable=False)
    farmer_amount = Column(Numeric(12,2), nullable=False)
    owner_amount = Column(Numeric(12,2), nullable=False)
    export_id = Column(Integer, ForeignKey('bank_payment_exports.id'), index=True)
    paid_at = Column(DateTime(timezone=True))
    payment_reference = Column(String(120))
    __table_args__ = (CheckConstraint('farmer_amount >= 0 AND owner_amount >= 0', name='ck_remittance_amounts'),)


class SettlementCreditDraft(Base):
    __tablename__ = 'settlement_credit_drafts'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    kind = Column(String(12), nullable=False)
    value = Column(Numeric(14,4), nullable=False)
    eligible_litres_snapshot = Column(Numeric(14,4), nullable=True)
    source_start = Column(Date, nullable=True)
    source_end = Column(Date, nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','customer_id','start_date','end_date','kind',name='uq_settlement_credit_draft'),)


class MilkSyncReceipt(Base):
    """Only batch operations need a durable original acknowledgement."""
    __tablename__ = 'milk_sync_receipts'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)
    request_id = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    result = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ReportJob(Base):
    __tablename__ = 'report_jobs'
    id = Column(String(36), primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    role = Column(String(20), nullable=False)
    kind = Column(String(30), nullable=False)
    parameters = Column(JSON, nullable=False)
    status = Column(String(12), nullable=False, default='PENDING')
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    claim_id = Column(String(36), nullable=True)
    error = Column(String(200), nullable=True)
    output = Column(LargeBinary, nullable=True)
    media_type = Column(String(100), nullable=True)
    disposition = Column(String(240), nullable=True)


class DeviceAuthSession(Base):
    """Revocable role-scoped server session; only refresh digests are stored."""
    __tablename__ = 'device_auth_sessions'
    id = Column(String(36), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    role = Column(String(20), nullable=False)
    password_version = Column(String(64), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    previous_hash = Column(String(64), nullable=True, index=True)
    rotated_at = Column(DateTime(timezone=True), nullable=True)
    idle_until = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class AppInstallHandoff(Base):
    """Short-lived single-use installation bridge, never the original invite."""
    __tablename__ = 'app_install_handoffs'
    id = Column(Integer, primary_key=True)
    role = Column(String(20), nullable=False)
    staff_invite_id = Column(Integer, ForeignKey('staff_activation_invites.id'), nullable=True, index=True)
    farmer_invite_id = Column(Integer, ForeignKey('farmer_invites.id'), nullable=True, index=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    code_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)

# v486: operational milk-supply roster; deliberately independent of accounts.
class MilkSupplyRule(Base):
    __tablename__ = 'milk_supply_rules'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), primary_key=True)
    effective_from = Column(Date, primary_key=True)
    status = Column(String(12), nullable=False)
    morning = Column(Boolean, nullable=False, default=True)
    evening = Column(Boolean, nullable=False, default=True)
    __table_args__ = (CheckConstraint("status IN ('ACTIVE','PAUSED','LEFT')", name='ck_milk_supply_status'),)


class MilkNoSupply(Base):
    __tablename__ = 'milk_no_supply'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), primary_key=True)
    collection_date = Column(Date, primary_key=True)
    shift = Column(String(8), primary_key=True)
    __table_args__ = (CheckConstraint("shift IN ('morning','evening')", name='ck_no_supply_shift'),)


class RegisterMilkUndo(Base):
    __tablename__ = 'register_milk_undo'
    token = Column(String(36), primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    snapshot = Column(JSON, nullable=False)


# v488: business policy is data. Existing milk/ledger/bill records are not migrated
# or reinterpreted. Immutable published versions are referenced in bill snapshots.
class DairyRuleVersion(Base):
    __tablename__ = 'dairy_rule_versions'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    rule_key = Column(String(36), nullable=False)
    revision = Column(Integer, nullable=False)
    effective_from = Column(Date, nullable=False)
    status = Column(String(12), nullable=False, default='DRAFT')
    definition = Column(JSON, nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    approved_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    __table_args__ = (
        UniqueConstraint('dairy_id', 'rule_key', 'revision', name='uq_dairy_rule_revision'),
        Index('ix_dairy_rule_effective', 'dairy_id', 'status', 'effective_from'),
        CheckConstraint("status IN ('DRAFT','ACTIVE','DISCARDED')", name='ck_dairy_rule_status'),
    )


class DairyRuleGroup(Base):
    __tablename__ = 'dairy_rule_groups'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','name', name='uq_dairy_rule_group'),)


class DairyRuleAssignment(Base):
    __tablename__ = 'dairy_rule_assignments'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    group_id = Column(Integer, ForeignKey('dairy_rule_groups.id'), nullable=True)
    effective_from = Column(Date, nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','farmer_id','effective_from',name='uq_dairy_rule_assignment'),
                      Index('ix_dairy_rule_assignment_lookup','dairy_id','farmer_id','effective_from'))


class DairyRuleOverride(Base):
    __tablename__ = 'dairy_rule_overrides'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    rule_key = Column(String(36), nullable=False)
    effective_from = Column(Date, nullable=False)
    settings = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','farmer_id','rule_key','effective_from',name='uq_dairy_rule_override'),
                      Index('ix_dairy_rule_override_lookup','dairy_id','farmer_id','effective_from'))


class DairyRuleAccountEvent(Base):
    __tablename__ = 'dairy_rule_account_events'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    rule_key = Column(String(36), nullable=False)
    bill_id = Column(Integer, ForeignKey('customer_bills.id'), nullable=True)
    event_date = Column(Date, nullable=False)
    kind = Column(String(24), nullable=False)
    amount = Column(Numeric(14,2), nullable=False)
    reference = Column(String(90), nullable=False)
    __table_args__ = (
        UniqueConstraint('dairy_id','reference',name='uq_dairy_rule_account_ref'),
        Index('ix_dairy_rule_account_lookup','dairy_id','farmer_id','rule_key','event_date'),
        CheckConstraint('amount > 0',name='ck_dairy_rule_account_amount'),
    )


class DairyRuleRelease(Base):
    __tablename__ = 'dairy_rule_releases'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    rule_key = Column(String(36), nullable=False)
    term_start = Column(Date, nullable=False)
    term_end = Column(Date, nullable=False)
    amount = Column(Numeric(14,2), nullable=False)
    posted_bill_id = Column(Integer, ForeignKey('customer_bills.id'), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (UniqueConstraint('dairy_id','farmer_id','rule_key','term_start','term_end',name='uq_dairy_rule_release'),
                      CheckConstraint('amount >= 0 AND term_end >= term_start',name='ck_dairy_rule_release'))


class DairyRuleAccess(Base):
    __tablename__ = 'dairy_rule_access'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)
    support_until = Column(Date, nullable=True)
    ui_settings = Column(JSON, nullable=True)  # legacy display preferences
    onboarding = Column(JSON, nullable=True)  # NULL means legacy dairy; no activation gate


class DairyRulePresentation(Base):
    __tablename__ = 'dairy_rule_presentations'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    effective_from = Column(Date, nullable=False)
    settings = Column(JSON, nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    __table_args__ = (Index('ix_dairy_rule_presentation_date','dairy_id','effective_from'),)


def _immutable_rule_account(_mapper, _connection, target):
    raise ValueError(f'Rule account events are immutable (event {target.id})')

event.listen(DairyRuleAccountEvent, 'before_update', _immutable_rule_account)
event.listen(DairyRuleAccountEvent, 'before_delete', _immutable_rule_account)

class DairyKapatVersion(Base):
    """Approved basic-policy revisions; never overwrite historical configuration."""
    __tablename__ = 'dairy_kapat_versions'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    effective_from = Column(Date, nullable=False)
    definition = Column(JSON, nullable=False)
    approved_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    approval_note = Column(String(500), nullable=False)
    __table_args__ = (Index('ix_dairy_kapat_date', 'dairy_id', 'effective_from', 'id'),)


class DairyKapatFarmerCarry(Base):
    """First managed term's inherited legacy Anamat rates; never used by legacy bills."""
    __tablename__ = 'dairy_kapat_farmer_carry'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), primary_key=True)
    effective_from = Column(Date, primary_key=True)
    cow_rate = Column(Numeric(12,4), nullable=False)
    buffalo_rate = Column(Numeric(12,4), nullable=False)

class FarmerTermKapat(Base):
    """Versioned owner overrides; None preserves the original loan agreement."""
    __tablename__ = 'farmer_term_kapat'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)
    farmer_id = Column(Integer, ForeignKey('customers.id'), primary_key=True)
    effective_from = Column(Date, primary_key=True)
    annual_interest_rate = Column(Numeric(8,4), nullable=True)
    use_dairy_interest = Column(Boolean, nullable=False, default=False)
    installment_total = Column(Numeric(12,2), nullable=True)

# V501 bank file workflow. Independent of finalized bill/ledger state.
class BankPayoutProfile(Base):
    __tablename__ = 'bank_payout_profiles'
    dairy_id = Column(Integer, ForeignKey('dairies.id'), primary_key=True)
    bank = Column(String(12), nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)
    template = Column(JSON, nullable=False)
    validation_note = Column(String(255), nullable=False, default='')
    updated_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BankPayoutBatch(Base):
    __tablename__ = 'bank_payout_batches'
    id = Column(Integer, primary_key=True)
    dairy_id = Column(Integer, ForeignKey('dairies.id'), nullable=False)
    source_kind = Column(String(12), nullable=False)
    source_id = Column(Integer, nullable=False)
    bank = Column(String(12), nullable=False)
    payment_date = Column(Date, nullable=False)
    template = Column(JSON, nullable=False)
    filename = Column(String(160), nullable=False)
    file_sha256 = Column(String(64), nullable=False)
    file_encrypted = Column(Text, nullable=False)
    export_id = Column(Integer, ForeignKey('bank_payment_exports.id'), nullable=True)
    parent_id = Column(Integer, ForeignKey('bank_payout_batches.id'), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    downloaded_at = Column(DateTime(timezone=True))
    submitted_at = Column(DateTime(timezone=True))
    __table_args__ = (Index('ix_payout_dairy_source', 'dairy_id', 'source_kind', 'source_id'),
                      Index('uq_payout_root', 'dairy_id', 'source_kind', 'source_id', unique=True,
                            postgresql_where=text('parent_id IS NULL'), sqlite_where=text('parent_id IS NULL')),
                      CheckConstraint("source_kind IN ('FARMER','SALARY')", name='ck_payout_source'))


class BankPayoutRow(Base):
    __tablename__ = 'bank_payout_rows'
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey('bank_payout_batches.id'), nullable=False, index=True)
    obligation = Column(String(80), nullable=False)
    farmer_id = Column(Integer, ForeignKey('customers.id'), nullable=True)
    code = Column(String(40), nullable=False)
    name = Column(String(160), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    reference = Column(String(24), nullable=False, unique=True)
    details_encrypted = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default='GENERATED')
    # Unverified owner-reported exception; never a bank failure or retry authorization.
    owner_failed_at = Column(DateTime(timezone=True), nullable=True)
    utr = Column(String(120), nullable=True)
    reason = Column(String(255), nullable=True)
    previous_id = Column(Integer, ForeignKey('bank_payout_rows.id'), nullable=True, unique=True)
    __table_args__ = (UniqueConstraint('batch_id','obligation',name='uq_payout_batch_obligation'),
                      CheckConstraint('amount > 0', name='ck_payout_amount'),
                      CheckConstraint("status IN ('GENERATED','SUBMITTED','OWNER_CONFIRMED','PAID','FAILED')", name='ck_payout_status'))
