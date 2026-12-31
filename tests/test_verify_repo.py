from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import scripts.verify_repo as vr

_VALID_SHA40 = "3d3c42e5aac5ba805825da76410c181273ba90b1"
_VALID_SHA64 = "a" * 64
_VALID_HEADERS = (
    "/*\n"
    "  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; "
    "script-src-attr 'none'; style-src 'self'; img-src 'self'; "
    "connect-src 'self' https://govdata-api.eyeeh.ca https://cloudflareinsights.com; "
    "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\n"
    "  X-Content-Type-Options: nosniff\n"
    "  Referrer-Policy: no-referrer\n"
    "  X-Frame-Options: DENY\n"
    "  Strict-Transport-Security: max-age=63072000; includeSubDomains; preload\n"
    "\n"
    "/\n"
    "  ! Cache-Control\n"
    "  Cache-Control: public, max-age=300, stale-while-revalidate=3600, stale-if-error=86400\n"
    "\n"
    "/region-unavailable/\n"
    "  ! Cache-Control\n"
    "  Cache-Control: private, no-store\n"
)


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _write_json(path: Path, obj: object) -> None:
    _write_lf(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def _make_minimal_repo(root: Path) -> Path:
    """Create a minimal, self-contained synthetic repository passing all G1-G12 checks."""
    for rel in vr.REQUIRED_ROOT_FILES:
        target = root / rel
        if not target.exists():
            _write_lf(target, "# stub\n")

    _write_lf(
        root / "README.md",
        "# EyeEh GovData\n\n"
        "Cost: \\$0/month.\n"
        "EyeEh GovData is not affiliated with, endorsed by, or sponsored by any government.\n"
        "Contact: security@enhancedheuristics.ca and +1 (437) 332-1211.\n",
    )

    _write_json(
        root / "config" / "domains.json",
        {
            "schema_version": 1,
            "domains": [
                {
                    "slug": slug,
                    "name_en": f"Domain {slug}",
                    "name_fr": f"Domaine {slug}",
                    "summary_en": f"Summary {slug}",
                    "summary_fr": f"Résumé {slug}",
                }
                for slug in vr.EXPECTED_DOMAINS
            ],
        },
    )
    _write_json(
        root / "config" / "licenses.json",
        {
            "schema_version": 1,
            "licenses": [
                {
                    "license_id": "OGL-Canada-2.0",
                    "name_en": "Open Government Licence — Canada",
                    "name_fr": "Licence du gouvernement ouvert — Canada",
                    "jurisdiction": "CA",
                    "url": "https://open.canada.ca/en/open-government-licence-canada",
                    "attribution_en": "Contains information licensed under OGL-Canada.",
                    "attribution_fr": "Contient des renseignements visés par LGO-Canada.",
                    "mirror_allowed": True,
                }
            ],
        },
    )
    _write_json(
        root / "config" / "portals.json",
        {
            "schema_version": 1,
            "portals": [
                {
                    "portal_id": "ca-open-canada",
                    "tier": "federal",
                    "jurisdiction": "CA",
                    "name_en": "Open Government Portal",
                    "name_fr": "Portail du gouvernement ouvert",
                    "authority_en": "Treasury Board",
                    "authority_fr": "Conseil du Trésor",
                    "protocol": "ckan_v3",
                    "portal_url": "https://open.canada.ca/en/open-data",
                    "api_base_url": "https://open.canada.ca/data/api/3/action",
                    "allowed_hosts": ["open.canada.ca"],
                    "license_id": "OGL-Canada-2.0",
                    "languages": ["en", "fr"],
                }
            ],
        },
    )
    _write_json(
        root / "config" / "jurisdictions.json",
        {
            "schema_version": 1,
            "jurisdictions": [
                {
                    "code": code,
                    "slug": code.lower(),
                    "tier": "federal" if code == "CA" else "provincial",
                    "name_en": f"Jurisdiction {code}",
                    "name_fr": f"Juridiction {code}",
                    "primary_portal_id": "ca-open-canada",
                    "license_id": "OGL-Canada-2.0",
                }
                for code in vr.EXPECTED_JURISDICTIONS
            ],
        },
    )
    _write_json(
        root / "config" / "datasets.json",
        {
            "schema_version": 1,
            "datasets": [
                {
                    "dataset_id": "ca-sample-ds",
                    "domain": "spending",
                    "tier": "federal",
                    "jurisdiction": "CA",
                    "portal_id": "ca-open-canada",
                    "license_id": "OGL-Canada-2.0",
                    "cadence": "daily",
                    "harvester": "ckan_search",
                    "data_kind": "row_level",
                    "max_bytes": 1048576,
                    "allowed_hosts": ["open.canada.ca"],
                    "upstream_url": "https://open.canada.ca/data/api/3/action/package_search?q=test",
                    "portal_page_url": "https://open.canada.ca/en/open-data",
                    "title_en": "Sample Dataset",
                    "title_fr": "Jeu d'essai",
                    "summary_en": "Sample summary",
                    "summary_fr": "Résumé d'essai",
                    "status": "active",
                }
            ],
        },
    )
    _write_json(
        root / "config" / "edge-plan.json",
        {
            "schema_version": 1,
            "site_host": "govdata.eyeeh.ca",
            "api_host": "govdata-api.eyeeh.ca",
            "api_allowed_prefixes": ["/v1/catalog/", "/v1/datasets/", "/feeds/"],
            "cache_control_mutable": "public, max-age=300, stale-while-revalidate=3600, stale-if-error=86400",
            "cache_control_immutable_shard": "public, max-age=31536000, immutable",
            "ceh_waf_1_govdata_api_branch": "(http.host eq \"govdata-api.eyeeh.ca\")",
        },
    )
    _write_json(
        root / "state" / "r2-manifest.json",
        {
            "schema_version": 1,
            "bucket": "eyeeh-govdata-snapshots",
            "soft_limit_bytes": 8_000_000_000,
            "hard_limit_bytes": 8_500_000_000,
            "total_bytes": 128,
            "daily_puts": {"date": "2026-12-29", "count": 10},
            "objects": {
                "v1/catalog/index.json": {
                    "bytes": 128,
                    "content_type": "application/json; charset=utf-8",
                    "sha256": _VALID_SHA64,
                    "updated_at": "2026-12-29T00:00:00Z",
                }
            },
        },
    )

    _write_lf(root / "site" / "favicon.svg", '<svg xmlns="http://www.w3.org/2000/svg"></svg>\n')
    _write_lf(root / "site" / "assets" / "css" / "govdata.css", "body { margin: 0; }\n")
    _write_lf(
        root / "site" / "assets" / "js" / "govdata.js",
        "(function () {\n  'use strict';\n  var el = document.createElement('span');\n  el.textContent = 'ok';\n})();\n",
    )
    _write_lf(
        root / "site" / "index.html",
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
        '  <link rel="stylesheet" href="/assets/css/govdata.css?v=a1b2c3d4">\n'
        '  <script src="/assets/js/govdata.js?v=a1b2c3d4" defer></script>\n'
        "</head>\n<body>\n"
        '  <a href="#main-content">Skip</a>\n'
        '  <main id="main-content"><a href="/about/">About</a></main>\n'
        "  <footer>Not affiliated with, endorsed by, or sponsored by any government. "
        "security@enhancedheuristics.ca +1 (437) 332-1211</footer>\n"
        "</body>\n</html>\n",
    )
    _write_lf(
        root / "site" / "about" / "index.html",
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
        '  <script src="/assets/js/govdata.js?v=a1b2c3d4" defer></script>\n'
        "</head>\n<body><main id=\"about-main\"><a href=\"/\">Home</a></main></body>\n</html>\n",
    )
    _write_lf(
        root / "site" / "404.html",
        "<!DOCTYPE html>\n<html lang=\"en\"><body><h1>404</h1><a href=\"/\">Home</a></body></html>\n",
    )
    _write_lf(
        root / "site" / "region-unavailable" / "index.html",
        "<!DOCTYPE html>\n<html lang=\"en\"><body><h1>Canada Only</h1></body></html>\n",
    )
    _write_lf(root / "site" / "_headers", _VALID_HEADERS)
    _write_lf(
        root / "site" / ".well-known" / "security.txt",
        "Contact: mailto:security@enhancedheuristics.ca\n"
        "Expires: 2099-12-31T00:00:00.000Z\n"
        "Canonical: https://govdata.eyeeh.ca/.well-known/security.txt\n",
    )
    _write_lf(
        root / "site" / "sitemap.xml",
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url><loc>https://govdata.eyeeh.ca/</loc></url>\n"
        "  <url><loc>https://govdata.eyeeh.ca/about/</loc></url>\n"
        "</urlset>\n",
    )
    _write_json(
        root / "site" / "api" / "openapi.json",
        {
            "openapi": "3.1.0",
            "info": {"title": "EyeEh GovData API", "version": "1.0.0"},
            "paths": {"/v1/catalog/index.json": {"get": {"summary": "Catalog"}}},
        },
    )
    for schema_name in vr.REQUIRED_SCHEMA_FILES:
        _write_json(
            root / "site" / "api" / "schemas" / schema_name,
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {"schema_version": {"type": "integer"}},
            },
        )

    valid_wf = (
        "name: Test\n"
        "on: [push]\n"
        "permissions:\n"
        "  contents: read\n"
        "jobs:\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        f"      - uses: actions/checkout@{_VALID_SHA40} # v7\n"
        "        with:\n"
        "          persist-credentials: false\n"
    )
    for wf_name in (
        "ci.yml",
        "codeql.yml",
        "deploy-pages.yml",
        "sync-daily.yml",
        "sync-weekly.yml",
        "sync-monthly.yml",
    ):
        _write_lf(root / ".github" / "workflows" / wf_name, valid_wf)

    return root


class VerifyRepoTests(unittest.TestCase):
    def test_minimal_repo_baseline_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            summary = vr.verify_repo(root)
            self.assertTrue(summary.startswith("verify_repo OK"))

    def test_script_tag_collector_positive_and_negative(self) -> None:
        valid_cases = [
            '<head><script src="/assets/js/govdata.js" defer></script></head>',
            '<head><script src="/assets/js/govdata.js?v=10" defer></script></head>',
            '<head><script src="/assets/js/govdata.js?v=a1b2c3d4" defer></script></head>',
        ]
        for html in valid_cases:
            with self.subTest(valid=html):
                self.assertTrue(vr._has_single_allowed_script(html))

        invalid_cases = [
            '<head><script>alert(1)</script></head>',
            '<head><script src="/assets/js/govdata.js" defer/></head>',
            '<head><script src="/assets/js/govdata.js" defer></head>',
            '<head><script src="https://evil.example/x.js" defer></script></head>',
            '<head><script src="/assets/js/govdata.js?v=ZZZZ" defer></script></head>',
            '<head><script src="/assets/js/govdata.js" defer>x</script></head>',
            '<head><script src="/assets/js/govdata.js" defer></script><script src="/assets/js/govdata.js" defer></script></head>',
        ]
        for html in invalid_cases:
            with self.subTest(invalid=html):
                self.assertFalse(vr._has_single_allowed_script(html))

    def test_no_script_allowed_on_404_and_region_unavailable(self) -> None:
        for rel in ("404.html", "region-unavailable/index.html"):
            with self.subTest(page=rel), tempfile.TemporaryDirectory() as tmp:
                root = _make_minimal_repo(Path(tmp))
                _write_lf(
                    root / "site" / rel,
                    '<html><body><script src="/assets/js/govdata.js" defer></script></body></html>\n',
                )
                with self.assertRaisesRegex(AssertionError, "Forbidden <script>"):
                    vr.verify_repo(root)

    def test_govdata_js_forbidden_sinks_and_setattribute(self) -> None:
        bad_snippets = [
            ("innerHTML", "el." + "inner" + "HTML = 'x';\n"),
            ("outerHTML", "el." + "outer" + "HTML = 'x';\n"),
            ("insertAdjacentHTML", "el." + "insertAdjacent" + "HTML('beforeend', 'x');\n"),
            ("document.write", "document." + "write('x');\n"),
            ("document.writeln", "document." + "writeln('x');\n"),
            ("createContextualFragment", "range." + "createContextualFragment('x');\n"),
            ("DOMParser", "new " + "DOMParser().parseFromString('<a/>', 'text/html');\n"),
            ("eval", "ev" + "al('1+1');\n"),
            ("new Function", "new " + "Function('return 1');\n"),
            ("setAttribute onclick", "el.setAttribute('onclick', 'x');\n"),
            ("setAttribute style", 'el.setAttribute("style", "color:red");\n'),
            ("setAttributeNS onclick", "el.setAttributeNS(null, 'onload', 'x');\n"),
        ]
        for label, snippet in bad_snippets:
            with self.subTest(sink=label), tempfile.TemporaryDirectory() as tmp:
                root = _make_minimal_repo(Path(tmp))
                _write_lf(root / "site" / "assets" / "js" / "govdata.js", snippet)
                with self.assertRaisesRegex(AssertionError, "Forbidden"):
                    vr.verify_repo(root)

    def test_headers_csp_s_maxage_and_region_unavailable_checks(self) -> None:
        # Positive
        vr._verify_headers(_VALID_HEADERS)

        # Missing required CSP directives
        for directive in ("script-src-attr 'none'", "object-src 'none'", "frame-ancestors 'none'"):
            with self.subTest(missing=directive):
                broken = _VALID_HEADERS.replace(directive, "")
                with self.assertRaisesRegex(AssertionError, "missing required directive"):
                    vr._verify_headers(broken)

        # Unsafe-inline rejected
        with self.assertRaisesRegex(AssertionError, "Forbidden CSP directive"):
            vr._verify_headers(_VALID_HEADERS.replace("style-src 'self'", "style-src 'self' 'unsafe-inline'"))

        # s-maxage paired with stale-while-revalidate rejected (G7)
        with self.assertRaisesRegex(AssertionError, "Forbidden s-maxage"):
            vr._verify_headers(
                _VALID_HEADERS.replace(
                    "max-age=300, stale-while-revalidate=3600",
                    "max-age=300, s-maxage=60, stale-while-revalidate=3600",
                )
            )

        # Missing Cache-Control: private, no-store on /region-unavailable/
        with self.assertRaisesRegex(AssertionError, "/region-unavailable/"):
            vr._verify_headers(_VALID_HEADERS.replace("Cache-Control: private, no-store", "Cache-Control: public, max-age=60"))

    def test_g2_r2_manifest_limits_and_integrity(self) -> None:
        self.assertEqual(vr.G2_R2_SOFT_LIMIT_BYTES, 8_000_000_000)
        self.assertEqual(vr.G2_R2_HARD_LIMIT_BYTES, 8_500_000_000)

        # soft_limit_bytes > 8_000_000_000
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            mp = root / "state" / "r2-manifest.json"
            data = json.loads(mp.read_text(encoding="utf-8"))
            data["soft_limit_bytes"] = 8_589_934_592
            _write_json(mp, data)
            with self.assertRaisesRegex(AssertionError, "soft_limit_bytes"):
                vr.verify_repo(root)

        # hard_limit_bytes > 8_500_000_000
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            mp = root / "state" / "r2-manifest.json"
            data = json.loads(mp.read_text(encoding="utf-8"))
            data["hard_limit_bytes"] = 9_126_805_504
            _write_json(mp, data)
            with self.assertRaisesRegex(AssertionError, "hard_limit_bytes"):
                vr.verify_repo(root)

        # total_bytes mismatch
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            mp = root / "state" / "r2-manifest.json"
            data = json.loads(mp.read_text(encoding="utf-8"))
            data["total_bytes"] = 999
            _write_json(mp, data)
            with self.assertRaisesRegex(AssertionError, "total_bytes"):
                vr.verify_repo(root)

        # Invalid SHA-256 hash
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            mp = root / "state" / "r2-manifest.json"
            data = json.loads(mp.read_text(encoding="utf-8"))
            data["objects"]["v1/catalog/index.json"]["sha256"] = "not-a-sha"
            _write_json(mp, data)
            with self.assertRaisesRegex(AssertionError, "Invalid sha256"):
                vr.verify_repo(root)

        # daily_puts.count > 5000
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            mp = root / "state" / "r2-manifest.json"
            data = json.loads(mp.read_text(encoding="utf-8"))
            data["daily_puts"] = {"date": "2026-12-29", "count": 5001}
            _write_json(mp, data)
            with self.assertRaisesRegex(AssertionError, "daily_puts"):
                vr.verify_repo(root)

    def test_g2_pages_file_count_and_size_caps(self) -> None:
        self.assertEqual(vr.G2_PAGES_MAX_FILES, 5000)
        self.assertEqual(vr.G2_PAGES_MAX_FILE_BYTES, 5 * 1024 * 1024)

        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            with mock.patch.object(vr, "G2_PAGES_MAX_FILES", 5):
                with self.assertRaisesRegex(AssertionError, "must stay strictly below 5"):
                    vr.verify_repo(root)

        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            with mock.patch.object(vr, "G2_PAGES_MAX_FILE_BYTES", 64):
                with self.assertRaisesRegex(AssertionError, "must stay strictly below 5 MiB"):
                    vr.verify_repo(root)

    def test_g9_workflow_pins_permissions_persist_credentials_and_raw_ids(self) -> None:
        # Workflow with sibling `- name:` + `uses:` + `with: persist-credentials: false` passes
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            _write_lf(
                root / ".github" / "workflows" / "ci.yml",
                "name: CI\non: [push]\npermissions:\n  contents: read\njobs:\n  j:\n"
                "    runs-on: ubuntu-latest\n    steps:\n"
                "      - name: Checkout repo\n"
                f"        uses: actions/checkout@{_VALID_SHA40} # v7\n"
                "        with:\n"
                "          persist-credentials: false\n",
            )
            vr.verify_repo(root)

        # Unpinned tag in .yaml workflow file
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            _write_lf(
                root / ".github" / "workflows" / "extra.yaml",
                "name: Extra\non: [push]\npermissions:\n  contents: read\njobs:\n  j:\n"
                "    runs-on: ubuntu-latest\n    steps:\n"
                "      - uses: actions/checkout@v7\n"
                "        with:\n"
                "          persist-credentials: false\n",
            )
            with self.assertRaisesRegex(AssertionError, "not pinned by full SHA"):
                vr.verify_repo(root)

        # Missing top-level permissions:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            _write_lf(
                root / ".github" / "workflows" / "ci.yml",
                "name: CI\non: [push]\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps:\n"
                f"      - uses: actions/checkout@{_VALID_SHA40}\n"
                "        with:\n          persist-credentials: false\n",
            )
            with self.assertRaisesRegex(AssertionError, "permissions:"):
                vr.verify_repo(root)

        # Missing persist-credentials: false
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            _write_lf(
                root / ".github" / "workflows" / "ci.yml",
                "name: CI\non: [push]\npermissions:\n  contents: read\njobs:\n  j:\n"
                "    runs-on: ubuntu-latest\n    steps:\n"
                f"      - uses: actions/checkout@{_VALID_SHA40}\n",
            )
            with self.assertRaisesRegex(AssertionError, "persist-credentials: false"):
                vr.verify_repo(root)

        # Raw UUID inside .github/workflows/ci.yml is caught (no exemption!)
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            raw_uuid = "-".join(["12345678", "1234", "5678", "1234", "123456789abc"])
            wf = root / ".github" / "workflows" / "ci.yml"
            _write_lf(wf, wf.read_text(encoding="utf-8") + f"# leaked {raw_uuid}\n")
            with self.assertRaisesRegex(AssertionError, "Raw UUID"):
                vr.verify_repo(root)

        # Raw 32-hex ID inside .github/workflows/ci.yml is caught (no exemption!)
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            raw_hex32 = "0123456789abcdef" * 2
            wf = root / ".github" / "workflows" / "ci.yml"
            _write_lf(wf, wf.read_text(encoding="utf-8") + f"# acct {raw_hex32}\n")
            with self.assertRaisesRegex(AssertionError, "Raw 32-char hex ID"):
                vr.verify_repo(root)

    def test_g9_bom_crlf_and_sha256_git_check(self) -> None:
        # UTF-8 BOM rejected
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            p = root / "SECURITY.md"
            p.write_bytes(b"\xef\xbb\xbf# Security\n")
            with self.assertRaisesRegex(AssertionError, "UTF-8 BOM"):
                vr.verify_repo(root)

        # CRLF rejected
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            p = root / "SECURITY.md"
            p.write_bytes(b"# Security\r\n")
            with self.assertRaisesRegex(AssertionError, "CRLF/CR"):
                vr.verify_repo(root)

        # Git SHA-1 rejected when .git exists
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            (root / ".git").mkdir()
            fake_sha1 = subprocess.CompletedProcess(args=["git"], returncode=0, stdout="sha1\n", stderr="")
            with mock.patch("scripts.verify_repo.subprocess.run", return_value=fake_sha1):
                with self.assertRaisesRegex(AssertionError, "Expected git object format sha256"):
                    vr.verify_repo(root)

    def test_g6_bilingual_g11_contact_g12_title_security_txt_and_links(self) -> None:
        # Empty title_fr / summary_fr rejected (G6)
        for field in ("title_fr", "summary_fr"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                root = _make_minimal_repo(Path(tmp))
                dp = root / "config" / "datasets.json"
                cfg = json.loads(dp.read_text(encoding="utf-8"))
                cfg["datasets"][0][field] = "   "
                _write_json(dp, cfg)
                with self.assertRaisesRegex(AssertionError, field):
                    vr.verify_repo(root)

        # Expired RFC 9116 security.txt rejected
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            _write_lf(
                root / "site" / ".well-known" / "security.txt",
                "Contact: mailto:security@enhancedheuristics.ca\n"
                "Expires: 2020-01-01T00:00:00.000Z\n"
                "Canonical: https://govdata.eyeeh.ca/.well-known/security.txt\n",
            )
            with self.assertRaisesRegex(AssertionError, "in the past"):
                vr.verify_repo(root)

        # Broken internal HTML href & src rejected
        for bad_link, expect in (
            ('<a href="/does-not-exist/">Bad</a>', "Broken internal link"),
            ('<img src="/assets/missing.svg" alt="x">', "Broken internal link"),
            ('<a href="#missing-anchor">Jump</a>', "Broken anchor"),
            ('<a href="//evil.example/x">ProtoRel</a>', "Invalid internal"),
        ):
            with self.subTest(link=bad_link), tempfile.TemporaryDirectory() as tmp:
                root = _make_minimal_repo(Path(tmp))
                ap = root / "site" / "about" / "index.html"
                _write_lf(
                    ap,
                    '<!DOCTYPE html>\n<html lang="en"><head>'
                    '<script src="/assets/js/govdata.js?v=a1b2c3d4" defer></script></head>'
                    f'<body>{bad_link}</body></html>\n',
                )
                with self.assertRaisesRegex(AssertionError, expect):
                    vr.verify_repo(root)

        # Forbidden stale phone number rejected (G11)
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            stale_phone = "416" + "-" + "276" + "-" + "2021"
            _write_lf(root / "NOTICE", f"Call {stale_phone}\n")
            with self.assertRaisesRegex(AssertionError, "Forbidden stale phone"):
                vr.verify_repo(root)

        # Forbidden protected title rejected (G12)
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            bad_word = "eng" + "ineer"
            _write_lf(root / "NOTICE", f"Maintained by a {bad_word}.\n")
            with self.assertRaisesRegex(AssertionError, "Forbidden protected title"):
                vr.verify_repo(root)

    def test_json_schema_validation_checks(self) -> None:
        # Missing required schema file
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            (root / "site" / "api" / "schemas" / "dataset-manifest.schema.json").unlink()
            with self.assertRaisesRegex(AssertionError, "Missing JSON Schema"):
                vr.verify_repo(root)

        # Invalid schema missing properties
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_minimal_repo(Path(tmp))
            _write_json(
                root / "site" / "api" / "schemas" / "dataset-latest.schema.json",
                {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object"},
            )
            with self.assertRaisesRegex(AssertionError, "Invalid JSON Schema"):
                vr.verify_repo(root)


if __name__ == "__main__":
    unittest.main()
