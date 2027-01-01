# Multi-Frontier Public-Readiness & Security Audit — `EyeEh-GovData`

| Field | Value |
| --- | --- |
| **Repository** | `EnhancedHeuristics/EyeEh-GovData` (`https://govdata.eyeeh.ca`) |
| **Visibility & License** | Public · Apache License 2.0 |
| **Audit Date** | `2027-01-01` |
| **Baseline SHA-256 OID** | `3e0710d02bc4c4330cce9de059c1c291e1f0775b869dd9c18df233bfc6b60597` |
| **Participating Models** | `stream-carbon` (Security/CI/Segregation), `stream-neon` (Architecture/Tests/Contracts), `stream-hydrogen` (Public Visibility/Docs/Wikis), `stream-helium` (Static-Web CSP/A11y/SEO/EN-FR/Hygiene/Legal) |
| **Scope** | Repository + companion wiki `wikis/EyeEh-GovData.wiki` |

---

## 1. Per-Model Findings & Remediation Status

### 1.1 `stream-carbon` — Security, Hardening, Org Segregation & CI/Workflows

| ID | Severity | Location | Finding | Status |
| --- | :---: | --- | --- | --- |
| `CARBON-GOV-01` | P1 | `scripts/build_site.py:181,1555`, `AGENTS.md:60`, `README.md:60`, `SECURITY.md:16`, 33 `site/**/*.html`, `wikis/EyeEh-GovData.wiki` | Public `<legacy-handle>` leak propagated across all 33 generated HTML pages, docs, and companion wiki (`Home.md:84,88`, `_Footer.md:1`). | **FIXED** — Replaced with `+1 (437) 332-1211 (Signal / Telegram)` / `Enhanced Heuristics`, regenerated `site/` (47 written files), and scrubbed `wikis/EyeEh-GovData.wiki`. |
| `CARBON-GOV-02` | P1 | `.github/workflows/deploy-pages.yml`, `scripts/lib/r2_publish.py:61-92` | Unlocked `npx --yes wrangler@4.173.1` executed with production `CLOUDFLARE_API_TOKEN`. | **FIXED (Pages deploy)** — Isolated secret-free `wrangler` install (`NPM_CONFIG_IGNORE_SCRIPTS: "true"`, `${RUNNER_TEMP}/wrangler-bin`, `--ignore-scripts`) from token-bearing `pages deploy`. **DEFERRED:** `r2_publish.py` per-object `npx` invocation refactor (pending committed `package-lock.json` for R2 sync workflows). |
| `CARBON-GOV-03` | P2 | `site/assets/js/govdata.js:375`, `scripts/lib/fetch_quarantine.py:217`, `scripts/verify_live.py:91`, `.github/workflows/sync-{daily,weekly,monthly}.yml` | Missing default `AbortSignal.timeout` in `fetchJsonStrict`, missing explicit `TLSVersion.TLSv1_2` floor in Python openers, and `git -c` token in `argv`. | **FIXED** — Added `AbortSignal.timeout(15000)` default in `govdata.js`, enforced `ssl.TLSVersion.TLSv1_2` in `fetch_quarantine.py` and `verify_live.py` (updating mock signature in `tests/test_sync_and_live.py:849`), and switched all 3 sync workflows to `GIT_CONFIG_COUNT=1` env config. |
| `CARBON-GOV-04` | P3 | `.github/workflows/auto-assign-issue.yml`, `scripts/verify_repo.py` | Missing `auto-assign-issue.yml` and cross-org guard in `verify_repo.py`. | **FIXED** — Added `auto-assign-issue.yml` pinned to `64`-char SHA-256 `0919cb1b70ffc3b64c9149d931772dbd218f1a68af4cc96ebca86e85c53b5c95` and added `FORBIDDEN_CROSS_ORG_RE` to `scripts/verify_repo.py`. |

### 1.2 `stream-neon` — Architecture, Tests, Validators & Cross-Repo Contracts

| ID | Severity | Location | Finding | Status |
| --- | :---: | --- | --- | --- |
| `NEON-P2-12` | P2 | `scripts/build_site.py:181,1555`, `AGENTS.md:60`, `README.md:60`, `SECURITY.md:16`, 33 HTML files | Legacy `Telegram <legacy-handle>` handle across 37 tracked files. | **FIXED** — Replaced and rebuilt all 33 HTML pages. |
| `NEON-P3-13` | P3 | `site/assets/js/govdata.js` (3,476 LOC), `scripts/lib/harvesters.py` (2,647 LOC), `scripts/build_site.py` (1,817 LOC) | Three monolithic modules. | **DEFERRED** — Non-blocking maintenance refactor; all offline test suites pass cleanly. |

### 1.3 `stream-hydrogen` — Public Visibility, Docs, Onboarding, Branding & Wiki

| ID | Severity | Location | Finding | Status |
| --- | :---: | --- | --- | --- |
| `HYD-P1-01` | P1 | Repo root | Missing `CONTRIBUTING.md`. | **FIXED** — Added `CONTRIBUTING.md` covering `G1`–`G12`, catalog additions, and offline verification. |
| `HYD-P2-01` | P2 | `README.md` | Missing Alpha status banner. | **FIXED** — Added `> [!WARNING]` Alpha development banner (Beta target: Q1 2027). |
| `HYD-P2-02` | P2 | `README.md:3`, `AGENTS.md:13` | Backtick-escaped `\$` rendered literal backslashes. | **FIXED** — Removed backslashes inside backticks. |
| `HYD-P2-03` | P2 | `README.md:60`, `SECURITY.md:16`, `scripts/build_site.py:181,1555` | `<legacy-handle>` Telegram branding. | **FIXED** — Replaced and rebuilt `site/`. |
| `HYD-WIKI-01` | P0/P1/P2 | `wikis/EyeEh-GovData.wiki/*.md` | `_Footer.md` linked `https://<legacy-domain>`; `Home.md:84` named `<legacy-org>`; missing Alpha banner; backtick `\$` in `Ingestion-Pipeline-...md`. | **FIXED** — Scrubbed all `<legacy-org>`/`<legacy-handle>` refs, added Alpha banner on `Home.md`, fixed backtick `\$`, and updated `_Footer.md` copyright to `2026-2027`. |

### 1.4 `stream-helium` — Static-Web Strict CSP, A11y, SEO, EN/FR, File Hygiene & Legal

| ID | Severity | Location | Finding | Status |
| --- | :---: | --- | --- | --- |
| `HEL-HYG` | — | Repo root (`git ls-files`) | `sha256` 64-char OID, `core.autocrlf=false`, `.gitattributes` present, 94 tracked files, 0 BOM/CRLF/lCR/noNL/badUTF8/stray. | **VERIFIED CLEAN** |
| `HEL-CSP-I18N` | — | `site/` (33 HTML, 1 JS, `site/_headers`) | Zero forbidden files, zero inline scripts/styles/`on*` handlers, zero JS DOM sinks; **33/33** HTML pages have **5,358/5,358** paired `data-en`/`data-fr` attributes; `config/licenses.json` byte-identical to `site/assets/data/licenses.json`. | **VERIFIED CLEAN** |
| `HEL-P2-01` | P2 | `LICENSE:189`, `NOTICE:2`, `scripts/build_site.py` | Stale `2026` copyright year. | **FIXED** — Updated to `2026-2027 Andrew D. Paolucci / EnhancedHeuristics.ca`. |
| `HEL-P2-02` | P2 | `scripts/build_site.py`, 33 HTML pages | `<legacy-handle>` Telegram handle. | **FIXED** — Replaced and rebuilt `site/`. |
| `HEL-P2-03` | P2 | `site/**/*.html`, `site/sitemap.xml` | Missing `og:image` and sitemap `<lastmod>`. | **DEFERRED** — Non-blocking SEO polish for follow-up release wave. |
| `HEL-P3-01` | P3 | `site/robots.txt`, `site/**/*.html` | Optional `Content-Signal` parity and `lang="en-CA"`. | **DEFERRED** — Minor consistency polish. |

---

## 2. Post-Edit Verification Outputs

| Command | Exit | Summary |
| --- | ---: | --- |
| `scripts/build_site.py` | `0` | `build_site OK (47 files written to site/)` |
| `scripts/verify_repo.py` | `0` | `verify_repo OK (6 domains, 14 jurisdictions, 30 portals, 71 datasets, 26 licences, 33 HTML pages, 50 site files, 3 schemas, sha256 git, Zero-XSS, CSP, G1-G12 clean)` |
| `python -O -m unittest discover -s tests` | `0` | `Ran 93 tests in 4.460s — OK` |
| `bun test tests/js/govdata.test.mjs` | `0` | `17 pass, 0 fail` |

---

## 3. Public-Visibility Readiness Rubric

| Criterion | Status | Evidence |
| --- | :---: | --- |
| Git SHA-256 (64-char) & BOM-free LF hygiene | PASS | `verify_repo.py` + `core.autocrlf=false` + `.gitattributes` |
| Complete segregation from `<legacy-org>` | PASS | `0` unauthorized hits; `FORBIDDEN_CROSS_ORG_RE` enforced |
| Protected title compliance (Andrew D. Paolucci) | PASS | `0` violations enforced by `FORBIDDEN_TITLE_RE` |
| Governance files (`README`, `LICENSE`, `NOTICE`, `SECURITY`, `CONTRIBUTING`) | PASS | All present at repo root (`2026-2027` Apache-2.0) |
| Strict CSP, Zero-XSS & EN/FR parity | PASS | 33/33 HTML pages, 5,358/5,358 paired EN/FR strings |
| Deploy pipeline supply-chain isolation | PASS | Secret-free isolated `wrangler` install; `GIT_CONFIG_COUNT=1` in sync workflows |
| Offline test & static verification suites green | PASS | `verify_repo=0`, `93/93` Python `-O`, `17/17` JS |
| Companion wiki parity (`wikis/EyeEh-GovData.wiki`) | PASS | `0` `<legacy-org>` hits; Alpha banner present |
