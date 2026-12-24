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
