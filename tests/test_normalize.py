from __future__ import annotations

import json
from pathlib import Path
import unittest

from scripts.lib.normalize import (
    build_provenance_manifest,
    canonical_json_bytes,
    sha256_hex,
    strip_html,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class NormalizeTests(unittest.TestCase):
    def test_strip_html_removes_scripts_and_tags(self) -> None:
        raw = '<p>Hello <b>Canada</b><script>alert(1)</script><style>.x{}</style><br>Data&amp;More</p>'
        self.assertEqual(strip_html(raw), "Hello Canada Data&More")

    def test_strip_html_truncates_with_ellipsis(self) -> None:
        self.assertEqual(strip_html("abcdefghij", max_len=6), "abcde\u2026")

    def test_canonical_json_and_sha256(self) -> None:
        a = canonical_json_bytes({"b": 1, "a": "Québec"})
        b = canonical_json_bytes({"a": "Québec", "b": 1})
        self.assertEqual(a, b)
        self.assertTrue(a.endswith(b"\n"))
        self.assertEqual(len(sha256_hex(a)), 64)

    def test_build_provenance_manifest_valid_and_disallowed(self) -> None:
        licenses = json.loads((REPO_ROOT / "config" / "licenses.json").read_text(encoding="utf-8"))["licenses"]
        lic_by_id = {lic["license_id"]: lic for lic in licenses}
        datasets = json.loads((REPO_ROOT / "config" / "datasets.json").read_text(encoding="utf-8"))["datasets"]
        ds = datasets[0]
        digest = sha256_hex(b"sample")
        manifest = build_provenance_manifest(
            dataset=ds,
            licenses_by_id=lic_by_id,
            record_count=12,
            fields=[{"name": "id", "type": "string"}],
            artifacts=[{"format": "json", "path": "/v1/datasets/test/data.json", "bytes": 6, "sha256": digest}],
            mirrored_at="2026-12-27T20:00:00Z",
            publisher_en="Treasury Board",
            publisher_fr="Conseil du Trésor",
        )
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["license_id"], ds["license_id"])
        self.assertEqual(manifest["artifacts"][0]["sha256"], digest)

        bad_lic = dict(lic_by_id)
        bad_lic[ds["license_id"]] = {**bad_lic[ds["license_id"]], "mirror_allowed": False}
        with self.assertRaises(ValueError):
            build_provenance_manifest(
                dataset=ds,
                licenses_by_id=bad_lic,
                record_count=0,
                fields=[],
                artifacts=[],
            )

    def test_strip_html_removes_c0_control_chars_preserves_whitespace_and_accents(self) -> None:
        raw = "Montr\u00e9al\x00\x07\x08\x0b\x0c\x1f\x7f\tQu\u00e9bec\n<b>Canada</b>"
        cleaned = strip_html(raw)
        self.assertEqual(cleaned, "Montr\u00e9al Qu\u00e9bec Canada")
        for ch in ("\x00", "\x07", "\x08", "\x0b", "\x0c", "\x1f", "\x7f"):
            self.assertNotIn(ch, cleaned)

    def test_canonical_json_bytes_rejects_nan_and_inf(self) -> None:
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    canonical_json_bytes({"value": bad})

    def test_build_provenance_manifest_note_and_download_url(self) -> None:
        licenses = json.loads((REPO_ROOT / "config" / "licenses.json").read_text(encoding="utf-8"))["licenses"]
        lic_by_id = {lic["license_id"]: lic for lic in licenses}
        datasets = json.loads((REPO_ROOT / "config" / "datasets.json").read_text(encoding="utf-8"))["datasets"]
        ds = datasets[0]
        digest = sha256_hex(b"sample")
        manifest = build_provenance_manifest(
            dataset=ds,
            licenses_by_id=lic_by_id,
            record_count=5,
            fields=[{"name": "id", "type": "string"}],
            artifacts=[{"format": "json", "path": "/v1/datasets/test/latest.json", "bytes": 6, "sha256": digest}],
            mirrored_at="2026-12-27T20:00:00Z",
            publisher_en="Treasury Board",
            publisher_fr="Conseil du Tr\u00e9sor",
            note="<b>Quarter 2026Q2</b>\x07",
            upstream_download_url="https://open.canada.ca/data/resolved.json",
        )
        self.assertEqual(manifest["note"], "Quarter 2026Q2")
        self.assertEqual(manifest["upstream_download_url"], "https://open.canada.ca/data/resolved.json")

        manifest_no_note = build_provenance_manifest(
            dataset=ds,
            licenses_by_id=lic_by_id,
            record_count=5,
            fields=[{"name": "id", "type": "string"}],
            artifacts=[{"format": "json", "path": "/v1/datasets/test/latest.json", "bytes": 6, "sha256": digest}],
            mirrored_at="2026-12-27T20:00:00Z",
        )
        self.assertNotIn("note", manifest_no_note)


if __name__ == "__main__":
    unittest.main()
