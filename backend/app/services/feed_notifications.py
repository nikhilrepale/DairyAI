"""Farmer-scoped feed messages and durable Firebase outbox.

Must be called inside the explicit owner receipt-send or correction transaction,
before commit. New sales do not emit a notification until sent.
"""
from ..models import V3Notification, V3OutboxEvent


def notify_feed(db, context, farmer_id, sale_id, event_type, title, message):
    note = V3Notification(dairy_id=context.dairy.id, farmer_id=farmer_id,
                          collection_id=None, feed_sale_id=sale_id,
                          kind=event_type, title=title[:160], message=message[:300])
    db.add(note)
    db.flush()
    db.add(V3OutboxEvent(dairy_id=context.dairy.id, notification_id=note.id,
                         event_type=event_type))
    return note


def feed_payment_description(sale):
    if not sale.paid_amount:
        return f"दूध बिलातून कपात ₹{sale.bill_amount}"
    method = {"CASH": "रोख", "UPI": "UPI"}.get(sale.payment_mode, "")
    return f"₹{sale.paid_amount} {method + " " if method else ""}जमा; बिलातून कपात ₹{sale.bill_amount}"


def notify_feed_sale(db, sale):
    # Same transaction as inventory and ledger. Idempotent sale replay returns
    # before this point. No notification can escape a rolled-back sale.
    summary = ", ".join(f"{item.product.product_name} {item.quantity} {item.product.unit}" for item in sale.items)
    from ..models import V3Notification, V3OutboxEvent
    note = V3Notification(dairy_id=sale.dairy_id, farmer_id=sale.customer_id,
                          collection_id=None, feed_sale_id=sale.id, kind="FEED_SALE",
                          title="पशुखाद्य विक्री नोंदली",
                          message=f"{sale.sale_date} | {feed_payment_description(sale)} | {summary}"[:300])
    db.add(note)
    db.flush()
    db.add(V3OutboxEvent(dairy_id=sale.dairy_id, notification_id=note.id, event_type="FEED_SALE"))
    sale.notice_state = "SENT"
