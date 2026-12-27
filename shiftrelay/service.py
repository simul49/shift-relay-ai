from sqlalchemy import select
from sqlalchemy.orm import Session

from .analysis import analyze, stop_trends
from .config import Settings
from .database import Database, Event, Shift, now_ms
from .intake import interpret
from .safety import hazard_in, incident_log
from .schemas import HazardSignal, IncidentReport, IncidentUpdate, Note, Reading, Review, SignOff


class Problem(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def current(session: Session, workspace_id: int) -> Shift:
    shift = session.scalar(
        select(Shift)
        .where(Shift.workspace_id == workspace_id, Shift.active.is_(True))
        .with_for_update()
    )
    if shift is None:
        raise Problem("The active shift changed. Refresh and try again.")
    return shift


def snapshot(db: Session, shift: Shift, settings: Settings, now: int) -> dict:
    previous = db.scalar(
        select(Shift.report)
        .where(Shift.workspace_id == shift.workspace_id, Shift.id < shift.id)
        .order_by(Shift.id.desc())
        .limit(1)
    )
    carry = []
    incoming = None
    if previous:
        carry = [
            item for line in previous["lines"] for item in (line["signal"], line["note"]) if item
        ]
        incoming = {k: previous[k] for k in ("id", "operator", "incoming", "message", "ended_at")}
        incoming["follow_ups"] = [
            {"line": line["id"], "text": line["review"]["text"]}
            for line in previous["lines"]
            if line["review"]
        ]

    events = [
        event.public()
        for event in db.scalars(
            select(Event)
            .where(Event.shift_id == shift.id)
            .order_by(Event.at.desc(), Event.id.desc())
        )
    ]
    result = analyze(shift.id, carry + events, now, settings.stale_minutes)
    incidents = incident_log(previous, events)
    return {
        "id": shift.id,
        "started_at": shift.started_at,
        "as_of": now,
        "events": events,
        "previous": incoming,
        "incidents": incidents,
        "stop_trends": stop_trends(previous, events, now, settings.stale_minutes),
        "unacknowledged": sum(not item["ack"] for item in incidents),
        **result,
    }


def save_operator_text(db: Session, event: Event) -> dict:
    """Save the operator's original words and a linked warning atomically."""
    db.add(event)
    db.flush()
    category = hazard_in(event.text or "")
    if category:
        warning = Event(
            shift_id=event.shift_id,
            line=event.line,
            at=event.at,
            kind="incident",
            source=event.kind,
            method=category,
            text=event.text,
            reference=str(event.id),
            event_key=f"incident:text:{event.id}",
            operator=event.operator,
            language=event.language,
        )
        db.add(warning)
        db.flush()
        return {**event.public(), "incident_id": warning.id}
    return event.public()


class Station:
    def __init__(self, settings: Settings, database: Database, workspace_id: int):
        self.settings = settings
        self.database = database
        self.workspace_id = workspace_id

    def board(self) -> dict:
        with self.database.transaction() as db:
            return snapshot(db, current(db, self.workspace_id), self.settings, now_ms())

    def note(self, note: Note) -> dict:
        # Do model work outside the transaction. Never hold a write lock across HTTP.
        claim, method = (
            interpret(note, self.settings) if note.claim == "auto" else (note.claim, "operator")
        )
        if note.claim == "auto" and note.preview_state and note.preview_state != claim:
            raise Problem("The detected state changed. Select the correct state before saving.")
        with self.database.transaction(write=True) as db:
            shift = current(db, self.workspace_id)
            if shift.id != note.shift_id:
                raise Problem("A new shift started. Check your note before saving it again.")
            event = Event(
                shift_id=shift.id,
                kind="note",
                line=note.line,
                at=now_ms(),
                operator=note.operator,
                text=note.text,
                language=note.language,
                state=claim,
                method=method,
                source=note.source,
            )
            return save_operator_text(db, event)

    def report_incident(self, data: IncidentReport | HazardSignal) -> dict:
        """Log an observation. The only side effect is a local database write."""
        sensor = isinstance(data, HazardSignal)
        source = "mqtt" if sensor else "manual"
        key = f"{self.workspace_id}:incident:{source}:{data.event_id}"
        with self.database.transaction(write=True) as db:
            shift = current(db, self.workspace_id)
            now = now_ms()
            at = int(data.observed_at.timestamp() * 1000) if sensor else now
            found = db.scalar(select(Event).where(Event.event_key == key))
            if found:
                if (
                    found.line != data.line
                    or found.method != data.category
                    or found.text != data.text
                    or (sensor and found.at != at)
                    or (not sensor and found.operator != data.operator)
                ):
                    raise Problem("The incident ID already belongs to another observation.")
                return {"event": found.public(), "duplicate": True}
            if sensor and not shift.started_at <= at <= now:
                raise Problem("The hazard observation is outside this shift.", 422)
            event = Event(
                shift_id=shift.id,
                line=data.line,
                kind="incident",
                source=source,
                method=data.category,
                text=data.text,
                at=at,
                event_key=key,
                operator=None if sensor else data.operator,
            )
            db.add(event)
            db.flush()
            return {"event": event.public(), "duplicate": False}

    def update_incident(self, report_id: int, data: IncidentUpdate) -> dict:
        with self.database.transaction(write=True) as db:
            shift = current(db, self.workspace_id)
            now = now_ms()
            board = snapshot(db, shift, self.settings, now)
            item = next((i for i in board["incidents"] if i["report"]["id"] == report_id), None)
            if item is None:
                raise Problem("This incident is not in the active log.", 404)
            if item["close"] or (data.action == "ack" and item["ack"]):
                raise Problem("This record changed. Check the latest incident log.")
            if data.action == "close" and not item["ack"]:
                raise Problem("Acknowledge the incident and record the follow-up before closure.")
            event = Event(
                shift_id=shift.id,
                kind=data.action,
                reference=str(report_id),
                at=now,
                source="operator",
                operator=data.operator,
                text=data.text,
                method=item["report"]["method"],
                line=item["report"]["line"],
                event_key=f"incident:{data.action}:{report_id}",
            )
            db.add(event)
            db.flush()
            return event.public()

    def reading(self, reading: Reading, source: str, operator: str | None = None) -> dict:
        with self.database.transaction(write=True) as db:
            shift = current(db, self.workspace_id)
            now = now_ms()
            observed = int(reading.observed_at.timestamp() * 1000) if reading.observed_at else now
            key = f"{self.workspace_id}:{source}:{reading.event_id}"
            found = db.scalar(select(Event).where(Event.event_key == key))
            if found:
                if (
                    found.line != reading.line
                    or found.state != reading.state
                    or found.operator != operator
                    or (reading.observed_at and found.at != observed)
                ):
                    raise Problem("This event ID is already used by a different reading.")
                return {"event": found.public(), "duplicate": True}
            if observed > now:
                raise Problem("The reading is dated in the future. Check the source clock.", 422)
            if observed < shift.started_at:
                raise Problem("The reading predates the active shift.", 422)
            event = Event(
                shift_id=shift.id,
                kind="signal",
                operator=operator,
                line=reading.line,
                at=observed,
                state=reading.state,
                event_key=key,
                source=source,
            )
            db.add(event)
            db.flush()
            return {"event": event.public(), "duplicate": False}

    def review(self, data: Review) -> dict:
        with self.database.transaction(write=True) as db:
            shift = current(db, self.workspace_id)
            now = now_ms()
            board = snapshot(db, shift, self.settings, now)
            line = next(item for item in board["lines"] if item["id"] == data.line)
            if line["reference"] != data.reference or line["code"] == "clear":
                raise Problem("The evidence changed. Check the latest note and reading first.")
            if line["review"]:
                raise Problem("Someone already reviewed this item. Refresh to see their note.")
            event = Event(
                shift_id=shift.id,
                kind="review",
                line=data.line,
                at=now,
                operator=data.operator,
                text=data.text,
                reference=data.reference,
                source="operator",
            )
            return save_operator_text(db, event)

    def sign_off(self, data: SignOff) -> dict:
        with self.database.transaction(write=True) as db:
            shift = current(db, self.workspace_id)
            now = now_ms()
            board = snapshot(db, shift, self.settings, now)
            if data.revision != board["revision"]:
                raise Problem(
                    "The shift changed after the preview. Read the new report before signing."
                )
            if board["unacknowledged"]:
                raise Problem(
                    "Acknowledge every new incident and record a follow-up before signing."
                )
            if board["pending"]:
                raise Problem("Review every flagged line and leave a follow-up before signing.")
            # Freeze the exact evidence. The next shift can never edit or overwrite this report.
            report = {**board, "ended_at": now, **data.model_dump(), "demo": self.settings.demo}
            shift.active = None
            shift.ended_at = now
            shift.report = report
            db.flush()
            db.add(Shift(workspace_id=self.workspace_id, started_at=now, active=True))
            return report

    def history(self) -> list:
        with self.database.transaction() as db:
            rows = db.scalars(
                select(Shift)
                .where(Shift.workspace_id == self.workspace_id, Shift.ended_at.is_not(None))
                .order_by(Shift.id.desc())
            )
            return [
                {
                    **{
                        key: row.report[key]
                        for key in (
                            "id",
                            "started_at",
                            "ended_at",
                            "operator",
                            "incoming",
                            "language",
                            "demo",
                        )
                    },
                    "flag_count": sum(item["code"] != "clear" for item in row.report["lines"]),
                }
                for row in rows
            ]

    def report(self, shift_id: int) -> dict:
        with self.database.transaction() as db:
            shift = db.scalar(
                select(Shift).where(Shift.id == shift_id, Shift.workspace_id == self.workspace_id)
            )
            if not shift or not shift.report:
                raise Problem("Signed handover not found.", 404)
            return shift.report
