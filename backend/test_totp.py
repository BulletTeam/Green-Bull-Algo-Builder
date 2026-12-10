import base64
import unittest
from gb_backend.security.totp import generate

class TotpTests(unittest.TestCase):
    def test_rfc6238_appendix_b(self):
        times=(59,1111111109,1111111111,1234567890,2000000000,20000000000)
        vectors={
            "sha1":(20,("94287082","07081804","14050471","89005924","69279037","65353130")),
            "sha256":(32,("46119246","68084774","67062674","91819424","90698825","77737706")),
            "sha512":(64,("90693936","25091201","99943326","93441116","38618901","47863826"))
        }
        for algorithm,(size,expected) in vectors.items():
            seed=base64.b32encode((b"1234567890"*7)[:size]).decode()
            for now,code in zip(times,expected):
                self.assertEqual(generate(seed,now,digits=8,algorithm=algorithm),code)

    def test_broker_defaults_and_validation(self):
        seed="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.assertEqual(generate(seed.lower(),59),"287082")
        self.assertEqual(generate(seed,1111111109),"081804")
        self.assertEqual(generate(seed,30),generate(seed,59.99))
        self.assertNotEqual(generate(seed,29),generate(seed,30))
        for value in ("", "PRIVATE-INVALID-SECRET", seed+"=", "A"*17):
            with self.assertRaisesRegex(ValueError,"invalid_totp_secret_format") as e:
                generate(value,59)
            self.assertNotIn("PRIVATE",str(e.exception))
        for now in (True,-1,float("nan"),float("inf"),"59"):
            with self.assertRaisesRegex(ValueError,"invalid_clock"):generate(seed,now)
        for kwargs in ({"digits":7},{"period":0},{"algorithm":"md5"},{"digits":True}):
            with self.assertRaisesRegex(ValueError,"invalid_totp_policy"):generate(seed,59,**kwargs)
