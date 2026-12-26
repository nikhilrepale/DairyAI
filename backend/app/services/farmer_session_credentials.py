"""Choose from the two pre-existing HttpOnly farmer session cookies.

A *known* root credential is authoritative, including if it is expired or
revoked. A missing/unknown root can be repaired from the scoped credential,
but only by the caller's normal database-backed account verification.
"""
ROOT_COOKIE = 'dairyai_farmer_device'
SCOPED_COOKIE = 'dairyai_farmer_refresh'


def select_farmer_credential(cookies, lookup):
    supplied = False
    for name in (ROOT_COOKIE, SCOPED_COOKIE):
        raw = cookies.get(name)
        if not raw:
            continue
        supplied = True
        if len(raw) > 128:
            continue
        row = lookup(raw)
        if row is not None:
            return row, name, None
    return None, None, 'unknown_cookie' if supplied else 'missing_cookie'
