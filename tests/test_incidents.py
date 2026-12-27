import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from conftest import TestClient, config

from scripts.render_card import OUTPUT, render
from shiftrelay.main import create_app
from shiftrelay.mqtt import parse_hazard
from shiftrelay.safety import hazard_in
from shiftrelay.service import Problem

MANUAL = {
    "event_id": "report-1",
    "line": 0,
    "category": "medical",
    "operator": "Sam",
    "text": "An operator requested assistance.",
}
ACK = {"operator": "Supervisor", "action": "ack", "text": "Shift lead is following up."}
CLOSE = {
    "confirmed": True,
    "operator": "Supervisor",
    "action": "close",
    "text": "Site response team confirmed this record can be closed.",
}


def test_static_card_matches_the_ui_guidance():
    content = OUTPUT.read_text(encoding="utf-8")
    assert content == render()
    assert "<script" not in content and "http:" not in content and "https:" not in content


def shift(client):
    return client.get("/api/shift").raise_for_status().json()


def report(client, **fields):
    return client.post("/api/incidents", json=MANUAL | fields).raise_for_status().json()


def update(client, report_id, data):
    return client.post(f"/api/incidents/{report_id}/updates", json=data)


def sign(client):
    return client.post(
        "/api/handovers",
        json={"operator": "Test lead", "incoming": "Team B", "revision": shift(client)["revision"]},
    )


def complete_reviews(client):
    for item in shift(client)["lines"]:
        if item["code"] != "clear" and not item["review"]:
            client.post(
                "/api/reviews",
                json={
                    "operator": "Sam",
                    "line": item["id"],
                    "reference": item["reference"],
                    "text": "Team lead will check status.",
                },
            ).raise_for_status()


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("There is SMOKE near the loading area.", "fire"),
        ("আগুন লেগেছে", "fire"),
        ("ধোঁয়া উঠছে", "fire"),
        ("三号线冒烟了", "fire"),
        ("I can’t breathe", "medical"),
        ("not   breathing", "medical"),
        ("有人受伤", "medical"),
        ("অপারেটর আহত হয়েছে", "medical"),
        ("Gas is leaking", "leak"),
        ("I smell gas near the door", "leak"),
        ("气体泄漏", "leak"),
        ("গ্যাসের গন্ধ", "leak"),
        ("A guard is missing", "equipment"),
        ("手被夹住了", "equipment"),
        ("কেউ আটকে পড়েছে", "equipment"),
        ("Help me now!", "other"),
        ("বাঁচাও", "other"),
        ("救命", "other"),
        ("no smoke, but an operator is hurt", "medical"),
        ("Fire drill completed. Now there is smoke.", "fire"),
        ("没有火灾，有人受伤。", "medical"),
        ("আগুন নেই, কিন্তু একজন আহত।", "medical"),
        ("No visible smoke. No fire. No injuries.", None),
        ("No one was hurt.", None),
        ("fire drill practice near a fire exit", None),
        ("আগুনের মহড়া", None),
        ("消防演习结束，无人受伤", None),
        ("The line is stopped", None),
        ("Which lines are idle?", None),
        ("Firefighter refresher", None),
    ],
)
def test_hazard_detection(text, category):
    assert hazard_in(text) == category


@pytest.mark.parametrize(
    ("source", "claim", "language", "text", "category"),
    [
        ("typed", "context", "en", "There is smoke.", "fire"),
        ("voice", "auto", "zh", "有人受伤", "medical"),
        ("typed", "running", "bn", "গ্যাস লিক", "leak"),
    ],
)
def test_saving_note_is_the_trigger(client, source, claim, language, text, category):
    before = shift(client)
    preview = (
        client.post("/api/interpret", json={"text": text, "language": language})
        .raise_for_status()
        .json()
    )
    assert preview["hazard"] == category
    assert shift(client)["incidents"] == []
    payload = {
        "text": text,
        "language": language,
        "source": source,
        "claim": claim,
        "line": 2,
        "operator": "Taylor",
        "shift_id": 1,
    }
    note = client.post("/api/notes", json=payload).raise_for_status().json()
    after = shift(client)
    assert after["revision"] != before["revision"]
    assert after["unacknowledged"] == 1
    warning = after["incidents"][0]["report"]
    assert warning["method"] == category
    assert warning["source"] == "note"
    assert warning["reference"] == str(note["id"])
    assert warning["id"] == note["incident_id"]
    assert warning["text"] == text
    assert warning["line"] == 2
    assert after["monitor"]["alerts"][0]["kind"] == "incident"


def test_review_text_can_warn(client):
    item = shift(client)["lines"][2]
    result = (
        client.post(
            "/api/reviews",
            json={
                "operator": "Lead",
                "line": 3,
                "reference": item["reference"],
                "text": "Chemical spill by conveyor.",
            },
        )
        .raise_for_status()
        .json()
    )
    incident = shift(client)["incidents"][0]["report"]
    assert incident["source"] == "review"
    assert incident["method"] == "leak"
    assert incident["reference"] == str(result["id"])


def test_handover_requires_acknowledgment_and_preserves_history(client):
    complete_reviews(client)
    assert shift(client)["pending"] == 0
    original = report(client)["event"]
    event_id = original["id"]
    assert original["line"] == 0
    assert shift(client)["unacknowledged"] == 1
    denied = sign(client)
    assert denied.status_code == 409 and "Acknowledge" in denied.json()["detail"]
    assert update(client, event_id, CLOSE).status_code == 409
    ack = update(client, event_id, ACK).raise_for_status().json()
    assert update(client, event_id, CLOSE | {"confirmed": False}).status_code == 422
    assert update(client, event_id, ACK).status_code == 409
    first = sign(client).raise_for_status().json()
    assert first["incidents"] == [{"report": original, "ack": ack, "close": None}]
    assert shift(client)["incidents"] == first["incidents"]
    assert shift(client)["monitor"]["alerts"][0]["kind"] == "acknowledged"
    complete_reviews(client)
    second = sign(client).raise_for_status().json()
    assert second["incidents"] == first["incidents"]
    close = update(client, event_id, CLOSE).raise_for_status().json()
    assert update(client, event_id, CLOSE).status_code == 409
    assert shift(client)["incidents"][0]["close"] == close
    assert client.get("/api/handovers/1").json() == first
    assert client.get("/api/handovers/2").json() == second
    complete_reviews(client)
    assert sign(client).raise_for_status().json()["incidents"][0]["close"] == close
    assert shift(client)["incidents"] == []
    assert update(client, event_id, ACK).status_code == 404


def test_running_does_not_resolve_a_hazard(client):
    event = report(client, line=3)["event"]
    client.post(
        "/api/readings", json={"line": 3, "state": "running", "event_id": "recovered"}
    ).raise_for_status()
    board = shift(client)
    assert board["lines"][2]["state"] == "running"
    assert board["incidents"] == [{"report": event, "ack": None, "close": None}]
    assert board["unacknowledged"] == 1


def test_concurrent_duplicate_reports_and_updates(client):
    with ThreadPoolExecutor(2) as pool:
        received = list(pool.map(lambda _: report(client), range(2)))
        assert sorted(r["duplicate"] for r in received) == [False, True]
        assert received[0]["event"] == received[1]["event"]
        event_id = received[0]["event"]["id"]
        results = list(pool.map(lambda _: update(client, event_id, ACK).status_code, range(2)))
        assert sorted(results) == [201, 409]
    assert client.post("/api/incidents", json=MANUAL | {"line": 2}).status_code == 409
    assert len(shift(client)["incidents"]) == 1


def test_incident_survives_restart(tmp_path):
    settings = config(
        database_url=f"sqlite:///{tmp_path / 'log.db'}", site_contact="Site response desk"
    )
    with TestClient(create_app(settings)) as client:
        event = report(client)["event"]
        assert client.get("/api/health").json()["site_contact"] == "Site response desk"
    with TestClient(create_app(settings)) as client:
        assert shift(client)["incidents"][0]["report"] == event
        assert report(client)["duplicate"]
        assert shift(client)["monitor"]["changes"] == []


@pytest.mark.parametrize(
    "change",
    [
        {"line": True},
        {"line": 5},
        {"line": -1},
        {"event_id": "bad key"},
        {"category": "unexpected"},
        {"operator": "  "},
        {"text": "x" * 1601},
        {"dispatch": True},
    ],
)
def test_reject_incorrect_reports(client, change):
    assert client.post("/api/incidents", json=MANUAL | change).status_code == 422
    assert not shift(client)["incidents"]


TOPIC = "shiftrelay/lines/2/hazard"


def hazard(**changes):
    data = {
        "line": 2,
        "event_id": "obs-1",
        "category": "leak",
        "text": "Synthetic leak signal",
        "observed_at": datetime.now(UTC).isoformat(),
    }
    return json.dumps(data | changes).encode()


@pytest.mark.parametrize(
    "payload",
    [
        b"{",
        b"x" * 8193,
        hazard(line=0),
        hazard(line=1),
        hazard(event_id=""),
        hazard(observed_at=None),
        hazard(observed_at="2024-08-10T12:00:00"),
        hazard(category="water"),
        hazard(text=" "),
    ],
)
def test_reject_invalid_mqtt_hazard(payload):
    with pytest.raises(ValueError):
        parse_hazard(TOPIC, payload)


def test_duplicate_mqtt_hazard_and_invalid_time(live_client):
    client = live_client
    station = client.app.state.station
    receiver = client.app.state.subscriber
    message = SimpleNamespace(
        topic=TOPIC.replace("shiftrelay/", f"shiftrelay/{client.topic}/"), payload=hazard()
    )
    for _ in range(2):
        receiver.on_message(None, None, message)
    incidents = shift(client)["incidents"]
    assert len(incidents) == 1 and incidents[0]["report"]["source"] == "mqtt"
    assert incidents[0]["report"]["method"] == "leak"
    for delta in [-1, 1]:
        out_of_range = (datetime.now(UTC) + timedelta(days=delta)).isoformat()
        with pytest.raises(Problem) as exc:
            station.report_incident(
                parse_hazard(TOPIC, hazard(event_id="obs-2", observed_at=out_of_range))
            )
        assert exc.value.status == 422
    assert len(shift(client)["incidents"]) == 1
