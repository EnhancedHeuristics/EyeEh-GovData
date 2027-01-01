# Contributing to EyeEh-GovData

Thank you for contributing to **EyeEh-GovData** (`https://govdata.eyeeh.ca`), a zero-cost, pure-static explorer and SHA-256-verified mirror of official Canadian government open data.

This repository uses **64-character SHA-256 Git object format** (`Git 2.41+`), BOM-free UTF-8 encoding, and Unix LF (`\n`) line endings.

## Ground Rules (`G1`–`G12`)

1. **100% Pure-Static Cloudflare Pages:** Never add `site/_worker.js`, `site/functions/`, or `wrangler.*` inside `site/`.
2. **Official Open-Data Sources Only:** Additions under `config/domains.json`, `config/portals.json`, and `config/datasets.json` must preserve bilingual EN/FR metadata, license attribution (`config/licenses.json`), and SHA-256 provenance.
3. **Zero-XSS Client JS:** `site/assets/js/govdata.js` uses `textContent`/`createElement` exclusively with strict CSP and CWE-1236 CSV neutralization.
4. **Zero Secrets, PII, or Cross-Org References:** Never commit tokens, raw UUIDs/32-hex IDs, local user paths, or references to unrelated organizations.
5. **Protected Title Restriction:** Never refer to Andrew D. Paolucci using the legally protected title in Canada.
6. **Security Disclosures:** Report vulnerabilities privately via [GitHub Private Vulnerability Reporting](https://github.com/EnhancedHeuristics/EyeEh-GovData/security/advisories/new) or `security@enhancedheuristics.ca` (see [SECURITY.md](SECURITY.md)).

## Local Verification

```bash
python3 scripts/build_site.py --check
python3 scripts/verify_repo.py
python3 -O -m unittest discover -s tests -v
node --test tests/js/govdata.test.mjs
```

After editing `config/*.json` or `scripts/build_site.py`, run `python3 scripts/build_site.py` to regenerate `site/` deterministically.
