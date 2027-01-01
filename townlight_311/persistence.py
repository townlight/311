from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock

import sqlalchemy as sa
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import IntegrityError

from townlight_311.request_intake import ServiceRequestIntake, create_service_request_stub
from townlight_311.triage import suggest_triage

metadata = sa.MetaData()

# Guards metadata.create_all (and the PostgreSQL CREATE SCHEMA) against two
# threads building the schema on the same database file at once. Without it, a
# concurrent first request can raise "table ... already exists" (a 500) instead
# of creating the table once. The lock is per-process only; _create_schema_with_retry
# below covers the cross-process version of the same race, for the schema and the
# tables alike.
_SCHEMA_INIT_LOCK = Lock()

service_request_records = sa.Table(
    "service_request_records",
    metadata,
    sa.Column("request_id", sa.String(160), primary_key=True),
    sa.Column("category", sa.String(255), nullable=False),
    sa.Column("description", sa.Text(), nullable=False),
    sa.Column("location", sa.String(500), nullable=False),
    sa.Column("intake_notes", sa.JSON(), nullable=False),
    sa.Column("disclaimer", sa.Text(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    schema="townlight_311",
)

triage_review_records = sa.Table(
    "triage_review_records",
    metadata,
    sa.Column("request_id", sa.String(160), primary_key=True),
    sa.Column("category", sa.String(255), nullable=False),
    sa.Column("priority", sa.String(120), nullable=False),
    sa.Column("suggested_department", sa.String(255), nullable=False),
    sa.Column("reasons", sa.JSON(), nullable=False),
    sa.Column("staff_review_required", sa.Boolean(), nullable=False),
    sa.Column("disclaimer", sa.Text(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    schema="townlight_311",
)


@dataclass(frozen=True)
class StoredTriageReview:
    request_id: str
    category: str
    priority: str
    suggested_department: str
    reasons: tuple[str, ...]
    staff_review_required: bool
    disclaimer: str
    created_at: datetime


class DuplicateTriageReviewError(ValueError):
    """Raised when a triage review already exists for the requested request_id."""

    def __init__(self, request_id: str) -> None:
        super().__init__(f"Triage review already exists for request_id {request_id!r}.")
        self.request_id = request_id


def _create_schema_with_retry(engine: Engine, *, pre_statement: str | None = None) -> None:
    """Create the schema and tables, retrying when another process wins the race.

    _SCHEMA_INIT_LOCK only serialises threads inside one process. When several
    processes open the same database at once, two of them can both see the schema
    or a table as missing and race to create it; the loser gets "already exists".
    Retrying re-runs the statements, whose check-first pass now finds what the
    winning process created, so the first open succeeds either way.

    `pre_statement` runs inside the same retried try as metadata.create_all on
    purpose. CREATE SCHEMA IF NOT EXISTS is itself a check-then-create, so two
    concurrent transactions can both decide to create it and one still gets a
    duplicate-schema error: the round 3 audit measured 4 of 40 three-process
    rounds failing on an empty PostgreSQL database while the statement sat inside
    the lock but outside this retry. Inside the retry, 0 of 40 failed.
    """
    for attempt in range(3):
        try:
            if pre_statement is not None:
                with engine.begin() as connection:
                    connection.execute(sa.text(pre_statement))
            metadata.create_all(engine)
            return
        except sa.exc.DatabaseError as exc:
            if "already exists" not in str(exc).lower() or attempt == 2:
                raise


class ServiceRequestRepository:
    """SQLAlchemy-backed resident service request and triage-review records."""

    def __init__(self, *, db_url: str | None = None, engine: Engine | None = None) -> None:
        base_engine = engine or create_engine(db_url or "sqlite+pysqlite:///:memory:", future=True)
        if base_engine.dialect.name == "sqlite":
            self.engine = base_engine.execution_options(schema_translate_map={"townlight_311": None})
        else:
            self.engine = base_engine
        with _SCHEMA_INIT_LOCK:
            # CREATE SCHEMA belongs in the retry, not just the lock: the round 2
            # audit measured 10 of 60 concurrent first opens failing on Postgres
            # while it sat outside the lock, and round 3 measured 4 of 40
            # three-process rounds still failing while it sat inside the lock but
            # outside the retry.
            pre_statement = None
            if base_engine.dialect.name != "sqlite":
                pre_statement = "CREATE SCHEMA IF NOT EXISTS townlight_311"
            _create_schema_with_retry(self.engine, pre_statement=pre_statement)

    def create_request(
        self, *, request_id: str, category: str, description: str, location: str
    ) -> ServiceRequestIntake:
        intake = create_service_request_stub(
            request_id=request_id,
            category=category,
            description=description,
            location=location,
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            exists = connection.execute(
                sa.select(service_request_records.c.request_id).where(
                    service_request_records.c.request_id == intake.request_id
                )
            ).first()
            values = {
                "request_id": intake.request_id,
                "category": intake.category,
                "description": intake.description,
                "location": intake.location,
                "intake_notes": list(intake.intake_notes),
                "disclaimer": intake.disclaimer,
                "updated_at": now,
            }
            if exists is None:
                try:
                    with connection.begin_nested():
                        connection.execute(service_request_records.insert().values(**values, created_at=now))
                except IntegrityError:
                    # Another writer inserted this request_id between the check above
                    # and this insert (a double-click, or two workers on one request).
                    # Fall back to the update so the caller still gets a 200 instead of
                    # a 500 from the raw database error.
                    connection.execute(
                        service_request_records.update()
                        .where(service_request_records.c.request_id == intake.request_id)
                        .values(**values)
                    )
            else:
                connection.execute(
                    service_request_records.update()
                    .where(service_request_records.c.request_id == intake.request_id)
                    .values(**values)
                )
        return intake

    def get_request(self, request_id: str) -> ServiceRequestIntake | None:
        with self.engine.begin() as connection:
            row = connection.execute(
                sa.select(service_request_records).where(
                    service_request_records.c.request_id == request_id
                )
            ).mappings().first()
        if row is None:
            return None
        return _row_to_request(row)

    def create_triage_review(
        self, *, request_id: str, category: str, description: str, location: str
    ) -> StoredTriageReview:
        triage = suggest_triage(category=category, description=description, location=location)
        stored = StoredTriageReview(
            request_id=request_id.strip() or "unassigned-request",
            category=triage.category,
            priority=triage.priority,
            suggested_department=triage.suggested_department,
            reasons=triage.reasons,
            staff_review_required=triage.staff_review_required,
            disclaimer=triage.disclaimer,
            created_at=datetime.now(UTC),
        )
        with self.engine.begin() as connection:
            exists = connection.execute(
                sa.select(triage_review_records.c.request_id).where(
                    triage_review_records.c.request_id == stored.request_id
                )
            ).first()
            if exists is not None:
                raise DuplicateTriageReviewError(stored.request_id)
            try:
                connection.execute(
                    triage_review_records.insert().values(
                        request_id=stored.request_id,
                        category=stored.category,
                        priority=stored.priority,
                        suggested_department=stored.suggested_department,
                        reasons=list(stored.reasons),
                        staff_review_required=stored.staff_review_required,
                        disclaimer=stored.disclaimer,
                        created_at=stored.created_at,
                    )
                )
            except IntegrityError:
                # The pre-check above and this insert are not atomic. When a second
                # writer wins the race the database raises the unique-constraint error
                # instead; translate it to the same 409 the pre-check produces so a
                # double-click can never surface a 500.
                raise DuplicateTriageReviewError(stored.request_id) from None
        return stored

    def get_triage_review(self, request_id: str) -> StoredTriageReview | None:
        with self.engine.begin() as connection:
            row = connection.execute(
                sa.select(triage_review_records).where(triage_review_records.c.request_id == request_id)
            ).mappings().first()
        if row is None:
            return None
        return _row_to_triage(row)


def _row_to_request(row: object) -> ServiceRequestIntake:
    data = dict(row)
    return ServiceRequestIntake(
        request_id=data["request_id"],
        category=data["category"],
        description=data["description"],
        location=data["location"],
        intake_notes=tuple(data["intake_notes"]),
        disclaimer=data["disclaimer"],
    )


def _row_to_triage(row: object) -> StoredTriageReview:
    data = dict(row)
    return StoredTriageReview(
        request_id=data["request_id"],
        category=data["category"],
        priority=data["priority"],
        suggested_department=data["suggested_department"],
        reasons=tuple(data["reasons"]),
        staff_review_required=data["staff_review_required"],
        disclaimer=data["disclaimer"],
        created_at=data["created_at"],
    )
