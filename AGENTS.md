# EyeEh GovData Operating Invariants (`G1`–`G12`)

Every contributor, maintainer, and automated agent working on **EyeEh GovData** (`https://github.com/EnhancedHeuristics/EyeEh-GovData`) MUST uphold these 12 invariants without exception:

1. **`G1` — Zero-Worker Hot Read Plane:**
   - `govdata.eyeeh.ca` is served from pure-static Cloudflare Pages project `eyeeh-govdata` (`site/`), with **zero** `_worker.js` and **zero** `functions/` directories.
   - `govdata-api.eyeeh.ca` is an R2 Custom Domain on bucket `eyeeh-govdata-snapshots` with `r2.dev` disabled, `minTLS: "1.3"`, and Smart Tiered Cache ON.
   - **Zero** Cloudflare Workers, **zero** Cloudflare Crons, and **zero** D1 databases. All mirroring, normalization, and delta-gating run via scheduled GitHub Actions workflows.

2. **`G2` — Free-Tier Storage & Class A/B Circuit Breakers:**
   - Hard `8.5 GB` decimal (`8,500,000,000` bytes) R2 storage abort ceiling and `8.0 GB` decimal (`8,000,000,000` bytes) soft ceiling, preserving headroom inside Cloudflare's `10 GB` Free R2 tier.
   - SHA-256 delta-gated uploads and cumulative UTC-day PUT counters tracked exclusively in `state/r2-manifest.json`; **zero** `R2.list()` calls.
   - Daily Class A `PUT` budget capped at `<= 5,000/day` (`\$1` Cloudflare account budget alert serves as the overage backstop).
   - Keep Cloudflare Pages deployments strictly below `5,000` files and `5 MiB` (`5,242,880` bytes) per file.

3. **`G3` — Strict Open-Licence & Provenance Mandate:**
   - Only datasets licensed under an approved entry in `config/licenses.json` with `"mirror_allowed": true` may be directly mirrored.
   - Every mirrored dataset carries verbatim bilingual EN/FR attribution, canonical upstream portal/download URLs, `mirrored_at` UTC timestamp, and SHA-256 artifact checksums.
   - Explicitly **excluded** from mirroring (link-only or omitted): CanLII full-text decisions, fee-based/paywalled corporate registry reports, non-commercial-only feeds without permission, and personal/sensitive records.

4. **`G4` — Upstream Fetch Quarantine & Politeness (`E6` Parity):**
   - Static HTTPS port-443 public FQDN allowlist only (`allowed_hosts` per portal/dataset) with resolved-IP safety checks against private/loopback/link-local/ULA destinations.
   - Zero IP literals, RFC 1918, link-local, ULA, `localhost`, `.local`, or `.internal` addresses; zero URL credentials or fragments.
   - Manual redirect handling with at most `1` allowlisted HTTPS hop.
   - Streaming byte caps enforced during reads and bounded decompression for ZIP/XLSX archives, `Retry-After` backoff (`60s`–`86400s`), zero auth/cookie headers, and `User-Agent: EyeEh-GovDataMirror/1.0 (+https://govdata.eyeeh.ca)`.

5. **`G5` — Zero-XSS Output Pipeline (`E7` Parity):**
   - Strip all HTML at ingestion via stdlib `HTMLParser` into length-capped plain text.
   - Pure-static HTML with a single deferred `/assets/js/govdata.js` module on interactive pages (zero `<script>` tags on `404.html` and `region-unavailable/index.html`).
   - Zero inline `<script>`, `<style>`, `style=`, or `on*=` attributes.
   - JavaScript uses `textContent` / `createElement` / `createElementNS` exclusively — zero `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `document.writeln`, `createContextualFragment`, `DOMParser`, `eval`, or `new Function`, with strict URL validation on all dynamic `href`/`fetch` sinks.
   - Strict CSP with zero `'unsafe-inline'`, `'unsafe-eval'`, or `'wasm-unsafe-eval'`.

6. **`G6` — Bilingual EN/FR & WCAG 2.2 AA:**
   - Provide an EN/FR language switcher, preserve official English and French government metadata where published, support light/dark/system themes, and maintain WCAG 2.2 AA contrast, landmarks, skip links, and keyboard navigation.

7. **`G7` — `eyeeh.ca` Zone WAF, Cache & SSL Harmony (`E8` Parity):**
   - Respect the Cloudflare Free-plan 5-rule custom WAF cap on the `eyeeh.ca` zone: `ceh_waf_1` (`4028/4096` chars) covers `govdata.eyeeh.ca` and `govdata-api.eyeeh.ca` host + `GET`/`HEAD`/`OPTIONS` method allowlisting, while `ceh_waf_5` (`2051/4096` chars) enforces both Canada-only access on `govdata.eyeeh.ca` & `govdata-api.eyeeh.ca` (exempting `/region-unavailable/`, CSS, `favicon.svg`, `robots.txt`, `sitemap.xml`, `llms.txt`, `/.well-known/security.txt`, `/cdn-cgi/*`) AND the `govdata-api.eyeeh.ca` path prefix lock (`/v1/catalog/`, `/v1/datasets/`, `/feeds/`).
   - Use single-level subdomains (`govdata.eyeeh.ca` and `govdata-api.eyeeh.ca`) for Free Universal SSL coverage.
   - Extend `ceh_hdr_2`, `ceh_rw_eyeeh_strip_qs`, and `ceh_cache_eyeeh_data` for `govdata-api.eyeeh.ca` (`edge_ttl.mode: "respect_origin"`).
   - **Never** combine `s-maxage` with `stale-while-revalidate` (RFC 9111 §4.2.4): mutable artifacts use `public, max-age=300, stale-while-revalidate=3600, stale-if-error=86400`; closed historical shards use `public, max-age=31536000, immutable`.
   - Always back up live zone rulesets and validate with `cf rulesets entrypoint replace --validate-only` before any zone mutation.

8. **`G8` — Privacy & Non-PII Hygiene:**
   - Zero user accounts, zero tracking cookies, zero advertising SDKs, and zero PII mirroring.
   - Use cookieless Cloudflare Web Analytics only. `https://eyeeh.ca/privacy/` documents bilingual EN/FR privacy disclosures for `govdata.eyeeh.ca` and `govdata-api.eyeeh.ca`; keep it updated whenever data practices change.

9. **`G9` — Zero Raw IDs, SHA-256 Git & Supply-Chain Hygiene (`E11` Parity):**
   - Zero raw Cloudflare UUIDs or 32-character hex IDs committed anywhere in the repository (including `.github/workflows/`).
   - 64-character SHA-256 Git object format (`Git 2.41+`).
   - All GitHub Actions `uses:` references pinned to full 40-character or 64-character commit SHAs, with explicit `permissions:` and `persist-credentials: false`.
   - BOM-free UTF-8 encoding with LF (`\n`) line endings across all text files.

10. **`G10` — Independent Deployment & Ecosystem Cross-Linking:**
    - Keep `EyeEh-GovData` builds and deployments decoupled from `EnhancedHeuristics/EyeEh`.
    - `eyeeh.ca` footer and README reference `govdata.eyeeh.ca`; wait until automated CI sync and full hardening are live-verified before promoting `govdata.eyeeh.ca` into `eyeeh.ca` primary top navigation.

11. **`G11` — Non-Affiliation & Public Contact Policy (`E10` Parity):**
    - Display an explicit non-affiliation disclaimer stating that EyeEh GovData is not affiliated with, endorsed by, or sponsored by the Government of Canada or any provincial, territorial, regional, or municipal government.
    - Public contact: `+1 (437) 332-1211` (Telegram `TitanHoldCA` / Signal) and `security@enhancedheuristics.ca` only.

12. **`G12` — Protected Title Restriction (`E12` Parity):**
    - Never refer to Andrew Paolucci (or anyone in repository copy, docs, comments, or metadata) using the legally protected Canadian title or any compound/French variant. Enforced automatically by `scripts/verify_repo.py`.

---

## Pure-Static Web, Client JS & Python Verifier Best Practices

- **100% Pure-Static Cloudflare Pages (`G1`/`G2`):** Keep `site/` strictly pure static with zero `_worker.js`, zero `wrangler.*`, zero Pages Functions (`functions/`), zero Cloudflare Workers/Crons/D1, `< 5,000` files, and `< 5 MiB` per file (with `govdata-api.eyeeh.ca` served via R2 Custom Domain).
- **Strict CSP & Trusted Types Report-Only (`site/_headers`):** Maintain zero `'unsafe-inline'`, `'unsafe-eval'`, or `'wasm-unsafe-eval'`, keeping `script-src-attr 'none'`, `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'none'`, `Content-Security-Policy-Report-Only: require-trusted-types-for 'script'; trusted-types 'none'`, `script-src 'none'` on `404.html` and `/region-unavailable/`, and RFC 9111 caching without `s-maxage` alongside `stale-while-revalidate`.
- **Single-Script Client JS & DOM-Sink Bans (`G5`):** Interactive HTML pages load a single deferred `/assets/js/govdata.js` module (`0` `<script>` tags on `404.html` and `region-unavailable/index.html`; zero inline `<script>`, `<style>`, `style=`, or `on*=` attributes). `site/assets/js/govdata.js` must avoid all banned DOM sinks (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `document.writeln`, `createContextualFragment`, `DOMParser`, `eval`, `new Function`, and `setAttribute('on*'|'style')`). Run `node --test tests/js/govdata.test.mjs` locally and target **Biome** or **Oxlint** static JS linting in CI.
- **HTML & CSS Standards-Based Linting:** Pair `scripts/verify_repo.py` structural checks with target CI gates running The Nu Html Checker (`vnu`) or `HTMLHint` across generated HTML under `site/` and **Stylelint** (`stylelint-config-standard`) on `site/assets/css/govdata.css`.
- **Quarantined Python Harvesters, `python -O` & `ruff`:** Keep all upstream harvesters inside the `G4` fetch quarantine (`scripts/lib/fetch_quarantine.py` allowlisted HTTPS FQDNs, resolved-IP checks, streaming byte caps, bounded archive decompression, HTML stripping). Validate locally with `py scripts/verify_repo.py` (or `python3 scripts/verify_repo.py`) and `python -O` (`py -O -m unittest discover -s tests -v`) so invariant enforcement never depends on stripped `assert` statements, and target **`ruff`** (`ruff check` + `ruff format --check`, including Ruff `S` security rules) across `scripts/` and `tests/`.
- **Workflow Supply-Chain Security (`G9`):** Preserve full 40-char/64-char SHA-pinned `uses:` refs, explicit `permissions:`, `persist-credentials: false`, SHA-256 Git, and BOM-free UTF-8 with Unix LF (`\n`) across all text files, and target **`zizmor`** static workflow auditing across `.github/workflows/*.yml`.
