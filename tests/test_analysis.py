import pytest

from shiftrelay.analysis import analyze, classify


@pytest.mark.parametrize(
    ("claim", "sensor", "sensor_at", "expired", "expected"),
    [
        ("running", "running", 12, False, "clear"),
        ("running", "idle", 13, False, "mismatch"),
        ("running", "stopped", 9, False, "pending"),
        ("stopped", "running", 12, False, "mismatch"),
        ("stopped", "stopped", 14, False, "stopped"),
        ("idle", "idle", 8, False, "idle"),
        ("running", "stopped", 10, True, "stale"),
        ("unknown", "stopped", 10, False, "uncertain"),
        (None, "running", 10, False, "clear"),
        ("running", None, 10, False, "missing"),
    ],
)
def test_policy(claim, sensor, sensor_at, expired, expected):
    note = {"state": claim, "at": 10} if claim else None
    reading = {"state": sensor, "at": sensor_at} if sensor else None
    assert classify(note, reading, expired) == expected


def test_timestamp_order_with_same_timestamp_tiebreak():
    data = [
        {"kind": "signal", "line": 1, "state": "stopped", "id": 2, "at": 21},
        {"kind": "signal", "line": 1, "state": "idle", "id": 3, "at": 20},
        {"kind": "signal", "line": 1, "state": "running", "id": 1, "at": 21},
        {"kind": "note", "line": 1, "state": "running", "id": 4, "at": 10},
        {"kind": "note", "line": 1, "state": "context", "id": 5, "at": 22},
    ]
    item = analyze(1, data, 30, 1)["lines"][0]
    assert item["state"] == "stopped"
    assert item["note"]["id"] == 4
    assert item["code"] == "mismatch"


def test_stale_cutoff_changes_revision_even_without_writes():
    data = [{"kind": "signal", "line": 1, "state": "running", "id": 1, "at": 1}]
    before = analyze(1, data, 60_000, 1)
    after = analyze(1, data, 60_001, 1)
    assert before["lines"][0]["state"] == "running"
    assert after["lines"][0]["code"] == "stale"
    assert after["lines"][0]["state"] == "unknown"
    assert before["revision"] != after["revision"]
    assert before["pending"] == 3 and after["pending"] == 4
