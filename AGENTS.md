<a id="townlight-311-agent-board"></a>

# Townlight 311 Agent Board

## Source of Truth

- Upstream suite spec: `townlight/townlight/docs/CivicSuiteUnifiedSpec.md`, especially the Townlight 311 catalog entry and suite-wide non-negotiables.
- Townlight 311 supports resident service request intake, deterministic triage, duplicate-candidate review, department routing, durable resident/staff workflow, records, notifications, and Open311-compatible interchange checklists.
- Staff own every decision.
- The principal package is the distribution `townlight-311`, imported as `townlight_311`.

## Hard Boundaries

- Townlight 311 never dispatches crews, creates official work orders, handles emergencies, provides legal advice, writes back to 311/work-order systems, or updates a 311 system of record.
- The owner's explicit `0.2.0` plan supersedes the `0.1.1` prototype non-persistence constraint. The current native `townlight_311` module implements durable resident/staff workflow; that persistence does not authorize emergency, dispatch, or external vendor write-backs.
- Townlight 311 must not call live LLMs or live external vendor/311/work-order systems.
- Triage, duplicate-candidate review, routing, and exports must be marked staff-review-required where applicable.
- Townlight 311 depends on Townlight Core; Townlight Core must never depend on Townlight 311.
- Townlight 311 may reference Townlight Access and Townlight Code concepts only through released APIs or deterministic sample data.
- Roles are `local-admin`, `city-staff`, and `clerk`; no new roles are introduced.

## Verification

Run `bash scripts/verify-release.sh` before every push or release.

- Agent-Ready rollout (`townlight_311/agent_ready.py`, `install-manifest.json`, `docs/AGENT-API.md`, `docs/llms.txt`, `tests/test_agent_ready.py`): verify with `agent_check.py verify-manifest install-manifest.json`, Draft 2020-12 schema validation, and `pytest tests/test_agent_ready.py -q`.
- Persistence authorization: when `CIVIC311_REQUEST_DB_URL` is configured, the four intake/triage persistence routes require the operator staff key (`TOWNLIGHT_311_STAFF_API_KEY`); duplicate triage reviews return `409`.

## CHECK TESTS TWICE RULE (Scott, Dec 10 2026) - every project, every agent, every time

Check every test twice before you run it, dispatch it, or build on it. Every time. No exceptions.
- Check 1: re-read the test against the code it tests. At each step: what process is running, what state exists, what happened just before (stops, restarts, in-memory vs saved state, timing, machine load).
- Check 2: confirm it another way before spending CI time, a long run, or money: a local run, a fixture test, or a written step-by-step trace.
- Only then run it. In your report, say what each check covered.
- Why: bad tests cost Scott time, usage, effort and money (Dec 10 2026: two rounds of hour-long CI exit runs failed only because of test mistakes a careful trace would have caught).
- Put this rule in every brief, handoff and prompt that you give to another agent.
