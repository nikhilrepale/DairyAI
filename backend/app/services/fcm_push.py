"""Explicit, separately deployed FCM push worker; in-app inbox is authoritative.

Run once: python -m app.services.fcm_push --once
Run one long-lived worker: python -m app.services.fcm_push --loop
Do NOT launch per Uvicorn process. Pending messages remain in PostgreSQL.
"""
import argparse
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from sqlalchemy import exists, select, func
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import (DairyPushReceipt, DairyPushToken, V3Notification,
                      V3OutboxEvent)

log = logging.getLogger(__name__)


def push_config():
    try:
        public = json.loads(os.getenv('FIREBASE_WEB_CONFIG_JSON', '{}'))
    except (ValueError, TypeError):
        public = {}
    fields = ('apiKey', 'appId', 'messagingSenderId', 'projectId')
    # Client app needs these public values; never send a service-account key.
    config = {k: str(public.get(k) or '') for k in (
        'apiKey', 'appId', 'messagingSenderId', 'projectId', 'authDomain', 'storageBucket') if public.get(k)}
    vapid = os.getenv('FIREBASE_VAPID_PUBLIC_KEY', '').strip()
    ready = all(config.get(k) for k in fields) and bool(vapid)
    return {'enabled': ready, 'firebase': config if ready else {},
            'vapid_public_key': vapid if ready else ''}


def register_push_token(db: Session, dairy_id: int, farmer_id: int, user_id: int, token: str):
    """Binding is always derived from authenticated membership, never request-supplied IDs."""
    if not 40 <= len(token) <= 512:
        raise ValueError('FCM registration token length is invalid')
    current = db.query(DairyPushToken).filter_by(token=token).first()
    if current:
        current.dairy_id, current.farmer_id, current.user_id = dairy_id, farmer_id, user_id
        current.updated_at = datetime.now(timezone.utc)
    else:
        db.add(DairyPushToken(dairy_id=dairy_id, farmer_id=farmer_id,
                              user_id=user_id, token=token))
    db.commit()


def service_credentials_available() -> bool:
    """Check secret presence without exposing it to the browser or logs."""
    path = os.getenv('FIREBASE_SERVICE_ACCOUNT_PATH', '').strip()
    if path and os.path.isfile(path):
        return True
    raw = os.getenv('FIREBASE_SERVICE_ACCOUNT_JSON', '').strip()
    if not raw:
        return False
    try:
        parsed = json.loads(raw)
        return isinstance(parsed, dict) and all(parsed.get(k) for k in
            ('project_id', 'client_email', 'private_key'))
    except (ValueError, TypeError):
        return False


def _firebase():
    import firebase_admin
    from firebase_admin import credentials, messaging
    if not firebase_admin._apps:
        key_path = os.getenv('FIREBASE_SERVICE_ACCOUNT_PATH', '').strip()
        if key_path and os.path.isfile(key_path):
            firebase_admin.initialize_app(credentials.Certificate(key_path))
        elif service_credentials_available():
            firebase_admin.initialize_app(credentials.Certificate(
                json.loads(os.environ['FIREBASE_SERVICE_ACCOUNT_JSON'])))
        else:
            raise RuntimeError('Configure FIREBASE_SERVICE_ACCOUNT_PATH or FIREBASE_SERVICE_ACCOUNT_JSON')
    public_url = (os.getenv('DAIRYAI_PUBLIC_URL') or
                  os.getenv('PUBLIC_APP_BASE_URL') or '').rstrip('/')
    if not public_url.startswith('https://'):
        raise RuntimeError('DAIRYAI_PUBLIC_URL or PUBLIC_APP_BASE_URL must be the public HTTPS origin')
    return messaging, public_url


def _farmer_push_message(messaging, public_url, note, token):
    """Brand browser notifications and preserve the PWA-scoped entry link."""
    link = public_url + '/farmer/?' + urlencode({'inbox': '1', 'notice': note.id})
    icon = public_url + '/icons/icon-192.png'
    title = str(note.title or 'नवीन सूचना')
    if not title.startswith('माझी डेअरी'):
        title = 'माझी डेअरी · ' + title
    return messaging.Message(
        token=token,
        notification=messaging.Notification(title=title, body=note.message),
        webpush=messaging.WebpushConfig(
            notification=messaging.WebpushNotification(
                title=title, body=note.message, icon=icon, badge=icon,
                tag=f'dairyai-farmer-{note.id}', language='mr',
                data={'url': link, 'notice_id': str(note.id)}),
            fcm_options=messaging.WebpushFCMOptions(link=link)),
        data={'kind': str(note.kind), 'notification_id': str(note.id)})


def send_outbox_batch(limit=100):
    """Send only messages from the last 10 days, recording success per device.

    Exactly one worker process is recommended. PostgreSQL row locks prevent
    concurrent workers from selecting the same outbox rows during dispatch.
    """
    messaging, public_url = _firebase()
    cutoff = datetime.now(timezone.utc) - timedelta(days=10)
    db = SessionLocal()
    delivered = 0
    try:
        has_device = exists(select(DairyPushToken.id).where(
            DairyPushToken.dairy_id == V3Notification.dairy_id,
            DairyPushToken.farmer_id == V3Notification.farmer_id))
        pending = (db.query(V3OutboxEvent)
                   .join(V3Notification, V3Notification.id == V3OutboxEvent.notification_id)
                   .filter(V3OutboxEvent.delivered_at.is_(None),
                           V3Notification.created_at >= cutoff, has_device)
                   .order_by(V3OutboxEvent.id.asc())
                   .with_for_update(skip_locked=True).limit(limit).all())
        for event in pending:
            note = db.query(V3Notification).filter_by(
                id=event.notification_id, dairy_id=event.dairy_id).first()
            if not note:
                continue
            tokens = db.query(DairyPushToken).filter_by(
                dairy_id=note.dairy_id, farmer_id=note.farmer_id).all()
            success = True
            for token in tokens:
                sent = db.query(DairyPushReceipt.id).filter_by(
                    notification_id=note.id, token_id=token.id).first()
                if sent:
                    continue
                try:
                    messaging.send(_farmer_push_message(messaging, public_url, note, token.token))
                    db.add(DairyPushReceipt(notification_id=note.id, token_id=token.id))
                    db.flush()
                    delivered += 1
                except Exception as exc:
                    # Invalid/unregistered devices must not block all other devices.
                    if type(exc).__name__ in ('UnregisteredError', 'SenderIdMismatchError'):
                        db.delete(token)
                        db.flush()
                        log.info('Discarded invalid FCM registration on notification %s', note.id)
                    else:
                        success = False
                        log.exception('FCM delivery failed notification_id=%s', note.id)
            event.attempts = (event.attempts or 0) + 1
            if success:
                event.delivered_at = datetime.now(timezone.utc)
            db.commit()
        return delivered
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description='DairyAI Firebase push delivery worker')
    parser.add_argument('--once', action='store_true', help='process one batch and exit')
    parser.add_argument('--loop', action='store_true', help='keep running every few seconds')
    parser.add_argument('--interval', type=int, default=5)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    if not args.loop:
        print(f'FCM delivered to {send_outbox_batch()} device(s)')
        return
    while True:
        try:
            count = send_outbox_batch()
            if count:
                log.info('FCM sent to %d devices', count)
        except Exception:
            log.exception('FCM worker will retry after next interval')
        time.sleep(max(2, min(args.interval, 120)))


if __name__ == '__main__':
    main()
