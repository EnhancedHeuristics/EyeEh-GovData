# EyeEh GovData

> [!WARNING]
> **Status: Alpha — Active Development.** `EyeEh-GovData` (`https://govdata.eyeeh.ca`) is in active Alpha development; schemas, mirrors, and interfaces may change without notice. Beta target: Q1 2027.

**EyeEh GovData** (`https://govdata.eyeeh.ca`) is an open, free, zero-cost (`$0/month` on Cloudflare Free tier) pure-static explorer and SHA-256-verified mirror for official Canadian government open data across **federal**, **all 13 provincial and territorial**, and **8 major municipal** portals.

Its static API and mirrored dataset plane lives at `https://govdata-api.eyeeh.ca` (R2 Custom Domain backed by `eyeeh-govdata-snapshots`, zero Cloudflare Workers, zero D1 databases, and zero Cloudflare Crons).

## Architecture Overview

- **Frontend (`govdata.eyeeh.ca`):** Pure-static Cloudflare Pages (`eyeeh-govdata`, `site/` — 33 HTML pages, zero `_worker.js` or `functions/`), WCAG 2.2 AA, bilingual EN/FR, light/dark/system themes, and strict Zero-XSS CSP (`G1`/`G5`/`G6`).
- **Interactive Hubs:** Live Economic & Civic Pulse + global search (`/`), Parliament 343-seat MP dossiers, expenses & votes (`/parliament/`), IRCC immigration trends & ESDC LMIA disclosures (`/immigration/`), live civic/economic briefings & automated audit flags (`/insights/`), SHA-256 change ledger & deleted-records archive (`/changes/`), dataset explorer with charts, historical shard switcher & CSV export (`/explore/`), Canada heat-map & 14-jurisdiction scorecard (`/compare/`), jurisdiction civic profiles (`/jurisdictions/`), portal directory (`/portals/`), and OpenAPI 3.1.0 / JSON Schema docs (`/api/`).
- **Data Plane (`govdata-api.eyeeh.ca`):** R2 bucket `eyeeh-govdata-snapshots` serving SHA-256-verified JSON/CSV extracts, immutable multi-year historical shards (`public, max-age=31536000, immutable` for closed years), provenance manifests, intelligence indexes, OpenAPI 3.1.0 spec, and Atom feed (`<= 8.0 GB` soft / `<= 8.5 GB` hard ceiling inside Cloudflare's `10 GB` Free tier; zero `R2.list()`, `<= 5,000` Class A PUTs/day).
- **Sync Plane (GitHub Actions):** Quarantined Python harvesters (`G3`/`G4` open-licence allowlist, HTTPS/443 FQDN + DNS IP safety, bounded ZIP/XLSX decompression, `Retry-After` backoff, HTML stripping) running on unified daily/weekly/monthly schedules with partial-cadence hydration, publish safety guards, and SHA-256 delta gating (`state/r2-manifest.json`).
- **Regional Policy:** Canada-only access via `eyeeh.ca` zone `ceh_waf_5` (exempting `/region-unavailable/`, CSS, `favicon.svg`, `robots.txt`, `sitemap.xml`, `llms.txt`, and `/.well-known/security.txt`) paired with `ceh_waf_1` host/method allowlisting (`G7`).

## 6 Canonical Domains × 3 Government Tiers

| Domain Slug | Focus | Tiers Covered | Mirrored Datasets |
| :--- | :--- | :--- | :---: |
| `spending` | Public Spending, Contracts & Grants | Federal, P/T, Regional/Municipal | 10 |
| `registries` | Business, Charity & Regulator Registries | Federal, P/T, Regional/Municipal | 8 |
| `legislation` | Legislation, Parliament & Gazettes | Federal, P/T, Regional/Municipal | 6 |
| `health-environment` | Health, Safety Recalls & Environment | Federal, P/T, Regional/Municipal | 15 |
| `economy-stats` | Statistics, Demographics & Economy | Federal, P/T, Regional/Municipal | 21 |
| `regional-municipal` | Regional & Municipal Open Data | Regional & Municipal (plus crosswalks) | 11 |

**Current Catalog Coverage (Wave 8):** **6 canonical domains**, **14 jurisdictions** (`CA` + `BC`–`NU`), **30 official portals** (9 federal, 13 provincial/territorial, 8 major municipal), **71 mirrored datasets** (44 row-level, 27 catalog indexes across 7 daily / 32 weekly / 32 monthly cadences), **26 approved open licences** (including `Parl-Canada-Open`), and **33 generated HTML pages**.

## Repository Layout

| Path | Description |
| :--- | :--- |
| [`AGENTS.md`](AGENTS.md) | Operating invariants `G1`–`G12`, Free-tier ceilings, and legal/security contracts |
| [`config/`](config/) | Declarative JSON catalogs: `licenses.json`, `domains.json`, `jurisdictions.json`, `portals.json`, `datasets.json`, `edge-plan.json` |
| [`state/r2-manifest.json`](state/r2-manifest.json) | Delta-gating object & UTC-day PUT ledger tracking SHA-256 digests and total bytes (zero `R2.list()`) |
| [`scripts/lib/`](scripts/lib/) | Stdlib pipeline modules: `fetch_quarantine.py`, `normalize.py`, `harvesters.py`, `intelligence.py`, `change_tracker.py`, `shards.py`, `openapi_spec.py`, `r2_publish.py` |
| [`scripts/`](scripts/) | Entrypoints: `build_site.py`, `sync_datasets.py`, `sync_catalog.py`, `verify_repo.py`, `verify_live.py` |
| [`site/`](site/) | Pure-static Cloudflare Pages output (33 HTML pages, OpenAPI 3.1.0 + JSON Schemas, `_headers`, zero `_worker.js` or `functions/`) |
| [`tests/`](tests/) | Python `unittest` suite (`tests/*.py`) and zero-dependency JS security/unit suite (`tests/js/govdata.test.mjs`) covering quarantine, normalization, harvesters, intelligence, change-tracking, shards, R2 publishing, frontend helpers, and repository invariants |
| [`.github/workflows/`](.github/workflows/) | SHA-pinned `ci.yml`, `codeql.yml`, `deploy-pages.yml`, `sync-daily.yml`, `sync-weekly.yml`, and `sync-monthly.yml` |

## Git Format & Offline Verification

This repository uses **64-character SHA-256 Git object format** (`Git 2.41+`).

```bash
python3 scripts/build_site.py --check
python3 scripts/verify_repo.py
python3 -m unittest discover -s tests -v
python3 -O -m unittest discover -s tests
node --test tests/js/govdata.test.mjs  # or: bun test tests/js/govdata.test.mjs
python3 scripts/verify_live.py --dry-run
```

## Non-Affiliation, Contact & Security

EyeEh GovData is an independent public-interest project and is **not affiliated with, endorsed by, or sponsored by** the Government of Canada or any provincial, territorial, regional, or municipal government.

- **Privacy Policy:** [https://eyeeh.ca/privacy/](https://eyeeh.ca/privacy/) (bilingual EN/FR covering `govdata.eyeeh.ca` and `govdata-api.eyeeh.ca`)
- **Security Advisories:** [GitHub Private Vulnerability Reporting](https://github.com/EnhancedHeuristics/EyeEh-GovData/security/advisories/new) or `security@enhancedheuristics.ca` (see [SECURITY.md](SECURITY.md) and [`/.well-known/security.txt`](site/.well-known/security.txt))
- **Direct Messaging:** `+1 (437) 332-1211` (Signal / Telegram)
- **License:** Apache License 2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE))
