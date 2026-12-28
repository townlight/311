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
