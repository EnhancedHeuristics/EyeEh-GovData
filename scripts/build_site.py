#!/usr/bin/env python3
"""Deterministic pure-static site builder for EyeEh GovData (govdata.eyeeh.ca)."""

from __future__ import annotations

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from scripts.lib.openapi_spec import build_json_schemas, build_openapi_31
SITE_ORIGIN = "https://govdata.eyeeh.ca"
API_ORIGIN = "https://govdata-api.eyeeh.ca"


def _asset_version(path: Path) -> str:
    if path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()[:8]
    return "00000000"


SCRIPT_VERSION = _asset_version(REPO_ROOT / "site" / "assets" / "js" / "govdata.js")
CSS_VERSION = _asset_version(REPO_ROOT / "site" / "assets" / "css" / "govdata.css")

BRAND_SVG = (
    '<svg class="brand-mark" width="44" height="28" viewBox="0 0 44 28" aria-hidden="true" focusable="false">'
    '<path class="brand-eye-sclera" d="M2 14C8.2 2.6 35.8 2.6 42 14C35.8 25.4 8.2 25.4 2 14Z"/>'
    '<circle class="brand-eye-iris" cx="22" cy="14" r="6.9"/>'
    '<g transform="translate(22 13.9) scale(0.96)">'
    '<path class="brand-eye-leaf" d="M0-5.1L1.1-3.1L2.3-3.6L1.8-1.1L3.4-2.1L3.7-1.1L5.3-0.8L4.7 0.3L5.2 0.9L2.6 2.1L2.9 2.9L0.4 2.5L0.5 5.1H-0.5L-0.4 2.5L-2.9 2.9L-2.6 2.1L-5.2 0.9L-4.7 0.3L-5.3-0.8L-3.7-1.1L-3.4-2.1L-1.8-1.1L-2.3-3.6L-1.1-3.1Z"/>'
    "</g>"
    '<circle class="brand-eye-glint" cx="25.8" cy="10.2" r="1.05"/>'
    "</svg>"
)

TIER_LABELS = {
    "federal": ("Federal", "Fédéral"),
    "provincial": ("Provincial", "Provincial"),
    "territorial": ("Territorial", "Territorial"),
    "regional": ("Regional", "Régional"),
    "municipal": ("Municipal", "Municipal"),
}

PROTOCOL_LABELS = {
    "ckan_v3": "CKAN v3 API",
    "socrata_soda": "Socrata SODA",
    "arcgis_hub": "ArcGIS Hub / DCAT",
    "opendatasoft": "OpenDataSoft v2.1",
    "rest_json": "REST JSON API",
    "xml_git": "XML / Official Index",
    "csv_tables": "CSV Tables",
    "ogc_api": "OGC API — Features",
}


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _bi(en: str, fr: str, *, tag: str = "span", cls: str = "") -> str:
    cls_attr = f' class="{_e(cls)}"' if cls else ""
    return f'<{tag}{cls_attr} data-en="{_e(en)}" data-fr="{_e(fr)}">{_e(en)}</{tag}>'


def _aria_bi(en: str, fr: str) -> str:
    return f'aria-label="{_e(en)}" data-en-aria-label="{_e(en)}" data-fr-aria-label="{_e(fr)}"'


def _ph_bi(en: str, fr: str) -> str:
    return f'placeholder="{_e(en)}" data-en-placeholder="{_e(en)}" data-fr-placeholder="{_e(fr)}"'


def _caption_bi(en: str, fr: str) -> str:
    return f'<caption class="visually-hidden" data-en="{_e(en)}" data-fr="{_e(fr)}">{_e(en)}</caption>'


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def _render_header(active_nav: str, *, include_controls: bool = True) -> str:
    nav_items = [
        ("home", "/", "Home", "Accueil"),
        ("parliament", "/parliament/", "Parliament", "Parlement"),
        ("immigration", "/immigration/", "Immigration", "Immigration"),
        ("insights", "/insights/", "Insights", "Analyses"),
        ("changes", "/changes/", "Changes", "Changements"),
        ("explore", "/explore/", "Explore", "Explorer"),
        ("jurisdictions", "/jurisdictions/", "Jurisdictions", "Juridictions"),
        ("portals", "/portals/", "Portals", "Portails"),
        ("compare", "/compare/", "Compare", "Comparer"),
        ("api", "/api/", "API", "API"),
        ("about", "/about/", "About", "À propos"),
    ]
    nav_html = []
    for key, href, label_en, label_fr in nav_items:
        current = ' aria-current="page"' if key == active_nav else ""
        nav_html.append(
            f'<li><a href="{href}" class="nav-link"{current} data-en="{_e(label_en)}" data-fr="{_e(label_fr)}">{_e(label_en)}</a></li>'
        )

    controls = ""
    if include_controls:
        controls = (
            '<div class="header-actions">'
            f'<div id="lang-switch" class="segmented lang-switch" role="group" {_aria_bi("Language", "Langue")}>'
            '<button type="button" class="lang-btn" data-lang-choice="en" aria-pressed="true">EN</button>'
            '<button type="button" class="lang-btn" data-lang-choice="fr" aria-pressed="false">FR</button>'
            "</div>"
            f'<div id="theme-switch" class="theme-switch" role="group" {_aria_bi("Color theme", "Thème de couleur")}>'
            '<button type="button" class="theme-btn" data-theme-choice="system" aria-pressed="true" data-en="System" data-fr="Système">System</button>'
            '<button type="button" class="theme-btn" data-theme-choice="light" aria-pressed="false" data-en="Light" data-fr="Clair">Light</button>'
            '<button type="button" class="theme-btn" data-theme-choice="dark" aria-pressed="false" data-en="Dark" data-fr="Sombre">Dark</button>'
            "</div>"
            "</div>"
        )

    return (
        '<a id="skip-link" href="#main-content" class="skip-link visually-hidden" data-en="Skip to main content" data-fr="Passer au contenu principal">Skip to main content</a>'
        '<header class="site-header">'
        '<div class="container header-inner">'
        '<div class="brand">'
        '<a class="brand-link" href="/">'
        f"{BRAND_SVG}"
        '<span class="brand-wordmark">Eye<span class="brand-wordmark-eh">Eh</span> <span class="brand-sub">GovData</span></span>'
        "</a>"
        f'{_bi("Open Canadian Government Data Explorer", "Explorateur de données ouvertes du Canada", tag="p", cls="tagline")}'
        "</div>"
        f'<nav id="primary-nav" class="site-nav" {_aria_bi("Primary", "Navigation principale")}>'
        '<button type="button" id="nav-menu-btn" class="nav-menu-btn" popovertarget="nav-menu" aria-controls="nav-menu">'
        f'{_bi("Menu", "Menu")}'
        "</button>"
        f'<ul id="nav-menu" class="nav-list" popover="auto">{"".join(nav_html)}</ul>'
        "</nav>"
        f"{controls}"
        "</div>"
        "</header>"
    )


def _render_footer() -> str:
    return (
        '<footer class="site-footer">'
        '<div class="container footer-inner">'
        '<div class="footer-disclosures">'
        '<p class="footer-note">'
        f'{_bi("Non-Affiliation:", "Non-affiliation :", tag="strong")} '
        f'{_bi("EyeEh GovData is an independent public-interest project and is not affiliated with, endorsed by, or sponsored by the Government of Canada or any provincial, territorial, regional, or municipal government.", "EyeEh GovData est un projet indépendant d\u2019intérêt public et n\u2019est affilié à, approuvé par ni commandité par le gouvernement du Canada ou tout gouvernement provincial, territorial, régional ou municipal.")}'
        "</p>"
        '<p class="footer-note">'
        f'{_bi("Privacy:", "Confidentialité :", tag="strong")} '
        f'{_bi("No user accounts, no tracking cookies, and no personal data collection. Cookieless aggregate analytics only.", "Aucun compte utilisateur, aucun témoin de suivi et aucune collecte de données personnelles. Mesures agrégées sans témoin uniquement.")}'
        "</p>"
        '<p class="footer-links">'
        '<a href="/portals/" data-en="Official Portals" data-fr="Portails officiels">Official Portals</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="/changes/" data-en="Change & Deleted-Record Ledger" data-fr="Changements et suppressions">Change &amp; Deleted-Record Ledger</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="/compare/" data-en="Compare Jurisdictions" data-fr="Comparer les juridictions">Compare Jurisdictions</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="/api/" data-en="Static API Docs" data-fr="Documentation API">Static API Docs</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="/about/" data-en="Methodology & Licences" data-fr="Méthodologie et licences">Methodology &amp; Licences</a>'
        '<span aria-hidden="true">&middot;</span>'
        f'<a href="{API_ORIGIN}/v1/catalog/index.json" rel="noopener noreferrer">catalog/index.json</a>'
        '<span aria-hidden="true">&middot;</span>'
        f'<a href="{API_ORIGIN}/feeds/updates.xml" rel="noopener noreferrer" data-en="Atom Feed" data-fr="Flux Atom">Atom Feed</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="mailto:security@enhancedheuristics.ca">security@enhancedheuristics.ca</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<span>+1 (437) 332-1211 (<a href="https://t.me/TitanHoldCA" rel="noopener noreferrer">Telegram TitanHoldCA</a> / Signal)</span>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="https://github.com/EnhancedHeuristics/EyeEh-GovData" rel="noopener noreferrer">GitHub</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="https://eyeeh.ca/" rel="noopener noreferrer" data-en="EyeEh Status" data-fr="Statut EyeEh">EyeEh Status</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="https://eyeeh.ca/privacy/" rel="noopener noreferrer" data-en="Privacy Policy" data-fr="Confidentialité">Privacy Policy</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="https://github.com/EnhancedHeuristics/EyeEh-GovData/blob/main/SECURITY.md" rel="noopener noreferrer" data-en="Security Policy" data-fr="Politique de sécurité">Security Policy</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<span>Apache-2.0 &copy; 2026 Andrew Paolucci</span>'
        "</p>"
        "</div>"
        "</div>"
        "</footer>"
    )


def _render_page(
    *,
    title: str,
    title_fr: str | None = None,
    description: str,
    canonical_path: str,
    active_nav: str,
    body_html: str,
    include_script: bool = True,
    robots: str | None = None,
    include_controls: bool = True,
    main_class: str = "container main-content",
    script_version: str = SCRIPT_VERSION,
    css_version: str = CSS_VERSION,
) -> str:
    fr_title = title_fr or title
    robots_tag = f'\n  <meta name="robots" content="{_e(robots)}">' if robots else ""
    canonical_url = f"{SITE_ORIGIN}{canonical_path}" if canonical_path else ""
    canonical_tag = f'\n  <link rel="canonical" href="{_e(canonical_url)}">' if canonical_url else ""
    og_url_tag = f'\n  <meta property="og:url" content="{_e(canonical_url)}">' if canonical_url else ""
    script_tag = (
        f'\n  <script src="/assets/js/govdata.js?v={_e(script_version)}" defer></script>'
        if include_script
        else ""
    )
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en" data-en-title="{_e(title)}" data-fr-title="{_e(fr_title)}">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <meta name="color-scheme" content="light dark">\n'
        '  <meta name="theme-color" content="#f5f5f4" media="(prefers-color-scheme: light)">\n'
        '  <meta name="theme-color" content="#17130f" media="(prefers-color-scheme: dark)">\n'
        f"  <title>{_e(title)}</title>\n"
        f'  <meta name="description" content="{_e(description)}">{robots_tag}\n'
        '  <meta property="og:site_name" content="EyeEh GovData">\n'
        '  <meta property="og:type" content="website">\n'
        f'  <meta property="og:title" content="{_e(title)}">\n'
        f'  <meta property="og:description" content="{_e(description)}">\n'
        '  <meta property="og:locale" content="en_CA">\n'
        f'  <meta property="og:locale:alternate" content="fr_CA">{og_url_tag}\n'
        '  <meta name="twitter:card" content="summary">\n'
        f'  <meta name="twitter:title" content="{_e(title)}">\n'
        f'  <meta name="twitter:description" content="{_e(description)}">\n'
        '  <link rel="icon" type="image/svg+xml" href="/favicon.svg">'
        f"{canonical_tag}\n"
        f'  <link rel="stylesheet" href="/assets/css/govdata.css?v={_e(css_version)}">'
        f"{script_tag}\n"
        "</head>\n"
        "<body>\n"
        f"  {_render_header(active_nav, include_controls=include_controls)}\n"
        f'  <main id="main-content" class="{_e(main_class)}" tabindex="-1">\n'
        f"{body_html}\n"
        "  </main>\n"
        f"  {_render_footer()}\n"
        "</body>\n"
        "</html>\n"
    )


def _render_cartogram(jurisdictions: list[dict[str, Any]], dataset_counts: dict[str, int], portal_counts: dict[str, int]) -> str:
    cells = []
    for jur in jurisdictions:
        code = jur["code"]
        slug = jur["slug"]
        row = int(jur["cartogram_row"])
        col = int(jur["cartogram_col"])
        pos_cls = f"tile-r{row}-c{col}"
        tier_cls = f"tile-tier-{jur['tier']}"
        p_count = portal_counts.get(code, 0)
        d_count = dataset_counts.get(code, 0)
        cells.append(
            f'<a class="carto-tile {pos_cls} {tier_cls}" href="/jurisdictions/{_e(slug)}/" '
            f'data-jur="{_e(code)}" data-en-title="{_e(jur["name_en"])}" data-fr-title="{_e(jur["name_fr"])}">'
            f'<span class="carto-code">{_e(code)}</span>'
            f'<span class="carto-meta">{p_count}P / {d_count}D</span>'
            "</a>"
        )
    return (
        f'<div class="cartogram-grid" role="group" {_aria_bi("Canada Federal, Provincial, and Territorial Tile Cartogram", "Cartogramme fédéral, provincial et territorial du Canada")}>'
        f'{"".join(cells)}'
        "</div>"
        '<p class="cartogram-legend">'
        f'{_bi("P = official portals registered · D = mirrored datasets · All 14 jurisdictions covered · Click any tile to explore.", "P = portails officiels enregistrés · D = jeux de données copiés · Les 14 juridictions couvertes · Cliquez sur une tuile pour explorer.")}'
        "</p>"
    )


def _render_dataset_card(
    ds: dict[str, Any],
    domains_by_slug: dict[str, dict[str, Any]],
    licenses_by_id: dict[str, dict[str, Any]],
) -> str:
    dom = domains_by_slug[ds["domain"]]
    lic = licenses_by_id[ds["license_id"]]
    tier_en, tier_fr = TIER_LABELS.get(ds["tier"], (ds["tier"], ds["tier"]))
    cadence_map = {"daily": ("Daily", "Quotidien"), "weekly": ("Weekly", "Hebdomadaire"), "monthly": ("Monthly", "Mensuel")}
    cad_en, cad_fr = cadence_map.get(ds["cadence"], (ds["cadence"], ds["cadence"]))
    kind = ds.get("data_kind", "catalog_index")
    kind_en, kind_fr = ("Row-Level", "Ligne par ligne") if kind == "row_level" else ("Catalog", "Catalogue")
    kind_cls = "badge-kind-row" if kind == "row_level" else "badge-kind-cat"
    return (
        f'<article class="card dataset-card" data-dataset-id="{_e(ds["dataset_id"])}" data-domain="{_e(ds["domain"])}" data-tier="{_e(ds["tier"])}" '
        f'data-jur="{_e(ds["jurisdiction"])}" data-cadence="{_e(ds["cadence"])}" data-kind="{_e(kind)}">'
        '<div class="badge-row">'
        f'<span class="badge {kind_cls}">{_bi(kind_en, kind_fr)}</span>'
        f'<span class="badge badge-tier">{_bi(tier_en, tier_fr)}</span>'
        f'<span class="badge badge-jur">{_e(ds["jurisdiction"])}</span>'
        f'<span class="badge badge-status" data-status-badge="true">{_bi("Mirrored", "Copié")}</span>'
        "</div>"
        f'<h3>{_bi(ds["title_en"], ds["title_fr"])}</h3>'
        f'<p class="card-desc">{_bi(ds["summary_en"], ds["summary_fr"])}</p>'
        '<dl class="meta-grid">'
        f'<div><dt>{_bi("Domain", "Domaine")}</dt><dd><a href="/domains/{_e(ds["domain"])}/">{_bi(dom["short_en"], dom["short_fr"])}</a></dd></div>'
        f'<div><dt>{_bi("Cadence", "Cadence")}</dt><dd>{_bi(cad_en, cad_fr)}</dd></div>'
        f'<div><dt>{_bi("Licence", "Licence")}</dt><dd><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_e(ds["license_id"])}</a></dd></div>'
        f'<div><dt>{_bi("Source", "Source")}</dt><dd><a href="{_e(ds["portal_page_url"])}" rel="noopener noreferrer">{_bi("Official portal", "Portail officiel")}</a></dd></div>'
        "</dl>"
        f'<p class="card-link-row"><a class="btn btn-primary btn-small inspect-btn" href="/explore/?dataset={_e(ds["dataset_id"])}" data-inspect-id="{_e(ds["dataset_id"])}" data-en="Inspect Data" data-fr="Inspecter les données">Inspect Data</a></p>'
        "</article>"
    )


def _render_portal_row(portal: dict[str, Any], licenses_by_id: dict[str, dict[str, Any]]) -> str:
    tier_en, tier_fr = TIER_LABELS.get(portal["tier"], (portal["tier"], portal["tier"]))
    proto_label = PROTOCOL_LABELS.get(portal["protocol"], portal["protocol"])
    lic = licenses_by_id[portal["license_id"]]
    langs = ", ".join(lang.upper() for lang in portal["languages"])
    return (
        f'<tr data-tier="{_e(portal["tier"])}" data-jur="{_e(portal["jurisdiction"])}" data-protocol="{_e(portal["protocol"])}">'
        f'<td><a href="{_e(portal["portal_url"])}" rel="noopener noreferrer">{_bi(portal["name_en"], portal["name_fr"])}</a>'
        f'<div class="cell-sub">{_bi(portal["authority_en"], portal["authority_fr"])}</div></td>'
        f'<td>{_bi(tier_en, tier_fr)}</td>'
        f'<td><a href="/jurisdictions/{_e(portal["jurisdiction"].lower())}/">{_e(portal["jurisdiction"])}</a></td>'
        f'<td><code>{_e(proto_label)}</code></td>'
        f'<td><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_e(portal["license_id"])}</a></td>'
        f'<td>{_e(langs)}</td>'
        "</tr>"
    )


def _render_viewer_section() -> str:
    return (
        '<section id="dataset-viewer" class="card section-block" hidden aria-labelledby="viewer-title">'
        '<div class="viewer-header">'
        "<div>"
        '<div id="viewer-badges" class="badge-row"></div>'
        '<h2 id="viewer-title" tabindex="-1" data-en="Dataset Viewer" data-fr="Visionneuse de jeu">Dataset Viewer</h2>'
        '<p id="viewer-summary" class="card-desc"></p>'
        "</div>"
        '<div id="viewer-header-actions" class="viewer-header-actions">'
        f'<select id="viewer-jump" class="viewer-jump" {_aria_bi("Jump to dataset", "Aller au jeu de données")}><option value="" data-en="Switch dataset..." data-fr="Changer de jeu...">Switch dataset...</option></select>'
        '<button type="button" id="viewer-close" class="btn btn-secondary btn-small" data-en="Close viewer" data-fr="Fermer">Close viewer</button>'
        "</div>"
        "</div>"
        '<div id="viewer-metrics" class="kpi-strip viewer-metrics" hidden></div>'
        f'<div id="viewer-shards" class="shard-bar" hidden {_aria_bi("Historical shards", "Partitions historiques")}></div>'
        '<div id="viewer-provenance" class="provenance-box">'
        '<dl class="meta-grid">'
        '<div><dt data-en="Publisher" data-fr="Éditeur">Publisher</dt><dd id="viewer-publisher">—</dd></div>'
        '<div><dt data-en="Mirrored (UTC)" data-fr="Copié (UTC)">Mirrored (UTC)</dt><dd id="viewer-mirrored">—</dd></div>'
        '<div><dt data-en="Licence" data-fr="Licence">Licence</dt><dd><a id="viewer-license-link" href="https://open.canada.ca/" rel="noopener noreferrer">—</a></dd></div>'
        '<div><dt data-en="Official Source" data-fr="Source officielle">Official Source</dt><dd><a id="viewer-upstream-link" href="https://open.canada.ca/" rel="noopener noreferrer" data-en="Open official portal" data-fr="Ouvrir le portail officiel">Open official portal</a></dd></div>'
        "</dl>"
        '<p id="viewer-attribution" class="hint-line"></p>'
        '<div class="sha-row">'
        '<span class="sha-label" data-en="SHA-256 (JSON):" data-fr="SHA-256 (JSON) :">SHA-256 (JSON):</span> '
        '<code id="viewer-sha256">—</code> '
        '<button type="button" id="viewer-copy-sha" class="btn btn-secondary btn-small" data-en="Copy SHA-256" data-fr="Copier SHA-256">Copy SHA-256</button> '
        '<span id="viewer-copy-status" class="hint-line" aria-live="polite"></span>'
        "</div>"
        '<div class="banner-actions">'
        f'<a id="viewer-dl-json" class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/index.json" rel="noopener noreferrer">latest.json</a>'
        f'<a id="viewer-dl-csv" class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/index.json" rel="noopener noreferrer">latest.csv</a>'
        f'<a id="viewer-dl-manifest" class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/index.json" rel="noopener noreferrer">manifest.json</a>'
        '<button type="button" id="viewer-export-csv" class="btn btn-primary btn-small" data-en="Export Filtered CSV" data-fr="Exporter CSV filtré">Export Filtered CSV</button>'
        "</div>"
        "</div>"
        '<div id="viewer-chart-wrap" class="chart-wrap" hidden>'
        '<div class="section-header-row">'
        '<h3 id="viewer-chart-title" class="chart-title" data-en="Distribution" data-fr="Répartition">Distribution</h3>'
        '<label class="chart-picker-label"><span data-en="Chart column" data-fr="Colonne">Chart column</span> '
        f'<select id="viewer-chart-col" {_aria_bi("Chart column", "Colonne du graphique")}><option value="" data-en="Auto" data-fr="Automatique">Auto</option></select></label>'
        '</div>'
        '<div id="viewer-chart"></div>'
        "</div>"
        '<div class="viewer-toolbar">'
        '<div class="field-group">'
        '<label for="viewer-search" data-en="Filter rows" data-fr="Filtrer les lignes">Filter rows</label>'
        f'<input id="viewer-search" type="search" {_ph_bi("Search within dataset rows...", "Rechercher dans les lignes du jeu...")}>'
        "</div>"
        '<div class="field-group viewer-size-group">'
        '<label for="viewer-page-size" data-en="Rows / page" data-fr="Lignes / page">Rows / page</label>'
        '<select id="viewer-page-size">'
        '<option value="25" selected>25</option>'
        '<option value="50">50</option>'
        '<option value="100">100</option>'
        "</select>"
        "</div>"
        "</div>"
        '<p id="viewer-status" class="hint-line" aria-live="polite"></p>'
        f'<div class="table-wrap"><table id="viewer-table" class="data-table">{_caption_bi("Mirrored dataset rows", "Lignes du jeu de données copié")}<thead><tr id="viewer-thead-row"></tr></thead><tbody id="viewer-tbody"></tbody></table></div>'
        '<div class="pagination-row">'
        '<button type="button" id="viewer-prev" class="btn btn-secondary btn-small" data-en="Previous" data-fr="Précédent">Previous</button>'
        '<span id="viewer-page-label" class="hint-line"></span>'
        '<button type="button" id="viewer-next" class="btn btn-secondary btn-small" data-en="Next" data-fr="Suivant">Next</button>'
        "</div>"
        "</section>"
    )


def build_all_files(repo_root: Path) -> dict[str, str]:
    config_dir = repo_root / "config"
    script_ver = _asset_version(repo_root / "site" / "assets" / "js" / "govdata.js")
    css_ver = _asset_version(repo_root / "site" / "assets" / "css" / "govdata.css")

    def render_page(**kwargs: Any) -> str:
        return _render_page(script_version=script_ver, css_version=css_ver, **kwargs)
    domains_cfg = _load_json(config_dir / "domains.json")
    jurs_cfg = _load_json(config_dir / "jurisdictions.json")
    portals_cfg = _load_json(config_dir / "portals.json")
    datasets_cfg = _load_json(config_dir / "datasets.json")
    licenses_cfg = _load_json(config_dir / "licenses.json")
    edge_cfg = _load_json(config_dir / "edge-plan.json")

    domains = domains_cfg["domains"]
    jurisdictions = jurs_cfg["jurisdictions"]
    portals = portals_cfg["portals"]
    datasets = datasets_cfg["datasets"]
    licenses = licenses_cfg["licenses"]

    domains_by_slug = {d["slug"]: d for d in domains}
    licenses_by_id = {lic["license_id"]: lic for lic in licenses}
    portals_by_id = {p["portal_id"]: p for p in portals}

    portal_counts: dict[str, int] = {}
    for p in portals:
        portal_counts[p["jurisdiction"]] = portal_counts.get(p["jurisdiction"], 0) + 1
    dataset_counts: dict[str, int] = {}
    for ds in datasets:
        dataset_counts[ds["jurisdiction"]] = dataset_counts.get(ds["jurisdiction"], 0) + 1

    out: dict[str, str] = {}

    # Public JSON data bundles
    public_portals = [
        {
            "portal_id": p["portal_id"],
            "tier": p["tier"],
            "jurisdiction": p["jurisdiction"],
            "name_en": p["name_en"],
            "name_fr": p["name_fr"],
            "authority_en": p["authority_en"],
            "authority_fr": p["authority_fr"],
            "protocol": p["protocol"],
            "portal_url": p["portal_url"],
            "license_id": p["license_id"],
            "languages": p["languages"],
        }
        for p in portals
    ]
    public_datasets = [
        {
            "dataset_id": ds["dataset_id"],
            "domain": ds["domain"],
            "tier": ds["tier"],
            "jurisdiction": ds["jurisdiction"],
            "portal_id": ds["portal_id"],
            "license_id": ds["license_id"],
            "cadence": ds["cadence"],
            "data_kind": ds.get("data_kind", "catalog_index"),
            "portal_page_url": ds["portal_page_url"],
            "title_en": ds["title_en"],
            "title_fr": ds["title_fr"],
            "summary_en": ds["summary_en"],
            "summary_fr": ds["summary_fr"],
            "status": ds["status"],
        }
        for ds in datasets
    ]
    catalog_seed = {
        "schema_version": 1,
        "api_origin": API_ORIGIN,
        "site_origin": SITE_ORIGIN,
        "counts": {
            "domains": len(domains),
            "jurisdictions": len(jurisdictions),
            "portals": len(portals),
            "datasets": len(datasets),
            "licenses": len(licenses),
        },
        "domains": domains,
        "jurisdictions": jurisdictions,
        "portals": public_portals,
        "datasets": public_datasets,
    }
    out["assets/data/domains.json"] = _canonical_json(domains_cfg)
    out["assets/data/jurisdictions.json"] = _canonical_json(jurs_cfg)
    out["assets/data/portals.json"] = _canonical_json({"schema_version": 1, "portals": public_portals})
    out["assets/data/licenses.json"] = _canonical_json(licenses_cfg)
    out["assets/data/catalog-seed.json"] = _canonical_json(catalog_seed)
    out["api/openapi.json"] = _canonical_json(build_openapi_31([d["dataset_id"] for d in datasets]))
    for schema_name, schema_obj in build_json_schemas().items():
        out[f"api/schemas/{schema_name}"] = _canonical_json(schema_obj)

    jur_options = ['<option value="" data-en="All jurisdictions" data-fr="Toutes les juridictions">All jurisdictions</option>']
    for j in jurisdictions:
        lbl_en = f"{j['code']} — {j['name_en']}"
        lbl_fr = f"{j['code']} — {j['name_fr']}"
        jur_options.append(f'<option value="{_e(j["code"])}" data-en="{_e(lbl_en)}" data-fr="{_e(lbl_fr)}">{_e(lbl_en)}</option>')
    dom_options = ['<option value="" data-en="All domains" data-fr="Tous les domaines">All domains</option>']
    for d in domains:
        dom_options.append(f'<option value="{_e(d["slug"])}" data-en="{_e(d["short_en"])}" data-fr="{_e(d["short_fr"])}">{_e(d["short_en"])}</option>')

    # Home page (/)
    domain_cards = []
    for d in domains:
        d_count = sum(1 for ds in datasets if ds["domain"] == d["slug"])
        domain_cards.append(
            f'<article class="card domain-card">'
            f'<div class="badge-row"><span class="badge badge-tier">{d_count} {_bi("datasets", "jeux")}</span></div>'
            f'<h3><a href="/domains/{_e(d["slug"])}/">{_bi(d["name_en"], d["name_fr"])}</a></h3>'
            f'<p class="card-desc">{_bi(d["summary_en"], d["summary_fr"])}</p>'
            f'<p class="card-link-row"><a class="btn btn-secondary btn-small" href="/domains/{_e(d["slug"])}/" data-en="Open domain guide" data-fr="Ouvrir le guide">Open domain guide</a></p>'
            "</article>"
        )

    featured_ids = (
        "ca-boc-valet-rates",
        "bc-orgbook-orgs",
        "ca-parl-bills",
        "ca-recalls-safety",
        "ca-boc-bond-yields",
        "muni-montreal-catalog",
    )
    ds_by_id = {ds["dataset_id"]: ds for ds in datasets}
    featured_cards = "".join(
        _render_dataset_card(ds_by_id[fid], domains_by_slug, licenses_by_id)
        for fid in featured_ids
        if fid in ds_by_id
    )

    pulse_strip = (
        '<section id="pulse-section" class="section-block" aria-labelledby="pulse-heading">'
        f'<div class="section-header-row"><h2 id="pulse-heading">{_bi("Live Canadian Economic & Civic Pulse", "Pouls économique et civique du Canada (en direct)")}</h2>'
        f'<div class="banner-actions">'
        f'<a class="btn btn-primary btn-small" href="/parliament/">{_bi("Parliament & MPs", "Parlement et députés")}</a>'
        f'<a class="btn btn-primary btn-small" href="/immigration/">{_bi("Immigration & LMIA", "Immigration et EIMT")}</a>'
        f'<a class="btn btn-secondary btn-small" href="/insights/">{_bi("Live Briefings (/insights/)", "Analyses (/insights/)")}</a>'
        f'<a class="btn btn-secondary btn-small" href="/api/">{_bi("API Docs", "API")}</a></div></div>'
        '<div id="pulse-strip" class="pulse-strip">'
        '<a class="pulse-card" href="/explore/?dataset=ca-boc-valet-rates">'
        f'<span class="kpi-label">{_bi("BoC Policy Rate", "Taux directeur BdC")}</span>'
        '<span id="pulse-policy-rate" class="pulse-value">—</span>'
        f'<span id="pulse-policy-date" class="pulse-sub" data-en="Bank of Canada Valet" data-fr="Banque du Canada Valet">Bank of Canada Valet</span></a>'
        '<a class="pulse-card" href="/explore/?dataset=ca-boc-valet-rates">'
        f'<span class="kpi-label">{_bi("USD / CAD FX", "Change USD / CAD")}</span>'
        '<span id="pulse-fx" class="pulse-value">—</span>'
        f'<span id="pulse-fx-date" class="pulse-sub" data-en="Bank of Canada Valet" data-fr="Banque du Canada Valet">Bank of Canada Valet</span></a>'
        '<a class="pulse-card" href="/explore/?dataset=ca-boc-cpi-inflation">'
        f'<span class="kpi-label">{_bi("Canada Total CPI", "IPC total Canada")}</span>'
        '<span id="pulse-cpi" class="pulse-value">—</span>'
        f'<span id="pulse-cpi-date" class="pulse-sub" data-en="BoC / StatCan" data-fr="BdC / StatCan">BoC / StatCan</span></a>'
        '<a class="pulse-card" href="/explore/?dataset=ca-boc-bond-yields">'
        f'<span class="kpi-label">{_bi("10Y GoC Bond Yield", "Rendement 10 ans")}</span>'
        '<span id="pulse-yield-10y" class="pulse-value">—</span>'
        '<span id="pulse-yield-sub" class="pulse-sub">BD.CDN.10YR.DQ.YLD</span></a>'
        '<a class="pulse-card" href="/explore/?dataset=ca-parl-bills">'
        f'<span class="kpi-label">{_bi("Federal Bills Tracked", "Projets de loi suivis")}</span>'
        '<span id="pulse-bills" class="pulse-value">—</span>'
        '<span class="pulse-sub">LEGISinfo JSON</span></a>'
        '<a class="pulse-card" href="/explore/?dataset=ca-recalls-safety">'
        f'<span class="kpi-label">{_bi("Safety Alerts Mirrored", "Avis de sécurité")}</span>'
        '<span id="pulse-recalls" class="pulse-value">—</span>'
        f'<span class="pulse-sub" data-en="Health Canada / CFIA" data-fr="Santé Canada / ACIA">Health Canada / CFIA</span></a>'
        '<a class="pulse-card" href="/explore/">'
        f'<span class="kpi-label">{_bi("Total Mirrored Records", "Enregistrements copiés")}</span>'
        '<span id="pulse-records" class="pulse-value">—</span>'
        '<span class="pulse-sub">govdata-api.eyeeh.ca</span></a>'
        "</div>"
        "</section>"
    )

    home_body = (
        '<section class="banner banner-advisory" role="status">'
        '<div class="banner-body">'
        '<span class="status-glyph" aria-hidden="true">&#9670;</span>'
        "<div>"
        f'{_bi("Open Canadian Civic & Economic Data — Live Mirrors, Historical Shards & OpenAPI 3.1", "Données ouvertes civiques et économiques du Canada — Miroirs en direct, partitions historiques et OpenAPI 3.1", tag="p", cls="banner-title")}'
        f'{_bi("Immutable historical JSON/CSV shards, OpenAPI 3.1 & JSON Schemas, SHA-256 provenance, and persistent deleted-record tracking — zero Workers, zero cookies.", "Partitions JSON/CSV immuables, OpenAPI 3.1 et schémas JSON, provenance SHA-256 et suivi persistant des suppressions — sans Worker ni témoin.", tag="p", cls="banner-detail")}'
        "</div></div></section>"
        '<section class="hero">'
        f'{_bi("Open Canadian Government Data", "Données ouvertes des gouvernements canadiens", tag="h1", cls="page-heading")}'
        f'{_bi("A free, open, Canada-only explorer aggregating official federal, provincial, territorial, and municipal datasets with SHA-256 provenance and explicit open licences.", "Un explorateur gratuit, ouvert et réservé au Canada regroupant des données officielles fédérales, provinciales, territoriales et municipales avec provenance SHA-256 et licences ouvertes explicites.", tag="p", cls="hero-lead")}'
        '<div class="kpi-strip">'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Domains", "Domaines")}</span><span class="kpi-value">{len(domains)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Jurisdictions", "Juridictions")}</span><span class="kpi-value">{len(jurisdictions)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Official Portals", "Portails officiels")}</span><span class="kpi-value">{len(portals)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Mirrored Datasets", "Jeux copiés")}</span><span class="kpi-value">{len(datasets)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Open Licences", "Licences ouvertes")}</span><span class="kpi-value">{len(licenses)}</span></div>'
        "</div>"
        "</section>"
        f"{pulse_strip}"
        '<section id="search-section" class="card search-panel" aria-labelledby="search-heading">'
        f'<h2 id="search-heading">{_bi("Quick Search Across Mirrored Datasets & Official Portals", "Recherche rapide parmi les jeux copiés et portails officiels")}</h2>'
        '<form id="home-search-form" class="filter-bar" action="/explore/" method="get">'
        '<div class="field-group">'
        f'<label for="home-q">{_bi("Keyword", "Mot-clé")}</label>'
        f'<input id="home-q" name="q" type="search" {_ph_bi("contracts, OrgBook, LEGISinfo, yields, Montréal...", "contrats, OrgBook, LEGISinfo, rendements, Montréal...")}>'
        "</div>"
        '<div class="field-group">'
        f'<label for="home-domain">{_bi("Domain", "Domaine")}</label>'
        f'<select id="home-domain" name="domain">{"".join(dom_options)}</select>'
        "</div>"
        '<div class="field-group">'
        f'<label for="home-jur">{_bi("Jurisdiction", "Juridiction")}</label>'
        f'<select id="home-jur" name="jur">{"".join(jur_options)}</select>'
        "</div>"
        f'<button type="submit" class="btn btn-primary">{_bi("Explore", "Explorer")}</button>'
        "</form>"
        '<div id="home-live-count" class="hint-line" aria-live="polite"></div>'
        '<div id="global-search-results" class="global-search-results" hidden aria-live="polite"></div>'
        "</section>"
        '<section id="cartogram-section" class="section-block" aria-labelledby="cartogram-heading">'
        '<div class="section-header-row">'
        f'<h2 id="cartogram-heading">{_bi("Explore by Canadian Jurisdiction (CA + 13 P/Ts)", "Explorer par juridiction canadienne (CA + 13 P/T)")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/compare/">{_bi("Compare all 14", "Comparer les 14")}</a>'
        "</div>"
        f'{_render_cartogram(jurisdictions, dataset_counts, portal_counts)}'
        "</section>"
        '<section id="domains-section" class="section-block" aria-labelledby="domains-heading">'
        f'<h2 id="domains-heading">{_bi("Six Canonical Data Domains", "Six domaines canoniques de données")}</h2>'
        f'<div class="card-grid">{"".join(domain_cards)}</div>'
        "</section>"
        '<section id="featured-section" class="section-block" aria-labelledby="featured-heading">'
        '<div class="section-header-row">'
        f'<h2 id="featured-heading">{_bi("Featured Live Mirrors (All 6 Domains)", "Miroirs en vedette (6 domaines)")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/explore/">{_bi(f"View all {len(datasets)} datasets", f"Voir les {len(datasets)} jeux")}</a>'
        "</div>"
        f'<div class="card-grid">{featured_cards}</div>'
        "</section>"
        '<section id="federated-strip" class="card section-block" hidden aria-labelledby="fed-heading">'
        f'<h2 id="fed-heading">{_bi("Live Federated Portal Samples Across Canada", "Échantillons en direct des portails fédérés")}</h2>'
        '<p id="federated-summary" class="hint-line"></p>'
        '<div id="federated-grid" class="chip-grid"></div>'
        "</section>"
    )
    out["index.html"] = render_page(
        title="EyeEh GovData — Open Canadian Government Data Explorer",
        title_fr="EyeEh GovData — Explorateur de données ouvertes du Canada",
        description="Free, open, Canada-only explorer for Canadian federal, provincial, territorial, and municipal open government data with SHA-256 provenance.",
        canonical_path="/",
        active_nav="home",
        body_html=home_body,
    )

    # 6 Domain pages (/domains/<slug>/)
    for d in domains:
        d_datasets = [ds for ds in datasets if ds["domain"] == d["slug"]]
        d_cards = "".join(_render_dataset_card(ds, domains_by_slug, licenses_by_id) for ds in d_datasets)
        d_portal_ids = {ds["portal_id"] for ds in d_datasets}
        d_portals = [p for p in portals if p["portal_id"] in d_portal_ids]
        d_portal_rows = "".join(_render_portal_row(p, licenses_by_id) for p in d_portals)
        tier_pills = "".join(
            f'<span class="badge badge-tier">{_bi(*TIER_LABELS.get(t, (t, t)))}</span>'
            for t in d["tiers"]
        )
        questions_html = "".join(
            f"<li>{_bi(q_en, q_fr)}</li>"
            for q_en, q_fr in zip(d.get("key_questions_en", []), d.get("key_questions_fr", []))
        )
        d_body = (
            f'<nav class="breadcrumb" {_aria_bi("Breadcrumb", "Fil d\u2019Ariane")}><a href="/">{_bi("Home", "Accueil")}</a> <span aria-hidden="true">/</span> <span>{_bi(d["short_en"], d["short_fr"])}</span></nav>'
            f'<h1>{_bi(d["name_en"], d["name_fr"])}</h1>'
            f'<p class="hero-lead">{_bi(d["summary_en"], d["summary_fr"])}</p>'
            f'<div class="badge-row">{tier_pills}</div>'
            '<section class="card section-block">'
            f'<h2>{_bi("Domain Guide & Scope", "Guide du domaine et portée")}</h2>'
            f'<p>{_bi(d.get("guide_en", ""), d.get("guide_fr", ""))}</p>'
            f'<h3>{_bi("Key Questions You Can Investigate", "Questions clés à explorer")}</h3>'
            f'<ul class="clean-list">{questions_html}</ul>'
            f'<p class="hint-line"><strong>{_bi("Exclusions:", "Exclusions :")}</strong> {_bi(d.get("exclusions_en", ""), d.get("exclusions_fr", ""))}</p>'
            "</section>"
            '<section class="section-block">'
            f'<h2>{_bi("Mirrored Datasets", "Jeux de données copiés")} ({len(d_datasets)})</h2>'
            f'<div class="card-grid">{d_cards}</div>'
            "</section>"
            '<section class="section-block">'
            f'<h2>{_bi("Source Portals in This Domain", "Portails sources de ce domaine")} ({len(d_portals)})</h2>'
            f'<div class="table-wrap"><table class="data-table">{_caption_bi("Source portals in this domain", "Portails sources de ce domaine")}<thead><tr>'
            f'<th scope="col">{_bi("Portal", "Portail")}</th>'
            f'<th scope="col">{_bi("Tier", "Palier")}</th>'
            f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
            f'<th scope="col">{_bi("Protocol", "Protocole")}</th>'
            f'<th scope="col">{_bi("Licence", "Licence")}</th>'
            f'<th scope="col">{_bi("Lang.", "Lang.")}</th>'
            f'</tr></thead><tbody>{d_portal_rows}</tbody></table></div>'
            "</section>"
        )
        out[f"domains/{d['slug']}/index.html"] = render_page(
            title=f"{d['name_en']} | EyeEh GovData",
            title_fr=f"{d['name_fr']} | EyeEh GovData",
            description=d["summary_en"],
            canonical_path=f"/domains/{d['slug']}/",
            active_nav="explore",
            body_html=d_body,
        )

    # Jurisdictions index (/jurisdictions/)
    jur_cards = []
    for j in jurisdictions:
        tier_en, tier_fr = TIER_LABELS.get(j["tier"], (j["tier"], j["tier"]))
        p_count = portal_counts.get(j["code"], 0)
        d_count = dataset_counts.get(j["code"], 0)
        jur_cards.append(
            '<article class="card jur-card">'
            f'<div class="badge-row"><span class="badge badge-jur">{_e(j["code"])}</span><span class="badge badge-tier">{_bi(tier_en, tier_fr)}</span></div>'
            f'<h3><a href="/jurisdictions/{_e(j["slug"])}/">{_bi(j["name_en"], j["name_fr"])}</a></h3>'
            f'<p class="card-desc">{_bi(j.get("overview_en", ""), j.get("overview_fr", ""))}</p>'
            f'<p class="hint-line">{p_count} {_bi("portal(s)", "portail(s)")} &middot; {d_count} {_bi("mirrored dataset(s)", "jeu(x) copié(s)")}</p>'
            "</article>"
        )
    jurs_index_body = (
        f'<h1>{_bi("Canadian Jurisdictions", "Juridictions canadiennes")}</h1>'
        f'<p class="hero-lead">{_bi("Federal government plus all 13 provinces and territories, complete with FOI statutes, legislatures, statistical agencies, official portals, and mirrored datasets.", "Gouvernement fédéral et les 13 provinces et territoires, avec lois d\u2019accès à l\u2019information, assemblées législatives, agences statistiques, portails officiels et jeux copiés.")}</p>'
        f'<div class="banner-actions"><a class="btn btn-primary" href="/compare/">{_bi("Open Side-by-Side Comparison Matrix", "Ouvrir la matrice comparative")}</a></div>'
        f'<section class="section-block" aria-labelledby="jur-map-h"><h2 id="jur-map-h" data-en="Jurisdiction Cartogram" data-fr="Cartogramme des juridictions">Jurisdiction Cartogram</h2>{_render_cartogram(jurisdictions, dataset_counts, portal_counts)}</section>'
        f'<section class="section-block" aria-labelledby="jur-list-h"><h2 id="jur-list-h" data-en="All 14 Canadian Jurisdictions" data-fr="Les 14 juridictions canadiennes">All 14 Canadian Jurisdictions</h2><div class="card-grid">{"".join(jur_cards)}</div></section>'
    )
    out["jurisdictions/index.html"] = render_page(
        title="Jurisdictions | EyeEh GovData",
        title_fr="Juridictions | EyeEh GovData",
        description="Federal Canada plus all 13 provinces and territories with civic profiles, open-data portals, and mirrored datasets.",
        canonical_path="/jurisdictions/",
        active_nav="jurisdictions",
        body_html=jurs_index_body,
    )

    # Individual jurisdiction pages (/jurisdictions/<slug>/)
    for j in jurisdictions:
        j_portals = [p for p in portals if p["jurisdiction"] == j["code"]]
        j_datasets = [ds for ds in datasets if ds["jurisdiction"] == j["code"]]
        tier_en, tier_fr = TIER_LABELS.get(j["tier"], (j["tier"], j["tier"]))
        p_rows = "".join(_render_portal_row(p, licenses_by_id) for p in j_portals)
        ds_cards = "".join(_render_dataset_card(ds, domains_by_slug, licenses_by_id) for ds in j_datasets)
        lic = licenses_by_id[j["license_id"]]
        j_body = (
            f'<nav class="breadcrumb" {_aria_bi("Breadcrumb", "Fil d\u2019Ariane")}><a href="/">{_bi("Home", "Accueil")}</a> <span aria-hidden="true">/</span> <a href="/jurisdictions/">{_bi("Jurisdictions", "Juridictions")}</a> <span aria-hidden="true">/</span> <span>{_e(j["code"])}</span></nav>'
            f'<div class="badge-row"><span class="badge badge-jur">{_e(j["code"])}</span><span class="badge badge-tier">{_bi(tier_en, tier_fr)}</span></div>'
            f'<h1>{_bi(j["name_en"], j["name_fr"])}</h1>'
            f'<p class="hero-lead">{_bi(j.get("overview_en", ""), j.get("overview_fr", ""))}</p>'
            '<section class="card section-block">'
            f'<h2>{_bi("Civic & Open-Data Legal Profile", "Profil civique et cadre de données ouvertes")}</h2>'
            '<dl class="meta-grid profile-grid">'
            f'<div><dt>{_bi("Access / Privacy Statute", "Loi d\u2019accès et vie privée")}</dt><dd>{_bi(j.get("foi_statute_en", ""), j.get("foi_statute_fr", ""))}</dd></div>'
            f'<div><dt>{_bi("Open Licence", "Licence ouverte")}</dt><dd><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_e(j["license_id"])}</a></dd></div>'
            f'<div><dt>{_bi("Legislature", "Assemblée")}</dt><dd><a href="{_e(j["legislature_url"])}" rel="noopener noreferrer">{_bi(j.get("legislature_en", ""), j.get("legislature_fr", ""))}</a></dd></div>'
            f'<div><dt>{_bi("Official Statutes / Laws", "Lois officielles")}</dt><dd><a href="{_e(j["laws_url"])}" rel="noopener noreferrer">{_bi("Browse consolidated laws", "Consulter les lois codifiées")}</a></dd></div>'
            f'<div><dt>{_bi("Statistical Agency", "Agence statistique")}</dt><dd><a href="{_e(j["stats_url"])}" rel="noopener noreferrer">{_bi(j.get("stats_agency_en", ""), j.get("stats_agency_fr", ""))}</a></dd></div>'
            f'<div><dt>{_bi("Coverage", "Couverture")}</dt><dd>{len(j_portals)} {_bi("portal(s)", "portail(s)")} &middot; {len(j_datasets)} {_bi("mirrored dataset(s)", "jeu(x) copié(s)")}</dd></div>'
            "</dl>"
            "</section>"
            '<section class="section-block">'
            f'<h2>{_bi("Registered Official Portals", "Portails officiels enregistrés")} ({len(j_portals)})</h2>'
            f'<div class="table-wrap"><table class="data-table">{_caption_bi("Registered official portals", "Portails officiels enregistrés")}<thead><tr>'
            f'<th scope="col">{_bi("Portal", "Portail")}</th>'
            f'<th scope="col">{_bi("Tier", "Palier")}</th>'
            f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
            f'<th scope="col">{_bi("Protocol", "Protocole")}</th>'
            f'<th scope="col">{_bi("Licence", "Licence")}</th>'
            f'<th scope="col">{_bi("Lang.", "Lang.")}</th>'
            f'</tr></thead><tbody>{p_rows}</tbody></table></div>'
            "</section>"
            '<section class="section-block">'
            f'<h2>{_bi("Mirrored Datasets", "Jeux de données copiés")} ({len(j_datasets)})</h2>'
            f'<div class="card-grid">{ds_cards}</div>'
            "</section>"
        )
        out[f"jurisdictions/{j['slug']}/index.html"] = render_page(
            title=f"{j['name_en']} ({j['code']}) | EyeEh GovData",
            title_fr=f"{j['name_fr']} ({j['code']}) | EyeEh GovData",
            description=f"Official open-data portals, civic statutes, and mirrored datasets for {j['name_en']}.",
            canonical_path=f"/jurisdictions/{j['slug']}/",
            active_nav="jurisdictions",
            body_html=j_body,
        )

    # New: Compare page (/compare/)
    compare_rows = []
    for j in jurisdictions:
        primary = portals_by_id[j["primary_portal_id"]]
        lic = licenses_by_id[j["license_id"]]
        tier_en, tier_fr = TIER_LABELS.get(j["tier"], (j["tier"], j["tier"]))
        proto = primary["protocol"]
        compare_rows.append(
            f'<tr data-tier="{_e(j["tier"])}" data-protocol="{_e(proto)}">'
            f'<td><a href="/jurisdictions/{_e(j["slug"])}/"><strong>{_e(j["code"])}</strong> — {_bi(j["name_en"], j["name_fr"])}</a>'
            f'<div class="cell-sub">{_bi(tier_en, tier_fr)}</div></td>'
            f'<td><a href="{_e(primary["portal_url"])}" rel="noopener noreferrer">{_bi(primary["name_en"], primary["name_fr"])}</a>'
            f'<div class="cell-sub"><code>{_e(PROTOCOL_LABELS.get(proto, proto))}</code></div></td>'
            f'<td><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_e(j["license_id"])}</a></td>'
            f'<td>{_bi(j.get("foi_statute_en", ""), j.get("foi_statute_fr", ""))}</td>'
            f'<td><a href="{_e(j["legislature_url"])}" rel="noopener noreferrer">{_bi(j.get("legislature_en", ""), j.get("legislature_fr", ""))}</a>'
            f'<div class="cell-sub"><a href="{_e(j["laws_url"])}" rel="noopener noreferrer">{_bi("Consolidated laws", "Lois codifiées")}</a></div></td>'
            f'<td><a href="{_e(j["stats_url"])}" rel="noopener noreferrer">{_bi(j.get("stats_agency_en", ""), j.get("stats_agency_fr", ""))}</a></td>'
            f'<td>{portal_counts.get(j["code"], 0)}P / <a href="/explore/?jur={_e(j["code"])}">{dataset_counts.get(j["code"], 0)}D</a></td>'
            "</tr>"
        )
    heatmap_tiles = []
    for jur in jurisdictions:
        code = jur["code"]
        slug = jur["slug"]
        row = int(jur["cartogram_row"])
        col = int(jur["cartogram_col"])
        pos_cls = f"tile-r{row}-c{col}"
        heatmap_tiles.append(
            f'<a class="carto-tile {pos_cls} heatmap-tile" href="/jurisdictions/{_e(slug)}/" '
            f'data-jur="{_e(code)}" data-heat-jur="{_e(code)}" data-en-title="{_e(jur["name_en"])}" data-fr-title="{_e(jur["name_fr"])}">'
            f'<span class="carto-code">{_e(code)}</span>'
            f'<span class="carto-meta heat-val">—</span>'
            "</a>"
        )
    compare_body = (
        f'<h1>{_bi("Cross-Canada Open-Data & Socio-Economic Comparison", "Comparaison socio-économique et données ouvertes au Canada")}</h1>'
        f'<p class="hero-lead">{_bi("Explore the interactive Canada metric heat-map and live provincial scorecard powered by Statistics Canada, IRCC, ESDC, and House of Commons feeds, plus the legal/open-data matrix for all 14 jurisdictions.", "Explorez la carte thermique interactive et le tableau de bord provincial alimentés par Statistique Canada, IRCC, EDSC et la Chambre des communes, ainsi que la matrice légale des 14 juridictions.")}</p>'
        '<section id="heatmap-section" class="card section-block" aria-labelledby="heatmap-h">'
        '<div class="section-header-row">'
        f'<h2 id="heatmap-h">{_bi("Interactive Canada Metric Heat-Map", "Carte thermique interactive du Canada")}</h2>'
        '<div class="chart-picker-label">'
        f'<label for="heatmap-metric">{_bi("Metric", "Indicateur")}</label>'
        '<select id="heatmap-metric">'
        '<option value="population" data-en="Population (StatCan)" data-fr="Population (StatCan)">Population (StatCan)</option>'
        '<option value="csi_overall" data-en="Crime Severity Index (CSI)" data-fr="Indice de gravité de la criminalité">Crime Severity Index (CSI)</option>'
        '<option value="pr_per_1k" data-en="PR Admissions per 1,000" data-fr="RP par 1 000 habitants">PR Admissions per 1,000</option>'
        '<option value="housing_starts" data-en="Housing Starts (SAAR)" data-fr="Mises en chantier">Housing Starts (SAAR)</option>'
        '<option value="avg_rent_2br_cad" data-en="Avg 2BR Rent (CAD)" data-fr="Loyer moyen 2 ch. ($ CA)">Avg 2BR Rent (CAD)</option>'
        '<option value="mp_seats" data-en="Federal MP Seats" data-fr="Sièges de députés fédéraux">Federal MP Seats</option>'
        '<option value="lmia_positions" data-en="Top LMIA Positions" data-fr="Postes EIMT (top)">Top LMIA Positions</option>'
        '</select>'
        '</div></div>'
        f'<div id="heatmap-grid" class="cartogram-grid" role="group" {_aria_bi("Canada Metric Heat-Map", "Carte thermique des indicateurs du Canada")}>{"".join(heatmap_tiles)}</div>'
        '<p class="heatmap-legend">'
        f'<span class="heat-swatch heat-1" aria-hidden="true"></span> {_bi("Lowest", "Bas")} '
        '<span class="heat-swatch heat-2" aria-hidden="true"></span> '
        '<span class="heat-swatch heat-3" aria-hidden="true"></span> '
        '<span class="heat-swatch heat-4" aria-hidden="true"></span> '
        f'<span class="heat-swatch heat-5" aria-hidden="true"></span> {_bi("Highest", "Élevé")} '
        f'&middot; <a href="{API_ORIGIN}/v1/catalog/provincial-scorecard.json" rel="noopener noreferrer">provincial-scorecard.json</a>'
        '</p>'
        '<p id="heatmap-status" class="hint-line" aria-live="polite" data-en="Loading provincial scorecard..." data-fr="Chargement du tableau de bord provincial...">Loading provincial scorecard...</p>'
        '</section>'
        '<section class="card section-block" aria-labelledby="scorecard-h">'
        f'<h2 id="scorecard-h">{_bi("Live Provincial & Territorial Scorecard", "Tableau de bord provincial et territorial")}</h2>'
        f'<div class="table-wrap"><table id="scorecard-table" class="data-table">{_caption_bi("Live provincial and territorial socio-economic scorecard", "Tableau de bord socio-économique provincial et territorial")}<thead><tr>'
        f'<th scope="col">{_bi("Jurisdiction", "Juridiction")}</th>'
        f'<th scope="col">{_bi("Population (YoY%)", "Population (Var. %)")}</th>'
        f'<th scope="col">{_bi("CSI", "IGC")}</th>'
        f'<th scope="col">{_bi("Housing Starts", "Mises en chantier")}</th>'
        f'<th scope="col">{_bi("Avg 2BR Rent", "Loyer 2 ch.")}</th>'
        f'<th scope="col">{_bi("PR / 1k", "RP / 1 000")}</th>'
        f'<th scope="col">{_bi("LMIA Pos.", "EIMT")}</th>'
        f'<th scope="col">{_bi("MPs", "Députés")}</th>'
        '</tr></thead><tbody id="scorecard-tbody"></tbody></table></div>'
        '</section>'
        f'<section class="card search-panel" {_aria_bi("Comparison filters", "Filtres de comparaison")}>'
        f'<h2>{_bi("Open-Data Legal & Protocol Matrix", "Matrice légale et protocoles de données ouvertes")}</h2>'
        '<form id="compare-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="compare-q">{_bi("Search", "Rechercher")}</label>'
        f'<input id="compare-q" type="search" {_ph_bi("FIPPA, Law 25, CKAN, Socrata, ISQ...", "LAIPVP, Loi 25, CKAN, Socrata, ISQ...")}>'
        "</div>"
        '<div class="field-group">'
        f'<label for="compare-tier">{_bi("Tier", "Palier")}</label>'
        '<select id="compare-tier">'
        '<option value="" data-en="All tiers" data-fr="Tous les paliers">All tiers</option>'
        '<option value="federal" data-en="Federal" data-fr="Fédéral">Federal</option>'
        '<option value="provincial" data-en="Provincial" data-fr="Provincial">Provincial</option>'
        '<option value="territorial" data-en="Territorial" data-fr="Territorial">Territorial</option>'
        "</select>"
        "</div>"
        '<div class="field-group">'
        f'<label for="compare-protocol">{_bi("Protocol", "Protocole")}</label>'
        '<select id="compare-protocol">'
        '<option value="" data-en="All protocols" data-fr="Tous les protocoles">All protocols</option>'
        '<option value="ckan_v3">CKAN v3</option>'
        '<option value="socrata_soda">Socrata SODA</option>'
        '<option value="arcgis_hub">ArcGIS Hub</option>'
        '<option value="csv_tables" data-en="CSV Tables" data-fr="Tableaux CSV">CSV Tables</option>'
        "</select>"
        "</div>"
        f'<button type="button" id="compare-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        "</form>"
        '<p id="compare-status" class="hint-line" aria-live="polite"></p>'
        "</section>"
        '<section class="section-block">'
        f'<div class="table-wrap"><table id="compare-table" class="data-table">{_caption_bi("Cross-Canada open-data legal and protocol comparison", "Comparaison légale et des protocoles de données ouvertes au Canada")}<thead><tr>'
        f'<th scope="col">{_bi("Jurisdiction", "Juridiction")}</th>'
        f'<th scope="col">{_bi("Primary Portal & Protocol", "Portail principal et protocole")}</th>'
        f'<th scope="col">{_bi("Licence", "Licence")}</th>'
        f'<th scope="col">{_bi("Access / Privacy Statute", "Loi d\u2019accès et vie privée")}</th>'
        f'<th scope="col">{_bi("Legislature & Laws", "Assemblée et lois")}</th>'
        f'<th scope="col">{_bi("Statistical Agency", "Agence statistique")}</th>'
        f'<th scope="col">{_bi("P / D", "P / D")}</th>'
        f'</tr></thead><tbody>{"".join(compare_rows)}</tbody></table></div>'
        "</section>"
    )
    out["compare/index.html"] = render_page(
        title="Compare All 14 Canadian Jurisdictions | EyeEh GovData",
        title_fr="Comparer les 14 juridictions canadiennes | EyeEh GovData",
        description="Side-by-side comparison of open-data portals, API protocols, open licences, FOI statutes, legislatures, and statistical agencies across Canada.",
        canonical_path="/compare/",
        active_nav="compare",
        body_html=compare_body,
    )

    # New: API & Verification Docs (/api/)
    curl_example = (
        f"curl -fsSL {API_ORIGIN}/v1/catalog/index.json | python3 -m json.tool | head -n 40"
    )
    python_example = (
        "import json, urllib.request\n"
        f'url = "{API_ORIGIN}/v1/datasets/ca-boc-valet-rates/latest.json"\n'
        "with urllib.request.urlopen(url, timeout=10) as r:\n"
        "    data = json.load(r)\n"
        'print(data["record_count"], data["records"][-1])'
    )
    duckdb_example = (
        "SELECT date, usd_cad_fx, policy_rate_pct\n"
        f"FROM read_csv('{API_ORIGIN}/v1/datasets/ca-boc-valet-rates/latest.csv')\n"
        "ORDER BY date DESC\n"
        "LIMIT 10;"
    )
    verify_example = (
        f"curl -fsSLO {API_ORIGIN}/v1/datasets/ca-boc-valet-rates/latest.json\n"
        f"curl -fsSLO {API_ORIGIN}/v1/datasets/ca-boc-valet-rates/latest.csv\n"
        f"curl -fsSLO {API_ORIGIN}/v1/datasets/ca-boc-valet-rates/latest.sha256\n"
        "sha256sum -c latest.sha256\n"
        "# Windows PowerShell:\n"
        "# Get-FileHash .\\latest.json -Algorithm SHA256"
    )
    duckdb_multi_example = (
        "SELECT fiscal_year, ministry, recipient, amount_cad\n"
        "FROM read_csv([\n"
        f"  '{API_ORIGIN}/v1/datasets/ab-grant-payments/shards/2023-2024.csv',\n"
        f"  '{API_ORIGIN}/v1/datasets/ab-grant-payments/shards/2024-2025.csv',\n"
        f"  '{API_ORIGIN}/v1/datasets/ab-grant-payments/shards/2025-2026.csv',\n"
        f"  '{API_ORIGIN}/v1/datasets/ab-grant-payments/shards/2026-2027.csv'\n"
        "])\n"
        "ORDER BY amount_cad DESC LIMIT 20;"
    )
    api_body = (
        f'<h1>{_bi("Static Open-Data API & Verification Guide", "API statique et guide de vérification SHA-256")}</h1>'
        f'<p class="hero-lead">{_bi("Zero authentication, zero API keys, and zero Cloudflare Workers. Every mirrored dataset and metadata index is published statically on govdata-api.eyeeh.ca with CORS enabled for Canadian visitors.", "Sans authentification, sans clé API et sans Worker Cloudflare. Chaque jeu copié et index est publié statiquement sur govdata-api.eyeeh.ca avec CORS activé pour les visiteurs canadiens.")}</p>'
        '<div class="banner-actions">'
        '<a class="btn btn-primary btn-small" href="/api/openapi.json" rel="noopener noreferrer" data-en="OpenAPI 3.1 Spec (JSON)" data-fr="Spécification OpenAPI 3.1 (JSON)">OpenAPI 3.1 Spec (JSON)</a>'
        '<a class="btn btn-secondary btn-small" href="/api/schemas/dataset-manifest.schema.json" rel="noopener noreferrer" data-en="Manifest Schema" data-fr="Schéma de manifeste">Manifest Schema</a>'
        '<a class="btn btn-secondary btn-small" href="/api/schemas/dataset-latest.schema.json" rel="noopener noreferrer" data-en="Dataset Schema" data-fr="Schéma de jeu">Dataset Schema</a>'
        f'<a class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/shards-index.json" rel="noopener noreferrer">shards-index.json</a>'
        '</div>'
        '<section class="section-block">'
        f'<h2>{_bi("Endpoint Reference", "Référence des points d\u2019accès")}</h2>'
        f'<div class="table-wrap"><table class="data-table">{_caption_bi("Static API endpoint reference", "Référence des points d\u2019accès API statiques")}<thead><tr>'
        f'<th scope="col">{_bi("Path", "Chemin")}</th>'
        f'<th scope="col">{_bi("Format", "Format")}</th>'
        f'<th scope="col">{_bi("Cache-Control", "Cache-Control")}</th>'
        f'<th scope="col">{_bi("Description", "Description")}</th>'
        '</tr></thead><tbody>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/index.json" rel="noopener noreferrer"><code>/v1/catalog/index.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Master catalog of all mirrored datasets, record counts, licences, and SHA-256 hashes.", "Catalogue principal de tous les jeux copiés, comptes, licences et condensats SHA-256.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/federated-portals.json" rel="noopener noreferrer"><code>/v1/catalog/federated-portals.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Live sampled catalog snapshots across federated federal, provincial, and municipal portals.", "Échantillons en direct des portails fédéraux, provinciaux et municipaux fédérés.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/parliament-dossiers.json" rel="noopener noreferrer"><code>/v1/catalog/parliament-dossiers.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Joined sitting MPs, quarterly expenses, caucus/province seat rollups, recent bills, and recorded votes.", "Députés en exercice, dépenses trimestrielles, répartition des sièges, projets de loi et votes.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/immigration-summary.json" rel="noopener noreferrer"><code>/v1/catalog/immigration-summary.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Annual IRCC PR, study permit, IMP work permit, asylum trends, and latest ESDC positive LMIA rollups.", "Tendances annuelles IRCC (RP, études, travail PMI, asile) et employeurs EIMT positive d\u2019EDSC.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/search-index.json" rel="noopener noreferrer"><code>/v1/catalog/search-index.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Compact client-side global search index covering datasets, MPs, ridings, bills, LMIA employers, recipients, and charities.", "Index global léger couvrant jeux, députés, circonscriptions, projets de loi, EIMT, bénéficiaires et organismes.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/audit-flags.json" rel="noopener noreferrer"><code>/v1/catalog/audit-flags.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Automated change ledger, MP spending outliers vs. median, top government-funded charities, and freshness checks.", "Journal des changements, écarts de dépenses des députés, organismes financés et vérifications de fraîcheur.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/provincial-scorecard.json" rel="noopener noreferrer"><code>/v1/catalog/provincial-scorecard.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Canada + 13 P/T scorecard joining StatCan population, CSI crime index, housing starts, NHPI, 2BR rents, IRCC PR/1k, LMIA, and MP seats.", "Tableau de bord CA + 13 P/T jumelant population, IGC, mises en chantier, IPLN, loyers, RP/1 000, EIMT et sièges.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/deleted-records.json" rel="noopener noreferrer"><code>/v1/catalog/deleted-records.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Cumulative archive of upstream records removed from monitored official datasets between sync runs.", "Archive cumulative des enregistrements officiels retirés entre deux synchronisations.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/change-history.json" rel="noopener noreferrer"><code>/v1/catalog/change-history.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Record-level diff counts (added, modified, removed) across 12 monitored high-scrutiny datasets.", "Statistiques d\u2019ajouts, modifications et suppressions sur 12 jeux de données surveillés.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/shards-index.json" rel="noopener noreferrer"><code>/v1/catalog/shards-index.json</code></a></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Directory of multi-year historical JSON/CSV shards, immutability flags, and SHA-256 hashes.", "Répertoire des partitions historiques JSON/CSV, indicateurs d\u2019immuabilité et SHA-256.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/v1/catalog/openapi.json" rel="noopener noreferrer"><code>/v1/catalog/openapi.json</code></a></td><td>OpenAPI 3.1</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Machine-readable OpenAPI 3.1.0 specification (also mirrored at govdata.eyeeh.ca/api/openapi.json).", "Spécification OpenAPI 3.1.0 lisible par machine.")}</td></tr>'
        f'<tr><td><code>/v1/datasets/&lt;id&gt;/shards/&lt;year&gt;.{{json,csv}}</code></td><td>JSON / CSV</td><td><code>max-age=31536000, immutable</code></td><td>{_bi("Closed historical year/fiscal-year shards cached immutably for 1 year (open year stays mutable).", "Partitions d\u2019années closes mises en cache de façon immuable pendant 1 an.")}</td></tr>'
        f'<tr><td><code>/v1/datasets/&lt;id&gt;/manifest.json</code></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Provenance manifest: upstream URL, ETag, open licence, EN/FR attribution, and SHA-256 artifacts.", "Manifeste de provenance : URL source, ETag, licence ouverte, attribution EN/FR et empreintes SHA-256.")}</td></tr>'
        f'<tr><td><code>/v1/datasets/&lt;id&gt;/latest.json</code></td><td>JSON</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Normalized records array paired with column schema metadata.", "Tableau d\u2019enregistrements normalisés avec le schéma des colonnes.")}</td></tr>'
        f'<tr><td><code>/v1/datasets/&lt;id&gt;/latest.csv</code></td><td>CSV (UTF-8 LF)</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Direct spreadsheet and DuckDB/Pandas-ready CSV extract.", "Extraction CSV prête pour tableurs, DuckDB et Pandas.")}</td></tr>'
        f'<tr><td><code>/v1/datasets/&lt;id&gt;/latest.sha256</code></td><td>Text</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Checksums file compatible with sha256sum -c.", "Fichier de sommes de contrôle compatible avec sha256sum -c.")}</td></tr>'
        f'<tr><td><a href="{API_ORIGIN}/feeds/updates.xml" rel="noopener noreferrer"><code>/feeds/updates.xml</code></a></td><td>Atom 1.0 XML</td><td><code>max-age=300, swr=3600</code></td><td>{_bi("Machine-readable feed announcing mirrored dataset updates.", "Flux lisible par machine annonçant les mises à jour des jeux copiés.")}</td></tr>'
        '</tbody></table></div>'
        '</section>'
        '<section class="card section-block">'
        f'<div class="section-header-row"><h2>curl</h2><button type="button" class="btn btn-secondary btn-small" data-copy-target="code-curl" data-en="Copy" data-fr="Copier">Copy</button></div>'
        f'<pre class="code-block"><code id="code-curl">{_e(curl_example)}</code></pre>'
        f'<div class="section-header-row"><h2>Python (stdlib)</h2><button type="button" class="btn btn-secondary btn-small" data-copy-target="code-python" data-en="Copy" data-fr="Copier">Copy</button></div>'
        f'<pre class="code-block"><code id="code-python">{_e(python_example)}</code></pre>'
        f'<div class="section-header-row"><h2>DuckDB SQL</h2><button type="button" class="btn btn-secondary btn-small" data-copy-target="code-duckdb" data-en="Copy" data-fr="Copier">Copy</button></div>'
        f'<pre class="code-block"><code id="code-duckdb">{_e(duckdb_example)}</code></pre>'
        f'<div class="section-header-row"><h2>{_bi("DuckDB Multi-Year Historical Shards", "DuckDB — Partitions historiques pluriannuelles")}</h2><button type="button" class="btn btn-secondary btn-small" data-copy-target="code-duckdb-shards" data-en="Copy" data-fr="Copier">Copy</button></div>'
        f'<pre class="code-block"><code id="code-duckdb-shards">{_e(duckdb_multi_example)}</code></pre>'
        f'<div class="section-header-row"><h2>{_bi("Verify SHA-256 Checksums", "Vérifier les empreintes SHA-256")}</h2><button type="button" class="btn btn-secondary btn-small" data-copy-target="code-verify" data-en="Copy" data-fr="Copier">Copy</button></div>'
        f'<pre class="code-block"><code id="code-verify">{_e(verify_example)}</code></pre>'
        '<p id="copy-feedback" class="hint-line" aria-live="polite"></p>'
        '</section>'
        '<section class="card section-block" aria-labelledby="shards-dir-h">'
        f'<div class="section-header-row"><h2 id="shards-dir-h">{_bi("Multi-Year Historical Shards Directory", "Répertoire des partitions historiques")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/shards-index.json" rel="noopener noreferrer">shards-index.json</a></div>'
        '<p id="shards-summary" class="hint-line" aria-live="polite" data-en="Loading historical shards index..." data-fr="Chargement de l\u2019index des partitions historiques...">Loading historical shards index...</p>'
        f'<div class="table-wrap"><table class="data-table">{_caption_bi("Multi-year historical shards directory", "Répertoire des partitions historiques")}<thead><tr>'
        f'<th scope="col">{_bi("Dataset", "Jeu")}</th>'
        f'<th scope="col">{_bi("Partition", "Partition")}</th>'
        f'<th scope="col">{_bi("Rows", "Lignes")}</th>'
        f'<th scope="col">{_bi("Cache Policy", "Politique de cache")}</th>'
        f'<th scope="col">{_bi("Downloads", "Téléchargements")}</th>'
        '</tr></thead><tbody id="shards-tbody"></tbody></table></div>'
        '</section>'
        '<section class="card section-block">'
        f'<h2>{_bi("CORS, Caching & Access Policy", "CORS, mise en cache et politique d\u2019accès")}</h2>'
        '<ul class="clean-list">'
        f'<li>{_bi("Methods allowed: GET, HEAD, and OPTIONS (CORS Access-Control-Allow-Origin: *).", "Méthodes autorisées : GET, HEAD et OPTIONS (Access-Control-Allow-Origin: *).")}</li>'
        f'<li>{_bi("RFC 9111 Cache-Control uses stale-while-revalidate without s-maxage so stale snapshots stay resilient.", "Cache-Control RFC 9111 utilise stale-while-revalidate sans s-maxage.")}</li>'
        f'<li>{_bi("Canada-only WAF policy (ceh_waf_5) protects R2 Free-tier quotas; unlisted paths return HTTP 403.", "La politique WAF réservée au Canada (ceh_waf_5) protège les quotas R2 gratuits ; les chemins non listés retournent HTTP 403.")}</li>'
        '</ul>'
        '</section>'
    )
    out["api/index.html"] = render_page(
        title="Static Open-Data API & Verification | EyeEh GovData",
        title_fr="API statique de données ouvertes et vérification | EyeEh GovData",
        description="Endpoint reference, curl/Python/DuckDB examples, and SHA-256 checksum verification for govdata-api.eyeeh.ca.",
        canonical_path="/api/",
        active_nav="api",
        body_html=api_body,
    )

    # New: Live Briefings (/insights/)
    insights_body = (
        f'<h1>{_bi("Live Canadian Civic & Economic Briefings", "Analyses civiques et économiques du Canada (en direct)")}</h1>'
        f'<p class="hero-lead">{_bi("Synthesized directly in your browser from live row-level official datasets on govdata-api.eyeeh.ca — zero server-side tracking, zero Workers, zero fabrication.", "Synthétisées directement dans votre navigateur à partir des jeux officiels ligne par ligne sur govdata-api.eyeeh.ca — sans suivi, sans Worker.")}</p>'
        '<section id="insight-macro" class="card section-block" aria-labelledby="ins-macro-h">'
        f'<div class="section-header-row"><h2 id="ins-macro-h">{_bi("1. Monetary Policy, Inflation & GoC Yield Curve", "1. Politique monétaire, inflation et courbe des rendements")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/explore/?dataset=ca-boc-bond-yields">{_bi("Inspect yield table", "Voir les rendements")}</a></div>'
        '<div class="pulse-strip">'
        f'<a class="pulse-card" href="/explore/?dataset=ca-boc-valet-rates"><span class="kpi-label">{_bi("Policy Rate", "Taux directeur")}</span><span id="ins-rate" class="pulse-value">—</span><span id="ins-rate-d" class="pulse-sub">BoC V39079</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-boc-cpi-inflation"><span class="kpi-label">{_bi("Total CPI (YoY)", "IPC total (12 mois)")}</span><span id="ins-cpi" class="pulse-value">—</span><span id="ins-cpi-d" class="pulse-sub">STATIC_TOTALCPICHANGE</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-boc-cpi-inflation"><span class="kpi-label">{_bi("CPI-Trim (Core)", "IPC-tronq")}</span><span id="ins-cpi-trim" class="pulse-value">—</span><span class="pulse-sub" data-en="Bank of Canada" data-fr="Banque du Canada">Bank of Canada</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-boc-fx-basket"><span class="kpi-label">USD / CAD</span><span id="ins-usd" class="pulse-value">—</span><span id="ins-fx-d" class="pulse-sub">FXUSDCAD</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-boc-fx-basket"><span class="kpi-label">EUR / CAD</span><span id="ins-eur" class="pulse-value">—</span><span class="pulse-sub">FXEURCAD</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-boc-bond-yields"><span class="kpi-label">{_bi("10Y − 2Y Spread", "Écart 10 ans − 2 ans")}</span><span id="ins-spread" class="pulse-value">—</span><span class="pulse-sub" data-en="GoC Benchmark Curve" data-fr="Courbe de référence BdC">GoC Benchmark Curve</span></a>'
        '</div>'
        f'<div class="chart-wrap insights-chart-wrap"><h3 class="chart-title" id="ins-yield-title" data-en="Government of Canada Benchmark Yield Curve (2Y / 5Y / 10Y / 30Y)" data-fr="Courbe des rendements de référence du Canada (2 / 5 / 10 / 30 ans)">Government of Canada Benchmark Yield Curve (2Y / 5Y / 10Y / 30Y)</h3><div id="ins-yield-chart"></div></div>'
        '</section>'
        '<section id="insight-parl" class="card section-block" aria-labelledby="ins-parl-h">'
        f'<div class="section-header-row"><h2 id="ins-parl-h">{_bi("2. Parliament of Canada — Active Legislative Pipeline", "2. Parlement du Canada — Projets de loi actifs")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/explore/?dataset=ca-parl-bills">{_bi("Inspect all bills", "Voir tous les projets de loi")}</a></div>'
        '<p id="ins-parl-summary" class="hint-line" aria-live="polite" data-en="Loading LEGISinfo bills..." data-fr="Chargement des projets de loi LEGISinfo...">Loading LEGISinfo bills...</p>'
        f'<div class="chart-wrap insights-chart-wrap"><h3 class="chart-title" data-en="Bills by Parliamentary Status" data-fr="Projets de loi par statut parlementaire">Bills by Parliamentary Status</h3><div id="ins-parl-chart"></div></div>'
        f'<div class="table-wrap"><table class="data-table">{_caption_bi("Recent federal parliamentary bills", "Projets de loi fédéraux récents")}<thead><tr>'
        f'<th scope="col">{_bi("Bill", "Projet")}</th>'
        f'<th scope="col">{_bi("Title", "Titre")}</th>'
        f'<th scope="col">{_bi("Status", "Statut")}</th>'
        f'<th scope="col">{_bi("Activity", "Activité")}</th>'
        '</tr></thead><tbody id="ins-parl-tbody"></tbody></table></div>'
        '</section>'
        '<section id="insight-safety" class="card section-block" aria-labelledby="ins-safety-h">'
        f'<div class="section-header-row"><h2 id="ins-safety-h">{_bi("3. Public Safety Recalls & Real-Time Air Quality (AQHI)", "3. Rappels de sécurité et qualité de l\u2019air (CAS)")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/explore/?dataset=ca-eccc-aqhi-realtime">{_bi("Inspect AQHI rows", "Voir les données CAS")}</a></div>'
        '<div class="two-col-grid">'
        '<div>'
        f'<h3>{_bi("Latest Health Canada / CFIA Alerts", "Derniers avis Santé Canada / ACIA")}</h3>'
        '<ul id="ins-recalls-list" class="clean-list"></ul>'
        '</div>'
        '<div>'
        f'<h3>{_bi("Live ECCC Air Quality Health Index (Sample)", "Cote air santé ECCC en temps réel")}</h3>'
        '<div id="ins-aqhi-grid" class="chip-grid"></div>'
        '</div>'
        '</div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="ins-row-h">'
        f'<h2 id="ins-row-h">{_bi("4. Explore Live Row-Level Official Tables", "4. Explorer les tables officielles ligne par ligne")}</h2>'
        '<div class="chip-grid">'
        f'<a class="portal-chip" href="/explore/?dataset=ca-proactive-contracts"><span class="badge badge-jur">CA</span> {_bi("Federal Contracts", "Contrats fédéraux")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-proactive-grants"><span class="badge badge-jur">CA</span> {_bi("Federal Grants", "Subventions fédérales")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-hoc-members"><span class="badge badge-jur">CA</span> {_bi("Sitting MPs", "Députés en exercice")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-hoc-votes"><span class="badge badge-jur">CA</span> {_bi("Recorded Votes", "Votes enregistrés")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-hoc-mp-expenses"><span class="badge badge-jur">CA</span> {_bi("MP Expenses", "Dépenses des députés")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-ircc-pr-province"><span class="badge badge-jur">CA</span> {_bi("IRCC PR by Province", "RP IRCC par province")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-ircc-study-permits"><span class="badge badge-jur">CA</span> {_bi("Study Permits", "Permis d\u2019études")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-ircc-work-permits"><span class="badge badge-jur">CA</span> {_bi("Work Permits (IMP)", "Permis de travail (PMI)")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-ircc-asylum-claims"><span class="badge badge-jur">CA</span> {_bi("Asylum Claims", "Demandes d\u2019asile")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-esdc-lmia-positive"><span class="badge badge-jur">CA</span> {_bi("ESDC LMIA Positive", "EIMT positives EDSC")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-cra-charities-financial"><span class="badge badge-jur">CA</span> {_bi("CRA T3010 Financials", "Finances ARC T3010")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ab-grant-payments"><span class="badge badge-jur">AB</span> {_bi("Alberta Grants", "Subventions Alberta")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=bc-public-accounts"><span class="badge badge-jur">BC</span> {_bi("BC Public Accounts", "Comptes publics CB")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=qc-seao-contracts"><span class="badge badge-jur">QC</span> {_bi("SEAO Awards (OCDS)", "Contrats SEAO (OCDS)")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=on-public-sector-salary"><span class="badge badge-jur">ON</span> {_bi("Sunshine List (Agg.)", "Salaires ON (agrégés)")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-contracts-department-agg"><span class="badge badge-jur">CA</span> {_bi("Federal Dept Contracts", "Contrats par ministère")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-tc-collisions"><span class="badge badge-jur">CA</span> {_bi("Transport Canada NCDB", "Collisions TC (BNDC)")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-osfi-frfi"><span class="badge badge-jur">CA</span> {_bi("OSFI Banks & Insurers", "Banques et assureurs BSIF")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-boc-rpaa-psp"><span class="badge badge-jur">CA</span> {_bi("BoC RPAA PSPs", "FSP LPAP BdC")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ca-cra-charities"><span class="badge badge-jur">CA</span> {_bi("CRA Charities", "Organismes ARC")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=qc-amp-rena"><span class="badge badge-jur">QC</span> {_bi("AMP RENA", "RENA AMP Québec")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=bc-orgbook-orgs"><span class="badge badge-jur">BC</span> {_bi("OrgBook BC", "OrgBook CB")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=on-dinesafe-metadata"><span class="badge badge-jur">ON</span> {_bi("Toronto DineSafe", "DineSafe Toronto")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=on-toronto-shelters"><span class="badge badge-jur">ON</span> {_bi("Toronto Shelters", "Refuges Toronto")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=bc-vancouver-permits"><span class="badge badge-jur">BC</span> {_bi("Vancouver Permits", "Permis Vancouver")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=ab-calgary-building-permits"><span class="badge badge-jur">AB</span> {_bi("Calgary Permits", "Permis Calgary")}</a>'
        f'<a class="portal-chip" href="/explore/?dataset=mb-winnipeg-311-wait-times"><span class="badge badge-jur">MB</span> {_bi("Winnipeg 311", "Winnipeg 311")}</a>'
        '</div>'
        '</section>'
        '<section id="insight-audit" class="card section-block" aria-labelledby="ins-audit-h">'
        f'<div class="section-header-row"><h2 id="ins-audit-h">{_bi("5. Automated Audit Flags, Spending Outliers & Change Ledger", "5. Alertes d\u2019audit automatisées, écarts de dépenses et journal des changements")}</h2>'
        f'<div class="banner-actions">'
        f'<a class="btn btn-primary btn-small" href="/changes/">{_bi("Open Change & Deleted-Record Ledger", "Registre des changements")}</a>'
        f'<a class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/audit-flags.json" rel="noopener noreferrer">audit-flags.json</a></div></div>'
        '<p id="ins-audit-summary" class="hint-line" aria-live="polite" data-en="Loading automated audit checks..." data-fr="Chargement des vérifications automatisées...">Loading automated audit checks...</p>'
        '<div class="two-col-grid">'
        '<div>'
        f'<h3>{_bi("MP Quarterly Spend Above 2x National Median", "Dépenses trimestrielles > 2x la médiane nationale")}</h3>'
        '<ul id="ins-audit-outliers" class="clean-list"></ul>'
        '</div>'
        '<div>'
        f'<h3>{_bi("Top Government-Funded Charities (T3010 Sample)", "Principaux organismes financés par les gouvernements (T3010)")}</h3>'
        '<ul id="ins-audit-charities" class="clean-list"></ul>'
        '</div>'
        '</div>'
        f'<h3>{_bi("Freshness & Dataset Change Checks", "Vérifications de fraîcheur et changements")}</h3>'
        '<ul id="ins-audit-freshness" class="clean-list"></ul>'
        '</section>'
        '<section id="insight-statcan" class="card section-block" aria-labelledby="ins-stc-h">'
        f'<div class="section-header-row"><h2 id="ins-stc-h">{_bi("6. Housing, Population & Public Safety (Statistics Canada Live)", "6. Logement, population et sécurité publique (Statistique Canada)")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/compare/">{_bi("Open Canada Heat-Map", "Carte thermique")}</a></div>'
        '<div class="pulse-strip">'
        f'<a class="pulse-card" href="/explore/?dataset=ca-statcan-population"><span class="kpi-label">{_bi("Canada Population", "Population du Canada")}</span><span id="ins-pop" class="pulse-value">—</span><span id="ins-pop-d" class="pulse-sub">StatCan 17-10-0009</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-statcan-csi"><span class="kpi-label">{_bi("Canada Crime Severity (CSI)", "IGC Canada")}</span><span id="ins-csi" class="pulse-value">—</span><span id="ins-csi-d" class="pulse-sub">StatCan 35-10-0026</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-statcan-housing-starts"><span class="kpi-label">{_bi("Housing Starts (SAAR)", "Mises en chantier")}</span><span id="ins-hs" class="pulse-value">—</span><span id="ins-hs-d" class="pulse-sub">StatCan 34-10-0158</span></a>'
        f'<a class="pulse-card" href="/explore/?dataset=ca-statcan-nhpi"><span class="kpi-label">{_bi("New Housing Price Index", "IPLN Canada")}</span><span id="ins-nhpi" class="pulse-value">—</span><span id="ins-nhpi-d" class="pulse-sub">StatCan 18-10-0205</span></a>'
        '</div>'
        f'<div class="chart-wrap insights-chart-wrap"><h3 class="chart-title">{_bi("Top 12 Highest Average 2-Bedroom Rents by Canadian City (CAD / mo)", "12 villes canadiennes aux loyers 2 chambres les plus élevés ($ CA / mois)")}</h3><div id="ins-rent-chart"></div></div>'
        '</section>'
    )
    out["insights/index.html"] = render_page(
        title="Live Civic & Economic Briefings | EyeEh GovData",
        title_fr="Analyses civiques et économiques en direct | EyeEh GovData",
        description="Live browser-rendered Canadian monetary policy, yield curve, inflation, parliamentary bills, recalls, AQHI, and automated audit briefings.",
        canonical_path="/insights/",
        active_nav="insights",
        body_html=insights_body,
    )

    # New: Parliament & Sitting MPs Dossiers (/parliament/)
    parliament_body = (
        f'<h1>{_bi("Parliament of Canada — Sitting MPs, Expenses & Votes", "Parlement du Canada — Députés, dépenses et votes")}</h1>'
        f'<p class="hero-lead">{_bi("Official House of Commons sitting Members of Parliament joined with latest quarterly office expenditures (salaries, travel, hospitality, contracts), party seat breakdown, and recorded votes — zero logins, zero paywalls.", "Députés en exercice de la Chambre des communes jumelés au dernier rapport trimestriel de dépenses (salaires, déplacements, accueil, contrats), répartition des sièges et votes officiels — sans compte ni mur payant.")}</p>'
        '<div class="pulse-strip">'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Sitting MPs", "Députés en exercice")}</span><span id="parl-kpi-mps" class="pulse-value">—</span><span class="pulse-sub">ourcommons.ca</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Quarterly MP Spend", "Dépenses trimestrielles")}</span><span id="parl-kpi-spend" class="pulse-value">—</span><span id="parl-kpi-period" class="pulse-sub" data-en="CAD total" data-fr="Total $ CA">CAD total</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("National Median MP", "Médiane par député")}</span><span id="parl-kpi-median" class="pulse-value">—</span><span class="pulse-sub" data-en="Salaries + Travel + Ops" data-fr="Salaires + dépl. + fonct.">Salaries + Travel + Ops</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Active Bills", "Projets de loi actifs")}</span><span id="parl-kpi-bills" class="pulse-value">—</span><span class="pulse-sub">LEGISinfo</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Recorded Votes", "Votes enregistrés")}</span><span id="parl-kpi-votes" class="pulse-value">—</span><span class="pulse-sub" data-en="House of Commons" data-fr="Chambre des communes">House of Commons</span></div>'
        '</div>'
        '<section class="card section-block" aria-labelledby="parl-party-h">'
        f'<div class="section-header-row"><h2 id="parl-party-h">{_bi("Party Seat Breakdown & Average Quarterly Spend", "Répartition des sièges par parti et dépense moyenne")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/parliament-dossiers.json" rel="noopener noreferrer">parliament-dossiers.json</a></div>'
        '<div id="parl-party-chart"></div>'
        '</section>'
        '<section id="mp-dossier" class="card dossier-panel section-block" hidden aria-labelledby="mp-dossier-name" aria-live="polite">'
        '<div class="viewer-header">'
        '<div>'
        '<div id="mp-dossier-badges" class="badge-row"></div>'
        '<h2 id="mp-dossier-name" tabindex="-1" data-en="MP Dossier" data-fr="Dossier du député">MP Dossier</h2>'
        '<p id="mp-dossier-sub" class="card-desc"></p>'
        '</div>'
        f'<button type="button" id="mp-dossier-close" class="btn btn-secondary btn-small" data-en="Close dossier" data-fr="Fermer">Close dossier</button>'
        '</div>'
        '<div id="mp-dossier-kpis" class="kpi-strip"></div>'
        '<p id="mp-dossier-note" class="hint-line"></p>'
        '<div class="banner-actions">'
        '<a class="btn btn-secondary btn-small" href="https://www.ourcommons.ca/Members/en" rel="noopener noreferrer" data-en="House of Commons Profile" data-fr="Chambre des communes">House of Commons Profile</a>'
        '<a class="btn btn-secondary btn-small" href="/explore/?dataset=ca-hoc-mp-expenses" data-en="Raw Expense Table" data-fr="Table des dépenses">Raw Expense Table</a>'
        '</div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="mp-dir-h">'
        f'<h2 id="mp-dir-h">{_bi("Sitting MP & Constituency Directory", "Répertoire des députés et circonscriptions")}</h2>'
        '<form id="mp-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="mp-q">{_bi("Search MP or Riding", "Rechercher député ou circonscription")}</label>'
        f'<input id="mp-q" type="search" {_ph_bi("Name, riding, province...", "Nom, circonscription, province...")}>'
        '</div>'
        '<div class="field-group">'
        f'<label for="mp-party">{_bi("Party", "Parti")}</label>'
        '<select id="mp-party"><option value="" data-en="All parties" data-fr="Tous les partis">All parties</option></select>'
        '</div>'
        '<div class="field-group">'
        f'<label for="mp-prov">{_bi("Province / Territory", "Province / Territoire")}</label>'
        '<select id="mp-prov"><option value="" data-en="All provinces" data-fr="Toutes les provinces">All provinces</option></select>'
        '</div>'
        '<div class="field-group">'
        f'<label for="mp-sort">{_bi("Sort by", "Trier par")}</label>'
        '<select id="mp-sort">'
        '<option value="total_desc" data-en="Total spend (high → low)" data-fr="Dépense totale (décroissant)">Total spend (high → low)</option>'
        '<option value="travel_desc" data-en="Travel spend (high → low)" data-fr="Déplacements (décroissant)">Travel spend (high → low)</option>'
        '<option value="contracts_desc" data-en="Contracts spend (high → low)" data-fr="Contrats (décroissant)">Contracts spend (high → low)</option>'
        '<option value="name_asc" data-en="Name (A → Z)" data-fr="Nom (A → Z)">Name (A → Z)</option>'
        '</select>'
        '</div>'
        f'<button type="button" id="mp-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        '</form>'
        '<p id="mp-status" class="hint-line" aria-live="polite" data-en="Loading sitting MPs..." data-fr="Chargement des députés en exercice...">Loading sitting MPs...</p>'
        f'<div class="table-wrap"><table id="mp-table" class="data-table">{_caption_bi("Sitting Members of Parliament and quarterly expenses", "Députés en exercice et dépenses trimestrielles")}<thead><tr>'
        f'<th scope="col">{_bi("Member", "Député(e)")}</th>'
        f'<th scope="col">{_bi("Constituency", "Circonscription")}</th>'
        f'<th scope="col">{_bi("Province", "Province")}</th>'
        f'<th scope="col">{_bi("Party", "Parti")}</th>'
        f'<th scope="col">{_bi("Salaries", "Salaires")}</th>'
        f'<th scope="col">{_bi("Travel", "Déplacements")}</th>'
        f'<th scope="col">{_bi("Total (CAD)", "Total ($ CA)")}</th>'
        '</tr></thead><tbody id="mp-tbody"></tbody></table></div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="votes-h">'
        f'<div class="section-header-row"><h2 id="votes-h">{_bi("Recent Recorded Votes (House of Commons)", "Votes récents par appel nominal")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/explore/?dataset=ca-hoc-votes">{_bi("Inspect all votes", "Voir tous les votes")}</a></div>'
        f'<div class="table-wrap"><table id="votes-table" class="data-table">{_caption_bi("Recent recorded House of Commons votes", "Votes récents par appel nominal à la Chambre des communes")}<thead><tr>'
        f'<th scope="col">{_bi("Vote #", "Vote #")}</th>'
        f'<th scope="col">{_bi("Date", "Date")}</th>'
        f'<th scope="col">{_bi("Bill", "Projet")}</th>'
        f'<th scope="col">{_bi("Result", "Résultat")}</th>'
        f'<th scope="col">{_bi("Yeas / Nays", "Pour / Contre")}</th>'
        f'<th scope="col">{_bi("Subject", "Objet")}</th>'
        '</tr></thead><tbody id="votes-tbody"></tbody></table></div>'
        '</section>'
    )
    out["parliament/index.html"] = render_page(
        title="Parliament of Canada — MPs, Expenses & Votes | EyeEh GovData",
        title_fr="Parlement du Canada — Députés, dépenses et votes | EyeEh GovData",
        description="Explore sitting Members of Parliament, quarterly office expenses, party seat breakdown, and recorded House of Commons votes.",
        canonical_path="/parliament/",
        active_nav="parliament",
        body_html=parliament_body,
    )

    # New: Immigration & Foreign Workers Hub (/immigration/)
    immigration_body = (
        f'<h1>{_bi("Canadian Immigration, Permits & LMIA Explorer", "Immigration, permis et EIMT au Canada")}</h1>'
        f'<p class="hero-lead">{_bi("Annual rollups directly from official IRCC Open Government cubes (Permanent Residents, Study Permits, IMP Work Permits, Asylum Claimants) paired with the latest quarterly ESDC Positive LMIA employer disclosures — street addresses omitted for privacy.", "Regroupements annuels issus directement des cubes officiels d\u2019IRCC (résidents permanents, permis d\u2019études, permis de travail PMI, demandeurs d\u2019asile) jumelés à la dernière publication trimestrielle d\u2019EDSC sur les EIMT positives.")}</p>'
        '<div class="pulse-strip">'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Permanent Residents", "Résidents permanents")}</span><span id="imm-kpi-pr" class="pulse-value">—</span><span id="imm-kpi-pr-yr" class="pulse-sub">IRCC</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Study Permits", "Permis d\u2019études")}</span><span id="imm-kpi-study" class="pulse-value">—</span><span id="imm-kpi-study-yr" class="pulse-sub">IRCC</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Work Permits (IMP)", "Permis de travail (PMI)")}</span><span id="imm-kpi-work" class="pulse-value">—</span><span id="imm-kpi-work-yr" class="pulse-sub">IRCC</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Asylum Claimants", "Demandeurs d\u2019asile")}</span><span id="imm-kpi-asylum" class="pulse-value">—</span><span id="imm-kpi-asylum-yr" class="pulse-sub">IRCC</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Top LMIA Positions", "Postes EIMT (top)")}</span><span id="imm-kpi-lmia" class="pulse-value">—</span><span id="imm-kpi-lmia-sub" class="pulse-sub" data-en="ESDC TFWP" data-fr="EDSC PTET">ESDC TFWP</span></div>'
        '</div>'
        '<section class="card section-block" aria-labelledby="imm-trend-h">'
        f'<div class="section-header-row"><h2 id="imm-trend-h">{_bi("Multi-Year Trends (2015–Latest)", "Tendances pluriannuelles (2015 à aujourd\u2019hui)")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/immigration-summary.json" rel="noopener noreferrer">immigration-summary.json</a></div>'
        '<div id="imm-trend-wrap" class="chart-wrap insights-chart-wrap">'
        f'<h3 id="imm-trend-sub" class="chart-title" data-en="Annual totals across IRCC programs" data-fr="Totaux annuels des programmes d\u2019IRCC">Annual totals across IRCC programs</h3>'
        '<div id="imm-trend-chart"></div>'
        '</div>'
        '<p class="hint-line">'
        f'{_bi("Note: IRCC open CSV cubes apply random rounding to multiples of 5 for privacy; annual sums are indicative aggregates.", "Note : les cubes CSV ouverts d\u2019IRCC appliquent un arrondissement aléatoire aux multiples de 5.")}'
        '</p>'
        '</section>'
        '<section class="section-block two-col-grid">'
        '<div class="card">'
        f'<h2>{_bi("Top PR Countries of Citizenship", "Principaux pays de citoyenneté (RP)")}</h2>'
        '<div id="imm-countries-chart"></div>'
        '</div>'
        '<div class="card">'
        f'<h2>{_bi("Permanent Residents by Province", "Résidents permanents par province")}</h2>'
        '<div id="imm-prov-chart"></div>'
        '</div>'
        '</section>'
        '<section class="card section-block">'
        f'<h2>{_bi("Asylum Claimants by Claim Office Type", "Demandeurs d\u2019asile par type de bureau")}</h2>'
        '<div id="imm-asylum-chips" class="chip-grid"></div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="lmia-h">'
        f'<div class="section-header-row"><h2 id="lmia-h">{_bi("ESDC Positive LMIA Employers (Latest Quarter)", "Employeurs PTET avec EIMT positive (dernier trimestre)")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/explore/?dataset=ca-esdc-lmia-positive">{_bi("Inspect full extract", "Voir l\u2019extrait complet")}</a></div>'
        '<form id="lmia-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="lmia-q">{_bi("Search Employer or Occupation", "Rechercher employeur ou profession")}</label>'
        f'<input id="lmia-q" type="search" {_ph_bi("Employer, NOC occupation...", "Employeur, profession CNP...")}>'
        '</div>'
        '<div class="field-group">'
        f'<label for="lmia-prov">{_bi("Province / Territory", "Province / Territoire")}</label>'
        '<select id="lmia-prov"><option value="" data-en="All provinces" data-fr="Toutes les provinces">All provinces</option></select>'
        '</div>'
        '<div class="field-group">'
        f'<label for="lmia-stream">{_bi("Program Stream", "Volet du programme")}</label>'
        '<select id="lmia-stream"><option value="" data-en="All streams" data-fr="Tous les volets">All streams</option></select>'
        '</div>'
        f'<button type="button" id="lmia-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        '</form>'
        '<p id="lmia-status" class="hint-line" aria-live="polite" data-en="Loading LMIA employer disclosures..." data-fr="Chargement des divulgations d\u2019employeurs EIMT...">Loading LMIA employer disclosures...</p>'
        f'<div class="table-wrap"><table id="lmia-table" class="data-table">{_caption_bi("ESDC positive LMIA employer disclosures", "Divulgations d\u2019employeurs avec EIMT positive d\u2019EDSC")}<thead><tr>'
        f'<th scope="col">{_bi("Province", "Province")}</th>'
        f'<th scope="col">{_bi("Stream", "Volet")}</th>'
        f'<th scope="col">{_bi("Employer", "Employeur")}</th>'
        f'<th scope="col">{_bi("Occupation (NOC)", "Profession (CNP)")}</th>'
        f'<th scope="col">{_bi("LMIAs", "EIMT")}</th>'
        f'<th scope="col">{_bi("Positions", "Postes")}</th>'
        '</tr></thead><tbody id="lmia-tbody"></tbody></table></div>'
        '</section>'
    )
    out["immigration/index.html"] = render_page(
        title="Immigration, Permits & LMIA Explorer | EyeEh GovData",
        title_fr="Explorateur immigration, permis et EIMT | EyeEh GovData",
        description="Official IRCC permanent resident, study permit, work permit, and asylum trends paired with ESDC positive LMIA employer disclosures.",
        canonical_path="/immigration/",
        active_nav="immigration",
        body_html=immigration_body,
    )

    # New: Change & Deleted-Record Archive (/changes/)
    changes_body = (
        f'<h1>{_bi("Upstream Change Ledger & Deleted Records Archive", "Registre des changements et archive des suppressions")}</h1>'
        f'<p class="hero-lead">{_bi("Deterministic SHA-256 primary-key snapshotting across 12 high-scrutiny official datasets detects added, modified, and removed government records between sync runs — archiving vanished rows publicly without a backend database.", "L\u2019empreinte SHA-256 déterministe sur 12 jeux officiels clés détecte les ajouts, modifications et suppressions d\u2019enregistrements entre deux synchronisations.")}</p>'
        '<div class="pulse-strip">'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Monitored Datasets", "Jeux surveillés")}</span><span id="chg-kpi-datasets" class="pulse-value">—</span><span class="pulse-sub" data-en="Primary-key SHA-256" data-fr="Clé primaire SHA-256">Primary-key SHA-256</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Fingerprinted Rows", "Lignes suivies")}</span><span id="chg-kpi-rows" class="pulse-value">—</span><span class="pulse-sub" data-en="Active baseline" data-fr="Référence active">Active baseline</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Added (Latest Run)", "Ajouts (dernier cycle)")}</span><span id="chg-kpi-added" class="pulse-value">—</span><span class="pulse-sub" data-en="New keys seen" data-fr="Nouvelles clés">New keys seen</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Modified (Latest Run)", "Modifiés (dernier cycle)")}</span><span id="chg-kpi-modified" class="pulse-value">—</span><span class="pulse-sub" data-en="Row hash changed" data-fr="Empreinte modifiée">Row hash changed</span></div>'
        f'<div class="pulse-card"><span class="kpi-label">{_bi("Archived Removed Rows", "Lignes archivées retirées")}</span><span id="chg-kpi-deleted" class="pulse-value">—</span><span class="pulse-sub" data-en="Cumulative archive" data-fr="Archive cumulative">Cumulative archive</span></div>'
        '</div>'
        '<section class="card section-block" aria-labelledby="del-h">'
        f'<div class="section-header-row"><h2 id="del-h">{_bi("Archived Deleted / Removed Upstream Records", "Enregistrements officiels retirés / archivés")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/deleted-records.json" rel="noopener noreferrer">deleted-records.json</a></div>'
        '<form id="del-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="del-q">{_bi("Search archived records", "Rechercher dans les archives")}</label>'
        f'<input id="del-q" type="search" {_ph_bi("Vendor, bill, recall, MP...", "Fournisseur, projet de loi, rappel, député...")}>'
        '</div>'
        '<div class="field-group">'
        f'<label for="del-ds">{_bi("Dataset", "Jeu de données")}</label>'
        '<select id="del-ds"><option value="" data-en="All monitored datasets" data-fr="Tous les jeux surveillés">All monitored datasets</option></select>'
        '</div>'
        f'<button type="button" id="del-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        '</form>'
        '<p id="del-status" class="hint-line" aria-live="polite" data-en="Loading deleted-records archive..." data-fr="Chargement de l\u2019archive des suppressions...">Loading deleted-records archive...</p>'
        f'<div class="table-wrap"><table id="del-table" class="data-table">{_caption_bi("Archived deleted or removed upstream records", "Enregistrements officiels retirés ou archivés")}<thead><tr>'
        f'<th scope="col">{_bi("Dataset", "Jeu")}</th>'
        f'<th scope="col">{_bi("Record Label", "Libellé")}</th>'
        f'<th scope="col">{_bi("Details", "Détails")}</th>'
        f'<th scope="col">{_bi("Last Seen", "Dernière vue")}</th>'
        f'<th scope="col">{_bi("Detected", "Détecté")}</th>'
        '</tr></thead><tbody id="del-tbody"></tbody></table></div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="mon-h">'
        f'<div class="section-header-row"><h2 id="mon-h">{_bi("Monitored High-Scrutiny Datasets", "Jeux de données surveillés")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="{API_ORIGIN}/v1/catalog/change-history.json" rel="noopener noreferrer">change-history.json</a></div>'
        f'<div class="table-wrap"><table id="mon-table" class="data-table">{_caption_bi("Monitored datasets change summary", "Résumé des changements par jeu surveillé")}<thead><tr>'
        f'<th scope="col">{_bi("Dataset", "Jeu")}</th>'
        f'<th scope="col">{_bi("Primary Key Fields", "Clés primaires")}</th>'
        f'<th scope="col">{_bi("Rows", "Lignes")}</th>'
        f'<th scope="col">{_bi("Added", "Ajouts")}</th>'
        f'<th scope="col">{_bi("Modified", "Modifiés")}</th>'
        f'<th scope="col">{_bi("Removed", "Retirés")}</th>'
        f'<th scope="col">{_bi("Checked (UTC)", "Vérifié (UTC)")}</th>'
        '</tr></thead><tbody id="mon-tbody"></tbody></table></div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="runs-h">'
        f'<h2 id="runs-h">{_bi("Recent Change-Tracking Runs", "Historique des vérifications")}</h2>'
        f'<div class="table-wrap"><table id="runs-table" class="data-table">{_caption_bi("Recent change-tracking runs", "Historique récent des vérifications")}<thead><tr>'
        f'<th scope="col">{_bi("Run Time (UTC)", "Date (UTC)")}</th>'
        f'<th scope="col">{_bi("Datasets", "Jeux")}</th>'
        f'<th scope="col">{_bi("Rows", "Lignes")}</th>'
        f'<th scope="col">{_bi("Added", "Ajouts")}</th>'
        f'<th scope="col">{_bi("Modified", "Modifiés")}</th>'
        f'<th scope="col">{_bi("Removed", "Retirés")}</th>'
        '</tr></thead><tbody id="runs-tbody"></tbody></table></div>'
        '</section>'
    )
    out["changes/index.html"] = render_page(
        title="Upstream Change Ledger & Deleted Records | EyeEh GovData",
        title_fr="Registre des changements et archive des suppressions | EyeEh GovData",
        description="Track added, modified, and removed official Canadian government records detected across monitored EyeEh GovData snapshots.",
        canonical_path="/changes/",
        active_nav="changes",
        body_html=changes_body,
    )

    # Explore page (/explore/)
    all_ds_cards = "".join(_render_dataset_card(ds, domains_by_slug, licenses_by_id) for ds in datasets)
    explore_body = (
        f'<h1>{_bi("Dataset Explorer", "Explorateur de jeux de données")}</h1>'
        f'<p class="hero-lead">{_bi(f"Browse and inspect all {len(datasets)} mirrored Canadian datasets across 6 domains, 14 jurisdictions, and 8 major cities. Click Inspect Data on any card to sort, filter, chart, verify SHA-256, and export CSV.", f"Parcourez et inspectez les {len(datasets)} jeux canadiens copiés dans 6 domaines, 14 juridictions et 8 grandes villes. Cliquez sur Inspecter les données pour trier, filtrer, visualiser, vérifier SHA-256 et exporter en CSV.")}</p>'
        f'<section class="card search-panel" {_aria_bi("Dataset filters", "Filtres de jeux de données")}>'
        '<form id="explore-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="explore-q">{_bi("Search", "Rechercher")}</label>'
        f'<input id="explore-q" type="search" {_ph_bi("Search titles, licences...", "Chercher titres, licences...")}>'
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-domain">{_bi("Domain", "Domaine")}</label>'
        f'<select id="explore-domain">{"".join(dom_options)}</select>'
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-tier">{_bi("Tier", "Palier")}</label>'
        '<select id="explore-tier">'
        '<option value="" data-en="All tiers" data-fr="Tous les paliers">All tiers</option>'
        '<option value="federal" data-en="Federal" data-fr="Fédéral">Federal</option>'
        '<option value="provincial" data-en="Provincial" data-fr="Provincial">Provincial</option>'
        '<option value="territorial" data-en="Territorial" data-fr="Territorial">Territorial</option>'
        '<option value="municipal" data-en="Municipal" data-fr="Municipal">Municipal</option>'
        "</select>"
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-jur">{_bi("Jurisdiction", "Juridiction")}</label>'
        f'<select id="explore-jur">{"".join(jur_options)}</select>'
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-kind">{_bi("Type", "Type")}</label>'
        '<select id="explore-kind">'
        '<option value="" data-en="All types" data-fr="Tous les types">All types</option>'
        '<option value="row_level" data-en="Row-level data" data-fr="Ligne par ligne">Row-level data</option>'
        '<option value="catalog_index" data-en="Catalog index" data-fr="Index catalogue">Catalog index</option>'
        "</select>"
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-cadence">{_bi("Cadence", "Cadence")}</label>'
        '<select id="explore-cadence">'
        '<option value="" data-en="Any cadence" data-fr="Toute cadence">Any cadence</option>'
        '<option value="daily" data-en="Daily" data-fr="Quotidien">Daily</option>'
        '<option value="weekly" data-en="Weekly" data-fr="Hebdomadaire">Weekly</option>'
        '<option value="monthly" data-en="Monthly" data-fr="Mensuel">Monthly</option>'
        "</select>"
        "</div>"
        f'<button type="button" id="explore-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        "</form>"
        '<p id="explore-status" class="hint-line" aria-live="polite"></p>'
        "</section>"
        f"{_render_viewer_section()}"
        '<section class="section-block" aria-labelledby="explore-grid-heading">'
        f'<h2 id="explore-grid-heading">{_bi(f"All {len(datasets)} Mirrored Datasets", f"Les {len(datasets)} jeux de données copiés")}</h2>'
        f'<div id="explore-grid" class="card-grid">{all_ds_cards}</div>'
        "</section>"
        '<section id="federated-explorer" class="card section-block" hidden aria-labelledby="fed-exp-heading">'
        f'<h2 id="fed-exp-heading">{_bi("Federated Portal Live Samples", "Échantillons en direct des portails fédérés")}</h2>'
        '<p id="fed-exp-summary" class="hint-line"></p>'
        f'<div class="table-wrap"><table id="fed-exp-table" class="data-table">{_caption_bi("Federated portal live dataset samples", "Échantillons en direct des portails fédérés")}<thead><tr>'
        f'<th scope="col">{_bi("Portal", "Portail")}</th>'
        f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
        f'<th scope="col">{_bi("Sampled Title", "Titre échantillonné")}</th>'
        f'<th scope="col">{_bi("Updated", "Mise à jour")}</th>'
        '</tr></thead><tbody id="fed-exp-tbody"></tbody></table></div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="provenance-heading">'
        f'<h2 id="provenance-heading">{_bi("API Endpoint & SHA-256 Provenance Contract", "Point d\u2019accès API et provenance SHA-256")}</h2>'
        f'<p>{_bi("Every mirrored dataset publishes normalized JSON, CSV, and a machine-readable SHA-256 provenance manifest at", "Chaque jeu de données copié publie des fichiers JSON, CSV et un manifeste SHA-256 lisible par machine à")} <code>{API_ORIGIN}/v1/datasets/&lt;dataset_id&gt;/manifest.json</code>. '
        f'<a href="/api/">{_bi("Read API guide", "Lire le guide API")}</a> &middot; '
        f'<a href="{API_ORIGIN}/feeds/updates.xml" rel="noopener noreferrer">{_bi("Atom updates feed", "Flux Atom des mises à jour")}</a>.</p>'
        '<p id="api-probe-status" class="hint-line" aria-live="polite"></p>'
        "</section>"
    )
    out["explore/index.html"] = render_page(
        title="Dataset Explorer | EyeEh GovData",
        title_fr="Explorateur de jeux de données | EyeEh GovData",
        description="Search, inspect, chart, verify SHA-256, and export Canadian government open datasets across federal, provincial, territorial, and municipal tiers.",
        canonical_path="/explore/",
        active_nav="explore",
        body_html=explore_body,
    )

    # Portals directory (/portals/)
    all_p_rows = "".join(_render_portal_row(p, licenses_by_id) for p in portals)
    portals_body = (
        f'<h1>{_bi("Official Canadian Open-Data Portals", "Portails officiels de données ouvertes du Canada")}</h1>'
        f'<p class="hero-lead">{_bi(f"Directory of {len(portals)} official federal, provincial, territorial, and major municipal portals with API protocol and open-licence metadata.", f"Répertoire de {len(portals)} portails officiels fédéraux, provinciaux, territoriaux et municipaux avec protocoles d\u2019API et licences ouvertes.")}</p>'
        f'<section class="card search-panel" {_aria_bi("Portal filters", "Filtres des portails")}>'
        '<form id="portal-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="portal-q">{_bi("Search portals", "Rechercher un portail")}</label>'
        f'<input id="portal-q" type="search" {_ph_bi("CKAN, Socrata, Québec, Toronto...", "CKAN, Socrata, Québec, Toronto...")}>'
        "</div>"
        '<div class="field-group">'
        f'<label for="portal-tier">{_bi("Tier", "Palier")}</label>'
        '<select id="portal-tier">'
        '<option value="" data-en="All tiers" data-fr="Tous les paliers">All tiers</option>'
        '<option value="federal" data-en="Federal" data-fr="Fédéral">Federal</option>'
        '<option value="provincial" data-en="Provincial" data-fr="Provincial">Provincial</option>'
        '<option value="territorial" data-en="Territorial" data-fr="Territorial">Territorial</option>'
        '<option value="municipal" data-en="Municipal" data-fr="Municipal">Municipal</option>'
        "</select>"
        "</div>"
        '<div class="field-group">'
        f'<label for="portal-jur">{_bi("Jurisdiction", "Juridiction")}</label>'
        f'<select id="portal-jur">{"".join(jur_options)}</select>'
        "</div>"
        f'<button type="button" id="portal-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        "</form>"
        '<p id="portal-status" class="hint-line" aria-live="polite"></p>'
        "</section>"
        '<section class="section-block">'
        f'<div class="table-wrap"><table id="portals-table" class="data-table">{_caption_bi("Official Canadian open-data portals directory", "Répertoire des portails officiels de données ouvertes du Canada")}<thead><tr>'
        f'<th scope="col">{_bi("Portal", "Portail")}</th>'
        f'<th scope="col">{_bi("Tier", "Palier")}</th>'
        f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
        f'<th scope="col">{_bi("Protocol", "Protocole")}</th>'
        f'<th scope="col">{_bi("Licence", "Licence")}</th>'
        f'<th scope="col">{_bi("Lang.", "Lang.")}</th>'
        f'</tr></thead><tbody>{all_p_rows}</tbody></table></div>'
        "</section>"
    )
    out["portals/index.html"] = render_page(
        title="Official Portals Directory | EyeEh GovData",
        title_fr="Répertoire des portails officiels | EyeEh GovData",
        description="Directory of official Canadian federal, provincial, territorial, and municipal open-data portals.",
        canonical_path="/portals/",
        active_nav="portals",
        body_html=portals_body,
    )

    # About / Methodology / Licences (/about/)
    lic_rows = []
    for lic in licenses:
        lic_rows.append(
            "<tr>"
            f'<td><code>{_e(lic["license_id"])}</code></td>'
            f'<td><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_bi(lic["name_en"], lic["name_fr"])}</a></td>'
            f'<td>{_e(lic["jurisdiction"])}</td>'
            f'<td>{_bi(lic["attribution_en"], lic["attribution_fr"])}</td>'
            "</tr>"
        )
    about_body = (
        f'<h1>{_bi("About, Methodology & Open Licences", "À propos, méthodologie et licences ouvertes")}</h1>'
        f'<p class="hero-lead">{_bi("EyeEh GovData operates as a zero-Worker, zero-cost static explorer and SHA-256-verified mirror of official Canadian public datasets.", "EyeEh GovData fonctionne comme un explorateur statique sans Worker ni coût mensuel et un miroir vérifié par SHA-256 de jeux de données publiques canadiens officiels.")}</p>'
        '<section class="card section-block">'
        f'<h2>{_bi("Architecture & Free-Tier Guardrails", "Architecture et garde-fous gratuits")}</h2>'
        '<ul class="clean-list">'
        f'<li>{_bi("Pure-static Cloudflare Pages frontend at govdata.eyeeh.ca (zero Workers, zero tracking cookies).", "Interface Cloudflare Pages purement statique sur govdata.eyeeh.ca (aucun Worker, aucun témoin de suivi).")}</li>'
        f'<li>{_bi("R2 Custom Domain static data plane at govdata-api.eyeeh.ca capped at 8.0 GB soft / 8.5 GB hard inside the 10 GB Free tier.", "Plan de données R2 statique sur govdata-api.eyeeh.ca plafonné à 8,0 Go (alerte) / 8,5 Go (arrêt) sous la limite gratuite de 10 Go.")}</li>'
        f'<li>{_bi("Quarantined HTTPS/443 fetching with strict host allowlists, DTD/ENTITY XML rejection, streaming byte caps, HTML stripping, and SHA-256 delta gating.", "Récupération HTTPS/443 en quarantaine avec listes blanches strictes, rejet DTD/ENTITY XML, limites de taille, suppression HTML et détection SHA-256.")}</li>'
        f'<li>{_bi("Zero R2.list() operations — every object key, size, and SHA-256 digest is tracked in state/r2-manifest.json.", "Zéro appel R2.list() — chaque objet, taille et empreinte SHA-256 est suivi dans state/r2-manifest.json.")}</li>'
        "</ul>"
        "</section>"
        '<section class="section-block">'
        f'<h2>{_bi("What We Mirror vs. Link-Only Exclusions", "Ce que nous copions vs exclusions en lien externe")}</h2>'
        f'<div class="table-wrap"><table class="data-table">{_caption_bi("Mirrored datasets vs. link-only exclusions", "Jeux copiés contre exclusions en lien externe")}<thead><tr>'
        f'<th scope="col">{_bi("Mirrored Directly (Tier 1)", "Copié directement (Niveau 1)")}</th>'
        f'<th scope="col">{_bi("Link-Only or Excluded", "Lien externe uniquement ou exclu")}</th>'
        '</tr></thead><tbody>'
        f'<tr><td>{_bi("Open-licensed CKAN, Socrata, OpenDataSoft, DCAT-US, and REST JSON indexes", "Index ouverts CKAN, Socrata, OpenDataSoft, DCAT-US et REST JSON")}</td><td>{_bi("CanLII full-text court decisions (CanLII ToS respected)", "Texte intégral des décisions CanLII (conditions respectées)")}</td></tr>'
        f'<tr><td>{_bi("Bank of Canada Valet rates, FX & yields, LEGISinfo bills, Health Canada recalls", "Taux, change et rendements BdC, projets de loi LEGISinfo, rappels Santé Canada")}</td><td>{_bi("Paid / fee-based corporate registry profile reports", "Rapports corporatifs payants des registres provinciaux")}</td></tr>'
        f'<tr><td>{_bi("Open federal/provincial rosters (OSFI FRFI, BoC RPAA, BC OrgBook, QC RENA)", "Listes ouvertes (BSIF, LPAP, OrgBook CB, RENA du Québec)")}</td><td>{_bi("Personal addresses, health records, or publication-banned files", "Adresses personnelles, dossiers médicaux ou ordonnances de non-publication")}</td></tr>'
        f'<tr><td>{_bi("Normalized CSV/JSON slices with verbatim attribution & SHA-256 manifests", "Fragments CSV/JSON normalisés avec attribution intégrale et manifestes SHA-256")}</td><td>{_bi("Multi-GB LiDAR/orthophoto rasters (linked directly to official portals)", "Fichiers LiDAR/orthophotos multi-Go (liés vers les portails officiels)")}</td></tr>'
        '</tbody></table></div>'
        '</section>'
        '<section class="section-block">'
        f'<h2>{_bi("Approved Open-Licence Allowlist", "Liste des licences ouvertes approuvées")} ({len(licenses)})</h2>'
        f'<div class="table-wrap"><table class="data-table">{_caption_bi("Approved open-licence allowlist", "Liste des licences ouvertes approuvées")}<thead><tr>'
        f'<th scope="col">{_bi("ID", "ID")}</th>'
        f'<th scope="col">{_bi("Licence", "Licence")}</th>'
        f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
        f'<th scope="col">{_bi("Required Attribution", "Attribution requise")}</th>'
        f'</tr></thead><tbody>{"".join(lic_rows)}</tbody></table></div>'
        "</section>"
        '<section class="card section-block">'
        f'<h2>{_bi("Non-Affiliation & Contact", "Non-affiliation et contact")}</h2>'
        f'<p>{_bi("EyeEh GovData is an independent public-interest initiative operated by Enhanced Heuristics (Andrew Paolucci, Canada). It is not affiliated with, endorsed by, or sponsored by any Canadian government body.", "EyeEh GovData est une initiative indépendante d\u2019intérêt public exploitée par Enhanced Heuristics (Andrew Paolucci, Canada). Elle n\u2019est affiliée à, approuvée par ni commanditée par aucun organisme gouvernemental canadien.")}</p>'
        '<p><a href="mailto:security@enhancedheuristics.ca">security@enhancedheuristics.ca</a> &middot; +1 (437) 332-1211 (<a href="https://t.me/TitanHoldCA" rel="noopener noreferrer">Telegram TitanHoldCA</a> / Signal)</p>'
        "</section>"
    )
    out["about/index.html"] = render_page(
        title="About & Licences | EyeEh GovData",
        title_fr="À propos et licences | EyeEh GovData",
        description="Methodology, architecture, exclusions, open-licence allowlist, non-affiliation statement, and security contact for EyeEh GovData.",
        canonical_path="/about/",
        active_nav="about",
        body_html=about_body,
    )

    # Region unavailable (zero <script>, noindex, nofollow, inline bilingual)
    region_body = (
        '<section class="card error-card" aria-labelledby="region-heading">'
        '<div class="banner banner-advisory">'
        '<p class="banner-title">Canadian Access Only / Accès réservé au Canada</p>'
        '<p class="banner-detail">Availability is restricted by geographic region (CA). / L\u2019accès est restreint par région géographique (CA).</p>'
        "</div>"
        '<h1 id="region-heading">This website isn\'t meant for your region</h1>'
        "<p>EyeEh GovData serves official Canadian government open-data mirrors and metadata catalogs exclusively to visitors connecting from Canada.</p>"
        "<p>If you are physically in Canada and see this notice, please disconnect from any non-Canadian VPN, corporate tunnel, or proxy and reload this page.</p>"
        "<hr>"
        '<h2 lang="fr">Ce site Web n\u2019est pas destiné à votre région</h2>'
        '<p lang="fr">EyeEh GovData diffuse des miroirs et catalogues de données ouvertes gouvernementales canadiennes exclusivement aux visiteurs situés au Canada. Si vous êtes au Canada, désactivez tout VPN ou mandataire hors Canada et rechargez la page.</p>'
        '<div class="banner-actions">'
        '<a class="btn btn-primary" href="/">Retry Connection / Réessayer</a>'
        '<a class="btn btn-secondary" href="https://github.com/EnhancedHeuristics/EyeEh-GovData" rel="noopener noreferrer">GitHub Repository / Dépôt GitHub</a>'
        "</div>"
        "</section>"
    )
    out["region-unavailable/index.html"] = render_page(
        title="EyeEh GovData — Not Available in Your Region",
        title_fr="EyeEh GovData — Non disponible dans votre région",
        description="EyeEh GovData is intended for Canadian users and organizations.",
        canonical_path="",
        active_nav="",
        body_html=region_body,
        include_script=False,
        robots="noindex, nofollow",
        include_controls=False,
    )

    # 404 page (zero <script>, inline bilingual)
    not_found_body = (
        '<section class="card error-card" aria-labelledby="error-title">'
        '<p class="error-code">404</p>'
        '<h1 id="error-title">Page Not Found / Page introuvable</h1>'
        "<p>The requested page does not exist on EyeEh GovData.</p>"
        f"<p>Mirrored datasets and manifests publish under <code>{API_ORIGIN}/v1/</code>.</p>"
        "<hr>"
        '<h2 lang="fr">Page introuvable</h2>'
        '<p lang="fr">La page demandée n\u2019existe pas sur EyeEh GovData. Les jeux de données copiés et leurs manifestes sont publiés sous <code>' + API_ORIGIN + '/v1/</code>.</p>'
        '<div class="banner-actions">'
        '<a class="btn btn-primary" href="/">Return Home / Accueil</a>'
        '<a class="btn btn-secondary" href="/explore/">Dataset Explorer / Explorateur</a>'
        '<a class="btn btn-secondary" href="/compare/">Compare / Comparer</a>'
        '<a class="btn btn-secondary" href="/api/">API Docs / Documentation API</a>'
        "</div>"
        "</section>"
    )
    out["404.html"] = render_page(
        title="404 — Page Not Found | EyeEh GovData",
        title_fr="404 — Page introuvable | EyeEh GovData",
        description="The requested page could not be found on EyeEh GovData.",
        canonical_path="",
        active_nav="",
        body_html=not_found_body,
        include_script=False,
        robots="noindex",
        include_controls=False,
    )

    # sitemap.xml (excludes 404.html and region-unavailable/index.html)
    public_routes = sorted(
        path
        for path in out
        if path.endswith(".html") and path not in ("404.html", "region-unavailable/index.html")
    )
    sitemap_urls = []
    for rel in public_routes:
        loc = f"{SITE_ORIGIN}/" if rel == "index.html" else f"{SITE_ORIGIN}/{rel.removesuffix('index.html')}"
        sitemap_urls.append(f"  <url><loc>{_e(loc)}</loc></url>")
    out["sitemap.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(sitemap_urls)
        + "\n</urlset>\n"
    )

    # robots.txt, llms.txt, security.txt, _headers
    out["robots.txt"] = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /region-unavailable/\n"
        f"Sitemap: {SITE_ORIGIN}/sitemap.xml\n"
    )
    domain_llms = "".join(
        f"- Domain — {d['name_en']}: {SITE_ORIGIN}/domains/{d['slug']}/\n"
        for d in domains
    )
    out["llms.txt"] = (
        "# EyeEh GovData\n\n"
        "> Open, free, Canada-only explorer for official Canadian federal, provincial, territorial, and municipal government open data.\n\n"
        f"- Site: {SITE_ORIGIN}/\n"
        f"- Static API: {API_ORIGIN}/v1/catalog/index.json\n"
        f"- Federated Portals: {API_ORIGIN}/v1/catalog/federated-portals.json\n"
        f"- Atom Feed: {API_ORIGIN}/feeds/updates.xml\n"
        f"- Dataset Explorer: {SITE_ORIGIN}/explore/\n"
        f"- Jurisdictions Directory (CA + 13 P/Ts): {SITE_ORIGIN}/jurisdictions/\n"
        f"{domain_llms}"
        f"- Live Briefings: {SITE_ORIGIN}/insights/\n"
        f"- Parliament (Sitting MPs, Expenses & Votes): {SITE_ORIGIN}/parliament/\n"
        f"- Immigration, Permits & LMIA: {SITE_ORIGIN}/immigration/\n"
        f"- Parliament Dossiers JSON: {API_ORIGIN}/v1/catalog/parliament-dossiers.json\n"
        f"- Immigration Summary JSON: {API_ORIGIN}/v1/catalog/immigration-summary.json\n"
        f"- Global Search Index JSON: {API_ORIGIN}/v1/catalog/search-index.json\n"
        f"- Automated Audit Flags JSON: {API_ORIGIN}/v1/catalog/audit-flags.json\n"
        f"- Change Ledger & Deleted Records: {SITE_ORIGIN}/changes/\n"
        f"- Provincial Scorecard JSON: {API_ORIGIN}/v1/catalog/provincial-scorecard.json\n"
        f"- Deleted Records Archive JSON: {API_ORIGIN}/v1/catalog/deleted-records.json\n"
        f"- Change History JSON: {API_ORIGIN}/v1/catalog/change-history.json\n"
        f"- Shards Index JSON: {API_ORIGIN}/v1/catalog/shards-index.json\n"
        f"- OpenAPI 3.1 Spec: {SITE_ORIGIN}/api/openapi.json\n"
        f"- OpenAPI 3.1 Spec (R2): {API_ORIGIN}/v1/catalog/openapi.json\n"
        f"- Cross-Canada Comparison: {SITE_ORIGIN}/compare/\n"
        f"- API & SHA-256 Guide: {SITE_ORIGIN}/api/\n"
        f"- Official Portals Directory: {SITE_ORIGIN}/portals/\n"
        f"- Methodology & Open Licences: {SITE_ORIGIN}/about/\n"
        "- Repository: https://github.com/EnhancedHeuristics/EyeEh-GovData\n"
    )
    out[".well-known/security.txt"] = (
        "Contact: mailto:security@enhancedheuristics.ca\n"
        "Contact: https://github.com/EnhancedHeuristics/EyeEh-GovData/security/advisories/new\n"
        "Expires: 2027-12-27T00:00:00.000Z\n"
        "Preferred-Languages: en, fr\n"
        "Policy: https://github.com/EnhancedHeuristics/EyeEh-GovData/blob/main/SECURITY.md\n"
        f"Canonical: {SITE_ORIGIN}/.well-known/security.txt\n"
    )
    cache_mut = edge_cfg["cache_control_mutable"]
    noscript_csp = (
        "default-src 'self'; script-src 'none'; script-src-attr 'none'; style-src 'self'; "
        "img-src 'self'; connect-src 'none'; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'none'"
    )
    out["_headers"] = (
        "# EyeEh GovData Pure-Static Pages Security & RFC 9111 Caching Headers\n"
        "/*\n"
        f"  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; script-src-attr 'none'; style-src 'self'; img-src 'self'; connect-src 'self' {API_ORIGIN} https://cloudflareinsights.com; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\n"
        "  Content-Security-Policy-Report-Only: require-trusted-types-for 'script'; trusted-types 'none'\n"
        "  X-Content-Type-Options: nosniff\n"
        "  Referrer-Policy: no-referrer\n"
        "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n"
        "  X-Frame-Options: DENY\n"
        "  Strict-Transport-Security: max-age=63072000; includeSubDomains; preload\n"
        "  Cross-Origin-Opener-Policy: same-origin\n"
        "  Cross-Origin-Resource-Policy: same-site\n\n"
        "/\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/index.html\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/domains/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/jurisdictions/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/compare/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/api/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/api/openapi.json\n  Content-Type: application/json; charset=utf-8\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/api/schemas/*\n  Content-Type: application/json; charset=utf-8\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/explore/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/insights/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/parliament/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/immigration/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/changes/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/portals/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/about/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/region-unavailable/\n"
        "  ! Content-Security-Policy\n"
        f"  Content-Security-Policy: {noscript_csp}\n"
        "  ! Cache-Control\n"
        "  Cache-Control: private, no-store\n\n"
        "/region-unavailable/index.html\n"
        "  ! Content-Security-Policy\n"
        f"  Content-Security-Policy: {noscript_csp}\n"
        "  ! Cache-Control\n"
        "  Cache-Control: private, no-store\n\n"
        "/404\n"
        "  ! Content-Security-Policy\n"
        f"  Content-Security-Policy: {noscript_csp}\n"
        "  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/404.html\n"
        "  ! Content-Security-Policy\n"
        f"  Content-Security-Policy: {noscript_csp}\n"
        "  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/assets/css/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/assets/js/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/assets/data/*\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/favicon.svg\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=86400, stale-while-revalidate=604800, stale-if-error=86400\n\n"
        "/robots.txt\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/sitemap.xml\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/llms.txt\n  Content-Type: text/plain; charset=utf-8\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/.well-known/security.txt\n  Content-Type: text/plain; charset=utf-8\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n"
    )

    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build EyeEh GovData static site.")
    parser.add_argument("--check", action="store_true", help="Verify generated files match disk without writing.")
    args = parser.parse_args(argv)

    site_dir = REPO_ROOT / "site"
    expected = build_all_files(REPO_ROOT)

    if args.check:
        mismatches: list[str] = []
        for rel, content in sorted(expected.items()):
            target = site_dir / rel
            if not target.is_file():
                mismatches.append(f"MISSING: site/{rel}")
                continue
            current = target.read_bytes().decode("utf-8")
            if current != content:
                mismatches.append(f"DRIFT: site/{rel}")
        if mismatches:
            for line in mismatches:
                print(line, file=sys.stderr)
            return 1
        print(f"build_site --check OK ({len(expected)} generated files verified)")
        return 0

    for rel, content in sorted(expected.items()):
        target = site_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    print(f"build_site OK ({len(expected)} files written to site/)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
