from threading import Event

import pytest
from conftest import TestClient, config

from shiftrelay.analysis import MINUTE, stop_trends
from shiftrelay.main import create_app
from shiftrelay.monitor import scan


def board(client):
    return client.get("/api/shift").raise_for_status().json()


def feed(client, states):
    for i, state in enumerate(states):
        client.post(
            "/api/readings", json={"line": 1, "event_id": f"status-{i}", "state": state}
        ).raise_for_status()


def alerts(data, kind):
    return [item for item in data["alerts"] if item["kind"] == kind]


def test_coverage_and_monitor_changes(client):
    data = client.get("/api/monitor").json()
    assert data["total"] == data["fresh"] == 4
    assert data["interval_seconds"] == 5
    assert data["background_ok"] and data["last_background_check"] > 0
    assert not alerts(data, "broker")
    assert alerts(data, "mismatch")[0]["line"] == 3
    assert alerts(data, "idle")[0]["line"] == 2
    feed(client, ["stopped"])
    current = board(client)["monitor"]
    assert current["changes"][0]["active"] and current["changes"][0]["line"] == 1
    client.post(
        "/api/readings", json={"line": 1, "event_id": "restart", "state": "running"}
    ).raise_for_status()
    latest = board(client)["monitor"]
    assert not latest["changes"][0]["active"]
    assert board(client)["monitor"]["changes"] == latest["changes"]


@pytest.mark.parametrize(
    ("demo", "broker", "expected"),
    [
        (True, "disabled", False),
        (False, "disabled", True),
        (False, "disconnected", True),
        (False, "connecting", True),
        (True, "connecting", True),
        (False, "connected", False),
    ],
)
def test_missing_coverage_and_broker(demo, broker, expected):
    with TestClient(create_app(config(demo=False))) as client:
        data = scan(board(client), broker, demo)
        assert bool(alerts(data, "broker")) is expected
        assert len(alerts(data, "missing")) == 4 and data["fresh"] == 0


def test_notifications_per_incident_not_just_type(client):
    ids = []
    for n in range(2):
        payload = {"operator": "Dan", "category": "fire", "line": 1, "event_id": f"fire-{n}"}
        report = client.post("/api/incidents", json=payload).raise_for_status().json()
        ids.append(report["event"]["id"])
        data = board(client)["monitor"]
    assert len(alerts(data, "incident")) == 2
    assert [item["report_id"] for item in data["changes"]] == ids[::-1]


def test_observed_stop_counts_ignore_repeated_samples(client):
    feed(client, ["stopped"] * 4 + ["running", "stopped", "running", "stopped", "stopped"])
    data = board(client)
    repeated = alerts(data["monitor"], "repeat")
    assert len(repeated) == 1 and repeated[0]["count"] == 3
    assert len(set(repeated[0]["event_ids"])) == 3
    assert not alerts(data["monitor"], "extended")
    for item in data["lines"]:
        if item["code"] != "clear":
            client.post(
                "/api/reviews",
                json={
                    "operator": "Sam",
                    "line": item["id"],
                    "reference": item["reference"],
                    "text": "Confirm observations.",
                },
            ).raise_for_status()
    client.post(
        "/api/handovers",
        json={"operator": "Sam", "incoming": "Crew", "revision": board(client)["revision"]},
    ).raise_for_status()
    latest = board(client)
    assert not latest["events"]
    assert alerts(latest["monitor"], "repeat") == repeated
    assert latest["stop_trends"]["1"]["since"] == data["stop_trends"]["1"]["since"]


def test_stale_breaks_duration_without_inventing_a_transition():
    events = [
        {"kind": "signal", "line": 1, "id": n, "at": n * MINUTE, "state": "stopped"}
        for n in (20, 2, 1, 0)
    ]
    trend = stop_trends(None, events, 20 * MINUTE, 10)["1"]
    assert trend["since"] == {"id": 20, "at": 20 * MINUTE}
    assert trend["recent"] == [{"id": 0, "at": 0}]
    assert stop_trends(None, events, 31 * MINUTE, 60)["1"]["recent"] == []


def test_duration_threshold_and_expiry(client, monkeypatch):
    first = board(client)
    stopped_at = first["lines"][2]["signal"]["at"]
    monkeypatch.setattr("shiftrelay.service.now_ms", lambda: stopped_at + 15 * MINUTE - 1)
    assert not alerts(board(client)["monitor"], "extended")
    monkeypatch.setattr("shiftrelay.service.now_ms", lambda: stopped_at + 15 * MINUTE)
    assert alerts(board(client)["monitor"], "extended")[0]["line"] == 3
    monkeypatch.setattr("shiftrelay.service.now_ms", lambda: stopped_at + 60 * MINUTE)
    expired = board(client)["monitor"]
    assert not alerts(expired, "extended")
    assert len(alerts(expired, "stale")) == 3 and expired["fresh"] == 1


def test_short_change_log_and_delayed_worker(client):
    monitor = client.app.state.monitor
    monitor.station.settings.demo = False
    state = board(client)
    for n in range(36):
        state["as_of"] += 1000
        monitor.subscriber.status = "disconnected" if n % 2 == 0 else "connected"
        current = monitor.inspect(state)
    assert len(current["changes"]) == 30
    assert not current["background_ok"]
    assert monitor.inspect(state, background=True)["background_ok"]


def test_worker_runs_without_dashboard_and_shuts_down(monkeypatch):
    monkeypatch.setattr("shiftrelay.monitor.INTERVAL_SECONDS", 0.02)
    app = create_app(config())
    with TestClient(app):
        worker = app.state.monitor
        observed = Event()
        original = worker.inspect

        def inspect(data, *, background):
            response = original(data, background=background)
            if background and alerts(response, "repeat"):
                observed.set()
            return response

        monkeypatch.setattr(worker, "inspect", inspect)
        from shiftrelay.schemas import Reading

        for n, state in enumerate(["stopped", "running", "stopped", "idle", "stopped"]):
            app.state.station.reading(Reading(line=1, event_id=str(n), state=state), "demo")
        assert observed.wait(timeout=2)
        assert app.state.pool._thread.is_alive()
    assert not app.state.pool._thread.is_alive()


def test_inactive_scan_skips_reanalysis_until_data_or_deadline_changes(live_client, monkeypatch):
    app = live_client.app
    monitor = app.state.monitor
    old = monitor.station.board
    calls = []

    def inspect_board():
        calls.append(1)
        return old()

    monkeypatch.setattr(monitor.station, "board", inspect_board)
    app.state.pool.run_once()
    assert calls == []
    live_client.post(
        "/api/observations", json={"line": 1, "state": "stopped", "event_id": "monitor-test"}
    ).raise_for_status()
    app.state.pool.run_once()
    assert len(calls) == 1
    app.state.pool.run_once()
    assert len(calls) == 1
    monitor.subscriber.status = "connected"
    app.state.pool.run_once()
    assert len(calls) == 2
    at = old()["lines"][0]["signal"]["at"]
    monkeypatch.setattr("shiftrelay.monitor.now_ms", lambda: at + 15 * MINUTE)
    monkeypatch.setattr("shiftrelay.service.now_ms", lambda: at + 15 * MINUTE)
    app.state.pool.run_once()
    assert len(calls) == 3
    assert monitor._changes[0]["kind"] == "extended" and monitor._changes[0]["active"]
    monkeypatch.setattr("shiftrelay.monitor.now_ms", lambda: at + 60 * MINUTE)
    monkeypatch.setattr("shiftrelay.service.now_ms", lambda: at + 60 * MINUTE)
    app.state.pool.run_once()
    assert len(calls) == 4
    assert any(i["kind"] == "stale" and i["active"] for i in monitor._changes)


def test_manual_and_practice_events_never_count_as_mqtt(live_client, client):
    app = live_client.app
    app.state.subscriber.status = "connected"
    assert board(client)["monitor"]["mqtt_fresh"] == 0
    live_client.post(
        "/api/observations", json={"line": 1, "state": "running", "event_id": "hand"}
    ).raise_for_status()
    data = board(live_client)["monitor"]
    assert data["fresh"] == 1 and data["mqtt_fresh"] == 0
    result = live_client.post("/api/assistant", json={"text": "Are all sensors reporting?"}).json()
    assert "0 came from MQTT" in result["answer"]
