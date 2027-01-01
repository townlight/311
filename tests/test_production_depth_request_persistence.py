from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from townlight_311 import persistence
from townlight_311.main import _dispose_request_repository, app
from townlight_311.persistence import (
    DuplicateTriageReviewError,
    ServiceRequestRepository,
)

client = TestClient(app)
STAFF_HEADERS = {
    "X-Townlight-311-Role": "staff",
    "X-Townlight-311-Staff-Key": "test-only-key",
}


def test_repository_persists_request_and_triage_review(tmp_path: Path) -> None:
    db_path = tmp_path / "townlight_311.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"

    repository = ServiceRequestRepository(db_url=db_url)
    request = repository.create_request(
        request_id="sr-001",
        category="street",
        description="blocked road hazard",
        location="5th Ave",
    )
    triage = repository.create_triage_review(
        request_id="sr-001",
        category="street",
        description="blocked road hazard",
        location="5th Ave",
    )
    repository.engine.dispose()

    reloaded = ServiceRequestRepository(db_url=db_url)
    stored_request = reloaded.get_request(request.request_id)
    stored_triage = reloaded.get_triage_review(triage.request_id)
    reloaded.engine.dispose()

    assert stored_request is not None
    assert stored_request.location == "5th Ave"
    assert stored_triage is not None
    assert stored_triage.priority == "urgent-review"
    assert stored_triage.suggested_department == "Public Works"
    db_path.unlink()


def test_request_persistence_api_round_trip(monkeypatch, tmp_path: Path) -> None:
    db_path = tmp_path / "townlight_311-api.db"
    monkeypatch.setenv("CIVIC311_REQUEST_DB_URL", f"sqlite+pysqlite:///{db_path.as_posix()}")
    _dispose_request_repository()

    created = client.post(
        "/api/v1/townlight_311/intake",
        headers=STAFF_HEADERS,
        json={
            "request_id": "sr-001",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        },
    )
    fetched = client.get("/api/v1/townlight_311/intake/sr-001", headers=STAFF_HEADERS)
    triage = client.post(
        "/api/v1/townlight_311/triage",
        headers=STAFF_HEADERS,
        json={
            "request_id": "sr-001",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        },
    )
    fetched_triage = client.get("/api/v1/townlight_311/triage/sr-001", headers=STAFF_HEADERS)

    _dispose_request_repository()
    monkeypatch.delenv("CIVIC311_REQUEST_DB_URL")

    assert created.status_code == 200
    assert fetched.status_code == 200
    assert fetched.json()["request_id"] == "sr-001"
    assert triage.status_code == 200
    assert triage.json()["request_id"] == "sr-001"
    assert fetched_triage.status_code == 200
    assert fetched_triage.json()["suggested_department"] == "Public Works"
    db_path.unlink()


def test_get_request_without_persistence_returns_actionable_503(monkeypatch) -> None:
    monkeypatch.delenv("CIVIC311_REQUEST_DB_URL", raising=False)
    _dispose_request_repository()

    response = client.get("/api/v1/townlight_311/intake/sr-001")

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["message"] == "Townlight 311 request persistence is not configured."
    assert "Set CIVIC311_REQUEST_DB_URL" in detail["fix"]


def test_get_triage_missing_id_returns_actionable_404(monkeypatch, tmp_path: Path) -> None:
    db_path = tmp_path / "townlight_311-missing.db"
    monkeypatch.setenv("CIVIC311_REQUEST_DB_URL", f"sqlite+pysqlite:///{db_path.as_posix()}")
    _dispose_request_repository()

    response = client.get("/api/v1/townlight_311/triage/missing", headers=STAFF_HEADERS)

    _dispose_request_repository()
    monkeypatch.delenv("CIVIC311_REQUEST_DB_URL")

    assert response.status_code == 404
    detail = response.json()["detail"]
    assert detail["message"] == "Triage review record not found."
    assert "POST /api/v1/townlight_311/triage" in detail["fix"]
    db_path.unlink()


def test_persistence_routes_require_staff_key_when_database_configured(
    monkeypatch, tmp_path: Path
) -> None:
    db_path = tmp_path / "townlight_311-auth.db"
    monkeypatch.setenv("CIVIC311_REQUEST_DB_URL", f"sqlite+pysqlite:///{db_path.as_posix()}")
    _dispose_request_repository()
    try:
        intake_payload = {
            "request_id": "sr-auth-1",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        }
        triage_payload = {
            "request_id": "sr-auth-1",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        }
        for method, path, payload in (
            ("POST", "/api/v1/townlight_311/intake", intake_payload),
            ("POST", "/api/v1/townlight_311/triage", triage_payload),
            ("GET", "/api/v1/townlight_311/intake/sr-auth-1", None),
            ("GET", "/api/v1/townlight_311/triage/sr-auth-1", None),
        ):
            response = client.request(method, path, json=payload)
            assert response.status_code == 403, (method, path, response.text)
            assert response.json()["detail"]["message"] == "Staff role required."

        wrong_key = {
            "X-Townlight-311-Role": "staff",
            "X-Townlight-311-Staff-Key": "wrong-key",
        }
        wrong = client.post("/api/v1/townlight_311/intake", headers=wrong_key, json=intake_payload)
        assert wrong.status_code == 403
        assert wrong.json()["detail"]["message"] == "Staff API key is missing or invalid."

        check_repo = ServiceRequestRepository(db_url=f"sqlite+pysqlite:///{db_path.as_posix()}")
        try:
            assert check_repo.get_request("sr-auth-1") is None
            assert check_repo.get_triage_review("sr-auth-1") is None
        finally:
            check_repo.engine.dispose()

        saved = client.post("/api/v1/townlight_311/intake", headers=STAFF_HEADERS, json=intake_payload)
        assert saved.status_code == 200, saved.text
        saved_triage = client.post(
            "/api/v1/townlight_311/triage", headers=STAFF_HEADERS, json=triage_payload
        )
        assert saved_triage.status_code == 200, saved_triage.text
        fetched = client.get("/api/v1/townlight_311/intake/sr-auth-1", headers=STAFF_HEADERS)
        assert fetched.status_code == 200
        fetched_triage = client.get("/api/v1/townlight_311/triage/sr-auth-1", headers=STAFF_HEADERS)
        assert fetched_triage.status_code == 200
    finally:
        _dispose_request_repository()
        monkeypatch.delenv("CIVIC311_REQUEST_DB_URL", raising=False)


def test_duplicate_triage_review_returns_409(monkeypatch, tmp_path: Path) -> None:
    db_path = tmp_path / "townlight_311-duplicate.db"
    monkeypatch.setenv("CIVIC311_REQUEST_DB_URL", f"sqlite+pysqlite:///{db_path.as_posix()}")
    _dispose_request_repository()
    try:
        payload = {
            "request_id": "sr-dup",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        }
        first = client.post("/api/v1/townlight_311/triage", headers=STAFF_HEADERS, json=payload)
        assert first.status_code == 200, first.text
        second = client.post("/api/v1/townlight_311/triage", headers=STAFF_HEADERS, json=payload)
        assert second.status_code == 409, second.text
        detail = second.json()["detail"]
        assert detail["message"] == "A triage review already exists for this request_id."
        assert "/api/v1/townlight_311/triage/{request_id}" in detail["fix"]

        default_payload = {
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        }
        first_default = client.post(
            "/api/v1/townlight_311/triage", headers=STAFF_HEADERS, json=default_payload
        )
        assert first_default.status_code == 200, first_default.text
        second_default = client.post(
            "/api/v1/townlight_311/triage", headers=STAFF_HEADERS, json=default_payload
        )
        assert second_default.status_code == 409, second_default.text

        check_repo = ServiceRequestRepository(db_url=f"sqlite+pysqlite:///{db_path.as_posix()}")
        try:
            assert check_repo.get_triage_review("sr-dup") is not None
            assert check_repo.get_triage_review("unassigned-request") is not None
        finally:
            check_repo.engine.dispose()
    finally:
        _dispose_request_repository()
        monkeypatch.delenv("CIVIC311_REQUEST_DB_URL", raising=False)


def test_concurrent_triage_saves_never_return_500(monkeypatch, tmp_path: Path) -> None:
    """Two writers racing on the same request_id must yield 200 + 409, never a 500.

    The check-then-insert in ServiceRequestRepository.create_triage_review is not
    atomic, so a concurrent writer can win the race between the pre-check SELECT
    and the INSERT. The IntegrityError handler in persistence.py translates that
    into the same DuplicateTriageReviewError the pre-check raises, so the route
    returns 409 instead of letting the raw database error surface as a 500.

    The thread race is timing-dependent, so this test alone cannot prove the
    handler runs; the deterministic test below (a second connection inserts the
    row between the pre-check and the INSERT) is what protects the fix. Both
    threads must report: a crashed thread counts as a failure, not a missing
    result.
    """
    import threading

    db_path = tmp_path / "townlight_311-concurrent.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("CIVIC311_REQUEST_DB_URL", db_url)
    _dispose_request_repository()
    try:
        payload = {
            "request_id": "sr-concurrent",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        }
        results: list = []
        barrier = threading.Barrier(2)

        def save() -> None:
            barrier.wait()
            try:
                response = client.post(
                    "/api/v1/townlight_311/triage", headers=STAFF_HEADERS, json=payload
                )
                results.append(response.status_code)
            except Exception as exc:  # a crashed thread is a failure, not a missing result
                results.append(f"crash: {exc!r}")

        threads = [threading.Thread(target=save) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        assert len(results) == 2, f"Expected 2 replies, got {results}"
        assert sorted(results) == [200, 409], f"Expected 200+409, got {sorted(results)}"
    finally:
        _dispose_request_repository()
        monkeypatch.delenv("CIVIC311_REQUEST_DB_URL", raising=False)


def test_concurrent_intake_saves_never_return_500(monkeypatch, tmp_path: Path) -> None:
    """Two writers racing on the same request_id for intake must not 500.

    The IntegrityError handler in persistence.py falls back to an UPDATE so the
    caller still gets a 200 instead of a 500 from the raw database error.

    The thread race is timing-dependent, so this test alone cannot prove the
    handler runs; the deterministic test below is what protects the fix. Both
    threads must report: a crashed thread counts as a failure, not a missing
    result.
    """
    import threading

    db_path = tmp_path / "townlight_311-concurrent-intake.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("CIVIC311_REQUEST_DB_URL", db_url)
    _dispose_request_repository()
    try:
        payload = {
            "request_id": "sr-concurrent-intake",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        }
        results: list = []
        barrier = threading.Barrier(2)

        def save() -> None:
            barrier.wait()
            try:
                response = client.post(
                    "/api/v1/townlight_311/intake", headers=STAFF_HEADERS, json=payload
                )
                results.append(response.status_code)
            except Exception as exc:  # a crashed thread is a failure, not a missing result
                results.append(f"crash: {exc!r}")

        threads = [threading.Thread(target=save) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        assert len(results) == 2, f"Expected 2 replies, got {results}"
        assert all(code == 200 for code in results), f"Expected all 200, got {results}"
    finally:
        _dispose_request_repository()
        monkeypatch.delenv("CIVIC311_REQUEST_DB_URL", raising=False)


def _wrap_engine_to_inject_after_precheck(
    repository: ServiceRequestRepository, db_url: str, table: sa.Table, values: dict
) -> sa.Engine:
    """Make the IntegrityError path fire deterministically.

    Wraps the repository's engine so that immediately after the pre-check SELECT
    runs, a second connection inserts the same row and commits. The repository's
    own INSERT then hits the unique constraint every time, exercising the
    IntegrityError handler on every run instead of relying on a thread race
    lining up. Returns the injector engine so the caller can dispose of it.
    """
    inner_engine = repository.engine
    injector_engine = sa.create_engine(db_url, future=True)
    if injector_engine.dialect.name == "sqlite":
        injector_engine = injector_engine.execution_options(
            schema_translate_map={"townlight_311": None}
        )
    state = {"injected": False}

    def inject() -> None:
        with injector_engine.begin() as connection:
            connection.execute(table.insert().values(**values))

    class _RacingConnection:
        def __init__(self, inner: sa.Connection) -> None:
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def execute(self, statement, *args, **kwargs):
            result = self._inner.execute(statement, *args, **kwargs)
            if not state["injected"] and isinstance(statement, sa.Select):
                state["injected"] = True
                inject()
            return result

    class _RacingEngine:
        def begin(self):
            @contextmanager
            def transaction():
                with inner_engine.begin() as connection:
                    yield _RacingConnection(connection)

            return transaction()

        def dispose(self) -> None:
            inner_engine.dispose()

    repository.engine = _RacingEngine()
    return injector_engine


def test_intake_insert_race_falls_back_to_update_every_time(tmp_path: Path) -> None:
    """The intake IntegrityError fallback must run whenever the row appears mid-race.

    A second connection inserts the same request_id right after the pre-check
    SELECT, so the repository's INSERT always fails with a unique constraint and
    the UPDATE fallback is the only thing standing between the caller and a 500.
    The injected row carries stale values; the fallback UPDATE must overwrite
    them, proving the fallback actually ran. Removing the handler makes this test
    fail with the raw IntegrityError.
    """
    db_path = tmp_path / "townlight_311-intake-race.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    repository = ServiceRequestRepository(db_url=db_url)
    injector_engine = _wrap_engine_to_inject_after_precheck(
        repository,
        db_url,
        persistence.service_request_records,
        {
            "request_id": "sr-intake-race",
            "category": "stale",
            "description": "stale row written by the racing writer",
            "location": "Elsewhere",
            "intake_notes": ["stale"],
            "disclaimer": "stale disclaimer",
            "created_at": datetime.now(UTC),
            "updated_at": datetime.now(UTC),
        },
    )
    try:
        repository.create_request(
            request_id="sr-intake-race",
            category="street",
            description="blocked road hazard",
            location="5th Ave",
        )
        stored = repository.get_request("sr-intake-race")
        assert stored is not None
        assert stored.description == "blocked road hazard"
        assert stored.location == "5th Ave"
    finally:
        repository.engine.dispose()
        injector_engine.dispose()
        db_path.unlink(missing_ok=True)


def test_triage_insert_race_raises_duplicate_not_raw_error(tmp_path: Path) -> None:
    """A row appearing mid-race must surface as DuplicateTriageReviewError.

    Without the IntegrityError handler the raw database error would escape as a
    500; the handler translates it to the same 409 the pre-check raises. The
    second connection inserts the row between the pre-check SELECT and the
    INSERT, so the handler runs on every execution of this test.
    """
    db_path = tmp_path / "townlight_311-triage-race.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    repository = ServiceRequestRepository(db_url=db_url)
    injector_engine = _wrap_engine_to_inject_after_precheck(
        repository,
        db_url,
        persistence.triage_review_records,
        {
            "request_id": "sr-triage-race",
            "category": "stale",
            "priority": "low",
            "suggested_department": "Stale Dept",
            "reasons": ["stale"],
            "staff_review_required": False,
            "disclaimer": "stale disclaimer",
            "created_at": datetime.now(UTC),
        },
    )
    try:
        with pytest.raises(DuplicateTriageReviewError):
            repository.create_triage_review(
                request_id="sr-triage-race",
                category="street",
                description="blocked road hazard",
                location="5th Ave",
            )
    finally:
        repository.engine.dispose()
        injector_engine.dispose()
        db_path.unlink(missing_ok=True)


def test_persistence_routes_return_503_when_staff_key_not_configured(
    monkeypatch, tmp_path: Path
) -> None:
    """With a DB URL set but no TOWNLIGHT_311_STAFF_API_KEY, routes return 503.

    The staff_key_gate in townlight_core.auth raises 503 ("Staff API key auth is
    not configured.") when the env var is missing, before checking the role or key
    headers. This is safe (no data leaks) but breaks an old keyless deployment
    silently, so the docs and a test cover it.
    """
    db_path = tmp_path / "townlight_311-nokey.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("CIVIC311_REQUEST_DB_URL", db_url)
    monkeypatch.delenv("TOWNLIGHT_311_STAFF_API_KEY", raising=False)
    _dispose_request_repository()
    try:
        payload = {
            "request_id": "sr-nokey",
            "category": "street",
            "description": "blocked road hazard",
            "location": "5th Ave",
        }
        for method, path, body in (
            ("POST", "/api/v1/townlight_311/intake", payload),
            ("POST", "/api/v1/townlight_311/triage", payload),
            ("GET", "/api/v1/townlight_311/intake/sr-nokey", None),
            ("GET", "/api/v1/townlight_311/triage/sr-nokey", None),
        ):
            response = client.request(method, path, headers=STAFF_HEADERS, json=body)
            assert response.status_code == 503, (method, path, response.text)
            detail = response.json()["detail"]
            assert detail["message"] == "Staff API key auth is not configured."
            assert "TOWNLIGHT_311_STAFF_API_KEY" in detail["fix"]
    finally:
        _dispose_request_repository()
        monkeypatch.delenv("CIVIC311_REQUEST_DB_URL", raising=False)
