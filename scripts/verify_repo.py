#!/usr/bin/env python3
"""Zero-dependency repository invariant verifier for EyeEh GovData (G1-G12)."""

from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.lib.fetch_quarantine import QuarantineError, validate_public_https_url
from scripts.lib.harvesters import ALLOWED_HARVESTERS

REQUIRED_ROOT_FILES = (
    ".gitattributes",
    ".gitignore",
    "AGENTS.md",
    "LICENSE",
    "NOTICE",
    "README.md",
    "SECURITY.md",
    "config/domains.json",
    "config/jurisdictions.json",
    "config/portals.json",
    "config/datasets.json",
    "config/licenses.json",
    "config/edge-plan.json",
    "state/r2-manifest.json",
    "scripts/lib/__init__.py",
    "scripts/lib/fetch_quarantine.py",
    "scripts/lib/change_tracker.py",
    "scripts/lib/harvesters.py",
    "scripts/lib/intelligence.py",
    "scripts/lib/normalize.py",
    "scripts/lib/openapi_spec.py",
    "scripts/lib/r2_publish.py",
    "scripts/lib/shards.py",
    "scripts/sync_datasets.py",
    "scripts/sync_catalog.py",
    "scripts/build_site.py",
    "scripts/verify_repo.py",
    "scripts/verify_live.py",
    "site/favicon.svg",
    "site/assets/css/govdata.css",
    "site/assets/js/govdata.js",
    ".github/workflows/ci.yml",
    ".github/workflows/codeql.yml",
    ".github/workflows/deploy-pages.yml",
    ".github/workflows/sync-daily.yml",
    ".github/workflows/sync-weekly.yml",
    ".github/workflows/sync-monthly.yml",
)

EXPECTED_DOMAINS = (
    "spending",
    "registries",
    "legislation",
    "health-environment",
    "economy-stats",
    "regional-municipal",
)

EXPECTED_JURISDICTIONS = (
    "CA", "BC", "AB", "SK", "MB", "ON", "QC", "NB", "NS", "PE", "NL", "YT", "NT", "NU"
)

ALLOWED_PROTOCOLS = {
    "ckan_v3",
    "socrata_soda",
    "arcgis_hub",
    "opendatasoft",
    "rest_json",
    "xml_git",
    "csv_tables",
    "ogc_api",
}

ALLOWED_SCRIPT_SRC_RE = re.compile(r"^/assets/js/govdata\.js(?:\?v=\d+)?$")
INLINE_STYLE_TAG_RE = re.compile(r"<style(?:\s|>|/)", re.IGNORECASE)
INLINE_STYLE_ATTR_RE = re.compile(r"<[a-zA-Z][^>]*\s+style\s*=", re.IGNORECASE)
INLINE_EVENT_ATTR_RE = re.compile(r"<[a-zA-Z][^>]*\s+on[a-zA-Z]+\s*=", re.IGNORECASE)
UNSAFE_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write")
EVAL_CALL_RE = re.compile(r"\beval\s*\(")
NEW_FUNCTION_RE = re.compile(r"\bnew\s+Function\b")
S_MAXAGE_RE = re.compile(r"\bs-maxage=\d+", re.IGNORECASE)
UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
HEX32_RE = re.compile(r"\b[0-9a-f]{32}\b", re.IGNORECASE)
WORKFLOW_USES_RE = re.compile(r"^\s*(?:-\s*)?uses\s*:\s*(.+?)\s*$")
WORKFLOW_FULL_SHA_RE = re.compile(r"^[^@\s]+@(?:[0-9a-f]{40}|[0-9a-f]{64})$")
FORBIDDEN_TITLE_RE = re.compile(
    r"\b(?:" + "eng" + r"ineer\w*|ing" + r"[e\u00e9]nieur\w*|ing" + r"[e\u00e9]nierie\w*)",
    re.IGNORECASE,
)

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".wrangler", ".cf", "dist", "output", ".venv"}
BINARY_EXTS = {".png", ".ico", ".jpg", ".jpeg", ".gif", ".webp", ".woff2", ".pdf"}
NO_SCRIPT_HTML = frozenset({"404.html", "region-unavailable/index.html"})


class _ScriptTagCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.scripts: list[tuple[str, list[tuple[str, str | None]], str, bool]] = []
        self.unmatched_end_tags = 0
        self._in_script = False
        self._start_text = ""
        self._attrs: list[tuple[str, str | None]] = []
        self._body_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self._in_script = True
            self._start_text = self.get_starttag_text() or ""
            self._attrs = list(attrs)
            self._body_parts = []

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._body_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script":
            if self._in_script:
                self.scripts.append((self._start_text, self._attrs, "".join(self._body_parts), True))
                self._in_script = False
            else:
                self.unmatched_end_tags += 1


def _has_single_allowed_script(html: str) -> bool:
    lower = html.lower()
    if lower.count("<script") != 1 or lower.count("</script") != 1:
        return False
    parser = _ScriptTagCollector()
    parser.feed(html)
    parser.close()
    if parser.unmatched_end_tags != 0 or len(parser.scripts) != 1:
        return False
    start_text, attrs, body, closed = parser.scripts[0]
    if not closed or body != "" or len(attrs) != 2:
        return False
    (k0, v0), (k1, v1) = attrs
    if k0 != "src" or v0 is None or not ALLOWED_SCRIPT_SRC_RE.fullmatch(v0):
        return False
    if k1 != "defer" or v1 is not None:
        return False
    expected = f'<script src="{v0}" defer>'
    return start_text == expected and f"{expected}</script>" in html


def find_unescaped_currency(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    fence_char: str | None = None
    fence_len = 0
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip(" ")
        if fence_char is not None:
            marker_len = len(stripped) - len(stripped.lstrip(fence_char))
            if marker_len >= fence_len and stripped[marker_len:].strip() == "":
                fence_char = None
            continue
        if stripped and stripped[0] in ("`", "~"):
            first = stripped[0]
            marker_len = len(stripped) - len(stripped.lstrip(first))
            if marker_len >= 3 and (first == "~" or "`" not in stripped[marker_len:]):
                fence_char = first
                fence_len = marker_len
                continue
        in_tick = False
        for i, ch in enumerate(line):
            if ch == "`":
                in_tick = not in_tick
                continue
            if not in_tick and ch == "$" and i + 1 < len(line) and line[i + 1].isdigit():
                bs = 0
                pos = i - 1
                while pos >= 0 and line[pos] == "\\":
                    bs += 1
                    pos -= 1
                if bs % 2 == 0:
                    hits.append((line_no, line[max(0, i - 8) : min(len(line), i + 12)]))
    return hits


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_repo(repo_root: Path) -> str:
    # 1. Git SHA-256 object format check
    if (repo_root / ".git").exists():
        res = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--show-object-format"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or res.stdout.strip() != "sha256":
            raise AssertionError(f"Expected git object format sha256, got {res.stdout.strip()!r}")

    # 2. Required files & Zero-Worker check
    for rel in REQUIRED_ROOT_FILES:
        if not (repo_root / rel).is_file():
            raise AssertionError(f"Missing required file: {rel}")
    if (repo_root / "site" / "_worker.js").exists():
        raise AssertionError("Forbidden site/_worker.js present (G1)")
    if (repo_root / "site" / "functions").exists():
        raise AssertionError("Forbidden site/functions/ present (G1)")

    # 3. Config schema & cross-reference checks
    domains_cfg = _load_json(repo_root / "config" / "domains.json")
    jurs_cfg = _load_json(repo_root / "config" / "jurisdictions.json")
    portals_cfg = _load_json(repo_root / "config" / "portals.json")
    datasets_cfg = _load_json(repo_root / "config" / "datasets.json")
    licenses_cfg = _load_json(repo_root / "config" / "licenses.json")
    edge_cfg = _load_json(repo_root / "config" / "edge-plan.json")
    manifest = _load_json(repo_root / "state" / "r2-manifest.json")

    domains = domains_cfg["domains"]
    domain_slugs = [d["slug"] for d in domains]
    if tuple(domain_slugs) != EXPECTED_DOMAINS:
        raise AssertionError(f"Unexpected domain slugs: {domain_slugs}")

    jurs = jurs_cfg["jurisdictions"]
    jur_codes = [j["code"] for j in jurs]
    if set(jur_codes) != set(EXPECTED_JURISDICTIONS) or len(jur_codes) != 14:
        raise AssertionError(f"Expected 14 jurisdictions {EXPECTED_JURISDICTIONS}, got {jur_codes}")

    licenses = licenses_cfg["licenses"]
    lic_by_id = {lic["license_id"]: lic for lic in licenses}
    if len(lic_by_id) != len(licenses):
        raise AssertionError("Duplicate license_id in config/licenses.json")
    for lic in licenses:
        if lic.get("mirror_allowed") is not True:
            raise AssertionError(f"Allowlist licence {lic['license_id']} must set mirror_allowed=true")
        validate_public_https_url(lic["url"], label=f"license.{lic['license_id']}.url")

    portals = portals_cfg["portals"]
    portal_by_id = {p["portal_id"]: p for p in portals}
    if len(portal_by_id) != len(portals):
        raise AssertionError("Duplicate portal_id in config/portals.json")
    for p in portals:
        if p["jurisdiction"] not in jur_codes:
            raise AssertionError(f"Portal {p['portal_id']} invalid jurisdiction {p['jurisdiction']}")
        if p["license_id"] not in lic_by_id:
            raise AssertionError(f"Portal {p['portal_id']} invalid license_id {p['license_id']}")
        if p["protocol"] not in ALLOWED_PROTOCOLS:
            raise AssertionError(f"Portal {p['portal_id']} invalid protocol {p['protocol']}")
        allowed = p["allowed_hosts"]
        validate_public_https_url(p["portal_url"], allowed_hosts=allowed, label=f"{p['portal_id']}.portal_url")
        validate_public_https_url(p["api_base_url"], allowed_hosts=allowed, label=f"{p['portal_id']}.api_base_url")

    for j in jurs:
        if j["primary_portal_id"] not in portal_by_id:
            raise AssertionError(f"Jurisdiction {j['code']} unknown primary_portal_id {j['primary_portal_id']}")
        if j.get("license_id") not in lic_by_id:
            raise AssertionError(f"Jurisdiction {j['code']} unknown license_id {j.get('license_id')!r}")
        for url_key in ("legislature_url", "laws_url", "stats_url"):
            if url_key in j:
                validate_public_https_url(j[url_key], label=f"jurisdiction.{j['code']}.{url_key}")

    datasets = datasets_cfg["datasets"]
    ds_ids = set()
    for ds in datasets:
        did = ds["dataset_id"]
        if did in ds_ids:
            raise AssertionError(f"Duplicate dataset_id: {did}")
        ds_ids.add(did)
        if ds["domain"] not in domain_slugs:
            raise AssertionError(f"Dataset {did} unknown domain {ds['domain']}")
        if ds["jurisdiction"] not in jur_codes:
            raise AssertionError(f"Dataset {did} unknown jurisdiction {ds['jurisdiction']}")
        if ds["portal_id"] not in portal_by_id:
            raise AssertionError(f"Dataset {did} unknown portal_id {ds['portal_id']}")
        if ds["license_id"] not in lic_by_id or lic_by_id[ds["license_id"]]["mirror_allowed"] is not True:
            raise AssertionError(f"Dataset {did} invalid or disallowed license_id {ds['license_id']}")
        if ds["cadence"] not in ("daily", "weekly", "monthly"):
            raise AssertionError(f"Dataset {did} invalid cadence {ds['cadence']}")
        if ds.get("harvester") not in ALLOWED_HARVESTERS:
            raise AssertionError(f"Dataset {did} invalid harvester {ds.get('harvester')!r}")
        if ds.get("data_kind") not in ("row_level", "catalog_index"):
            raise AssertionError(f"Dataset {did} invalid data_kind {ds.get('data_kind')!r}")
        if not isinstance(ds["max_bytes"], int) or ds["max_bytes"] <= 0 or ds["max_bytes"] > 26214400:
            raise AssertionError(f"Dataset {did} invalid max_bytes {ds['max_bytes']}")
        allowed = ds["allowed_hosts"]
        validate_public_https_url(ds["upstream_url"], allowed_hosts=allowed, label=f"{did}.upstream_url")
        validate_public_https_url(ds["portal_page_url"], allowed_hosts=allowed, label=f"{did}.portal_page_url")

    # 4. Edge plan & R2 manifest checks
    for host_key in ("site_host", "api_host"):
        host = edge_cfg[host_key]
        if not host.endswith(".eyeeh.ca") or host.count(".") != 2:
            raise AssertionError(f"{host_key} must be a single-level *.eyeeh.ca subdomain for Free Universal SSL: {host}")
    for cc_key in ("cache_control_mutable", "cache_control_immutable_shard"):
        cc = edge_cfg[cc_key]
        if S_MAXAGE_RE.search(cc):
            raise AssertionError(f"Forbidden s-maxage in {cc_key}: {cc}")
    if len(edge_cfg["ceh_waf_1_govdata_api_branch"]) >= 4096:
        raise AssertionError("ceh_waf_1_govdata_api_branch exceeds 4096 char WAF expression limit")
    if manifest["hard_limit_bytes"] > 10 * 1024 * 1024 * 1024:
        raise AssertionError("R2 hard_limit_bytes exceeds 10 GB Free tier")

    # 5. Zero-XSS verification on site HTML & JS
    site_dir = repo_root / "site"
    html_files = sorted(site_dir.rglob("*.html"))
    if not html_files:
        raise AssertionError("No HTML files found under site/")
    for html_path in html_files:
        rel = html_path.relative_to(site_dir).as_posix()
        text = html_path.read_text(encoding="utf-8")
        if INLINE_STYLE_TAG_RE.search(text):
            raise AssertionError(f"Inline <style> found in site/{rel}")
        if INLINE_STYLE_ATTR_RE.search(text):
            raise AssertionError(f"Inline style= attribute found in site/{rel}")
        if INLINE_EVENT_ATTR_RE.search(text):
            raise AssertionError(f"Inline event handler attribute found in site/{rel}")
        if "&amp;amp;" in text:
            raise AssertionError(f"Double-escaped &amp;amp; found in site/{rel}")
        if rel in NO_SCRIPT_HTML:
            if "<script" in text.lower():
                raise AssertionError(f"Forbidden <script> in site/{rel}")
        else:
            if not _has_single_allowed_script(text):
                raise AssertionError(f"site/{rel} must contain exactly one deferred /assets/js/govdata.js script tag")

    js_text = (site_dir / "assets" / "js" / "govdata.js").read_text(encoding="utf-8")
    for sink in UNSAFE_SINKS:
        if sink in js_text:
            raise AssertionError(f"Forbidden DOM sink {sink!r} in site/assets/js/govdata.js")
    if EVAL_CALL_RE.search(js_text) or NEW_FUNCTION_RE.search(js_text):
        raise AssertionError("Forbidden eval/new Function in site/assets/js/govdata.js")

    # 6. _headers CSP & RFC 9111 checks
    headers_text = (site_dir / "_headers").read_text(encoding="utf-8")
    for bad in ("unsafe-inline", "unsafe-eval", "wasm-unsafe-eval"):
        if bad in headers_text:
            raise AssertionError(f"Forbidden CSP directive {bad!r} in site/_headers")
    if S_MAXAGE_RE.search(headers_text):
        raise AssertionError("Forbidden s-maxage in site/_headers (G7)")
    if "https://govdata-api.eyeeh.ca" not in headers_text:
        raise AssertionError("site/_headers CSP missing https://govdata-api.eyeeh.ca connect-src")

    # 7. sitemap.xml validation
    sitemap_root = ET.fromstring((site_dir / "sitemap.xml").read_text(encoding="utf-8"))
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = {el.text.strip() for el in sitemap_root.findall("sm:url/sm:loc", ns) if el.text}
    expected_locs = set()
    for html_path in html_files:
        rel = html_path.relative_to(site_dir).as_posix()
        if rel in NO_SCRIPT_HTML:
            continue
        loc = "https://govdata.eyeeh.ca/" if rel == "index.html" else f"https://govdata.eyeeh.ca/{rel.removesuffix('index.html')}"
        expected_locs.add(loc)
    if locs != expected_locs:
        raise AssertionError(f"sitemap.xml mismatch: extra={locs - expected_locs}, missing={expected_locs - locs}")

    # 7b. OpenAPI 3.1.0 & JSON Schema check
    openapi_path = site_dir / "api" / "openapi.json"
    if not openapi_path.is_file():
        raise AssertionError("Missing site/api/openapi.json")
    oa_obj = _load_json(openapi_path)
    if oa_obj.get("openapi") != "3.1.0" or not oa_obj.get("paths"):
        raise AssertionError("Invalid OpenAPI 3.1.0 spec in site/api/openapi.json")

    # 8. Workflows full-SHA pin check
    for wf in sorted((repo_root / ".github" / "workflows").glob("*.yml")):
        for line_no, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), start=1):
            m = WORKFLOW_USES_RE.match(line)
            if not m:
                continue
            ref = m.group(1).split("#", 1)[0].strip().strip('"').strip("'")
            if not WORKFLOW_FULL_SHA_RE.fullmatch(ref):
                raise AssertionError(f"{wf.name}:{line_no} action not pinned by full SHA: {ref!r}")

    # 9. Repository-wide encoding, LF, UUID/HEX32, currency, and G12 checks
    for path in sorted(repo_root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts) or not path.is_file():
            continue
        if path.suffix.lower() in BINARY_EXTS:
            continue
        raw = path.read_bytes()
        rel = path.relative_to(repo_root).as_posix()
        if raw.startswith(b"\xef\xbb\xbf"):
            raise AssertionError(f"UTF-8 BOM found in {rel}")
        if b"\r" in raw:
            raise AssertionError(f"CRLF/CR line ending found in {rel}")
        text = raw.decode("utf-8")
        if FORBIDDEN_TITLE_RE.search(text):
            raise AssertionError(f"Forbidden protected title term found in {rel} (G12)")
        if path.suffix.lower() == ".md":
            hits = find_unescaped_currency(text)
            if hits:
                raise AssertionError(f"Unescaped currency in {rel}: {hits[:3]}")
        if rel not in (
            ".github/workflows/ci.yml",
            ".github/workflows/codeql.yml",
            ".github/workflows/deploy-pages.yml",
            ".github/workflows/sync-daily.yml",
            ".github/workflows/sync-weekly.yml",
            ".github/workflows/sync-monthly.yml",
        ):
            if UUID_RE.search(text):
                raise AssertionError(f"Raw UUID found in {rel} (G9)")
            if HEX32_RE.search(text):
                raise AssertionError(f"Raw 32-char hex ID found in {rel} (G9)")

    return (
        f"verify_repo OK ({len(domains)} domains, {len(jurs)} jurisdictions, "
        f"{len(portals)} portals, {len(datasets)} datasets, {len(licenses)} licences, "
        f"{len(html_files)} HTML pages, sha256 git, Zero-XSS, CSP, G1-G12 clean)"
    )


def main() -> int:
    try:
        summary = verify_repo(REPO_ROOT)
    except (AssertionError, QuarantineError, ValueError, ET.ParseError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
