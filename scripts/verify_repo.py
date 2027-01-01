#!/usr/bin/env python3
"""Zero-dependency repository invariant verifier for EyeEh GovData (G1-G12)."""

from __future__ import annotations

from datetime import datetime, timezone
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

REQUIRED_SCHEMA_FILES = (
    "catalog-index.schema.json",
    "dataset-latest.schema.json",
    "dataset-manifest.schema.json",
)

G2_R2_SOFT_LIMIT_BYTES = 8_000_000_000
G2_R2_HARD_LIMIT_BYTES = 8_500_000_000
G2_DAILY_PUT_CAP = 5000
G2_PAGES_MAX_FILES = 5000
G2_PAGES_MAX_FILE_BYTES = 5 * 1024 * 1024

ALLOWED_SCRIPT_SRC_RE = re.compile(r"^/assets/js/govdata\.js(?:\?v=[0-9a-f]{1,16})?$")
INLINE_STYLE_TAG_RE = re.compile(r"<style(?:\s|>|/)", re.IGNORECASE)
INLINE_STYLE_ATTR_RE = re.compile(r"<[a-zA-Z][^>]*\s+style\s*=", re.IGNORECASE)
INLINE_EVENT_ATTR_RE = re.compile(r"<[a-zA-Z][^>]*\s+on[a-zA-Z]+\s*=", re.IGNORECASE)
UNSAFE_SINKS = (
    "innerHTML",
    "outerHTML",
    "insertAdjacentHTML",
    "document.write",
    "document.writeln",
    "createContextualFragment",
    "DOMParser",
)
EVAL_CALL_RE = re.compile(r"\beval\s*\(")
NEW_FUNCTION_RE = re.compile(r"\bnew\s+Function\b")
UNSAFE_SET_ATTR_RE = re.compile(
    r"\b(?:setAttribute\s*\(\s*|setAttributeNS\s*\(\s*[^,\n]+,\s*)['\"](?:on[a-zA-Z]+|style)['\"]",
    re.IGNORECASE,
)
S_MAXAGE_RE = re.compile(r"\bs-maxage\s*=\s*\d+", re.IGNORECASE)
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
HEX32_RE = re.compile(r"\b[0-9a-f]{32}\b", re.IGNORECASE)
WORKFLOW_USES_RE = re.compile(r"^\s*(?:-\s*)?uses\s*:\s*(.+?)\s*$")
WORKFLOW_FULL_SHA_RE = re.compile(r"^[^@\s]+@(?:[0-9a-f]{40}|[0-9a-f]{64})$")
WORKFLOW_PERMS_RE = re.compile(r"^permissions\s*:", re.MULTILINE)
FORBIDDEN_CROSS_ORG_RE = re.compile(r"\b(?:" + "titan" + r"hold|" + "titan" + r"holdca)\b", re.IGNORECASE)
FORBIDDEN_PHONE_1 = "416" + "-" + "276" + "-" + "2021"
FORBIDDEN_PHONE_2 = "416" + "276" + "2021"
FORBIDDEN_TITLE_RE = re.compile(
    r"\b(?:" + "eng" + r"ineer\w*|ing" + r"[e\u00e9]nieur\w*|ing" + r"[e\u00e9]nierie\w*)",
    re.IGNORECASE,
)

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".wrangler", ".cf", "dist", "output", ".venv"}
BINARY_EXTS = {".png", ".ico", ".jpg", ".jpeg", ".gif", ".webp", ".woff2", ".pdf"}
NO_SCRIPT_HTML = frozenset({"404.html", "region-unavailable/index.html"})


class _ScriptTagCollector(HTMLParser):
    """Collects <script> elements via stdlib HTMLParser without regex tag filtering."""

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
            if self._in_script:
                self.scripts.append((self._start_text, self._attrs, "".join(self._body_parts), False))
            self._in_script = True
            self._start_text = self.get_starttag_text() or ""
            self._attrs = list(attrs)
            self._body_parts = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self.scripts.append((self.get_starttag_text() or "", list(attrs), "", False))

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._body_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script":
            if self._in_script:
                self.scripts.append((self._start_text, self._attrs, "".join(self._body_parts), True))
                self._in_script = False
                self._start_text = ""
                self._attrs = []
                self._body_parts = []
            else:
                self.unmatched_end_tags += 1

    def close(self) -> None:
        super().close()
        if self._in_script:
            self.scripts.append((self._start_text, self._attrs, "".join(self._body_parts), False))
            self._in_script = False


class _LinkCollector(HTMLParser):
    """Collects element IDs and href/src/action attributes for static link verification."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.links: list[tuple[str, str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, val in attrs:
            if not val:
                continue
            low = key.lower()
            if low == "id":
                self.ids.add(val)
            elif low in ("href", "src", "action"):
                self.links.append((tag.lower(), low, val))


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


def _require_non_empty_str(obj: dict, key: str, label: str) -> None:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise AssertionError(f"Missing or empty {key!r} on {label}")


def _verify_headers(headers_text: str) -> None:
    for bad in ("unsafe-inline", "unsafe-eval", "wasm-unsafe-eval"):
        if bad in headers_text:
            raise AssertionError(f"Forbidden CSP directive {bad!r} in site/_headers")
    if S_MAXAGE_RE.search(headers_text):
        raise AssertionError("Forbidden s-maxage in site/_headers (G7)")

    sections: dict[str, list[str]] = {}
    current_route: str | None = None
    for raw_line in headers_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not raw_line[0].isspace():
            current_route = stripped
            sections.setdefault(current_route, [])
        elif current_route is not None:
            sections[current_route].append(stripped)

    global_hdrs = sections.get("/*", [])
    if not global_hdrs:
        raise AssertionError("site/_headers missing global '/*' section")
    csp_lines = [h for h in global_hdrs if h.lower().startswith("content-security-policy:")]
    if not csp_lines:
        raise AssertionError("site/_headers missing Content-Security-Policy on '/*'")
    csp = csp_lines[0]
    for directive in (
        "default-src 'self'",
        "script-src 'self'",
        "script-src-attr 'none'",
        "style-src 'self'",
        "connect-src 'self' https://govdata-api.eyeeh.ca",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
    ):
        if directive not in csp:
            raise AssertionError(f"site/_headers CSP missing required directive {directive!r}")

    if not any(h.lower() == "x-content-type-options: nosniff" for h in global_hdrs):
        raise AssertionError("site/_headers missing 'X-Content-Type-Options: nosniff'")
    if not any(h.lower() == "x-frame-options: deny" for h in global_hdrs):
        raise AssertionError("site/_headers missing 'X-Frame-Options: DENY'")
    if not any(
        h.lower().startswith("strict-transport-security:")
        and "max-age=" in h.lower()
        and "includesubdomains" in h.lower()
        for h in global_hdrs
    ):
        raise AssertionError("site/_headers missing valid Strict-Transport-Security header")
    if not any(h.lower() == "referrer-policy: no-referrer" for h in global_hdrs):
        raise AssertionError("site/_headers missing 'Referrer-Policy: no-referrer'")

    region_hdrs = sections.get("/region-unavailable/", [])
    if not any(
        h.lower().startswith("cache-control:")
        and "private" in h.lower()
        and "no-store" in h.lower()
        for h in region_hdrs
    ):
        raise AssertionError("site/_headers /region-unavailable/ must set 'Cache-Control: private, no-store'")


def _verify_security_txt(sec_txt_path: Path) -> None:
    if not sec_txt_path.is_file():
        raise AssertionError("Missing site/.well-known/security.txt")
    lines = [
        line.strip()
        for line in sec_txt_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if "Contact: mailto:security@enhancedheuristics.ca" not in lines:
        raise AssertionError("site/.well-known/security.txt missing Contact: mailto:security@enhancedheuristics.ca")
    if "Canonical: https://govdata.eyeeh.ca/.well-known/security.txt" not in lines:
        raise AssertionError("site/.well-known/security.txt missing Canonical URL")
    expires_vals = [line.split(":", 1)[1].strip() for line in lines if line.lower().startswith("expires:")]
    if len(expires_vals) != 1 or not expires_vals[0]:
        raise AssertionError("site/.well-known/security.txt must contain exactly one Expires: field")
    raw_exp = expires_vals[0]
    try:
        exp_dt = datetime.fromisoformat(raw_exp[:-1] + "+00:00" if raw_exp.endswith("Z") else raw_exp)
    except ValueError as exc:
        raise AssertionError(f"Invalid ISO-8601 Expires timestamp in security.txt: {raw_exp!r}") from exc
    if exp_dt.tzinfo is None:
        raise AssertionError(f"security.txt Expires must include explicit timezone offset: {raw_exp!r}")
    if exp_dt <= datetime.now(timezone.utc):
        raise AssertionError(f"site/.well-known/security.txt Expires timestamp is in the past: {raw_exp!r}")


def _workflow_step_lines(lines: list[str], uses_idx: int) -> list[str]:
    """Return all lines belonging to the YAML step containing lines[uses_idx]."""
    line = lines[uses_idx]
    stripped = line.lstrip(" ")
    uses_indent = len(line) - len(stripped)
    start_idx = uses_idx
    item_indent = uses_indent
    if not stripped.startswith("-"):
        for back in range(uses_idx - 1, -1, -1):
            bline = lines[back]
            bstripped = bline.lstrip(" ")
            if not bstripped or bstripped.startswith("#"):
                continue
            bindent = len(bline) - len(bstripped)
            if bindent < uses_indent and bstripped.startswith("-"):
                start_idx = back
                item_indent = bindent
                break
            if bindent < uses_indent:
                break
    end_idx = len(lines)
    for fwd in range(uses_idx + 1, len(lines)):
        fline = lines[fwd]
        fstripped = fline.lstrip(" ")
        if not fstripped or fstripped.startswith("#"):
            continue
        findent = len(fline) - len(fstripped)
        if findent <= item_indent:
            end_idx = fwd
            break
    return lines[start_idx:end_idx]


def _verify_workflows(repo_root: Path) -> None:
    wf_dir = repo_root / ".github" / "workflows"
    wf_files = sorted(set(wf_dir.glob("*.yml")) | set(wf_dir.glob("*.yaml")))
    if not wf_files:
        raise AssertionError("No GitHub Actions workflow files found under .github/workflows/")
    for wf in wf_files:
        text = wf.read_text(encoding="utf-8")
        if not WORKFLOW_PERMS_RE.search(text):
            raise AssertionError(f"{wf.name} missing explicit top-level 'permissions:' block")
        lines = text.splitlines()
        for idx, line in enumerate(lines):
            line_no = idx + 1
            m = WORKFLOW_USES_RE.match(line)
            if not m:
                continue
            ref = m.group(1).split("#", 1)[0].strip().strip('"').strip("'")
            if not WORKFLOW_FULL_SHA_RE.fullmatch(ref):
                raise AssertionError(f"{wf.name}:{line_no} action not pinned by full SHA: {ref!r}")
            if ref.startswith("actions/checkout@"):
                step_lines = _workflow_step_lines(lines, idx)
                has_persist_false = any(
                    re.match(r"^\s*persist-credentials\s*:\s*false\b", sub)
                    for sub in step_lines
                )
                if not has_persist_false:
                    raise AssertionError(f"{wf.name}:{line_no} actions/checkout missing 'persist-credentials: false'")


def verify_repo(repo_root: Path) -> str:
    # 1. Git SHA-256 object format check (G9)
    if (repo_root / ".git").exists():
        res = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--show-object-format"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or res.stdout.strip() != "sha256":
            raise AssertionError(f"Expected git object format sha256, got {res.stdout.strip()!r}")

    # 2. Required files & Zero-Worker check (G1)
    for rel in REQUIRED_ROOT_FILES:
        if not (repo_root / rel).is_file():
            raise AssertionError(f"Missing required file: {rel}")
    if (repo_root / "site" / "_worker.js").exists():
        raise AssertionError("Forbidden site/_worker.js present (G1)")
    if (repo_root / "site" / "functions").exists():
        raise AssertionError("Forbidden site/functions/ present (G1)")

    # 3. Config schema, bilingual & cross-reference checks (G3, G4, G6)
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
    for d in domains:
        for k in ("name_en", "name_fr", "summary_en", "summary_fr"):
            _require_non_empty_str(d, k, f"domain.{d['slug']}")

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
        for k in ("name_en", "name_fr", "attribution_en", "attribution_fr"):
            _require_non_empty_str(lic, k, f"license.{lic['license_id']}")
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
        for k in ("name_en", "name_fr", "authority_en", "authority_fr"):
            _require_non_empty_str(p, k, f"portal.{p['portal_id']}")
        allowed = p["allowed_hosts"]
        validate_public_https_url(p["portal_url"], allowed_hosts=allowed, label=f"{p['portal_id']}.portal_url")
        validate_public_https_url(p["api_base_url"], allowed_hosts=allowed, label=f"{p['portal_id']}.api_base_url")

    for j in jurs:
        for k in ("name_en", "name_fr"):
            _require_non_empty_str(j, k, f"jurisdiction.{j['code']}")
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
        for k in ("title_en", "title_fr", "summary_en", "summary_fr"):
            _require_non_empty_str(ds, k, f"dataset.{did}")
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

    # 4. Edge plan & R2 manifest checks (G2, G7)
    for host_key in ("site_host", "api_host"):
        host = edge_cfg[host_key]
        if not host.endswith(".eyeeh.ca") or host.count(".") != 2:
            raise AssertionError(f"{host_key} must be a single-level *.eyeeh.ca subdomain for Free Universal SSL: {host}")
    for cc_key in ("cache_control_mutable", "cache_control_immutable_shard"):
        cc = edge_cfg[cc_key]
        if not isinstance(cc, str) or not cc.strip():
            raise AssertionError(f"Missing {cc_key} in config/edge-plan.json")
        if S_MAXAGE_RE.search(cc):
            raise AssertionError(f"Forbidden s-maxage in {cc_key}: {cc}")
    for expr_key in ("ceh_waf_1_govdata_api_branch", "ceh_waf_5_govdata_api_branch"):
        if expr_key in edge_cfg and len(str(edge_cfg[expr_key])) >= 4096:
            raise AssertionError(f"{expr_key} exceeds 4096 char WAF expression limit")

    soft_limit = manifest.get("soft_limit_bytes")
    hard_limit = manifest.get("hard_limit_bytes")
    if not isinstance(soft_limit, int) or soft_limit <= 0 or soft_limit > G2_R2_SOFT_LIMIT_BYTES:
        raise AssertionError(
            f"R2 soft_limit_bytes {soft_limit!r} exceeds G2 8.0 GB decimal ceiling ({G2_R2_SOFT_LIMIT_BYTES})"
        )
    if not isinstance(hard_limit, int) or hard_limit < soft_limit or hard_limit > G2_R2_HARD_LIMIT_BYTES:
        raise AssertionError(
            f"R2 hard_limit_bytes {hard_limit!r} exceeds G2 8.5 GB decimal ceiling ({G2_R2_HARD_LIMIT_BYTES})"
        )
    manifest_objects = manifest.get("objects")
    if not isinstance(manifest_objects, dict):
        raise AssertionError("state/r2-manifest.json missing 'objects' dict")
    calc_bytes = 0
    for obj_key, entry in manifest_objects.items():
        if not isinstance(entry, dict):
            raise AssertionError(f"Invalid manifest entry for {obj_key!r}")
        size_val = entry.get("bytes")
        if not isinstance(size_val, int) or size_val < 0:
            raise AssertionError(f"Invalid bytes value for {obj_key!r} in state/r2-manifest.json")
        sha_val = entry.get("sha256")
        if not isinstance(sha_val, str) or not SHA256_HEX_RE.fullmatch(sha_val):
            raise AssertionError(f"Invalid sha256 for {obj_key!r} in state/r2-manifest.json")
        calc_bytes += size_val
    total_bytes = manifest.get("total_bytes")
    if not isinstance(total_bytes, int) or total_bytes != calc_bytes:
        raise AssertionError(
            f"state/r2-manifest.json total_bytes={total_bytes!r} != sum(objects.bytes)={calc_bytes}"
        )
    if total_bytes > hard_limit:
        raise AssertionError(
            f"state/r2-manifest.json total_bytes={total_bytes} exceeds hard_limit_bytes={hard_limit} (G2)"
        )
    if "daily_puts" in manifest and isinstance(manifest["daily_puts"], dict):
        dp_count = manifest["daily_puts"].get("count", 0)
        if not isinstance(dp_count, int) or dp_count < 0 or dp_count > G2_DAILY_PUT_CAP:
            raise AssertionError(f"state/r2-manifest.json daily_puts.count={dp_count!r} exceeds G2 cap")

    # 5. Cloudflare Pages caps (G2), Zero-XSS (G5), and internal link validation
    site_dir = repo_root / "site"
    site_files = [p for p in site_dir.rglob("*") if p.is_file()]
    if len(site_files) >= G2_PAGES_MAX_FILES:
        raise AssertionError(f"site/ has {len(site_files)} files; must stay strictly below {G2_PAGES_MAX_FILES} (G2)")
    for sp in site_files:
        fsize = sp.stat().st_size
        if fsize >= G2_PAGES_MAX_FILE_BYTES:
            rel_sp = sp.relative_to(site_dir).as_posix()
            raise AssertionError(f"site/{rel_sp} is {fsize} bytes; must stay strictly below 5 MiB (G2)")

    html_files = sorted(site_dir.rglob("*.html"))
    if not html_files:
        raise AssertionError("No HTML files found under site/")
    link_maps: dict[str, _LinkCollector] = {}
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
        collector = _LinkCollector()
        collector.feed(text)
        collector.close()
        link_maps["/" + rel] = collector

    for page_rel, collector in link_maps.items():
        for tag, attr, val in collector.links:
            low_val = val.strip().lower()
            if low_val.startswith(("javascript:", "vbscript:", "data:")):
                raise AssertionError(f"Forbidden {attr} scheme in site{page_rel}: {val!r}")
            if low_val.startswith(("https://", "http://", "mailto:", "tel:")):
                continue
            if val.startswith("#"):
                if val[1:] not in collector.ids:
                    raise AssertionError(f"Broken anchor {val!r} in site{page_rel}")
                continue
            if not val.startswith("/") or val.startswith("//"):
                raise AssertionError(f"Invalid internal {attr}={val!r} in site{page_rel}")
            path_part = val.split("?", 1)[0].split("#", 1)[0]
            frag = val.split("#", 1)[1] if "#" in val else ""
            target = site_dir / path_part.lstrip("/")
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file():
                raise AssertionError(f"Broken internal link {val!r} in site{page_rel} (<{tag} {attr}>)")
            if frag:
                target_rel = "/" + target.relative_to(site_dir).as_posix()
                if target_rel in link_maps and frag not in link_maps[target_rel].ids:
                    raise AssertionError(f"Broken link fragment {val!r} in site{page_rel}")

    js_text = (site_dir / "assets" / "js" / "govdata.js").read_text(encoding="utf-8")
    for sink in UNSAFE_SINKS:
        if sink in js_text:
            raise AssertionError(f"Forbidden DOM sink {sink!r} in site/assets/js/govdata.js")
    if EVAL_CALL_RE.search(js_text) or NEW_FUNCTION_RE.search(js_text):
        raise AssertionError("Forbidden eval/new Function in site/assets/js/govdata.js")
    if UNSAFE_SET_ATTR_RE.search(js_text):
        raise AssertionError("Forbidden setAttribute('on...'/'style') in site/assets/js/govdata.js")

    # 6. _headers CSP & RFC 9111 checks (G5, G7)
    _verify_headers((site_dir / "_headers").read_text(encoding="utf-8"))

    # 6b. RFC 9116 security.txt & G11 non-affiliation/contact checks
    _verify_security_txt(site_dir / ".well-known" / "security.txt")
    for doc_rel in ("site/index.html", "README.md"):
        doc_text = (repo_root / doc_rel).read_text(encoding="utf-8")
        if "not affiliated with, endorsed by, or sponsored by" not in doc_text.lower():
            raise AssertionError(f"{doc_rel} missing explicit G11 non-affiliation disclaimer")
        if "security@enhancedheuristics.ca" not in doc_text:
            raise AssertionError(f"{doc_rel} missing G11 contact security@enhancedheuristics.ca")
        if "+1 (437) 332-1211" not in doc_text:
            raise AssertionError(f"{doc_rel} missing G11 contact +1 (437) 332-1211")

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

    # 7b. OpenAPI 3.1.0 & JSON Schema Draft 2020-12 checks
    openapi_path = site_dir / "api" / "openapi.json"
    if not openapi_path.is_file():
        raise AssertionError("Missing site/api/openapi.json")
    oa_obj = _load_json(openapi_path)
    if oa_obj.get("openapi") != "3.1.0" or not isinstance(oa_obj.get("paths"), dict) or not oa_obj["paths"]:
        raise AssertionError("Invalid OpenAPI 3.1.0 spec in site/api/openapi.json")
    allowed_prefixes = tuple(edge_cfg.get("api_allowed_prefixes") or ())
    if allowed_prefixes:
        for oa_path in oa_obj["paths"]:
            if not str(oa_path).startswith(allowed_prefixes):
                raise AssertionError(f"OpenAPI path {oa_path!r} outside edge-plan api_allowed_prefixes")

    schemas_dir = site_dir / "api" / "schemas"
    for req_schema in REQUIRED_SCHEMA_FILES:
        if not (schemas_dir / req_schema).is_file():
            raise AssertionError(f"Missing JSON Schema file site/api/schemas/{req_schema}")
    schema_files = sorted(schemas_dir.glob("*.json"))
    for sf in schema_files:
        sobj = _load_json(sf)
        if (
            not isinstance(sobj, dict)
            or not isinstance(sobj.get("$schema"), str)
            or not sobj["$schema"].strip()
            or not isinstance(sobj.get("type"), str)
            or not isinstance(sobj.get("properties"), dict)
            or not sobj["properties"]
        ):
            raise AssertionError(f"Invalid JSON Schema in site/api/schemas/{sf.name}")

    # 8. Workflows full-SHA pin, permissions, and persist-credentials checks (G9)
    _verify_workflows(repo_root)

    # 9. Repository-wide encoding, LF, UUID/HEX32, phone, currency, and G12 checks (including workflows)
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
        if FORBIDDEN_CROSS_ORG_RE.search(text):
            raise AssertionError(f"Forbidden cross-org reference found in {rel}")
        if FORBIDDEN_PHONE_1 in text or FORBIDDEN_PHONE_2 in text:
            raise AssertionError(f"Forbidden stale phone number found in {rel} (G11)")
        if path.suffix.lower() == ".md":
            hits = find_unescaped_currency(text)
            if hits:
                raise AssertionError(f"Unescaped currency in {rel}: {hits[:3]}")
        if UUID_RE.search(text):
            raise AssertionError(f"Raw UUID found in {rel} (G9)")
        if HEX32_RE.search(text):
            raise AssertionError(f"Raw 32-char hex ID found in {rel} (G9)")

    return (
        f"verify_repo OK ({len(domains)} domains, {len(jurs)} jurisdictions, "
        f"{len(portals)} portals, {len(datasets)} datasets, {len(licenses)} licences, "
        f"{len(html_files)} HTML pages, {len(site_files)} site files, {len(schema_files)} schemas, "
        f"sha256 git, Zero-XSS, CSP, G1-G12 clean)"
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
