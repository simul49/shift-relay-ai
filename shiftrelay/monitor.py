"""Observe every configured line while the API runs, even without a dashboard."""

import logging
from collections import deque
from threading import Event, Lock, Thread

from sqlalchemy import select

from .analysis import MINUTE
from .config import Settings
from .database import Database, Shift, Workspace, now_ms
from .database import Event as Record
from .mqtt import Subscriber
from .service import Station

logger = logging.getLogger(__name__)
INTERVAL_SECONDS = 5


def next_transition(board: dict, stale_minutes: int) -> int:
    """The first time a flag can change without a new event or broker transition."""
    now = board["as_of"]
    candidates = []
    for line in board["lines"]:
        if line["signal"]:
            candidates.append(line["signal"]["at"] + stale_minutes * MINUTE)
        trend = board["stop_trends"][str(line["id"])]
        if trend["since"]:
            candidates.append(trend["since"]["at"] + 15 * MINUTE)
        candidates.extend(e["at"] + 30 * MINUTE + 1 for e in trend["recent"])
    return min((at for at in candidates if at > now), default=now + 60 * MINUTE)


def scan(board: dict, broker: str, demo: bool) -> dict:
    """State changes, not repeated stopped samples, count as new stoppages."""
    now = board["as_of"]
    alerts = []
    if broker != "connected" and (broker != "disabled" or not demo):
        alerts.append({"line": 0, "kind": "broker", "count": 1, "event_ids": []})
    for item in board["incidents"]:
        if not item["close"]:
            report = item["report"]
            alerts.append(
                {
                    "line": report["line"],
                    "kind": "acknowledged" if item["ack"] else "incident",
                    "count": 1,
                    "event_ids": [report["id"]],
                }
            )
    for item in sorted(board["lines"], key=lambda item: item["rank"]):
        number = item["id"]
        if item["code"] != "clear":
            refs = [e["id"] for e in (item["signal"], item["note"]) if e]
            alerts.append({"line": number, "kind": item["code"], "count": 1, "event_ids": refs})
        trend = board["stop_trends"][str(number)]
        stops = trend["recent"]
        if len(stops) >= 3:
            alerts.append(
                {
                    "line": number,
                    "kind": "repeat",
                    "count": len(stops),
                    "event_ids": [e["id"] for e in stops],
                }
            )
        since = trend["since"]
        if item["state"] == "stopped" and since and now - since["at"] >= 15 * MINUTE:
            alerts.append(
                {"line": number, "kind": "extended", "count": 1, "event_ids": [since["id"]]}
            )
    return {
        "checked_at": now,
        "interval_seconds": INTERVAL_SECONDS,
        "broker": broker,
        "fresh": sum(item["state"] != "unknown" for item in board["lines"]),
        "mqtt_fresh": sum(
            item["state"] != "unknown" and item["signal"]["source"] == "mqtt"
            for item in board["lines"]
        ),
        "total": len(board["lines"]),
        "alerts": alerts,
    }


class FloorMonitor:
    """The change history is transient. Only the incident and shift records persist."""

    def __init__(self, station: Station, subscriber: Subscriber):
        self.station = station
        self.subscriber = subscriber
        self._lock = Lock()
        self._changes = deque(maxlen=30)
        self._previous: set | None = None
        self._last_scan = 0
        self._last_background = 0
        self._failure = False
        self._marker = None
        self._refresh_after = 0
        self._scan_lock = Lock()

    def inspect(self, board: dict, *, background: bool = False) -> dict:
        demo = self.station.settings.demo
        observation = scan(board, "disabled" if demo else self.subscriber.status, demo)
        current = {
            (
                a["line"],
                a["kind"],
                a["event_ids"][0] if a["kind"] in {"incident", "acknowledged"} else 0,
            )
            for a in observation["alerts"]
        }
        with self._lock:
            if background:
                self._last_background = observation["checked_at"]
                self._failure = False
            observation["last_background_check"] = self._last_background
            observation["background_ok"] = (
                not self._failure
                and observation["checked_at"] - self._last_background <= INTERVAL_SECONDS * 3000
            )
            if observation["checked_at"] >= self._last_scan:
                if self._previous is not None:
                    for line, kind, report in sorted(current ^ self._previous):
                        self._changes.appendleft(
                            {
                                "line": line,
                                "kind": kind,
                                "at": observation["checked_at"],
                                "active": (line, kind, report) in current,
                                "report_id": report or None,
                            }
                        )
                self._previous = current
                self._last_scan = observation["checked_at"]
            observation["changes"] = list(self._changes)
        return observation

    def check(self, shift_id=None, event_id=None):
        # The event stream is append-only. A poll can certify an unchanged workspace
        # without fetching its notes, running LangGraph or retaining its full snapshot.
        with self._scan_lock:
            now = now_ms()
            broker = "disabled" if self.station.settings.demo else self.subscriber.status
            with self._lock:
                if (
                    not self._failure
                    and self._marker == (shift_id, event_id, broker)
                    and self._last_background <= now < self._refresh_after
                ):
                    self._last_background = now
                    return
            try:
                board = self.station.board()
                watch = self.inspect(board, background=True)
                self._marker = (
                    board["id"],
                    max((e["id"] for e in board["events"]), default=None),
                    watch["broker"],
                )
                self._refresh_after = next_transition(board, self.station.settings.stale_minutes)
            except Exception:
                with self._lock:
                    self._failure = True
                logger.exception("A workspace scan failed. Retrying at the next interval.")


class MonitorPool:
    """A single worker scans live workspaces. Each has a separate change history."""

    def __init__(self, database: Database, settings: Settings, subscriber: Subscriber):
        self.database = database
        self.settings = settings
        self.subscriber = subscriber
        self._monitors: dict[int, FloorMonitor] = {}
        self._lock = Lock()
        self._stop = Event()

    def for_room(self, room: Workspace) -> FloorMonitor:
        with self._lock:
            monitor = self._monitors.get(room.id)
            if not monitor:
                config = self.settings.model_copy(update={"demo": room.demo})
                monitor = FloorMonitor(Station(config, self.database, room.id), self.subscriber)
                self._monitors[room.id] = monitor
        if not monitor._last_background:
            monitor.check()
        return monitor

    def run_once(self):
        last_event = (
            select(Record.id)
            .where(Record.shift_id == Shift.id)
            .order_by(Record.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        with self.database.transaction() as db:
            rooms = list(
                db.execute(
                    select(Workspace, Shift.id, last_event)
                    .join(Shift)
                    .where(Shift.active.is_(True))
                )
            )
        for room, shift_id, event_id in rooms:
            if self._stop.is_set():
                return
            with self._lock:
                existing = self._monitors.get(room.id)
            if existing:
                existing.check(shift_id, event_id)
            else:
                self.for_room(room)

    def _run(self):
        while not self._stop.wait(INTERVAL_SECONDS):
            try:
                self.run_once()
            except Exception:
                logger.exception("Cannot read workspace list. Retrying at the next interval.")

    def start(self):
        self._stop.clear()
        self._thread = Thread(target=self._run, name="shiftrelay-monitor", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join()
