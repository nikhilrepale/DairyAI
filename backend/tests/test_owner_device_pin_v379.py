"""Owner PIN unlock must work with no browser-side account identity."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request, Response

from app.routes import auth
from app.services.staff_device_hint import set_device_hint


def _actor(monkeypatch):
    monkeypatch.setenv('JWT_SECRET_KEY', 'owner-pin-only-test-secret-at-least-32-chars')
    user = SimpleNamespace(id=15, name='Owner', phone='9876543210', email=None,
                           password_hash='hashed-pin', active=True)
    dairy = SimpleNamespace(id=42, name='Demo Dairy', dairy_code='DC42', active=True)
    member = SimpleNamespace(user_id=15, dairy_id=42, role='OWNER', active=True)
    class Query:
        def filter(self, *_args):
            return self

        def filter_by(self, **_kwargs):
            return self

        def first(self):
            return member

    class DB:
        def get(self, model, identifier):
            return user if model is auth.User and identifier == user.id else (
                dairy if model is auth.Dairy and identifier == dairy.id else None)

        def add(self, row):
            self.session = row

        def commit(self):
            pass

        def query(self, *_args):
            return Query()

    response = Response()
    set_device_hint(response, 'owner', user, dairy)
    cookie = response.headers['set-cookie'].split(';', 1)[0]
    request = Request({'type': 'http', 'method': 'POST',
                       'headers': [(b'cookie', cookie.encode())]})
    monkeypatch.setattr(auth.device_sessions, 'create_access_token', lambda *_args, **_kw: 'test-token')
    return DB(), user, request


def test_owner_cookie_and_four_digit_pin_unlock_without_identifier(monkeypatch):
    db, user, request = _actor(monkeypatch)
    attempts = []
    monkeypatch.setattr(auth, 'verify_staff_credential',
                        lambda _db, actor, pin: attempts.append((actor.id, pin)) or pin == '2580')
    response = Response()
    session = auth.owner_device_pin_login(auth.DevicePinIn(pin='2580'), request, response, db)
    assert session['role'] == 'OWNER'
    assert session['dairy']['dairy_code'] == 'DC42'
    assert session['access_token'] == 'test-token'
    assert attempts == [(user.id, '2580')]
    assert response.headers['cache-control'] == 'no-store'
    assert 'HttpOnly' in response.headers['set-cookie']


def test_owner_cookie_is_not_enough_without_correct_pin(monkeypatch):
    db, _, request = _actor(monkeypatch)
    monkeypatch.setattr(auth, 'verify_staff_credential', lambda *_args: False)
    with pytest.raises(HTTPException) as error:
        auth.owner_device_pin_login(auth.DevicePinIn(pin='1111'), request, Response(), db)
    assert error.value.status_code == 401


def test_owner_missing_device_cookie_requires_one_time_pairing(monkeypatch):
    db, _, _ = _actor(monkeypatch)
    blank = Request({'type': 'http', 'method': 'POST', 'headers': []})
    with pytest.raises(HTTPException) as error:
        auth.owner_device_pin_login(auth.DevicePinIn(pin='2580'), blank, Response(), db)
    assert error.value.status_code == 404


def test_pin_input_rejects_non_digits_and_short_pin():
    from pydantic import ValidationError
    for wrong in ('123', '12345', 'abcd', '1234567'):
        with pytest.raises(ValidationError):
            auth.DevicePinIn(pin=wrong)
