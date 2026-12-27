"""Account lifecycle, workspace boundaries and authenticated operator attribution."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from conftest import DEMO, HEADERS, config, scope
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from shiftrelay.accounts import fingerprint
from shiftrelay.database import Invitation, Login, User
from shiftrelay.main import create_app


def register(client, username="north", **changes):
    profile = (
        client.post(
            "/api/auth/register", json={**DEMO, "demo": False, "username": username, **changes}
        )
        .raise_for_status()
        .json()
    )
    client.headers.update(scope(profile))
    return profile


def login(client, username="north", password=DEMO["password"]):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    if response.is_success:
        client.headers.update(scope(response.json()))
    return response


@pytest.fixture
def site():
    with TestClient(create_app(config(demo=False)), headers=HEADERS) as http:
        yield http


def test_guest_access_and_request_boundary(site):
    assert site.get("/api/ready").json() == {"status": "ok"}
    assert site.get("/api/auth/session").json() == {
        "user": None,
        "registration_open": True,
        "default_demo": False,
    }
    for path in ("health", "shift", "monitor", "handovers", "handovers/1", "workspaces/current"):
        response = site.get("/api/" + path)
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"
    assert site.post("/api/assistant", json={"text": "Show all lines"}).status_code == 401
    assert site.post("/api/assistant/check", json={}).status_code == 401
    assert (
        site.post("/api/transcribe", files={"audio": ("test.bin", b"example")}).status_code == 401
    )
    assert (
        site.post(
            "/api/auth/register", json=DEMO, headers={"Origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    assert (
        site.post("/api/auth/register", json=DEMO, headers={"X-ShiftRelay": ""}).status_code == 403
    )
    assert (
        site.post(
            "/api/auth/register", json=DEMO, headers={"Sec-Fetch-Site": "cross-site"}
        ).status_code
        == 403
    )
    assert site.post("/api/auth/register", json={**DEMO, "name": "x" * 33000}).status_code == 413


@pytest.mark.parametrize(
    "wrong",
    [
        {"username": "_test"},
        {"username": "two words"},
        {"password": "short"},
        {"password": "                 "},
        {"name": " "},
        {"demo": "false"},
        {"workspace": "bad\nname"},
        {"role": "administrator"},
    ],
)
def test_registration_validates_without_echoing_credentials(site, wrong):
    data = {**DEMO, **wrong}
    response = site.post("/api/auth/register", json=data)
    assert response.status_code == 422
    assert data["password"] not in response.text


def test_registration_closed_still_allows_existing_accounts(site):
    register(site)
    site.post("/api/auth/logout", json={}).raise_for_status()
    site.app.state.accounts.settings.registration_open = False
    assert site.get("/api/auth/session").json()["registration_open"] is False
    assert site.post("/api/auth/register", json=DEMO).status_code == 403
    assert login(site).is_success


def test_https_profile_and_revocable_session():
    origin = "https://shift.example.org"
    with TestClient(
        create_app(config(public_origin=origin)),
        base_url=origin,
        headers={**HEADERS, "Origin": origin},
    ) as client:
        response = client.post("/api/auth/register", json={**DEMO, "username": "Floor.Manager"})
        profile = response.raise_for_status().json()
        assert profile["user"]["username"] == "floor.manager"
        flags = response.headers["set-cookie"]
        assert all(
            k in flags
            for k in ("__Host-shiftrelay=", "HttpOnly", "Secure", "SameSite=strict", "Path=/")
        )
        assert "Domain=" not in flags
        assert "no-store" in response.headers["cache-control"]
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/api/shift").status_code == 412
        client.headers.update(scope(profile))
        token = client.cookies.get("__Host-shiftrelay")
        with client.app.state.accounts.db.transaction() as db:
            user = db.scalar(select(User))
            assert (
                user.password_hash.startswith("$argon2id$")
                and user.password_hash != DEMO["password"]
            )
            assert user.recovery_hash == fingerprint(profile["recovery_code"])
            assert db.scalar(select(Login.digest)) == fingerprint(token)
        assert client.get("/api/auth/session").json() == {
            k: v for k, v in profile.items() if k != "recovery_code"
        }
        assert (
            client.post(
                "/api/auth/register", json={**DEMO, "username": "floor.manager"}
            ).status_code
            == 409
        )
        assert client.get("/api/shift").is_success
        client.post("/api/auth/logout", json={}).raise_for_status()
        with client.app.state.accounts.db.transaction() as db:
            assert db.get(Login, fingerprint(token)) is None
        assert client.get("/api/shift").status_code == 401


def test_change_and_recover_rotate_codes_and_end_other_sessions(site):
    profile = register(site)
    other = TestClient(site.app, headers=HEADERS)
    login(other).raise_for_status()
    assert other.get("/api/shift").is_success
    updated = "First changed password"
    recovered = "A second changed password"
    change = {"password": DEMO["password"], "new_password": updated}
    assert (
        site.post("/api/auth/password", json={**change, "password": "incorrect"}).status_code == 400
    )
    assert (
        site.post("/api/auth/password", json={**change, "new_password": " " * 20}).status_code
        == 422
    )
    response = site.post("/api/auth/password", json=change).raise_for_status().json()
    assert response["recovery_code"] != profile["recovery_code"]
    assert other.get("/api/shift").status_code == 401
    assert login(other).status_code == 401
    assert login(other, password=updated).is_success
    form = {"username": "north", "new_password": recovered}
    for code in ("  ", profile["recovery_code"]):
        assert other.post("/api/auth/recover", json={**form, "code": code}).status_code == 400
    form["code"] = response["recovery_code"]
    reset = other.post("/api/auth/recover", json=form).raise_for_status().json()
    assert reset["recovery_code"] != response["recovery_code"]
    assert site.get("/api/shift").status_code == 401
    assert other.get("/api/shift").is_success
    assert site.post("/api/auth/recover", json=form).status_code == 400
    assert login(site, password=updated).status_code == 401
    assert login(site, password=recovered).is_success


def test_session_lifetime_and_limits(site):
    register(site)
    with site.app.state.accounts.db.transaction(write=True) as db:
        db.scalar(select(Login)).expires_at = 1
    assert site.get("/api/auth/session").json()["user"] is None
    assert site.get("/api/shift").status_code == 401
    limiter = site.app.state.accounts.limits
    for _ in range(10):
        limiter.check(("credential", "testclient", "north"), 10, 300)
    assert login(site).status_code == 429


def test_live_practice_switch_blocks_stale_writes(site):
    live = register(site)
    reading = {"line": 2, "state": "idle", "event_id": "test-copy"}
    assert site.post("/api/readings", json=reading).status_code == 403
    observation = site.post("/api/observations", json=reading).json()["event"]
    assert observation["operator"] == "@north" and observation["source"] == "manual"
    practice = (
        site.post("/api/workspaces/create", json={"name": "Practice", "demo": True})
        .raise_for_status()
        .json()
    )
    assert site.post("/api/observations", json=reading).status_code == 412
    site.headers.update(scope(practice))
    assert site.get("/api/workspaces/current").json()["topic"] is None
    assert site.get("/api/health").json()["mqtt"] == "disabled"
    assert site.post("/api/observations", json=reading).status_code == 403
    assert site.post("/api/readings", json=reading).json()["event"]["source"] == "demo"
    assert len(site.get("/api/shift").json()["events"]) > 1
    result = (
        site.post("/api/workspaces/switch", json={"workspace_id": live["workspace_id"]})
        .raise_for_status()
        .json()
    )
    site.headers.update(scope(result))
    assert site.get("/api/shift").json()["events"] == [observation]


def test_invitation_replacement_revocation_and_expiry(site):
    register(site)
    other = TestClient(site.app, headers=HEADERS)
    register(other, "another")

    def invite():
        return site.post("/api/workspaces/invite", json={}).raise_for_status().json()["code"]

    first = invite()
    second = invite()
    assert other.post("/api/workspaces/join", json={"code": first}).status_code == 400
    site.post("/api/workspaces/revoke", json={}).raise_for_status()
    assert other.post("/api/workspaces/join", json={"code": second}).status_code == 400
    expired = invite()
    with site.app.state.accounts.db.transaction(write=True) as db:
        assert db.scalar(select(Invitation.digest)) == fingerprint(expired)
        db.scalar(select(Invitation)).expires_at = 1
    assert other.post("/api/workspaces/join", json={"code": expired}).status_code == 400


def test_team_membership_ownership_and_stamped_records(site):
    owner = register(site)
    other = TestClient(site.app, headers=HEADERS)
    operator = register(other, "operator")
    third = TestClient(site.app, headers=HEADERS)
    register(third, "third")
    target = owner["workspace_id"]
    assert other.post("/api/workspaces/switch", json={"workspace_id": target}).status_code == 404
    assert other.get("/api/shift", headers=scope(owner)).status_code == 412
    assert site.post("/api/workspaces/remove", json={"username": "north"}).status_code == 409
    values = {"name": "West building", "site_contact": "West desk"}
    site.post("/api/workspaces/settings", json=values).raise_for_status()
    code = site.post("/api/workspaces/invite", json={}).json()["code"]
    joined = other.post("/api/workspaces/join", json={"code": code}).raise_for_status().json()
    assert joined["workspace_id"] == target
    assert third.post("/api/workspaces/join", json={"code": code}).status_code == 400
    other.headers.update(scope(joined))
    team = other.get("/api/workspaces/current").json()
    assert team["topic"] is None and team["site_contact"] == values["site_contact"]
    assert len(team["members"]) == 2
    for path, data in (
        ("settings", values),
        ("invite", {}),
        ("remove", {"username": "north"}),
        ("revoke", {}),
    ):
        assert other.post("/api/workspaces/" + path, json=data).status_code == 403
    board = other.get("/api/shift").json()
    note = {
        "line": 1,
        "shift_id": board["id"],
        "operator": "not the operator",
        "language": "en",
        "text": "Running.",
    }
    other.post("/api/notes", json=note).raise_for_status()
    assert site.get("/api/shift").json()["events"][0]["operator"] == "@operator"
    site.post("/api/workspaces/remove", json={"username": "operator"}).raise_for_status()
    assert other.get("/api/shift").status_code == 401
    assert login(other, "operator").json()["workspace_id"] == operator["workspace_id"]
    assert other.get("/api/shift").json()["events"] == []
    assert other.post("/api/workspaces/switch", json={"workspace_id": target}).status_code == 404


def test_mqtt_and_signed_reports_belong_to_one_workspace(site):
    register(site)
    other = TestClient(site.app, headers=HEADERS)
    register(other, "other")
    target = site.get("/api/workspaces/current").json()["topic"]
    another = other.get("/api/workspaces/current").json()["topic"]
    assert len(target) == 24 and target != another
    for line in range(1, 5):
        data = {
            "event_id": f"sequence-{line}",
            "line": line,
            "state": "running",
            "observed_at": datetime.now(UTC).isoformat(),
        }
        msg = SimpleNamespace(
            topic=f"shiftrelay/{target}/lines/{line}/status", payload=json.dumps(data).encode()
        )
        site.app.state.subscriber.on_message(None, None, msg)
    board = site.get("/api/shift").json()
    assert len(board["events"]) == 4 and not board["pending"]
    assert other.get("/api/shift").json()["events"] == []
    report = (
        site.post(
            "/api/handovers",
            json={"incoming": "East crew", "operator": "forged", "revision": board["revision"]},
        )
        .raise_for_status()
        .json()
    )
    assert report["operator"] == "@north"
    assert other.get(f"/api/handovers/{report['id']}").status_code == 404
    assert not other.get("/api/handovers").json()
    assert other.get("/api/shift").json()["previous"] is None
    assert (
        other.post("/api/assistant", json={"text": "Line 1"}).json()["findings"][0]["signal"]
        is None
    )
    msg.topic = f"shiftrelay/{another}/lines/4/status"
    site.app.state.subscriber.on_message(None, None, msg)
    assert len(other.get("/api/shift").json()["events"]) == 1
    assert site.get("/api/shift").json()["events"] == []


def test_legacy_records_are_preserved_but_never_assigned(site):
    with site.app.state.accounts.db.transaction(write=True) as db:
        db.execute(text("CREATE TABLE shifts (id INTEGER PRIMARY KEY, report TEXT)"))
        db.execute(text("INSERT INTO shifts (id, report) VALUES (1, 'private earlier record')"))
    register(site)
    assert site.get("/api/shift").json()["events"] == []
    assert site.get("/api/handovers").json() == []
    assert site.get("/api/handovers/1").status_code == 404
    with site.app.state.accounts.db.transaction() as db:
        assert db.scalar(text("SELECT report FROM shifts")) == "private earlier record"
