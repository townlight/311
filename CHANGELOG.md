# Changelog

All notable changes to this project are documented in this file. This file is additive: historical entries below any new entry are left unchanged.

## Unreleased — 0.2.0 source work (integration candidate)

License note: versions already released keep the license they shipped with (AGPL-3.0-only); new versions are Apache-2.0 for code and CC BY 4.0 for documents.

**Not released. Not tested as an installed Windows build.** This is an integration candidate only; it is not a release and makes no acceptance claim.

### Added

- Workflow library `townlight_311.workflow` under integration verification; it is an integration candidate and is not installed. The principal package is the distribution `townlight-311`, imported as `townlight_311`.
- Resident intake with privacy-aware tracking and a recovery flow.
- Staff lifecycle with existing native roles `local-admin`, `city-staff`, and `clerk`.
- Records/Data receiving requires additional permissions; Clerk gets 311 only and does not automatically receive access.
- Attachments up to 10 MiB.
- Records ZIP output reporting actual bytes plus operation history.
- SMTP notifications with administrator-managed STARTTLS settings and states `sent`, `pending`, `failed`, and `uncertain`. Delivery is not guaranteed.
- Authenticated Open311 catalogue/read/create with JSON/XML for the supported subset only (not full Open311 conformance).
- CSV/JSON import up to 2 MiB and 1000 rows, with stable external IDs, source key, and exact preview hash.
- Export capped at 10,000 requests, which fails instead of truncating when the limit would be exceeded.
- ForkCommons Agent-Ready Standard v1.0 rollout: runtime discovery endpoints (`/robots.txt`, `/llms.txt`, `/api/v1/public/openapi.json`), operator-managed public-agent policy and shared rate limit, scoped delegated Bearer tokens, `POST /api/v1/agent/mcp` JSON-RPC endpoint with `townlight_311_health` tool, persisted audit log, human-only gate for persistence/control routes, `install-manifest.json`, `docs/AGENT-API.md`, `docs/llms.txt`, and `tests/test_agent_ready.py`.

### Changed

- Root metadata of the developer-only prototype helper API now points to the implemented Windows routes `/desktop/v1/service-requests`, with Open311 at `/desktop/v1/service-requests/open311/...`, and stale post-v0.2.0 roadmap and CivicAccess/CivicCode branding references were removed. Helper route request and response formats are unchanged; the new Agent-Ready access rules now apply.
- Updated pinned Townlight Core to `1.3.0.dev6` and CI workflows to the matching Core commit; updated README, user manual, landing page, and documentation gates for Agent-Ready parity.
- Closed pre-existing repo debt: the four persistence routes now require the operator staff key when `CIVIC311_REQUEST_DB_URL` is configured, duplicate triage reviews return `409` instead of `500`, and older CI action references are pinned to full commit SHAs.
- Hardened persistence against concurrent writers: a race between the duplicate check and the insert now returns the same `409` (triage) or falls back to an update (intake) instead of a `500`. The intake fallback runs inside a savepoint, so it still works on PostgreSQL, where a failed insert otherwise aborts the whole transaction and the fallback update would fail with `InFailedSqlTransaction`. Schema creation — including the PostgreSQL `CREATE SCHEMA` — is guarded by an in-process lock, and the whole first-open sequence (schema statement plus table creation) retries when another process wins the same race, so two first requests on one database can no longer raise "schema already exists" or "table already exists".
- Documented that when a database is configured but `TOWNLIGHT_311_STAFF_API_KEY` is not set, the persistence routes return `503` ("Staff API key auth is not configured.") rather than `403`.

### Notes

- The old `townlight_311.main` helper API remains developer-only. It is not the Windows runtime and is not a complete standalone product.
