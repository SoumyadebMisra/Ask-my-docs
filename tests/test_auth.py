import unittest

from askmydocs.auth import Actor, account, require_member


class AuthTests(unittest.TestCase):
    def test_identity_is_based_on_issuer_and_subject(self):
        claims = {"iss": "https://tenant.example/", "sub": "identity-1", "exp": 100}
        first = account({**claims, "email": "before@example.com"}, now=50)
        second = account({**claims, "email": "after@example.com"}, now=50)
        self.assertEqual(first, second)
        self.assertNotEqual(first, account({**claims, "sub": "identity-2"}, now=50))
        self.assertEqual(require_member(first), first.key)

    def test_expired_claims_and_guests_are_denied(self):
        self.assertIsNone(account({"iss": "issuer", "sub": "identity", "exp": 99}, now=100))
        with self.assertRaises(PermissionError):
            require_member(Actor("session", member=False))
