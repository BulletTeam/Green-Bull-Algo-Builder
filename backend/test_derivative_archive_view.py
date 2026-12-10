"""Exercise the Data Centre's actual OI time buckets with Node."""
import json
import subprocess
import unittest

from gb_backend.web.desk.derivative_archive_view import JS


class DerivativeArchiveViewTests(unittest.TestCase):
    def test_buckets_preserve_bigint_changes_and_never_fill_unobserved_windows(self):
        events = [{"to_ts": 960, "delta": "9007199254740993"},
                  {"to_ts": 1020, "delta": "-9007199254740992"},
                  {"to_ts": 2700, "delta": "0"}]
        script = ("const $ = () => ({});\n" + JS +
                  "\nconsole.log(JSON.stringify([derivativeOiBuckets(" + json.dumps(events) +
                  "), derivativeOiBuckets([])]));")
        actual = subprocess.run(["node", "-"], input=script, check=True, text=True, capture_output=True)
        self.assertEqual(json.loads(actual.stdout), [[
            [900, 2, "9007199254740993", "9007199254740992", "1"],
            [2700, 1, "0", "0", "0"]], []])
