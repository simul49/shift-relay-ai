"""Smoke test an isolated Compose deployment. Only use on synthetic data."""

import argparse
import re
import secrets
import time
import uuid
from datetime import UTC, datetime

import httpx
from publish import send


def wait_for(check, message, timeout=20):
    limit = time.monotonic() + timeout
    while time.monotonic() < limit:
        try:
            if result := check():
                return result
        except httpx.ConnectError:
            pass
        time.sleep(0.3)
    raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-port", type=int, default=18215)
    parser.add_argument("--mqtt-port", type=int, default=18884)
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.app_port}/api"
    with httpx.Client(base_url=base, trust_env=False, headers={"X-ShiftRelay": "1"}) as client:
        assert client.get("/ready").json() == {"status": "ok"}
        assert client.get("/shift").status_code == 401
        username = "test-" + secrets.token_hex(6)
        account = {
            "username": username,
            "password": secrets.token_urlsafe(25),
            "name": "Integration test",
            "workspace": "Temporary test",
            "demo": False,
        }
        profile = client.post("/auth/register", json=account).raise_for_status().json()
        client.headers["X-Relay-Workspace"] = f"{profile['user']['id']}/{profile['workspace_id']}"
        namespace = client.get("/workspaces/current").raise_for_status().json()["topic"]
        assert re.fullmatch("[a-f0-9]{24}", namespace)

        def ready():
            health = client.get("/health").raise_for_status().json()
            if health["demo"] or health["database"] != "postgresql":
                raise RuntimeError("Expected an isolated live-mode PostgreSQL deployment.")
            return health["mqtt"] == "connected"

        wait_for(ready, "ShiftRelay did not connect to the test broker.")
        origin = f"http://127.0.0.1:{args.app_port}"
        html = client.get(origin + "/").raise_for_status().text
        bundle = re.search(r'src="(/assets/[^"]+\.js)"', html)
        assert bundle and "ShiftRelay" in client.get(origin + bundle[1]).raise_for_status().text
        assert "<svg" in client.get(origin + "/cartoning.svg").raise_for_status().text
        start = client.get("/shift").raise_for_status().json()
        assert not start["events"] and not start["incidents"]
        manual = (
            client.post(
                "/observations", json={"line": 1, "state": "idle", "event_id": str(uuid.uuid4())}
            )
            .raise_for_status()
            .json()["event"]
        )
        assert manual["source"] == "manual" and manual["operator"] == "@" + username
        start = client.get("/shift").raise_for_status().json()
        note = (
            client.post(
                "/notes",
                json={
                    "shift_id": start["id"],
                    "operator": "Integration test",
                    "line": 3,
                    "language": "bn",
                    "text": "লাইন ৩ আবার চলছে।",
                },
            )
            .raise_for_status()
            .json()
        )
        assert note["state"] == "running" and note["operator"] == "@" + username
        topic = f"shiftrelay/{namespace}/lines/3/status"
        event = {
            "line": 3,
            "event_id": str(uuid.uuid4()),
            "state": "stopped",
            "observed_at": datetime.now(UTC).isoformat(),
        }
        for _ in range(2):
            send(topic, event, args.mqtt_port)

        def arrived():
            board = client.get("/shift").raise_for_status().json()
            item = board["lines"][2]
            if (
                item["signal"]
                and item["signal"]["source"] == "mqtt"
                and item["signal"]["id"] > note["id"]
            ):
                return board
            return None

        data = wait_for(arrived, "Missing MQTT observation.")
        assert data["lines"][2]["code"] == "mismatch"
        time.sleep(0.5)
        board = client.get("/shift").raise_for_status().json()
        assert len(board["events"]) == len(start["events"]) + 2, "Duplicate telemetry was stored."
        assert "Emergency help" in client.get(origin + "/emergency.html").raise_for_status().text
        marker = str(uuid.uuid4())
        hazard = {
            "line": 3,
            "category": "equipment",
            "event_id": marker,
            "text": f"Synthetic monitoring exercise {marker}",
            "observed_at": datetime.now(UTC).isoformat(),
        }
        for _ in range(2):
            send(f"shiftrelay/{namespace}/lines/3/hazard", hazard, args.mqtt_port)

        def received_hazard():
            data = client.get("/shift").raise_for_status().json()
            return [i["report"] for i in data["incidents"] if i["report"]["text"] == hazard["text"]]

        incidents = wait_for(received_hazard, "Missing MQTT hazard.")
        assert len(incidents) == 1 and incidents[0]["source"] == "mqtt"
        report_id = incidents[0]["id"]
        monitor = client.get("/monitor").raise_for_status().json()
        assert monitor["background_ok"] and monitor["broker"] == "connected"
        assert any(
            a["kind"] == "incident" and a["event_ids"] == [report_id] for a in monitor["alerts"]
        )
        advice = client.post("/assistant", json={"text": "三号线"}).raise_for_status().json()
        assert advice["language"] == "zh" and advice["findings"][0]["code"] == "mismatch"
        assert incidents[0] in advice["evidence"]
        for line in board["lines"]:
            if line["code"] != "clear" and not line["review"]:
                client.post(
                    "/reviews",
                    json={
                        "line": line["id"],
                        "operator": "Review test",
                        "reference": line["reference"],
                        "text": "Confirm with the incoming shift.",
                    },
                ).raise_for_status()
        checked = client.get("/shift").raise_for_status().json()
        assert len(checked["incidents"]) == len(start["incidents"]) + 1
        refused = client.post(
            "/handovers",
            json={
                "operator": "Review test",
                "incoming": "Test crew",
                "revision": checked["revision"],
            },
        )
        assert refused.status_code == 409 and "Acknowledge" in refused.json()["detail"]
        updates = f"/incidents/{report_id}/updates"
        client.post(
            updates,
            json={"action": "ack", "operator": "Review test", "text": "Test crew to follow up."},
        ).raise_for_status()
        checked = client.get("/shift").raise_for_status().json()
        report = (
            client.post(
                "/handovers",
                json={
                    "operator": "Review test",
                    "incoming": "Test crew",
                    "revision": checked["revision"],
                },
            )
            .raise_for_status()
            .json()
        )
        archived = client.get("/handovers/" + str(report["id"])).raise_for_status().json()
        assert archived == report
        assert client.get("/shift").json()["id"] != start["id"]
        assert any(i["report"]["id"] == report_id for i in client.get("/shift").json()["incidents"])
        client.post(
            updates,
            json={
                "action": "close",
                "operator": "Test crew",
                "text": "Exercise completed.",
                "confirmed": True,
            },
        ).raise_for_status()
        assert client.get("/handovers/" + str(report["id"])).json() == report
        assert report["operator"] == "@" + username
        client.post("/auth/logout", json={}).raise_for_status()
        assert client.get("/shift").status_code == 401
        client.post(
            "/auth/login", json={"username": username, "password": account["password"]}
        ).raise_for_status()
        assert client.get("/handovers/" + str(report["id"])).json() == report
        another = (
            client.post("/workspaces/create", json={"name": "Other floor"})
            .raise_for_status()
            .json()
        )
        client.headers["X-Relay-Workspace"] = f"{another['user']['id']}/{another['workspace_id']}"
        assert not client.get("/shift").json()["events"]
        assert client.get("/handovers/" + str(report["id"])).status_code == 404
        client.post("/auth/logout", json={}).raise_for_status()
        print(
            "PASS: accounts and isolation, Vue assets, PostgreSQL, manual observation, Bangla note, authenticated MQTT readings and hazards, "
            "monitor, Chinese assistant evidence, human acknowledgment, carryover and frozen archive."
        )


if __name__ == "__main__":
    main()
