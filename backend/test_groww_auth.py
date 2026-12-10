import hashlib
import unittest
from unittest.mock import patch,Mock
from groww_auth import exchange,URL,ExchangeError,totp_code
from unittest.mock import MagicMock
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

    def test_redacted_http_failure(self):
        s=MagicMock()
        response=s.request.return_value.__enter__.return_value
        response.status_code=400
        response.iter_content.return_value=[b'{"error":{"code":"GA001","message":"PRIVATE_KEY_OR_SECRET"}}']
        with self.assertRaises(ExchangeError) as raised:
            exchange(s,"synthetic-key","approval","synthetic-secret",lambda:1796200000)
        exc=raised.exception
        self.assertEqual(exc.http_status,400)
        self.assertEqual(exc.broker_code,"GA001")
        self.assertNotIn("PRIVATE_KEY_OR_SECRET",str(exc))
        self.assertFalse(s.request.call_args.kwargs["allow_redirects"])

    def test_unknown_error_code_never_echoed(self):
        s=MagicMock()
        response=s.request.return_value.__enter__.return_value
        response.status_code=403
        response.iter_content.return_value=[b'{"error":{"code":"PRIVATE_VALUE"}}']
        with self.assertRaises(ExchangeError) as raised:
            exchange(s,"synthetic-key","totp","012345")
        self.assertEqual(raised.exception.http_status,403)
        self.assertIsNone(raised.exception.broker_code)
        self.assertEqual(str(raised.exception),"authentication_denied")

    def test_rfc6238_sha1_vector_truncated_to_six(self):
        # RFC 6238 public test seed, not a broker credential.
        seed="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.assertEqual(totp_code(seed,59),"287082")
        self.assertEqual(totp_code(seed.lower(),1111111109),"081804")
    def test_totp_secret_exchange_only_sends_code(self):
        seed="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        with patch("groww_auth.request",return_value={"isActive":True,"token":"synthetic-access"}) as r:
            self.assertEqual(exchange(Mock(),"synthetic-key","totp-secret",seed,lambda:59),"synthetic-access")
            self.assertEqual(r.call_args.kwargs["json"],{"key_type":"totp","totp":"287082"})
            self.assertNotIn(seed,str(r.call_args))
    def test_invalid_seed_stops_before_http(self):
        with patch("groww_auth.request") as r:
            for seed in ("123456","not-base32-secret!",""):
                with self.assertRaisesRegex(NeoError,"invalid_totp_secret_format"):
                    exchange(Mock(),"synthetic-key","totp-secret",seed)
            r.assert_not_called()

    def test_real_totp_shape_candidate_only(self):
        for mode,proof in (("totp","012345"),("totp-secret","GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ")):
            for extra in ({},{"isActive":None},{"isActive":"true"}):
                with patch("groww_auth.request",return_value={"token":"synthetic-access","expiry":"2026-12-03T06:00:00",**extra}):
                    self.assertEqual(exchange(Mock(),"synthetic-key",mode,proof,lambda:59),"synthetic-access")
    def test_explicit_inactive_and_bad_expiry_rejected(self):
        for response in ({"isActive":False,"expiry":"2026-12-03T06:00:00"},
                         {"isActive":"false","expiry":"2026-12-03T06:00:00"},
                         {"isActive":0,"expiry":"2026-12-03T06:00:00"},
                         {"expiry":None},{"expiry":""},{"expiry":{}},
                         {"expiry":"2026-12-03T06:00:00","status":"FAILURE"}):
            with patch("groww_auth.request",return_value={"token":"synthetic-access",**response}):
                with self.assertRaises(NeoError):exchange(Mock(),"synthetic-key","totp","012345")
    def test_approval_still_requires_boolean_true(self):
        with patch("groww_auth.request",return_value={"token":"synthetic-access","expiry":"2026-12-03T06:00:00"}):
            with self.assertRaises(NeoError):exchange(Mock(),"synthetic-key","approval","synthetic-secret",lambda:1796200000)
    def test_totp_candidate_cannot_skip_account_match(self):
        from groww_readonly import main
        import io
        import contextlib
        with patch("getpass.getpass",side_effect=["TEST","synthetic-key","012345"]), \
             patch("groww_auth.request",return_value={"token":"synthetic-access","expiry":"2026-12-03T06:00:00"}), \
             patch("groww_readonly.payload",return_value={"ucc":"OTHER","active_segments":["CASH"]}) as profile, \
             contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["--confirm-read-only","--auth","totp"]),1)
            self.assertIn("account_mismatch",err.getvalue())
            self.assertNotIn("synthetic-access",err.getvalue())
            profile.assert_called_once()
            self.assertEqual(profile.call_args.args[2],"/user/detail")


    def test_broker_totp_uses_shared_fixed_policy(self):
        from gb_backend.brokers.groww import groww_auth
        with patch.object(groww_auth,"generate",return_value="012345") as gen:
            self.assertEqual(totp_code("fixture",59),"012345")
            gen.assert_called_once_with("fixture",59,digits=6,period=30,algorithm="sha1")
        with patch.object(groww_auth,"generate",side_effect=ValueError("invalid_totp_secret_format")):
            with self.assertRaisesRegex(NeoError,"invalid_totp_secret_format"):totp_code("private-value",59)

    def test_approval_clock_and_response_type_fail_closed(self):
        with patch("groww_auth.request") as req:
            for clock in (lambda:True,lambda:float("nan"),lambda:"1796200000",lambda:0):
                with self.assertRaisesRegex(NeoError,"invalid_clock"):
                    exchange(Mock(),"fixture-key","approval","fixture-secret",clock)
            req.assert_not_called()
            req.return_value=[]
            with self.assertRaisesRegex(NeoError,"invalid_token_exchange_response"):
                exchange(Mock(),"fixture-key","totp","012345")


    def test_saved_groww_connection_uses_cached_token_without_new_totp(self):
        from gb_backend.workspace import shared
        profile={"access_token":"fixture-key","totp_secret":"GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"}
        report={"account_ucc_matched":True,"complete":True,"reports":{}}
        with patch.object(shared,"groww_exchange") as exchange_token, \
             patch.object(shared,"groww_reports",return_value=report) as reports, \
             patch.object(shared,"attach_groww_quotes",side_effect=lambda s,t,r:r):
            result,access,expiry=shared.groww_saved_fetch_once(profile,"TEST","fixture-issued")
            exchange_token.assert_not_called()
            self.assertEqual(reports.call_args.args[1:],("fixture-issued","TEST"))
            self.assertIs(result,report)
            self.assertEqual(access,"fixture-issued")
            self.assertIsNone(expiry)
            exchange_token.return_value=("fresh-issued","2026-12-03T06:00:00+05:30")
            result,access,expiry=shared.groww_saved_fetch_once(profile,"TEST")
            exchange_token.assert_called_once()
            self.assertEqual(reports.call_args.args[1:],("fresh-issued","TEST"))
            self.assertEqual(access,"fresh-issued")

    def test_encrypted_broker_profile_is_scoped_and_invalid_seed_not_reused(self):
        from broker_vault import encrypt_profile,decrypt_profile,scope
        from credential_vault import seal
        from uuid import uuid4
        owner,account=uuid4(),uuid4()
        key=b"x"*32
        seed="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        for provider,mobile,mpin in (("groww","",""),("kotak","+919000000000","654321")):
            blob=encrypt_profile(key,owner,account,provider,"fixture-key",seed,mobile,mpin)
            self.assertNotIn(seed.encode(),blob)
            self.assertEqual(decrypt_profile(key,owner,account,provider,blob)["totp_secret"],seed)
            with self.assertRaises(ValueError):decrypt_profile(key,uuid4(),account,provider,blob)
            record=decrypt_profile(key,owner,account,provider,blob)
            record["totp_secret"]="not-a-valid-seed"
            forged=seal(key,scope(owner,account,provider),record)
            with self.assertRaises(ValueError):decrypt_profile(key,owner,account,provider,forged)
