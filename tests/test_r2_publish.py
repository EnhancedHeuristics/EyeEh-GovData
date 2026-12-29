from __future__ import annotations

from contextlib import redirect_stderr
from datetime import date, datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts.lib import r2_publish
from scripts.lib.r2_publish import (
    DEFAULT_HARD_LIMIT_BYTES,
    DEFAULT_MUTABLE_CC,
    DEFAULT_SOFT_LIMIT_BYTES,
    PublishLimitError,
    WRANGLER_VERSION,
    is_partition_immutable,
    publish_directory,
)


class R2PublishTests(unittest.TestCase):
    def _init_manifest(
        self,
        path: Path,
        *,
        soft_limit: int | None = None,
        hard_limit: int = 100000,
        daily_puts: dict[str, object] | None = None,
    ) -> None:
        manifest: dict[str, object] = {
            "schema_version": 1,
            "bucket": "test-bucket",
            "api_origin": "https://govdata-api.eyeeh.ca",
            "soft_limit_bytes": soft_limit if soft_limit is not None else hard_limit,
            "hard_limit_bytes": hard_limit,
            "total_bytes": 0,
            "updated_at": None,
            "objects": {},
        }
        if daily_puts is not None:
            manifest["daily_puts"] = daily_puts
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

    def test_soft_limit_warning_and_decimal_ceilings(self) -> None:
        self.assertEqual(DEFAULT_SOFT_LIMIT_BYTES, 8_000_000_000)
        self.assertEqual(DEFAULT_HARD_LIMIT_BYTES, 8_500_000_000)
        self.assertEqual(WRANGLER_VERSION, "4.173.1")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            (stage / "mid.json").write_bytes(b"X" * 150)
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path, soft_limit=100, hard_limit=200)
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                summary = publish_directory(stage, manifest_path, uploader=lambda *a: None)
            self.assertEqual(summary.uploaded, 1)
            self.assertIn("exceeds soft cap", stderr.getvalue())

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

    def test_cumulative_daily_puts_and_date_reset(self) -> None:
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yesterday_str = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            (stage / "a.json").write_bytes(b'{"a":1}')
            manifest_path = root / "r2-manifest.json"

            # Already at 4999 PUTs today -> 1 more succeeds (5000), next fails
            self._init_manifest(manifest_path, daily_puts={"date": today_str, "count": 4999})
            s1 = publish_directory(stage, manifest_path, daily_put_cap=5000, uploader=lambda *a: None)
            self.assertEqual(s1.uploaded, 1)
            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["daily_puts"], {"date": today_str, "count": 5000})

            (stage / "b.json").write_bytes(b'{"b":2}')
            with self.assertRaises(PublishLimitError):
                publish_directory(stage, manifest_path, daily_put_cap=5000, uploader=lambda *a: None)

            # Yesterday's counter resets on a new UTC day
            self._init_manifest(manifest_path, daily_puts={"date": yesterday_str, "count": 5000})
            s2 = publish_directory(stage, manifest_path, daily_put_cap=5000, uploader=lambda *a: None)
            self.assertEqual(s2.uploaded, 2)
            saved2 = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(saved2["daily_puts"], {"date": today_str, "count": 2})

    def test_s_maxage_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            (stage / "a.json").write_bytes(b"{}")
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)

            with self.assertRaises(ValueError):
                publish_directory(
                    stage,
                    manifest_path,
                    cache_control="public, s-maxage=300, stale-while-revalidate=600",
                    uploader=lambda *a: None,
                )
            with self.assertRaises(ValueError):
                publish_directory(
                    stage,
                    manifest_path,
                    immutable_cache_control="public, s-maxage=86400",
                    uploader=lambda *a: None,
                )

    def test_dry_run_and_key_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            (stage / "keep.json").write_bytes(b'{"k":1}')
            (stage / "skip.json").write_bytes(b'{"s":2}')
            (stage / "other.json").write_bytes(b'{"o":3}')
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)
            before_raw = manifest_path.read_bytes()

            called: list[str] = []
            dry = publish_directory(stage, manifest_path, dry_run=True, uploader=lambda b, k, *a: called.append(k))
            self.assertEqual(dry.uploaded, 3)
            self.assertEqual(called, [])
            self.assertEqual(manifest_path.read_bytes(), before_raw)

            s_only = publish_directory(
                stage,
                manifest_path,
                only_keys={"keep.json", "skip.json"},
                skip_keys={"skip.json"},
                uploader=lambda b, k, *a: called.append(k),
            )
            self.assertEqual(s_only.uploaded, 1)
            self.assertEqual(called, ["keep.json"])

    def test_mid_batch_failure_persists_partial_manifest_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            (stage / "01-ok.json").write_bytes(b'{"ok":true}')
            (stage / "02-fail.json").write_bytes(b'{"fail":true}')
            (stage / "03-unreached.json").write_bytes(b'{"later":true}')
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)

            def flaky_put(bucket: str, key: str, fp: Path, ct: str, cc: str) -> None:
                if key == "02-fail.json":
                    raise RuntimeError("transient R2 failure")

            with self.assertRaises(RuntimeError):
                publish_directory(stage, manifest_path, uploader=flaky_put)

            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertIn("01-ok.json", saved["objects"])
            self.assertNotIn("02-fail.json", saved["objects"])
            self.assertEqual(saved["daily_puts"]["count"], 1)
            # No leftover atomic temp files
            self.assertEqual(list(root.glob("*.tmp")), [])

    def test_is_partition_immutable_boundaries(self) -> None:
        # Fiscal year 2026-2027 remains mutable through 2027-06-30, immutable on 2027-07-01
        self.assertFalse(is_partition_immutable("2026-2027", today=date(2026, 12, 29)))
        self.assertFalse(is_partition_immutable("2026-2027", today=date(2027, 1, 1)))
        self.assertFalse(is_partition_immutable("2026-2027", today=date(2027, 6, 30)))
        self.assertTrue(is_partition_immutable("2026-2027", today=date(2027, 7, 1)))

        # Prior fiscal year 2025-2026 closes after 2026-06-30
        self.assertFalse(is_partition_immutable("2025-2026", today=date(2026, 6, 30)))
        self.assertTrue(is_partition_immutable("2025-2026", today=date(2026, 7, 1)))
        self.assertTrue(is_partition_immutable("2025-2026", today=date(2026, 12, 29)))

        # Calendar year YYYY: immutable when <= cur_year - 2 OR (cur_year - 1 after June 30)
        self.assertFalse(is_partition_immutable("2026", today=date(2027, 1, 1)))
        self.assertFalse(is_partition_immutable("2026", today=date(2027, 6, 30)))
        self.assertTrue(is_partition_immutable("2026", today=date(2027, 7, 1)))
        self.assertTrue(is_partition_immutable("2025", today=date(2027, 1, 1)))
        self.assertFalse(is_partition_immutable("2025", today=date(2026, 6, 30)))
        self.assertTrue(is_partition_immutable("2025", today=date(2026, 7, 1)))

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

    def test_cache_control_transition_reuploads_and_legacy_mutable_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            shard_dir = stage / "v1" / "datasets" / "ab-grant-payments" / "shards"
            shard_dir.mkdir(parents=True)
            shard_bytes = b'{"partition":"2024-2025"}\n'
            mut_bytes = b'{"latest":true}\n'
            (shard_dir / "2024-2025.json").write_bytes(shard_bytes)
            (stage / "v1" / "datasets" / "ab-grant-payments" / "latest.json").write_bytes(mut_bytes)
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)

            # Seed manifest with identical SHA-256s: legacy mutable entry (no cache_control) + shard with old mutable CC
            from scripts.lib.normalize import sha256_hex

            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            m["objects"] = {
                "v1/datasets/ab-grant-payments/latest.json": {
                    "bytes": len(mut_bytes),
                    "content_type": "application/json; charset=utf-8",
                    "sha256": sha256_hex(mut_bytes),
                },
                "v1/datasets/ab-grant-payments/shards/2024-2025.json": {
                    "bytes": len(shard_bytes),
                    "content_type": "application/json; charset=utf-8",
                    "sha256": sha256_hex(shard_bytes),
                    "cache_control": DEFAULT_MUTABLE_CC,
                },
            }
            manifest_path.write_text(json.dumps(m), encoding="utf-8")

            uploaded: dict[str, str] = {}
            imm_cc = "public, max-age=31536000, immutable"
            s = publish_directory(
                stage,
                manifest_path,
                immutable_cache_control=imm_cc,
                uploader=lambda b, k, fp, ct, cc: uploaded.__setitem__(k, cc),
            )
            # Legacy mutable object skipped; closed shard re-uploaded with upgraded immutable CC
            self.assertEqual(s.uploaded, 1)
            self.assertEqual(s.skipped_unchanged, 1)
            self.assertEqual(uploaded, {"v1/datasets/ab-grant-payments/shards/2024-2025.json": imm_cc})

            # Second run skips both since cache_control is now recorded as imm_cc
            uploaded.clear()
            s2 = publish_directory(
                stage,
                manifest_path,
                immutable_cache_control=imm_cc,
                uploader=lambda b, k, fp, ct, cc: uploaded.__setitem__(k, cc),
            )
            self.assertEqual(s2.uploaded, 0)
            self.assertEqual(s2.skipped_unchanged, 2)

    def test_missing_stage_dir_and_default_uploader_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "r2-manifest.json"
            self._init_manifest(manifest_path)
            with self.assertRaises(FileNotFoundError):
                publish_directory(root / "does-not-exist", manifest_path)

            # _wrangler_cmd_prefix falls back to bun or raises when neither exists
            with mock.patch.object(r2_publish.shutil, "which", side_effect=[None, "/usr/bin/bun"]):
                self.assertEqual(r2_publish._wrangler_cmd_prefix(), ["/usr/bin/bun", "x", f"wrangler@{WRANGLER_VERSION}"])
            with mock.patch.object(r2_publish.shutil, "which", return_value=None):
                with self.assertRaises(RuntimeError):
                    r2_publish._wrangler_cmd_prefix()

            # _default_uploader success and failure paths (mocked subprocess)
            dummy_file = root / "f.json"
            dummy_file.write_bytes(b"{}")
            ok_proc = mock.Mock(returncode=0, stdout="ok", stderr="")
            with (
                mock.patch.object(r2_publish, "_wrangler_cmd_prefix", return_value=["npx", "--yes", f"wrangler@{WRANGLER_VERSION}"]),
                mock.patch.object(r2_publish.subprocess, "run", return_value=ok_proc) as run_mock,
            ):
                r2_publish._default_uploader("b", "k.json", dummy_file, "application/json", DEFAULT_MUTABLE_CC)
                self.assertEqual(run_mock.call_args.kwargs["timeout"], 60)

            bad_proc = mock.Mock(returncode=1, stdout="", stderr="R2 put error")
            with (
                mock.patch.object(r2_publish, "_wrangler_cmd_prefix", return_value=["npx", "--yes", f"wrangler@{WRANGLER_VERSION}"]),
                mock.patch.object(r2_publish.subprocess, "run", return_value=bad_proc),
            ):
                with self.assertRaises(RuntimeError):
                    r2_publish._default_uploader("b", "k.json", dummy_file, "application/json", DEFAULT_MUTABLE_CC)


if __name__ == "__main__":
    unittest.main()
