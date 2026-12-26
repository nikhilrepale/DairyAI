"""Cookie fallback is selection only: normal server checks still authorize."""
import unittest
from types import SimpleNamespace
from app.services.farmer_session_credentials import (
    ROOT_COOKIE, SCOPED_COOKIE, select_farmer_credential,
)


class FarmerCredentialTests(unittest.TestCase):
    def setUp(self):
        self.active = SimpleNamespace(revoked_at=None, expires_at=365)
        self.revoked = SimpleNamespace(revoked_at=1, expires_at=365)
        self.expired = SimpleNamespace(revoked_at=None, expires_at=0)
        self.rows = {'active': self.active, 'revoked': self.revoked, 'expired': self.expired}

    def choose(self, cookies):
        return select_farmer_credential(cookies, self.rows.get)

    def test_missing_and_unknown_root_recover_with_verified_scoped_credential(self):
        for primary in (None, 'old', 'x'*129):
            with self.subTest(primary=primary):
                self.assertEqual(self.choose({ROOT_COOKIE:primary, SCOPED_COOKIE:'active'}),
                                 (self.active, SCOPED_COOKIE, None))

    def test_known_root_is_authoritative_even_if_denied(self):
        for key in ('revoked', 'expired'):
            self.assertEqual(self.choose({ROOT_COOKIE:key, SCOPED_COOKIE:'active'}),
                             (self.rows[key], ROOT_COOKIE, None))

    def test_primary_valid_preferred_and_no_second_lookup(self):
        def lookup(raw):
            self.assertEqual(raw, 'active')
            return self.active
        self.assertEqual(select_farmer_credential(
            {ROOT_COOKIE:'active',SCOPED_COOKIE:'revoked'},lookup),
            (self.active,ROOT_COOKIE,None))

    def test_missing_credentials_cannot_authenticate(self):
        self.assertEqual(self.choose({}),(None,None,'missing_cookie'))
        self.assertEqual(self.choose({ROOT_COOKIE:'unknown',SCOPED_COOKIE:'invalid'}),
                         (None,None,'unknown_cookie'))


if __name__ == '__main__':
    unittest.main()
