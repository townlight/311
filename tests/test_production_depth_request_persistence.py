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


class _AlreadyExistsError(sa.exc.DatabaseError):
    """Stand-in for the driver error a losing process gets on a create race.

    The retry in persistence.py keys on the words "already exists" in the error
    text, so the test has to produce an error whose text carries them. Building a
    real driver error needs a live PostgreSQL server, which CI does not run, so
    the message is supplied directly.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, {}, None)
        # DBAPIError rewrites args, so keep the text we asked for.
        self._message = message

    def __str__(self) -> str:
        return self._message


def test_schema_creation_retries_when_another_process_wins(
    tmp_path: Path, monkeypatch
) -> None:
    """A first open that loses the create race must retry instead of failing.

    Several processes opening the same database can both see the schema as
    missing and race to create it; the loser gets "already exists". The retry in
    _create_schema_with_retry is the only thing between that loser and a 500 on
    the first request. CI runs on SQLite only, so nothing else exercises the
    retry: this test makes metadata.create_all fail once with the race error and
    requires the repository to come up anyway. Remove the retry and this test
    fails on the first call.
    """
    db_path = tmp_path / "townlight_311-schema-race.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    real_create_all = persistence.metadata.create_all
    calls = {"count": 0}

    def flaky_create_all(engine, *args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise _AlreadyExistsError(
                'psycopg2.errors.DuplicateTableError: relation "service_request_records" '
                "already exists"
            )
        return real_create_all(engine, *args, **kwargs)

    monkeypatch.setattr(persistence.metadata, "create_all", flaky_create_all)
    repository = ServiceRequestRepository(db_url=db_url)
    try:
        assert calls["count"] == 2, f"Expected one retry, got {calls['count']} call(s)"
        repository.create_request(
            request_id="sr-schema-race",
            category="street",
            description="blocked road hazard",
            location="5th Ave",
        )
        stored = repository.get_request("sr-schema-race")
        assert stored is not None
        assert stored.location == "5th Ave"
    finally:
        repository.engine.dispose()
        db_path.unlink(missing_ok=True)


class _AbortingConnection:
    """A connection that enforces PostgreSQL's abort-the-transaction rule.

    SQLite keeps accepting statements after one fails. PostgreSQL aborts the whole
    transaction and refuses everything until a ROLLBACK or a released SAVEPOINT.
    That difference is exactly what begin_nested() buys in create_request, and a
    SQLite-only test cannot see it. This wrapper reproduces the rule: after a
    failed statement every later statement is refused until a savepoint is
    released.
    """

    def __init__(self, inner) -> None:
        self._inner = inner
        self._aborted = False

    def __getattr__(self, name):
        return getattr(self._inner, name)

    @contextmanager
    def begin_nested(self):
        try:
            with self._inner.begin_nested() as nested:
                yield nested
        finally:
            # Both outcomes clear PostgreSQL's aborted-transaction state: a
            # released savepoint commits the work done inside it, and a rollback
            # to the savepoint undoes it. Either way the outer transaction is
            # usable again, which is what begin_nested() buys in create_request.
            self._aborted = False

    def execute(self, statement, *args, **kwargs):
        if self._aborted:
            raise _AlreadyExistsError(
                "current transaction is aborted, commands ignored until end of "
                "transaction block"
            )
        try:
            return self._inner.execute(statement, *args, **kwargs)
        except sa.exc.IntegrityError:
            self._aborted = True
            raise


class _AbortingEngine:
    def __init__(self, inner) -> None:
        self._inner = inner

    @contextmanager
    def begin(self):
        with self._inner.begin() as connection:
            yield _AbortingConnection(connection)

    def dispose(self) -> None:
        self._inner.dispose()


class _OnceFailingEngine:
    """An engine whose first statement fails with the create-race error.

    `pre_statement` runs on a non-SQLite dialect only, and CI runs on SQLite, so no
    other test ever reaches that line. This wrapper makes the first statement raise
    the error a losing process gets when two processes race to create the schema,
    then lets every later statement through.
    """

    def __init__(self, inner) -> None:
        self._inner = inner
        self.runs = {"count": 0}

    @contextmanager
    def begin(self):
        with self._inner.begin() as connection:
            yield _OnceFailingConnection(connection, self.runs)

    def dispose(self) -> None:
        self._inner.dispose()


class _OnceFailingConnection:
    def __init__(self, inner, runs) -> None:
        self._inner = inner
        self._runs = runs

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def execute(self, statement, *args, **kwargs):
        self._runs["count"] += 1
        if self._runs["count"] == 1:
            raise _AlreadyExistsError(
                'psycopg2.errors.DuplicateSchemaError: schema "townlight_311" already exists'
            )
        return self._inner.execute(statement, *args, **kwargs)


def test_schema_pre_statement_runs_inside_the_retry(tmp_path: Path, monkeypatch) -> None:
    """The PostgreSQL CREATE SCHEMA must sit inside the retried try, not beside it.

    CREATE SCHEMA IF NOT EXISTS is itself a check-then-create, so two processes can
    both decide to create the schema and one still gets a duplicate-schema error. The
    round 3 audit measured 4 of 40 three-process rounds failing on an empty PostgreSQL
    database while that statement sat inside the in-process lock but outside this
    retry; inside the retry, 0 of 40 failed.

    SQLite never runs the statement, so moving it back out of the retry would leave
    every other test passing. This test moves the statement through the retry directly
    and requires it to run twice: once to lose the race, once to succeed.
    """
    db_path = tmp_path / "townlight_311-prestatement.db"
    inner = sa.create_engine(f"sqlite+pysqlite:///{db_path.as_posix()}", future=True)
    engine = _OnceFailingEngine(inner)
    # Isolate the statement under test: only the pre_statement retry is in scope.
    monkeypatch.setattr(persistence.metadata, "create_all", lambda eng, *a, **k: None)
    try:
        persistence._create_schema_with_retry(
            engine, pre_statement="SELECT 1"
        )
        assert engine.runs["count"] == 2, (
            f"Expected the schema statement to run twice, got {engine.runs['count']}"
        )
    finally:
        engine.dispose()
        db_path.unlink(missing_ok=True)


class _NonSqliteDialect:
    """The dialect name a PostgreSQL deployment reports."""

    name = "postgresql"


class _RecordingConnection:
    def __init__(self, inner, engine) -> None:
        self._inner = inner
        self._engine = engine

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def execute(self, statement, *args, **kwargs):
        sql = str(statement)
        self._engine.statements.append(sql)
        self._engine.order.append("pre_statement")
        self._engine.runs["count"] += 1
        if self._engine.runs["count"] == 1:
            # Lose the create race once. CREATE SCHEMA IF NOT EXISTS is itself a
            # check-then-create, so a constructor that sends the statement beside
            # the retry helper instead of inside it gets no second chance here and
            # records the statement once; the correct code records it twice.
            raise _AlreadyExistsError(
                'psycopg2.errors.DuplicateSchemaError: '
                'schema "townlight_311" already exists'
            )
        if "SCHEMA" in sql.upper():
            # SQLite cannot create a schema, so the statement is recorded, not run.
            # What is under test is that the constructor sends it at all.
            return None
        return self._inner.execute(statement, *args, **kwargs)


class _RecordingNonSqliteEngine:
    """A real SQLite engine that reports a non-SQLite dialect and records what it sends.

    ServiceRequestRepository only builds the CREATE SCHEMA pre-statement when the
    dialect is not SQLite, so on the SQLite database every other test uses that
    line never runs. This wrapper keeps a real engine underneath, so any statement
    SQLite can run really runs, while reporting the dialect a PostgreSQL deployment
    reports and recording every statement and ordering the constructor produces.

    It also fails the first statement with the duplicate-schema error a losing
    process gets on a create race, so the constructor has to send CREATE SCHEMA
    through the retry helper rather than once beside it.
    """

    def __init__(self, inner) -> None:
        self._inner = inner
        self.dialect = _NonSqliteDialect()
        self.statements: list[str] = []
        self.order: list[str] = []
        # Shared with every connection this engine hands out, so the count survives
        # the rollback that the lost race causes.
        self.runs = {"count": 0}

    @contextmanager
    def begin(self):
        with self._inner.begin() as connection:
            yield _RecordingConnection(connection, self)

    def execution_options(self, **kwargs):
        return self

    def dispose(self) -> None:
        self._inner.dispose()


def test_repository_sends_create_schema_on_a_non_sqlite_dialect(
    tmp_path: Path, monkeypatch
) -> None:
    """A PostgreSQL deployment must be sent CREATE SCHEMA before its tables.

    The round 5 audit deleted the pre-statement assignment from the repository
    constructor and all 14 persistence tests still passed, because the dialect gate
    keeps that line out of reach on SQLite. On a fresh PostgreSQL database every
    open then failed with `schema "townlight_311" does not exist`. The earlier test
    in this file proves the statement survives the retry; this one proves the
    constructor actually sends it, which is the line that was untested.

    The engine loses the create race once, so the statement is expected twice: once
    to lose, once to succeed. The round 6 audit moved the statement out of the retry
    and found every persistence test still passing, because a single send satisfies
    a single-send assertion. Two sends is what only the retried code produces.
    """
    db_path = tmp_path / "townlight_311-schema-prestatement.db"
    inner = sa.create_engine(f"sqlite+pysqlite:///{db_path.as_posix()}", future=True)
    engine = _RecordingNonSqliteEngine(inner)

    def record_create_all(target_engine, *args, **kwargs) -> None:
        engine.order.append("create_all")

    # The tables belong to the translated schema, so create_all is out of scope here;
    # only the pre-statement and its position relative to create_all are under test.
    monkeypatch.setattr(persistence.metadata, "create_all", record_create_all)
    try:
        ServiceRequestRepository(engine=engine)
    finally:
        engine.dispose()
        db_path.unlink(missing_ok=True)

    _schema = "CREATE SCHEMA IF NOT EXISTS townlight_311"
    assert engine.statements == [_schema, _schema], engine.statements
    assert engine.order == ["pre_statement", "pre_statement", "create_all"], engine.order


def test_intake_fallback_survives_a_poisoned_transaction(tmp_path: Path) -> None:
    """The intake UPDATE fallback must run on a live transaction, not a dead one.

    On PostgreSQL the losing INSERT aborts the whole transaction, so an UPDATE run
    straight after it would itself be refused and the caller would still get a 500.
    begin_nested() runs the INSERT inside a SAVEPOINT, so rolling back to the
    savepoint leaves the outer transaction usable for the fallback UPDATE.

    This test layers PostgreSQL's abort rule on top of the deterministic
    mid-race injector: the row always appears between the pre-check SELECT and the
    INSERT, and the connection then refuses every statement until a savepoint is
    released. Remove begin_nested() from persistence.py and the fallback UPDATE is
    refused, so this test fails.
    """
    db_path = tmp_path / "townlight_311-poisoned.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    repository = ServiceRequestRepository(db_url=db_url)
    injector_engine = _wrap_engine_to_inject_after_precheck(
        repository,
        db_url,
        persistence.service_request_records,
        {
            "request_id": "sr-poisoned",
            "category": "stale",
            "description": "stale row written by the racing writer",
            "location": "Elsewhere",
            "intake_notes": ["stale"],
            "disclaimer": "stale disclaimer",
            "created_at": datetime.now(UTC),
            "updated_at": datetime.now(UTC),
        },
    )
    repository.engine = _AbortingEngine(repository.engine)
    try:
        repository.create_request(
            request_id="sr-poisoned",
            category="street",
            description="blocked road hazard",
            location="5th Ave",
        )
        stored = repository.get_request("sr-poisoned")
        assert stored is not None
        assert stored.description == "blocked road hazard"
        assert stored.location == "5th Ave"
    finally:
        repository.engine.dispose()
        injector_engine.dispose()
        db_path.unlink(missing_ok=True)