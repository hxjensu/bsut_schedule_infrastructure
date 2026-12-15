# Source security review — 2026-12-13

Scope: local API, Rails web app, Excel processor, scheduler and deployment code. The live production server was not tested. Existing uncommitted changes were retained.

## Changes

- The OOXML metadata sanitizer accepted a UTF-16 encoded DTD and expanded an entity despite its declared rejection policy. The check now rejects DTD/entity declarations with an encoding-aware XML parser. Macro markers in XML control parts are checked after XML decoding. Local synthetic checks reject UTF-8 and UTF-16 DTDs and macro content, preserve rejected files, and successfully sanitize benign DOCX/XLSX fixtures. An isolated API image also rejected the UTF-16 proof. This is a source change; the running API image was not replaced.
- The Rails dependency lock included `protocol-rack` 0.22.1, affected by high-severity [GHSA-rqf6-ghmm-r36j](https://github.com/socketry/protocol-rack/security/advisories/GHSA-rqf6-ghmm-r36j), a potential HTTP/1 connection and memory exhaustion issue. The lock was updated to 0.23.1, also updating `protocol-http` to 0.72.1. An updated bundler-audit database no longer reports the advisory. Image `milk-local/table-bsut-by:security-20261213` built successfully, loaded both updated gems, and returned HTTP 200 from `/up` in an isolated container. The running web image was not replaced.

## Checks and remaining risks

- Brakeman 8.0.6: zero warnings and zero errors for Rails.
- Semgrep 1.189.0 `p/security-audit`: 13 initial results, no scanner errors. The XML library findings still require context: the sanitizer rejects DTD/entity declarations before ElementTree parses control XML. Other scanner results require ongoing triage and are not asserted to be vulnerabilities.
- Bandit 1.9.4: 94 initial results across Python services and deployment scripts, including medium-severity dynamic SQL and URL use candidates. Inspected insert call sites use fixed table names and database-discovered columns; the scheduler callback target comes from service configuration rather than request input. This is not a complete disposition of every result.
- `pip-audit` 2.10.1: no known advisories for the 34 locked Excel dependencies and 9 scheduler dependencies. `bundle-audit` 0.9.3 with advisory database commit `d11a2222ee4190dd621fae93ebf79dbf1cacd049`: no remaining advisories in the API and updated Rails lockfiles.
- Production-dependency `npm audit`: zero frontend findings; API reports three moderate entries in the `hanami-assets` → `glob` → `minimatch` chain. A lockfile-only dry run did not resolve them; a forced major dependency replacement was not applied without compatibility testing.
- The local signature updater is unhealthy and reports CDN cooldown and a writable-directory warning. The running production-mode API's scanner was verified to reject scanning with stale signatures. Signature recovery remains an operational issue; do not bypass the freshness check.

Scans identify candidates, not proof of exploitability or the absence of other vulnerabilities. The older container-audit worklog describes additional image findings that were not reassessed here.
