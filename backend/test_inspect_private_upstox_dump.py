from unittest import TestCase
from inspect_private_upstox_dump import toc_tables


class TestPrivateDumpCatalog(TestCase):
    def test_catalog_of_exact_table_data(self):
        self.assertEqual(toc_tables(b"; Archive created\n4121; 0 24576 TABLE DATA gb_private upstox_intake_status owner\n"),
                         {"upstox_intake_status"})

    def test_foreign_ddl_duplicate_and_secret_tables_rejected(self):
        sample = b"4121; 0 24576 TABLE DATA gb_private upstox_intake_status owner\n"
        for text in (sample + sample, sample.replace(b"gb_private",b"public"),
                     sample.replace(b"upstox_intake_status", b"broker_credentials"),
                     sample.replace(b"TABLE DATA",b"TABLE"), b""):
            with self.subTest(text=text), self.assertRaises(ValueError):
                toc_tables(text)
