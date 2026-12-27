from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient as Browser
from sqlalchemy import select

from shiftrelay.config import Settings
from shiftrelay.database import Workspace
from shiftrelay.main import create_app

HEADERS = {"X-ShiftRelay": "1"}
DEMO = {
    "name": "Test operator",
    "username": "tester",
    "password": "practice fixture credential",
    "workspace": "Demo site",
    "demo": True,
}


def config(**changes) -> Settings:
    return Settings(
        _env_file=None,
        **{
            "database_url": "sqlite://",
            "demo": True,
            "voice": False,
            "stale_minutes": 60,
            "mqtt_host": None,
            "ollama_model": None,
            "deepseek_api_key": None,
            "deepseek_key_file": None,
            "public_origin": None,
            "registration_open": True,
            **changes,
        },
    )


def scope(profile):
    return {"X-Relay-Workspace": f"{profile['user']['id']}/{profile['workspace_id']}"}


@contextmanager
def TestClient(app):
    """Existing feature tests always traverse the production account flow."""
    with Browser(app, headers=HEADERS) as http:
        settings = app.state.accounts.settings
        data = {**DEMO, "demo": settings.demo}
        response = http.post("/api/auth/register", json=data)
        if response.status_code == 409:
            response = http.post(
                "/api/auth/login", json={k: data[k] for k in ("username", "password")}
            )
        profile = response.raise_for_status().json()
        http.headers.update(scope(profile))
        with app.state.accounts.db.transaction() as db:
            room = db.scalar(select(Workspace).where(Workspace.id == profile["workspace_id"]))
        app.state.monitor = app.state.pool.for_room(room)
        app.state.station = app.state.monitor.station
        yield http


@pytest.fixture
def client() -> Iterator[Browser]:
    with TestClient(create_app(config())) as http:
        yield http


@pytest.fixture
def live_client():
    with TestClient(create_app(config(demo=False))) as http:
        http.topic = http.get("/api/workspaces/current").json()["topic"]
        yield http
