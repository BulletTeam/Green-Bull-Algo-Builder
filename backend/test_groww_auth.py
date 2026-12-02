import hashlib
import unittest
from unittest.mock import patch,Mock
from groww_auth import exchange,URL
from kotak_readonly import NeoError

class Tests(unittest.TestCase):
    def test_approval_uses_documented_checksum(self):
        s=Mock()
        with patch("groww_auth.request",return_value={"isActive":True,"token":"synthetic-access"}) as r:
            self.assertEqual(exchange(s,"synthetic-key","approval","synthetic-secret",lambda:1796200000),"synthetic-access")
            args,kwargs=r.call_args
            self.assertEqual(args[1:3],("POST",URL))
            self.assertEqual(args[3]["Authorization"],"Bearer synthetic-key")
            self.assertEqual(kwargs["json"],{"key_type":"approval","timestamp":"1796200000","checksum":hashlib.sha256(b"synthetic-secret1796200000").hexdigest()})
            self.assertNotIn("synthetic-secret",str(r.call_args))
    def test_totp_preserves_leading_zero(self):
        with patch("groww_auth.request",return_value={"isActive":True,"token":"synthetic-access"}) as r:
            exchange(Mock(),"synthetic-key","totp","012345")
            self.assertEqual(r.call_args.kwargs["json"],{"key_type":"totp","totp":"012345"})
    def test_invalid_inputs_never_call_broker(self):
        with patch("groww_auth.request") as r:
            for mode,proof in (("totp","12345"),("totp","abcdef"),("invalid","123456"),("approval","")):
                with self.assertRaises(NeoError):exchange(Mock(),"synthetic-key",mode,proof)
            r.assert_not_called()
    def test_inactive_or_missing_token_fails_closed(self):
        for response in ({"isActive":False,"token":"fake"},{"token":"fake"},{"isActive":True}):
            with patch("groww_auth.request",return_value=response):
                with self.assertRaises(NeoError):exchange(Mock(),"synthetic-key","totp","123456")
