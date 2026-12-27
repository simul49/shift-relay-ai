"""Subscribe to status observations. The application never publishes commands."""

import logging

import paho.mqtt.client as mqtt
from pydantic import ValidationError
from sqlalchemy import select

from .config import Settings
from .database import Database, Workspace
from .schemas import HazardSignal, Reading
from .service import Problem, Station

logger = logging.getLogger(__name__)
TOPIC = "shiftrelay/+/lines/+/status"
HAZARD_TOPIC = "shiftrelay/+/lines/+/hazard"


def parse_reading(topic: str, payload: bytes) -> Reading:
    if len(payload) > 4096:
        raise ValueError("MQTT observation is too large")
    reading = Reading.model_validate_json(payload)
    if topic != f"shiftrelay/lines/{reading.line}/status":
        raise ValueError("Topic and line number must match")
    if not reading.observed_at:
        raise ValueError("Telemetry requires an observation timestamp")
    return reading


def parse_hazard(topic: str, payload: bytes) -> HazardSignal:
    if len(payload) > 8192:
        raise ValueError("Hazard observation is too large")
    item = HazardSignal.model_validate_json(payload)
    if topic != f"shiftrelay/lines/{item.line}/hazard":
        raise ValueError("Topic and hazard location must match")
    return item


class Subscriber:
    def __init__(self, settings: Settings, database: Database):
        self.settings = settings
        self.database = database
        self.status = "disabled"
        self.client = None

    def start(self):
        settings = self.settings
        if not settings.mqtt_host:
            return
        self.status = "connecting"
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if settings.mqtt_username:
            self.client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
        if settings.mqtt_tls:
            self.client.tls_set()
        self.client.on_connect = self.on_connect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=30)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            self.status = "disconnected"
            return
        client.subscribe([(TOPIC, 1), (HAZARD_TOPIC, 1)])

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        self.status = "disconnected" if any(r.is_failure for r in reason_codes) else "connected"

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.status = "disconnected"

    def on_message(self, client, userdata, msg):
        try:
            parts = msg.topic.split("/")
            if len(parts) != 5 or parts[0] != "shiftrelay" or len(parts[1]) != 24:
                raise ValueError("Workspace topic required")
            topic = "shiftrelay/" + "/".join(parts[2:])
            hazard = topic.endswith("/hazard")
            payload = (
                parse_hazard(topic, msg.payload) if hazard else parse_reading(topic, msg.payload)
            )
            with self.database.transaction() as db:
                workspace_id = db.scalar(
                    select(Workspace.id).where(
                        Workspace.topic == parts[1], Workspace.demo.is_(False)
                    )
                )
            if workspace_id is None:
                raise ValueError("Unknown live workspace")
            station = Station(self.settings, self.database, workspace_id)
            if hazard:
                station.report_incident(payload)
            else:
                station.reading(payload, "mqtt")
        except (ValueError, ValidationError, Problem):
            logger.warning("Discarded invalid, conflicting or out-of-shift telemetry.")
        except Exception:
            logger.exception("MQTT observation could not be recorded")

    def stop(self):
        if self.client:
            self.client.disconnect()
            self.client.loop_stop()
