from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from conftest import TestClient, config

from shiftrelay.main import create_app

AUTHOR = {"operator": "Alex", "incoming": "Night crew", "message": "Read the log."}


def board(client):
    return client.get("/api/shift").raise_for_status().json()


def review(item):
    return {
        "operator": "Alex",
        "reference": item["reference"],
        "line": item["id"],
        "text": "Ask the next line lead for a fresh observation.",
    }


def check_all(client):
    for item in board(client)["lines"]:
        if item["code"] != "clear" and not item["review"]:
            client.post("/api/reviews", json=review(item)).raise_for_status()
    return board(client)


def test_seed_and_no_reseed(tmp_path):
    settings = config(database_url=f"sqlite:///{tmp_path / 'test.sqlite3'}")
    with TestClient(create_app(settings)) as client:
        data = board(client)
        assert data["pending"] == 2
        assert [line["code"] for line in data["lines"]] == ["clear", "idle", "mismatch", "clear"]
        assert [x["at"] for x in data["events"]] == sorted(
            [x["at"] for x in data["events"]], reverse=True
        )
        client.post(
            "/api/notes",
            json={
                "shift_id": 1,
                "line": 1,
                "operator": "Me",
                "language": "zh",
                "text": "机器待机。",
            },
        ).raise_for_status()
    with TestClient(create_app(settings)) as client:
        data = board(client)
        assert data["lines"][0]["note"]["state"] == "idle"
        assert data["pending"] == 3
        assert len(data["events"]) == 17


def test_clean_workstation(tmp_path):
    with TestClient(create_app(config(demo=False, web_dir=tmp_path))) as client:
        assert not board(client)["events"]
        assert board(client)["pending"] == 4
        assert (
            client.post(
                "/api/readings", json={"line": 1, "state": "running", "event_id": "a"}
            ).status_code
            == 403
        )
        assert client.get("/api/health").json()["mqtt"] == "disabled"
        assert client.get("/api/handovers/42").status_code == 404


def test_signoff_immutable_and_carryover(client):
    original = board(client)
    assert (
        client.post("/api/handovers", json={**AUTHOR, "revision": original["revision"]}).status_code
        == 409
    )
    checked = check_all(client)
    assert checked["pending"] == 0
    assert checked["lines"][2]["state"] == "stopped"
    assert (
        client.post("/api/handovers", json={**AUTHOR, "revision": original["revision"]}).status_code
        == 409
    )
    report = (
        client.post(
            "/api/handovers", json={**AUTHOR, "revision": checked["revision"], "language": "zh"}
        )
        .raise_for_status()
        .json()
    )
    assert client.get("/api/handovers").json()[0]["flag_count"] == 2
    assert client.get("/api/handovers/1").json() == report
    data = board(client)
    assert data["id"] == 2 and data["pending"] == 2
    assert len(data["events"]) == 0
    assert data["previous"]["message"] == AUTHOR["message"]
    assert data["previous"]["follow_ups"][0]["line"] == 2
    assert data["lines"][2]["review"] is None
    assert client.post("/api/reviews", json=review(original["lines"][2])).status_code == 409
    assert (
        client.post(
            "/api/notes",
            json={"shift_id": 1, "line": 3, "operator": "Me", "language": "bn", "text": "বন্ধ"},
        ).status_code
        == 409
    )
    client.post(
        "/api/readings", json={"line": 3, "state": "running", "event_id": "recovered"}
    ).raise_for_status()
    assert board(client)["lines"][2]["code"] == "clear"
    assert client.get("/api/handovers/1").json() == report


def test_new_evidence_revokes_review(client):
    before = board(client)
    payload = review(before["lines"][2])
    client.post("/api/reviews", json=payload).raise_for_status()
    assert client.post("/api/reviews", json=payload).status_code == 409
    client.post(
        "/api/readings", json={"line": 3, "state": "idle", "event_id": "idle"}
    ).raise_for_status()
    after = board(client)
    assert after["pending"] == before["pending"]
    assert after["lines"][2]["review"] is None
    assert client.post("/api/reviews", json=payload).status_code == 409
    assert client.post("/api/reviews", json=review(after["lines"][0])).status_code == 409


def test_two_simultaneous_signoffs_only_close_once(client):
    checked = check_all(client)

    def sign(_):
        return client.post(
            "/api/handovers", json={**AUTHOR, "revision": checked["revision"]}
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(sign, [0, 1])) == [201, 409]
    assert board(client)["id"] == 2
    assert len(client.get("/api/handovers").json()) == 1


def test_sensor_idempotency_and_late_delivery(client):
    reading = {"line": 3, "state": "running", "event_id": "sensor-123"}
    first = client.post("/api/readings", json=reading).json()
    duplicate = client.post("/api/readings", json=reading).json()
    assert first["event"] == duplicate["event"]
    assert not first["duplicate"] and duplicate["duplicate"]
    assert client.post("/api/readings", json={**reading, "state": "idle"}).status_code == 409
    late = {
        "line": 3,
        "state": "stopped",
        "observed_at": (datetime.now(UTC) - timedelta(minutes=4)).isoformat(),
        "event_id": "late-test",
    }
    client.post("/api/readings", json=late).raise_for_status()
    assert board(client)["lines"][2]["state"] == "running"
    assert len(board(client)["events"]) == 18


@pytest.mark.parametrize(
    "when", ["0001-01-01T00:00:00Z", "2099-07-01T11:10:00+06:00", "2026-03-04T12:23:42"]
)
def test_rejects_out_of_shift_or_naive_timestamp(client, when):
    r = client.post(
        "/api/readings",
        json={"line": 1, "state": "idle", "observed_at": when, "event_id": "invalid"},
    )
    assert r.status_code == 422


def test_general_note_does_not_hide_a_problem(client):
    previous = board(client)
    client.post(
        "/api/notes",
        json={
            "line": 3,
            "operator": "Operator",
            "language": "en",
            "text": "Team change",
            "claim": "context",
            "shift_id": 1,
        },
    ).raise_for_status()
    new = board(client)
    assert new["lines"][2]["code"] == "mismatch"
    assert new["lines"][2]["note"] == previous["lines"][2]["note"]
    assert new["revision"] != previous["revision"]


@pytest.mark.parametrize(
    "bad",
    [
        {"line": 0},
        {"line": True},
        {"line": 5},
        {"operator": "   "},
        {"text": ""},
        {"language": "de"},
        {"claim": "bad"},
        {"text": "a" * 1601},
        {"unexpected": "extra"},
    ],
)
def test_validation(client, bad):
    result = client.post(
        "/api/notes",
        json={
            "line": 1,
            "operator": "Alex",
            "language": "en",
            "text": "Running",
            "shift_id": 1,
            **bad,
        },
    )
    assert result.status_code == 422
