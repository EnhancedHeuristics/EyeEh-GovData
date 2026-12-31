# Security Policy

## Scope

We take the security of **EyeEh GovData** and all in-scope public endpoints seriously:

- `https://govdata.eyeeh.ca` — pure-static Cloudflare Pages explorer (`eyeeh-govdata`) for Canadian federal, provincial, territorial, and regional/municipal open government data
- `https://govdata-api.eyeeh.ca` — R2 static mirror & JSON/CSV API data plane (`eyeeh-govdata-snapshots`)

EyeEh GovData is an independent public-interest project and is **not affiliated with, endorsed by, or sponsored by** the Government of Canada or any provincial, territorial, regional, or municipal government.

## Reporting a Vulnerability

- **Primary (Preferred):** [GitHub Private Vulnerability Reporting](https://github.com/EnhancedHeuristics/EyeEh-GovData/security/advisories/new)
- **Secondary:** `security@enhancedheuristics.ca` — please include the 64-character SHA-256 commit hash or release tag, impact assessment, minimal reproduction steps, and any suggested fix.
- **Direct Messaging:** `+1 (437) 332-1211` via Telegram ([`TitanHoldCA`](https://t.me/TitanHoldCA)) or Signal.
- **RFC 9116 Discovery:** `https://govdata.eyeeh.ca/.well-known/security.txt`

## Response & Disclosure

- **Initial Acknowledgement Target:** Within **72 hours**.
- **Coordinated Disclosure:** Please allow reasonable time to investigate, remediate, and deploy fixes before public disclosure.
- **Provenance:** This repository uses 64-character SHA-256 Git object format (`Git 2.41+`). Always include the full commit SHA-256 or release tag in security reports.
