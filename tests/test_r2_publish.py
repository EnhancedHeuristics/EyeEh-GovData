from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from scripts.lib.r2_publish import PublishLimitError, publish_directory


class R2PublishTests(unittest.TestCase):
    def _init_manifest(self, path: Path, hard_limit: int = 100000) -> None:
        manifest = {
            "schema_version": 1,
            "bucket": "test-bucket",
            "api_origin": "https://govdata-api.eyeeh.ca",
            "soft_limit_bytes": hard_limit,
            "hard_limit_bytes": hard_limit,
            "total_bytes": 0,
            "updated_at": None,
            "objects": {},
        }
        path.write_text(json.dumps(manifest), encoding="utf-8")

    def test_delta_gating_skips_unchanged_objects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            (stage / "v1" / "catalog").mkdir(parents=True)
            (stage / "v1" / "catalog" / "index.json").write_bytes(b'{"a":1}\n')
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)

            calls: list[str] = []

            def fake_put(bucket: str, key: str, fp: Path, ct: str, cc: str) -> None:
                self.assertNotIn("s-maxage", cc)
                calls.append(key)

            s1 = publish_directory(stage, manifest_path, uploader=fake_put)
            self.assertEqual(s1.uploaded, 1)
            self.assertEqual(s1.skipped_unchanged, 0)
            self.assertEqual(calls, ["v1/catalog/index.json"])

            calls.clear()
            s2 = publish_directory(stage, manifest_path, uploader=fake_put)
            self.assertEqual(s2.uploaded, 0)
            self.assertEqual(s2.skipped_unchanged, 1)
            self.assertEqual(calls, [])

            (stage / "v1" / "catalog" / "index.json").write_bytes(b'{"a":2}\n')
            s3 = publish_directory(stage, manifest_path, uploader=fake_put)
            self.assertEqual(s3.uploaded, 1)
            self.assertEqual(calls, ["v1/catalog/index.json"])

    def test_hard_storage_limit_aborts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            (stage / "big.json").write_bytes(b"X" * 200)
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path, hard_limit=100)
            with self.assertRaises(PublishLimitError):
                publish_directory(stage, manifest_path, uploader=lambda *a: None)

    def test_daily_put_cap_aborts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            (stage / "a.json").write_bytes(b"{}")
            (stage / "b.json").write_bytes(b"{}")
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)
            with self.assertRaises(PublishLimitError):
                publish_directory(stage, manifest_path, daily_put_cap=1, uploader=lambda *a: None)

    def test_immutable_cache_control_for_closed_shards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            shard_dir = stage / "v1" / "datasets" / "ab-grant-payments" / "shards"
            shard_dir.mkdir(parents=True)
            (shard_dir / "2024-2025.json").write_bytes(b"{}")
            (shard_dir / "2026-2027.json").write_bytes(b"{}")
            (stage / "v1" / "datasets" / "ab-grant-payments" / "latest.json").write_bytes(b"{}")
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)

            seen_cc: dict[str, str] = {}

            def fake_put(bucket: str, key: str, fp: Path, ct: str, cc: str) -> None:
                seen_cc[key] = cc

            imm_cc = "public, max-age=31536000, immutable"
            publish_directory(stage, manifest_path, immutable_cache_control=imm_cc, uploader=fake_put)
            self.assertEqual(seen_cc["v1/datasets/ab-grant-payments/shards/2024-2025.json"], imm_cc)
            self.assertNotEqual(seen_cc["v1/datasets/ab-grant-payments/shards/2026-2027.json"], imm_cc)
            self.assertNotEqual(seen_cc["v1/datasets/ab-grant-payments/latest.json"], imm_cc)


if __name__ == "__main__":
    unittest.main()
