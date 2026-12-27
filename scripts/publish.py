"""Publish one synthetic observation to a local development broker."""

import argparse
import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

import paho.mqtt.client as mqtt


def send(topic: str, payload: dict, port: int):
    path = Path(__file__).resolve().parents[1] / ".secrets" / "mqtt_writer_password"
    password = path.read_text(encoding="utf-8").strip()
    if not password:
        raise RuntimeError("Run python3 scripts/configure.py to initialize the local gateway.")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    client.username_pw_set("gateway", password)
    client.connect("127.0.0.1", port)
    client.loop_start()
    try:
        info = client.publish(topic, json.dumps(payload), qos=1)
        info.wait_for_publish(timeout=8)
        if not info.is_published():
            raise RuntimeError("No acknowledgment from the local broker. Check its configuration.")
    finally:
        client.disconnect()
        client.loop_stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("line", type=int, choices=range(1, 5))
    parser.add_argument("state", nargs="?", choices=["running", "idle", "stopped"])
    parser.add_argument("--hazard", choices=["fire", "medical", "leak", "equipment", "other"])
    parser.add_argument("--detail", default="Simulated hazard observation for training.")
    parser.add_argument("--port", type=int, default=18883)
    parser.add_argument(
        "--topic-id", required=True, help="Owner's workspace topic ID from Connections"
    )
    args = parser.parse_args()
    if bool(args.state) == bool(args.hazard):
        parser.error("Choose either one state or a --hazard category.")
    if not re.fullmatch(r"[0-9a-f]{24}", args.topic_id):
        parser.error("Use the 24-character topic ID of an isolated live test workspace.")
    topic = f"shiftrelay/{args.topic_id}/lines/{args.line}/{'hazard' if args.hazard else 'status'}"
    data = {
        "line": args.line,
        "event_id": str(uuid.uuid4()),
        "observed_at": datetime.now(UTC).isoformat(),
    }
    if args.hazard:
        data.update(category=args.hazard, text=args.detail)
    else:
        data["state"] = args.state
    send(topic, data, args.port)
    print(
        f"Published a synthetic {topic.rsplit('/', 1)[1]} event for line {args.line}. Check the workspace for receipt."
    )


if __name__ == "__main__":
    main()
