import unittest

from release_identity import validate_origin_dump, validate_version


class VersionTests(unittest.TestCase):
    def test_approved_increment(self):
        for name, code, prior in [
            ("1.0.1", "2", "1"), ("2.0.0-rc.1", "9", "8"),
            ("2.0.0+gb", "2100000000", "2099999999"),
        ]:
            with self.subTest(name=name, code=code):
                validate_version(name, code, prior)

    def test_reject_invalid_and_nonincreasing(self):
        for name, code, prior in [
            ("", "2", "1"), ("2", "2", "1"), ("1.0;bad", "2", "1"),
            ("1.0", "", "1"), ("1.0", "0", "1"), ("1.0", "02", "1"),
            ("1.0", "2", ""), ("1.0", "2", "2"), ("1.0", "2", "3"),
            ("1.0", "2100000001", "1"), ("1.0", "3e1", "1"),
            ("1.0", "2", "-1"), ("1.0", " 2", "1"), ("1.0", "2\n", "1"),
        ]:
            with self.subTest(name=name, code=code, prior=prior), self.assertRaises(ValueError):
                validate_version(name, code, prior)


class OriginTests(unittest.TestCase):
    expected = "https://gb-vps.example.test"
    header = "    resource 0x7f040001 string/gb_private_desk_origin"
    value = '      () "https://gb-vps.example.test"'
    trailer = '    resource 0x7f040002 string/other\n      () "Other"'

    def test_exact_default_literal(self):
        validate_origin_dump("\n".join([self.header, self.value, self.trailer]), self.expected)

    def test_reject_missing_wrong_reference_and_overlays(self):
        for text in [
            self.trailer,
            self.header + "\n",
            self.header + '\n      () "https://other.example.test"',
            self.header + '\n      () @0x7f040002',
            "\n".join([self.header, self.value, '      (en) "https://other.example.test"']),
            "\n".join([self.header, self.value, self.header, self.value]),
            "\n".join([self.header, self.value, '      (en) "https://gb-vps.example.test"']),
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_origin_dump(text, self.expected)


if __name__ == "__main__":
    unittest.main()
