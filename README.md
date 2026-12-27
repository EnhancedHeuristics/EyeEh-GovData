# EyeEh GovData

> [!WARNING]
> **Status: Wave 1 Alpha — Live Open-Data Mirror & Explorer.** `EyeEh GovData` is deployed at [govdata.eyeeh.ca](https://govdata.eyeeh.ca) with static mirrored datasets served from [govdata-api.eyeeh.ca](https://govdata-api.eyeeh.ca). APIs and schemas may evolve before public launch.

**EyeEh GovData** (`https://govdata.eyeeh.ca`) is an open, free, zero-cost (`\$0/month` on Cloudflare Free tier) explorer for information mirrored directly from official Canadian governmental sources across **federal**, **all 13 provincial and territorial**, and **regional/municipal** open-data portals.

Its static API and mirrored dataset plane lives at `https://govdata-api.eyeeh.ca` (R2 Custom Domain backed by `eyeeh-govdata-snapshots`, zero Cloudflare Workers, zero D1 databases, and zero Cloudflare Crons).

## Architecture Overview

- **Frontend (`govdata.eyeeh.ca`):** Pure-static Cloudflare Pages (`eyeeh-govdata`, `site/`), zero `_worker.js` or `functions/`, WCAG 2.2 AA, bilingual EN/FR, light/dark/system themes, and strict Zero-XSS CSP.
- **Data Plane (`govdata-api.eyeeh.ca`):** R2 bucket `eyeeh-govdata-snapshots` serving SHA-256-verified JSON/CSV dataset shards, provenance manifests, and federated catalog indexes (`<= 8.0 GB` soft / `<= 8.5 GB` hard ceiling inside Cloudflare's `10 GB` Free tier; zero `R2.list()`).
- **Sync Plane (GitHub Actions):** Quarantined Python harvesters (`G3`/`G4` open-licence allowlist, HTTPS/443 FQDN allowlist, streaming byte caps, `Retry-After` backoff, HTML stripping) pushing only SHA-256-changed objects.
- **Regional Policy:** Canada-only access via the existing `eyeeh.ca` zone `ceh_waf_5` rule (with `/region-unavailable/`, CSS, `robots.txt`, `sitemap.xml`, and `/.well-known/*` exemptions).

## 6 Canonical Domains × 3 Government Tiers

| Domain Slug | Focus | Tiers Covered | Wave 1 Planned Mirrors |
| :--- | :--- | :--- | :---: |
| `spending` | Public Spending, Contracts & Grants | Federal, P/T, Regional/Municipal | 3 |
| `registries` | Business, Charity & Regulator Registries | Federal, P/T, Regional/Municipal | 3 |
| `legislation` | Legislation, Parliament & Gazettes | Federal, P/T, Regional/Municipal | 3 |
| `health-environment` | Health, Safety Recalls & Environment | Federal, P/T, Regional/Municipal | 3 |
| `economy-stats` | Statistics, Demographics & Economy | Federal, P/T, Regional/Municipal | 3 |
| `regional-municipal` | Regional & Municipal Open Data | Regional & Municipal (plus crosswalks) | 3 |

Wave 0 registers **6 domains**, **14 jurisdictions** (`CA` + `BC`–`NU`), **27 official portals** (6 federal, 13 provincial/territorial, 8 major municipal), **25 approved open licences**, and **18 Wave 1 planned Tier-1 mirror specifications**.

## Repository Layout

| Path | Description |
| :--- | :--- |
| [`AGENTS.md`](AGENTS.md) | Operating invariants `G1`–`G12`, Free-tier budgets, and legal/security contracts |
| [`config/`](config/) | Declarative JSON catalogs: `licenses.json`, `domains.json`, `jurisdictions.json`, `portals.json`, `datasets.json`, `edge-plan.json` |
| [`state/r2-manifest.json`](state/r2-manifest.json) | Delta-gating object ledger tracking SHA-256 digests and total bytes (zero `R2.list()`) |
| [`scripts/lib/`](scripts/lib/) | Quarantined HTTPS fetcher (`fetch_quarantine.py`) and HTML-stripping/provenance normalizer (`normalize.py`) |
| [`scripts/build_site.py`](scripts/build_site.py) | Deterministic pure-static site & JSON seed builder (`--check` supported) |
| [`scripts/verify_repo.py`](scripts/verify_repo.py) | Zero-dependency invariant verifier (Zero-XSS, CSP, URLs, licences, SHA-256 Git, `G12`) |
| [`site/`](site/) | Generated pure-static Cloudflare Pages output (zero `_worker.js` or `functions/`) |
| [`tests/`](tests/) | Python `unittest` suite covering fetch quarantine, normalization, build determinism, and verifier checks |
| [`.github/workflows/`](.github/workflows/) | SHA-pinned `ci.yml`, `codeql.yml`, and `deploy-pages.yml` workflows |

## Git Format & Offline Verification

This repository uses **64-character SHA-256 Git object format** (`Git 2.41+`).

```bash
python3 scripts/build_site.py --check
python3 scripts/verify_repo.py
python3 -m unittest discover -s tests -v
python3 -O -m unittest discover -s tests
```

## Non-Affiliation, Contact & Security

EyeEh GovData is an independent public-interest project and is **not affiliated with, endorsed by, or sponsored by** the Government of Canada or any provincial, territorial, regional, or municipal government.

- **Security Advisories:** [GitHub Private Vulnerability Reporting](https://github.com/TitanHold/EyeEh-GovData/security/advisories/new) or `security@titanhold.ca` (see [SECURITY.md](SECURITY.md))
- **Direct Messaging:** `+1 (437) 332-1211` via Telegram ([`TitanHoldCA`](https://t.me/TitanHoldCA)) or Signal
- **License:** Apache License 2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE))
