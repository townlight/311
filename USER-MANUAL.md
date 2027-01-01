# Townlight 311 User Manual

## Windows 1.13.0.3 current release

Townlight for Windows 1.13.0.3 is the current signed public beta. See the [release notes](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) and [acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/ACCEPTANCE-Windows-1.13.0.3.md).

Townlight for Windows 1.13.0.3 is a feature update. It adds the Request pile and draft answers to Townlight Records on Windows: a clerk can bring in public records requests from email files, lists, or a read-only mailbox, count due dates under the Colorado and Massachusetts records laws, and draft, approve, and send answers one request at a time. It adds released-before copies, a requester's private page for requests sent from the town website, and optional local-AI help to find repeat requests (off until an administrator turns it on). Townlight Safety 0.1.1 is included as an unpublished `inspections-preview` candidate: it stores approved public information, training records, and aggregate statistics, excludes criminal-justice information, and is not police records. The city website gets fixes for Parks, 311, email preferences, meeting captions, and public records requests. Security fixes stop the Resident/Public walk-up screen from showing other people's records requests and clear staff data when switching to Resident/Public. Townlight Core is 1.3.0.dev4, Townlight Records 1.8.3, Townlight Meetings 1.0.9, and Townlight Code 1.0.11. No module version changed from 1.13.0.2.

> **Status: 0.2.0 ships in the signed [Townlight for Windows 1.13.0.3](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) public beta.** The earlier [Windows 1.10.0.1 acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.10.0.1/ACCEPTANCE-Windows-1.10.0.1.md) describes what was tested in that release. This is a public beta, not a general-availability release.

Townlight for Windows 1.13.0.3 was tested on the exact signed installer: a fresh installation and an upgrade from 1.13.0.2 passed in strict mode, and uninstall kept every city data file unchanged. These tests use synthetic data and a test portal, not real city data.

Townlight 311 is the Townlight module for resident service-request intake, privacy-aware tracking, staff workflow, records, notifications, and Open311-compatible interchange. The principal package is the distribution `townlight-311`, imported as `townlight_311`. The workflow library `townlight_311.workflow` is included in the Windows 1.13.0.3 public beta. The implemented Windows routes are `/desktop/v1/service-requests`, with Open311 at `/desktop/v1/service-requests/open311/...`.

## For New Residents

- Submit a service request through resident intake.
- Receive privacy-aware tracking information; resident-facing tracking does not expose internal detail.
- If you lose access to your tracking information, use the recovery flow. Recovery is designed so staff never disclose another resident's data.

## For Staff

- Your current role controls what you can do. Existing native roles are `local-admin`, `city-staff`, `clerk`, `records-staff`, and `code-staff`. `local-admin` and `city-staff` have all active profile module capabilities. `clerk` has Meetings, Notice, Access, 311, Communications, and Parks workflow access, but not Records, Code, or Data. `records-staff` has Records only; `code-staff` has Code only.
- Staff workflow follows the staff lifecycle and role assignments maintained by administrators.
- Records producer archive handoff requires both the module and Records access, so use `city-staff` or `local-admin` for that handoff. Records retrieval can also use `records-staff`. Aggregate Data approval uses `local-admin`.
- Records are produced as ZIP archives that report the actual bytes written plus the operation history.
- You can import CSV or JSON data (see limits below) and preview it before commit.

## For Administrators

- Manage SMTP notification settings, including STARTTLS connection settings.
- Notification states are `pending`, `sending`, `sent`, `failed`, and `uncertain`. Delivery is **not guaranteed**; `uncertain` means status is unknown after a send was attempted.
- Attachments are limited to **10 MiB** each.
- Import accepts CSV or JSON up to **2 MiB** and **1000 rows**, keyed by stable external IDs plus a source key, with an exact preview hash.
- Export is capped at **10,000 requests**; an export that would exceed the cap fails rather than truncating.
- Open311 support covers authenticated catalogue, read, and create with JSON/XML for the supported subset only. It is **not full Open311 conformance**.

## Agent-Ready Standard v1.0

### For Non-Technical Users

On unreleased `main`, Townlight 311 publishes a small public discovery surface for automated assistants: `/robots.txt`, `/llms.txt`, and a read-only OpenAPI description at `/api/v1/public/openapi.json`. Public agents can read the root status JSON, the public sample 311 support page at `/townlight_311`, and the public 311 helper POST routes (`/api/v1/townlight_311/deduplicate`, `/routing`, `/open311-export`). AI model training crawlers are off by default.

Staff can turn public-agent access on or off and set a per-minute rate limit through the authenticated Agent Access API (`/api/v1/agent/policy`). These Agent Access controls are part of the unreleased prototype API on `main`, not the Windows app. Turning public-agent access off also pauses the shared public routes (`/`, `/townlight_311`, and the public 311 helper POST routes) for human visitors until it is turned back on; `/health` and `/robots.txt` stay available, and the persistence routes keep working (when `CIVIC311_REQUEST_DB_URL` is configured they require the operator staff key). Delegated agent access is off until a staff operator mints a scoped token and enables it. The intake and triage persistence routes (`POST /api/v1/townlight_311/intake`, `POST /api/v1/townlight_311/triage`, which saves a triage review when a request database is configured), the persisted request/triage retrieval routes, Agent Access controls, and API documentation pages are human-only and cannot be used by delegated agent tokens. When `CIVIC311_REQUEST_DB_URL` is configured, the four persistence routes also require the operator staff key (`X-Townlight-311-Role: staff` plus `X-Townlight-311-Staff-Key`); without a database they are stateless helper routes (the two `GET` routes return `503` without persistence configured).

### For IT and Technical Staff

- Discovery endpoints: `GET /robots.txt`, `GET /llms.txt`, `GET /api/v1/public/openapi.json`.
- Public routes (policy and shared per-client rate limit): `GET /`, `GET /townlight_311`, `POST /api/v1/townlight_311/deduplicate`, `POST /api/v1/townlight_311/routing`, `POST /api/v1/townlight_311/open311-export`; `GET /health` and `GET /robots.txt` are exempt.
- Human-only persistence routes (not public, not rate-limited, blocked for delegated agent tokens; when `CIVIC311_REQUEST_DB_URL` is configured they also require the operator staff key `X-Townlight-311-Role: staff` plus `X-Townlight-311-Staff-Key`): `POST /api/v1/townlight_311/intake`, `POST /api/v1/townlight_311/triage` (persists a triage review when `CIVIC311_REQUEST_DB_URL` is configured), `GET /api/v1/townlight_311/intake/{request_id}`, `GET /api/v1/townlight_311/triage/{request_id}`. A second triage review for the same `request_id` returns `409`.
- Operator controls (operator staff key session: `X-Townlight-311-Role: staff` plus `X-Townlight-311-Staff-Key`; API-only on unreleased `main`, dedicated UI/CLI pending): `GET/PUT /api/v1/agent/policy`, `GET/POST /api/v1/agent/tokens`, `DELETE /api/v1/agent/tokens/{id}`, `GET /api/v1/agent/audit`.
- Delegated MCP endpoint: `POST /api/v1/agent/mcp` (JSON-RPC 2.0; default off; scoped `Authorization: Bearer tl_agent_...` tokens; tool `townlight_311_health`).
- Environment defaults: `TOWNLIGHT_311_PUBLIC_AGENTS_ENABLED` (default `true`), `TOWNLIGHT_311_AI_TRAINING_ALLOWED` (default `false`), `TOWNLIGHT_311_DELEGATED_AGENTS_ENABLED` (default `false`), `TOWNLIGHT_311_AGENT_RATE_LIMIT_PER_MINUTE` (default `60`), `TOWNLIGHT_311_AGENT_ACCESS_PATH` (sidecar path). Invalid boolean values fail closed; invalid rate-limit values fall back to 60; once the sidecar exists, it wins over environment defaults.
- See [docs/AGENT-API.md](docs/AGENT-API.md) for the full route and policy reference, and [install-manifest.json](install-manifest.json) for the Windows 1.13.0.3 Level 1 manifest.

### Architecture

```mermaid
flowchart LR
  Agent["Public agent or delegated MCP agent"] --> Discovery["Discovery: /robots.txt, /llms.txt, /api/v1/public/openapi.json"]
  Agent --> Public["Public routes: /, /health, /townlight_311, public 311 helper POST routes"]
  Operator["Human operator (staff key)"] --> Controls["Agent Access API: policy, tokens, audit"]
  Controls --> Store["Agent Access sidecar (policy, tokens, audit log)"]
  Store --> Policy["Public-agent OFF switch and shared rate limit"]
  Policy --> Public
  Agent --> MCP["POST /api/v1/agent/mcp (scoped Bearer, default off)"]
  Store --> MCP
```

## Technical Architecture

```mermaid
flowchart LR
  RP["Resident portal"] --> EI["Encrypted inbox"]
  OHP["Outbound host pump"] --> EI
  OHP --> DB["311 database"]
  DB --> REC["Records"]
  DB --> AD["Approved data"]
  DB --> SMTP["SMTP notifications"]
```

Residents submit through the resident portal into an encrypted inbox. The outbound host pump works with the encrypted inbox and persists into the 311 database. Records, approved data, and SMTP notifications are produced from the 311 database. Notification delivery is not guaranteed, and Open311 support is limited to the supported subset described above.

The old `townlight_311.main` module is a developer-only prototype helper API. It is not the Windows runtime and is not a complete standalone product. The implemented Windows routes are `/desktop/v1/service-requests`, with Open311 at `/desktop/v1/service-requests/open311/...`.
