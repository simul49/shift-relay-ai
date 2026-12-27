import io
import json
import wave
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from conftest import TestClient, config

from scripts.evaluate import evaluate
from shiftrelay.intake import interpret
from shiftrelay.main import create_app
from shiftrelay.mqtt import parse_reading
from shiftrelay.schemas import NoteText
from shiftrelay.service import Problem
from shiftrelay.voice import MAX_BYTES, decode, verify_script

TOPIC = "shiftrelay/lines/3/status"


def message(**changes):
    return json.dumps(
        {
            "line": 3,
            "event_id": "demo-device-1",
            "state": "idle",
            "observed_at": datetime.now(UTC).isoformat(),
            **changes,
        }
    ).encode()


@pytest.mark.parametrize(
    "raw",
    [
        b"broken",
        b"a" * 4097,
        message(line=1),
        message(observed_at=None),
        message(state="green"),
        message(event_id=""),
    ],
)
def test_invalid_mqtt_inputs(raw):
    with pytest.raises(ValueError):
        parse_reading(TOPIC, raw)


def test_mqtt_delivery(live_client):
    client = live_client
    receiver = client.app.state.subscriber
    packet = SimpleNamespace(
        topic=TOPIC.replace("shiftrelay/", f"shiftrelay/{client.topic}/"), payload=message()
    )
    for _ in range(2):
        receiver.on_message(None, None, packet)
    data = client.get("/api/shift").json()
    assert len(data["events"]) == 1
    assert data["lines"][2]["signal"]["source"] == "mqtt"
    assert data["lines"][2]["state"] == "idle"


def test_note_preview_consistency(client):
    result = client.post(
        "/api/notes",
        json={
            "line": 1,
            "operator": "Elena",
            "language": "en",
            "text": "Running",
            "preview_state": "idle",
            "shift_id": 1,
        },
    )
    assert result.status_code == 409
    assert len(client.get("/api/shift").json()["events"]) == 16


def test_disagreeing_model_agents_abstain(monkeypatch):
    roles = []

    def answer(url, **kwargs):
        roles.append(kwargs["json"]["messages"][0]["content"])
        state = "stopped" if len(roles) == 1 else "idle"
        text = json.dumps({"state": state, "quote": "Belts silent"})
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"message": {"content": text}}
        )

    monkeypatch.setattr(httpx, "post", answer)
    state, method = interpret(
        NoteText(language="en", text="Belts silent."), config(ollama_model="example")
    )
    assert (state, method) == ("unknown", "uncertain")
    assert len(roles) == 2 and roles[0] != roles[1]


def test_transcription_requires_enabled_voice(client):
    r = client.post(
        "/api/transcribe",
        files={"audio": ("note.wav", b"audio", "audio/wav")},
        data={"language": "en"},
    )
    assert r.status_code == 503


def test_audio_limit(client):
    r = client.post(
        "/api/transcribe",
        files={"audio": ("note.wav", b"x" * (MAX_BYTES + 1), "audio/wav")},
        data={"language": "en"},
    )
    assert r.status_code == 413


@pytest.mark.parametrize(
    ("lang", "text"),
    [("bn", "wrong script"), ("zh", "hello"), ("en", "运行正常"), ("bn", "বানানানানানানানানানা"), ("en", "")],
)
def test_rejects_unreliable_transcription(lang, text):
    with pytest.raises(Problem) as caught:
        verify_script(text, lang)
    assert caught.value.status == 422


def wav(seconds):
    with io.BytesIO() as buffer:
        with wave.open(buffer, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)
            output.writeframes(b"\0\0" * seconds * 16_000)
        return buffer.getvalue()


def test_invalid_audio_duration_and_format():
    pytest.importorskip("faster_whisper")
    for payload in [wav(61), b"not an audio recording", wav(0)]:
        with pytest.raises(Problem):
            decode(payload)


def test_transcription_does_not_create_a_note():
    pytest.importorskip("faster_whisper")

    class FakeModel:
        @staticmethod
        def transcribe(samples, language, **options):
            assert language == "bn"
            assert samples.shape == (16000,)
            return [SimpleNamespace(text="লাইন চলছে।")], None

    with TestClient(create_app(config(voice=True))) as http:
        http.app.state.speech.models["bangla"] = FakeModel()
        before = http.get("/api/shift").json()["revision"]
        answer = http.post(
            "/api/transcribe",
            files={"audio": ("note.wav", wav(1), "audio/wav")},
            data={"language": "bn"},
        )
        assert answer.json() == {"text": "লাইন চলছে।", "language": "bn"}
        assert http.get("/api/shift").json()["revision"] == before


def test_evaluation_is_reproducible_without_model():
    summary, rows = evaluate()
    assert len(set(row["id"] for row in rows)) == summary["scenarios"] == 45
    assert summary["notes_only"]["fn"] == 12
    assert summary["combined"]["fn"] == 0
    assert summary["combined"]["fp"] == 3
