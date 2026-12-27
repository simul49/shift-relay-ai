"""Account and workspace records. Legacy single-workstation tables stay isolated."""

import secrets
import time
from contextlib import contextmanager
from threading import RLock

from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool


def now_ms() -> int:
    return time.time_ns() // 1_000_000


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "relay_users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    password_hash: Mapped[str]
    recovery_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[int] = mapped_column(BigInteger, default=now_ms)


class Workspace(Base):
    __tablename__ = "relay_workspaces"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    owner_id: Mapped[int] = mapped_column(ForeignKey("relay_users.id"), index=True)
    topic: Mapped[str] = mapped_column(
        String(32), unique=True, default=lambda: secrets.token_hex(12)
    )
    demo: Mapped[bool]
    site_contact: Mapped[str] = mapped_column(String(140), default="")
    created_at: Mapped[int] = mapped_column(BigInteger, default=now_ms)


class Membership(Base):
    __tablename__ = "relay_memberships"
    user_id: Mapped[int] = mapped_column(ForeignKey("relay_users.id"), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("relay_workspaces.id"), primary_key=True, index=True
    )
    joined_at: Mapped[int] = mapped_column(BigInteger, default=now_ms)


class Login(Base):
    __tablename__ = "relay_sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("relay_users.id"), index=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("relay_workspaces.id"), index=True)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class Invitation(Base):
    __tablename__ = "relay_invitations"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("relay_workspaces.id"), index=True)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class ModelUsage(Base):
    __tablename__ = "relay_model_usage"
    day: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("relay_users.id"), primary_key=True)
    requests: Mapped[int] = mapped_column(default=0)


class Shift(Base):
    __tablename__ = "relay_shifts"
    __table_args__ = (UniqueConstraint("workspace_id", "active"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("relay_workspaces.id"), index=True)
    started_at: Mapped[int] = mapped_column(BigInteger)
    ended_at: Mapped[int | None] = mapped_column(BigInteger)
    report: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # A unique nullable marker permits many closed shifts but only one active one.
    active: Mapped[bool | None]


class Event(Base):
    __tablename__ = "relay_events"
    __table_args__ = (
        Index("ix_relay_shift_id_event_id", "shift_id", "id"),
        Index("ix_relay_shift_time", "shift_id", "at", "id"),
        Index("ix_relay_line_kind_time", "line", "kind", "at", "id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("relay_shifts.id"))
    line: Mapped[int]
    at: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))
    state: Mapped[str | None] = mapped_column(String(16))
    text: Mapped[str | None]
    operator: Mapped[str | None]
    language: Mapped[str | None] = mapped_column(String(2))
    method: Mapped[str | None]
    reference: Mapped[str | None]
    event_key: Mapped[str | None] = mapped_column(unique=True)

    def public(self) -> dict:
        return {
            k: getattr(self, k)
            for k in (
                "id",
                "shift_id",
                "line",
                "at",
                "kind",
                "source",
                "state",
                "text",
                "operator",
                "language",
                "method",
                "reference",
            )
        }


class Database:
    def __init__(self, url: str):
        options = {}
        if url.startswith("sqlite"):
            options["connect_args"] = {"check_same_thread": False, "timeout": 15}
            if url.endswith(":memory:") or url == "sqlite://":
                options["poolclass"] = StaticPool
        self.engine = create_engine(url, pool_pre_ping=True, hide_parameters=True, **options)
        if self.engine.dialect.name == "sqlite":

            @event.listens_for(self.engine, "connect")
            def set_sqlite_flags(conn, _):
                conn.execute("PRAGMA foreign_keys=ON")

        # One API process owns MQTT and serializes snapshot changes and daily quota reservations.
        self.lock = RLock()

    @contextmanager
    def transaction(self, *, write=False):
        with self.lock, Session(self.engine, expire_on_commit=False) as session, session.begin():
            if write and self.engine.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session

    def initialize(self):
        Base.metadata.create_all(self.engine)

    def close(self):
        self.engine.dispose()


def create_workspace(
    db: Session, user: User, name: str, demo: bool, site_contact: str = ""
) -> Workspace:
    room = Workspace(owner_id=user.id, name=name, demo=demo, site_contact=site_contact)
    db.add(room)
    db.flush()
    db.add(Membership(user_id=user.id, workspace_id=room.id))
    now = now_ms()
    shift = Shift(workspace_id=room.id, started_at=now - (185 * 60_000 if demo else 0), active=True)
    db.add(shift)
    db.flush()
    if demo:
        seed(db, shift.id, now)
    return room


def seed(db: Session, shift_id: int, now: int):
    """Synthetic examples. No generated readings are accepted as equipment commands."""

    def reading(age, line, state):
        db.add(
            Event(
                shift_id=shift_id,
                at=now - age * 60_000,
                line=line,
                kind="signal",
                source="demo",
                state=state,
            )
        )

    def note(age, line, operator, language, text, claim):
        db.add(
            Event(
                shift_id=shift_id,
                at=now - age * 60_000,
                line=line,
                kind="note",
                source="typed",
                state=claim,
                method="operator",
                operator=operator,
                language=language,
                text=text,
            )
        )

    for line in range(1, 5):
        reading(180 - line, line, "running")
    reading(115, 3, "stopped")
    reading(94, 2, "idle")
    reading(78, 2, "running")
    reading(51, 3, "running")
    note(37, 4, "Lin Wei", "zh", "托盘已更换，四号线运行正常。", "running")
    note(29, 2, "Nadia Khan", "en", "Waiting for a new label roll. The line is idle.", "idle")
    reading(26, 2, "idle")
    note(18, 3, "Rafi Ahmed", "bn", "জ্যাম সরানো হয়েছে। লাইন ৩ আবার চলছে।", "running")
    reading(14, 4, "running")
    reading(9, 3, "stopped")
    note(5, 1, "Nadia Khan", "en", "Fill check complete. Line 1 is running normally.", "running")
    reading(2, 1, "running")
