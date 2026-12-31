# Townlight 311

Townlight 311 is the Townlight module for resident service-request intake, privacy-aware tracking, staff workflow, records, notifications, and Open311-compatible interchange. [A Fork Commons project](https://forkcommons.org/townlight.html#shipping-now).

This module is released as part of the Townlight Windows suite. For the current release, see [Townlight Windows 1.13.0.3](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3).

## Windows 1.13.0.3 current release

Townlight for Windows 1.13.0.3 is the current signed public beta. See the [release notes](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) and [acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/ACCEPTANCE-Windows-1.13.0.3.md).

Townlight for Windows 1.13.0.3 is a feature update. It adds the Request pile and draft answers to Townlight Records on Windows: a clerk can bring in public records requests from email files, lists, or a read-only mailbox, count due dates under the Colorado and Massachusetts records laws, and draft, approve, and send answers one request at a time. It adds released-before copies, a requester's private page for requests sent from the town website, and optional local-AI help to find repeat requests (off until an administrator turns it on). Townlight Safety 0.1.1 is included as an unpublished `inspections-preview` candidate: it stores approved public information, training records, and aggregate statistics, excludes criminal-justice information, and is not police records. The city website gets fixes for Parks, 311, email preferences, meeting captions, and public records requests. Security fixes stop the Resident/Public walk-up screen from showing other people's records requests and clear staff data when switching to Resident/Public. Townlight Core is 1.3.0.dev4, Townlight Records 1.8.3, Townlight Meetings 1.0.9, and Townlight Code 1.0.11. No module version changed from 1.13.0.2.

Townlight 311 0.2.0 is included in the signed [Townlight for Windows 1.13.0.3](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) public beta. In the earlier [Windows 1.10.0.1 acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.10.0.1/ACCEPTANCE-Windows-1.10.0.1.md), the staff workflow completed eight observed milestones across 311, Communications and Parks. This is a public beta, not a general-availability release.

Townlight for Windows 1.13.0.3 was tested on the exact signed installer: a fresh installation and an upgrade from 1.13.0.2 passed in strict mode, and uninstall kept every city data file unchanged. These tests use synthetic data and a test portal, not real city data.

The principal package is the distribution **`townlight-311`**, imported as **`townlight_311`**.

## Workflow library

`townlight_311.workflow` is included in the Windows 1.13.0.3 public beta. The implemented Windows routes are `/desktop/v1/service-requests`, with Open311 at `/desktop/v1/service-requests/open311/...`.

## Resident intake, privacy, tracking, and recovery

- Residents submit service requests through resident intake.
- Tracking is privacy-aware: resident-facing tracking does not expose internal detail.
- A recovery flow lets a resident recover access to their tracking information without staff disclosing another resident's data.

## Staff lifecycle and roles

The workflow library covers the staff lifecycle and enforces the existing native roles:

- `local-admin`
- `city-staff`
- `clerk`

## Records and receiving-role permission

Records/Data receiving is gated by additional required permissions; Clerk gets 311 only and does not automatically receive Records/Data access. Records output is produced as ZIP archives that report the **actual bytes** written together with the operation history.

## Attachments

Attachments are accepted up to **10 MiB** each.

## Notifications

Notification delivery uses SMTP with STARTTLS; connection settings are managed by an administrator. Notification states are:

- `pending`
- `sending`
- `sent`
- `failed`
- `uncertain`

Delivery is **not guaranteed**. In particular, an SMTP acceptance is not proof that a message reached a recipient, and the `uncertain` state exists precisely because delivery status may be unknown after a send.

## Open311

The Open311 integration supports authenticated catalogue, read, and create operations with JSON/XML for the **supported subset** only. This is **not full Open311 conformance** and must not be represented as such.

## CSV/JSON import and export

- Import accepts CSV or JSON up to **2 MiB** and **1000 rows**.
- Import keys rows by **stable external IDs** together with a **source key**, and produces an **exact preview hash**.
- Export is limited to **10,000 requests**. A request that would exceed the limit **fails** instead of silently truncating the export.

## Developer-only prototype helper API

The old `townlight_311.main` FastAPI module is a **developer-only prototype helper API**. It is **not the Windows runtime** and is **not a complete standalone product**. Its existing helper routes keep the same request and response formats; the new Agent-Ready access rules (public-agent policy, shared rate limit, OFF switch, and human-only token block) now apply. Do not confuse it with, or substitute it for, the implemented Windows routes (`/desktop/v1/service-requests`, with Open311 at `/desktop/v1/service-requests/open311/...`).

## Agent-Ready Standard v1.0

Townlight 311 implements the [ForkCommons Agent-Ready Standard v1.0](https://github.com/forkcommons/.github/blob/main/docs/AGENT-READY-STANDARD.md). The tagged Windows release `townlight-windows-v1.13.0.3` is Level 1 (`install-manifest.json`); unreleased `main` adds Level 3 discovery and operator controls (`docs/AGENT-API.md`).

- Discovery: `GET /robots.txt`, `GET /llms.txt`, `GET /api/v1/public/openapi.json`.
- Public routes: `GET /`, `GET /health`, `GET /townlight_311`, and the public 311 helper POST routes `POST /api/v1/townlight_311/deduplicate`, `POST /api/v1/townlight_311/routing`, and `POST /api/v1/townlight_311/open311-export` (the POST-only routes are excluded from the public OpenAPI schema).
- Operator controls (human operator staff key session only; API-only on unreleased `main`, dedicated UI/CLI pending): `/api/v1/agent/policy`, `/api/v1/agent/tokens`, `DELETE /api/v1/agent/tokens/{id}`, `/api/v1/agent/audit`.
- Delegated agent MCP endpoint: `POST /api/v1/agent/mcp` (default off; scoped `Authorization: Bearer tl_agent_...` tokens; tool `townlight_311_health`).
- Human-only gates: the persistence routes `POST /api/v1/townlight_311/intake`, `POST /api/v1/townlight_311/triage` (which persists a triage review when `CIVIC311_REQUEST_DB_URL` is configured), `GET /api/v1/townlight_311/intake/{request_id}`, and `GET /api/v1/townlight_311/triage/{request_id}`, Agent Access policy/token/audit controls, and API docs (`/openapi.json`, `/docs`, `/redoc`) are blocked for delegated agent Bearer tokens. When `CIVIC311_REQUEST_DB_URL` is configured, the four persistence routes also require the operator staff key (`X-Townlight-311-Role: staff` plus `X-Townlight-311-Staff-Key`); without a database, `POST /intake` and `POST /triage` are stateless helper routes and the GET routes return `503`. A second triage review for the same `request_id` returns `409` instead of `500`.
- Turning public agent access off also blocks the shared public routes `/`, `/townlight_311`, and the public 311 helper POST routes for human visitors until it is turned back on; `/health` and `/robots.txt` remain available, and the persistence routes keep working (when `CIVIC311_REQUEST_DB_URL` is configured they require the operator staff key). Public rate limiting uses one shared per-client bucket across discovery and the public routes (default 60 requests/minute, `TOWNLIGHT_311_AGENT_RATE_LIMIT_PER_MINUTE`).

The standalone operator staff key (`TOWNLIGHT_311_STAFF_API_KEY`, `X-Townlight-311-Role: staff`, `X-Townlight-311-Staff-Key`) gates the Agent Access operator routes and, when `CIVIC311_REQUEST_DB_URL` is configured, the four persistence routes; it does not gate the stateless developer-only prototype helper routes, but the public-agent policy, shared rate limit, OFF switch, and human-only token block still apply to those routes. These Agent Access controls are part of the unreleased prototype API on `main`, not the Windows app. See [docs/AGENT-API.md](docs/AGENT-API.md) and [install-manifest.json](install-manifest.json).

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
```

These commands run the source tree. The installed Windows build is the signed 1.13.0.3 public beta.

## License

Code: Apache-2.0. See [LICENSE](LICENSE). Documentation is CC BY 4.0.
