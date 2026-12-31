from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from townlight_311.main import _dispose_request_repository, app
from townlight_311.persistence import ServiceRequestRepository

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
