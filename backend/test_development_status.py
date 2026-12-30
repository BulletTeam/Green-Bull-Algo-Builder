"""Contract checks for the current evidence snapshot, not feature certification."""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ITEM = r"GB-\d{2}-\d{2}"
SELECTOR = r"GB-\d{2}(?:-\d{2})?"


def select_ids(selector, canonical):
    """Resolve exact requirement or section prefix; reject ambiguous selectors."""
    if not re.fullmatch(SELECTOR, selector):
        raise ValueError(f"Invalid requirement selector: {selector}")
    matched = {item for item in canonical
               if item == selector or item.startswith(selector + "-")}
    if not matched:
        raise ValueError(f"Unknown requirement selector: {selector}")
    return matched


def expand_ownership(spec, canonical):
    """Expand the status table's compact, human-readable set notation."""
    selected = set()
    for term in re.split(r";\s*|\s+and\s+", spec):
        term = term.strip()
        if " except " in term:
            base, excluded = term.split(" except ")
            ids = select_ids(base, canonical)
            exclusions = select_ids(excluded, canonical)
            if not exclusions <= ids:
                raise ValueError("Excluded requirement is not in owner scope")
            ids -= exclusions
        elif " through " in term:
            first, last = term.split(" through ")
            if len(first) != len(last):
                raise ValueError("Section and individual ranges cannot be mixed")
            lower = min(select_ids(first, canonical))
            upper = max(select_ids(last, canonical))
            if lower > upper:
                raise ValueError("Reversed requirement range")
            ids = {item for item in canonical if lower <= item <= upper}
        else:
            ids = select_ids(term, canonical)
        if not ids or selected & ids:
            raise ValueError("Empty or overlapping owner scope")
        selected.update(ids)
    return selected


class DevelopmentStatusTests(unittest.TestCase):
    def setUp(self):
        self.status = (ROOT / "DEVELOPMENT_STATUS.md").read_text(encoding="utf-8")
        self.blueprint = (ROOT / "MASTER_BLUEPRINT.md").read_text(encoding="utf-8")

    def test_snapshot_identifies_tested_revision_and_references(self):
        matches = re.findall(
            r"\[\x60([0-9a-f]{40})\x60\]\(https://github\.com/"
            r"BulletTeam/Green-Bull-Algo-Builder/commit/([0-9a-f]{40})\)",
            self.status,
        )
        self.assertTrue(matches, "Missing exact tested source SHA and commit link")
        self.assertTrue(all(source == link for source, link in matches))
        links = re.findall(r"\]\((?!https?://)([^)]+)\)", self.status)
        for expected in ("archive/DEVELOPMENT_STATUS.md", "README.md",
                         "builder/ARCHITECTURE.md", "MASTER_BLUEPRINT.md"):
            self.assertIn(expected, links)
        for link in links:
            self.assertTrue((ROOT / link).is_file(), f"Missing referenced file: {link}")

    def test_every_blueprint_id_has_one_owner(self):
        items = re.findall(r"^- \[[ x~]\] \*\*(" + ITEM + r")\*\*",
                           self.blueprint, re.MULTILINE)
        canonical = set(items)
        self.assertEqual(len(items), 181)
        self.assertEqual(len(canonical), len(items))
        section = self.status.split("## Current requirement owners", 1)[1].split("\n## ", 1)[0]
        owned = set()
        counts = []
        totals = []
        for line in section.splitlines():
            if not line.startswith("|"):
                continue
            owner, scope, count = (part.strip() for part in line.strip("|").split("|"))
            if owner == "**Total**":
                totals.append(int(count.strip("*")))
                continue
            if not count.isdigit():
                continue
            self.assertTrue(owner)
            ids = expand_ownership(scope, canonical)
            self.assertEqual(len(ids), int(count), owner)
            self.assertFalse(owned & ids, f"Duplicate assignment: {owner}")
            owned.update(ids)
            counts.append(int(count))
        self.assertEqual(owned, canonical, "Unassigned requirement IDs")
        self.assertEqual(totals, [len(canonical)])
        self.assertEqual(sum(counts), len(canonical))

    def test_external_acceptance_is_separate_from_fixture_status(self):
        self.assertIn("## Remaining external acceptance (not complete here)", self.status)
        pending = self.status.split("## Remaining external acceptance (not complete here)", 1)[1].lower()
        for gate in ("signed android apk", "certificate fingerprint", "apk sha-256",
                     "physical android", "production archive", "real broker orders",
                     "authorization-gated"):
            self.assertIn(gate, pending, f"Missing external acceptance gate: {gate}")
        self.assertIn("not a signed apk", self.status.lower())
        self.assertRegex(self.status.lower(), r"\b(?:not|never) real broker evidence")


if __name__ == "__main__":
    unittest.main()
