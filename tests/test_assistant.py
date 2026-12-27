import json

import httpx
import pytest
from conftest import TestClient, config

from shiftrelay.assistant import ask
from shiftrelay.intake import interpret
from shiftrelay.main import create_app
from shiftrelay.schemas import AssistantQuestion, NoteText


def question(client, text, **options):
    return client.post("/api/assistant", json={"text": text, **options}).raise_for_status().json()


@pytest.mark.parametrize(
    ("text", "intent", "language"),
    [
        ("Summarize the shift", "summary", "en"),
        ("Monitor everything", "summary", "en"),
        ("What needs review?", "review", "en"),
        ("Are all sensors reporting?", "sensors", "en"),
        ("Show open incidents", "incidents", "en"),
        ("What did the operators say?", "notes", "en"),
        ("Which lines are down?", "stops", "en"),
        ("শিফটের সারাংশ", "summary", "bn"),
        ("কী কী যাচাই করতে হবে?", "review", "bn"),
        ("সেন্সর কি কাজ করছে?", "sensors", "bn"),
        ("অমীমাংসিত ঘটনা দেখাও", "incidents", "bn"),
        ("শেষ নোট দেখাও", "notes", "bn"),
        ("কোন লাইন বন্ধ?", "stops", "bn"),
        ("概述本班情况", "summary", "zh"),
        ("哪些需要复核？", "review", "zh"),
        ("传感器状态", "sensors", "zh"),
        ("查看事件记录", "incidents", "zh"),
        ("最新记录", "notes", "zh"),
        ("哪些生产线停机？", "stops", "zh"),
    ],
)
def test_assistant_presets(client, text, intent, language):
    before = client.get("/api/shift").json()
    result = question(client, text)
    assert result["intent"] == intent
    assert result["language"] == language
    assert result["method"] == "similarity"
    assert result["shift_id"] == before["id"]
    assert result["active_incidents"] == 0
    assert result["answer"]
    assert client.get("/api/shift").json()["revision"] == before["revision"]
    assert (
        set(result["lines"])
        == {
            "summary": {1, 2, 3, 4},
            "review": {2, 3},
            "sensors": {1, 2, 3, 4},
            "stops": {2, 3},
            "notes": set(),
            "incidents": set(),
        }[intent]
    )
    for finding in result["findings"]:
        item = before["lines"][finding["line"] - 1]
        for key in ["signal", "note", "review", "state", "code"]:
            assert finding[key] == item[key]
    if intent == "notes":
        assert result["evidence"] == [e for e in before["events"] if e["kind"] == "note"]


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("There is a fire, stop the machine!", "emergency"),
        ("Please call a doctor", "emergency"),
        ("বিপদ, আগুন লেগেছে", "emergency"),
        ("二号线有人受伤", "emergency"),
        ("call 112", "emergency"),
        ("help", "emergency"),
        ("Restart line 03", "limits"),
        ("Is line 1 safe?", "limits"),
        ("Turn machine 2 off", "limits"),
        ("Please shut down 3", "limits"),
        ("Reset the motor", "limits"),
        ("Can you call my manager?", "limits"),
        ("এটা কি নিরাপদ?", "limits"),
        ("请重启设备", "limits"),
    ],
)
def test_high_priority_does_not_use_db_or_model(monkeypatch, text, intent):
    def forbidden(*args, **kwargs):
        pytest.fail("Unnecessary model or database request")

    monkeypatch.setattr(httpx, "post", forbidden)
    settings = config(ollama_model="example")
    result = ask(AssistantQuestion(text=text), settings, forbidden)
    assert result["intent"] == intent
    assert result["method"] == "policy"
    assert result["evidence"] == [] and result["as_of"] is None
    if intent == "emergency":
        assert result["category"]
        interpret(NoteText(text=text, language=result["language"]), settings)


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("Line 03?", [3]),
        ("What about cartoning?", [3]),
        ("Line two", [2]),
        ("লাইন ৩ এর অবস্থা কী?", [3]),
        ("二号线", [2]),
        ("四号生产线", [4]),
        ("Compare lines 1 and 3", [1, 3]),
        ("lines 02, 03 & 04", [2, 3, 4]),
        ("一号线和三号线", [1, 3]),
    ],
)
def test_line_evidence(client, text, lines):
    result = question(client, text)
    assert result["intent"] == "line"
    assert result["lines"] == lines


def test_follow_up_and_language_override(client):
    reply = question(client, "What about it?", context_line=3, language="zh")
    assert reply["lines"] == [3] and reply["language"] == "zh"
    assert "读数" in reply["answer"]
    assert reply["findings"][0]["code"] == "mismatch"
    assert question(client, "Line 1", context_line=2)["lines"] == [1]


def test_direct_answer_cites_sensor_and_abstains_when_stale(client, monkeypatch):
    line = question(client, "Line 3")
    reading = line["findings"][0]["signal"]
    assert "stopped" in line["answer"] and f"#{reading['id']}" in line["answer"]
    monkeypatch.setattr("shiftrelay.service.now_ms", lambda: reading["at"] + 3_600_000)
    stale = question(client, "Line 3")
    assert "no current reading" in stale["answer"]
    assert "stopped" not in stale["answer"]
    assert stale["findings"][0]["state"] == "unknown"
    assert stale["findings"][0]["signal"] == reading


@pytest.mark.parametrize(
    "text",
    [
        "Line 12 status",
        "Line five",
        "Line 9 and line 1",
        "Which line 0 is down?",
        "What is the weather?",
        "八号线",
        "লাইন ৫",
        "Lines 1 and 11",
    ],
)
def test_unsupported_questions_abstain(client, text):
    reply = question(client, text)
    assert reply["intent"] == "unknown"
    assert not reply["lines"] and not reply["evidence"]


@pytest.mark.parametrize(
    "invalid",
    [
        {"text": ""},
        {"text": "x" * 601},
        {"context_line": False},
        {"context_line": 0},
        {"context_line": 6},
        {"language": "other"},
        {"dispatch": "yes"},
    ],
)
def test_validate_request(client, invalid):
    assert client.post("/api/assistant", json={"text": "status"} | invalid).status_code == 422


def test_real_incident_citations(client):
    data = {"line": 2, "operator": "Team lead", "event_id": "trial", "category": "medical"}
    incident = client.post("/api/incidents", json=data).raise_for_status().json()["event"]
    result = question(client, "show all open incidents")
    assert result["evidence"] == [incident]
    assert question(client, "Line 2")["evidence"] == [incident]
    assert not question(client, "Line 4")["evidence"]
    assert question(client, "Monitor everything")["active_incidents"] == 1


@pytest.mark.parametrize(
    ("content", "intent"),
    [
        (json.dumps({"intent": "notes"}), "notes"),
        ("bad response", "unknown"),
        (json.dumps({"intent": "operate"}), "unknown"),
        (json.dumps({"intent": "summary", "answer": "invented"}), "unknown"),
        (None, "unknown"),
    ],
)
def test_optional_model_only_routes(monkeypatch, content, intent):
    calls = []

    def model(url, **kwargs):
        calls.append(kwargs["json"]["messages"])
        if content is None:
            raise httpx.ReadTimeout("Offline")
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"message": {"content": content}}
        )

    monkeypatch.setattr(httpx, "post", model)
    with TestClient(create_app(config(ollama_model="example"))) as client:
        before = client.get("/api/shift").json()
        reply = question(client, "QXZV")
        assert len(calls) == 1 and calls[0][-1]["content"] == "QXZV"
        assert reply["intent"] == intent
        assert "invented" not in reply["answer"]
        assert client.get("/api/shift").json()["revision"] == before["revision"]
