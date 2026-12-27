from __future__ import annotations

from pathlib import Path
import unittest

from scripts.build_site import build_all_files
from scripts.verify_repo import find_unescaped_currency, verify_repo

REPO_ROOT = Path(__file__).resolve().parents[1]


class BuildAndVerifyTests(unittest.TestCase):
    def test_build_site_is_deterministic_and_complete(self) -> None:
        first = build_all_files(REPO_ROOT)
        second = build_all_files(REPO_ROOT)
        self.assertEqual(first, second)
        self.assertIn("index.html", first)
        self.assertIn("explore/index.html", first)
        self.assertIn("insights/index.html", first)
        self.assertIn("compare/index.html", first)
        self.assertIn("api/index.html", first)
        self.assertIn("portals/index.html", first)
        self.assertIn("about/index.html", first)
        self.assertIn("region-unavailable/index.html", first)
        self.assertIn("404.html", first)
        self.assertIn("domains/spending/index.html", first)
        self.assertIn("jurisdictions/ca/index.html", first)
        self.assertIn("jurisdictions/nu/index.html", first)
        self.assertIn("_headers", first)
        self.assertIn("sitemap.xml", first)

    def test_find_unescaped_currency(self) -> None:
        self.assertEqual(find_unescaped_currency(r"Cost is \$0 and `$10`."), [])
        self.assertEqual(len(find_unescaped_currency("Cost is $10 today.")), 1)

    def test_verify_repo_passes(self) -> None:
        summary = verify_repo(REPO_ROOT)
        self.assertTrue(summary.startswith("verify_repo OK"))


if __name__ == "__main__":
    unittest.main()
