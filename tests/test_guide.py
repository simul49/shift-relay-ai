"""The assistant can explain the project without reading private records."""

import httpx
import pytest
from conftest import config

from shiftrelay.assistant import ask
from shiftrelay.guide import ARTICLES, REFERENCE, topic_for
from shiftrelay.safety import chat_hazard, hazard_in
from shiftrelay.schemas import AssistantQuestion


@pytest.mark.parametrize(
    "topic,request_text,expected",
    [
        ("tour", "How does ShiftRelay work?", "Create handover"),
        (
            "tour",
            "How does ShiftRelay work? Give a four-step tour including Overview and Handovers.",
            "Create handover",
        ),
        ("tour", "Explain this whole project step by step", "Needs review"),
        ("tour", "Where do I get started with this app?", "Activity"),
        ("account", "How do I create an account?", "recovery code"),
        ("account", "How do I reset my password?", "Forgot password?"),
        ("workspace", "How do I switch workspaces?", "Active workspace"),
        ("team", "How do I invite a teammate?", "24 hours"),
        ("team", "Where do I paste my invitation code?", "Join another team"),
        ("reading", "How do I add a manual reading?", "Save observation"),
        ("note", "Where do I add a note for line 2?", "Reported state"),
        ("review", "How do I review a mismatch?", "Save follow-up"),
        ("monitor", "How does the floor monitor work?", "5 seconds"),
        ("voice", "How do I enable voice?", "Whisper"),
        ("mqtt", "Where do I connect MQTT?", "MQTT topics"),
        ("incident", "What does the Emergency help button do?", "Save to log"),
        ("activity", "How do I search the activity log?", "Search this shift"),
        ("handover", "Why can't I sign my handover?", "Review incidents"),
        ("handover", "How do I start a new shift?", "Sign & start next shift"),
        ("archive", "How to print a signed report?", "Print"),
        ("chat", "How does the assistant work?", "Clear chat"),
        ("architecture", "How is ShiftRelay built?", "FastAPI"),
        ("deployment", "How do I deploy this project?", "docker compose up"),
        ("tour", "এই প্রকল্প কীভাবে কাজ করে?", "শিফট"),
        ("note", "কীভাবে নোট লিখব?", "Save note"),
        ("team", "সহকর্মীকে কীভাবে আমন্ত্রণ জানাব?", "Join workspace"),
        ("handover", "শিফট হস্তান্তর কীভাবে করব?", "Next operator"),
        ("architecture", "ShiftRelay কী প্রযুক্তি ব্যবহার করে?", "SQLAlchemy"),
        ("tour", "这个项目怎么用？", "交接"),
        ("note", "如何添加操作员记录？", "Save note"),
        ("team", "如何邀请同事？", "Join workspace"),
        ("handover", "如何签署交接报告？", "Sign & start next shift"),
        ("architecture", "介绍 ShiftRelay 的架构", "FastAPI"),
    ],
)
def test_use_guide_without_database_or_model(monkeypatch, topic, request_text, expected):
    def forbidden(*a, **k):
        pytest.fail("The local product guide needs no external service or workspace records.")

    monkeypatch.setattr(httpx, "post", forbidden)
    result = ask(AssistantQuestion(text=request_text), config(ollama_model="not-needed"), forbidden)
    assert result["intent"] == result["method"] == "guide"
    article = ARTICLES[topic]
    assert result["answer"] == article.text(result["language"])
    assert result["destination"] == article.destination
    assert expected in result["answer"]
    assert not result["evidence"] and not result["lines"]
    assert article.en in REFERENCE


def test_local_guide_does_not_change_notes_or_suppress_real_hazards():
    assert hazard_in("Emergency help") == "other"
    assert chat_hazard("How do I use the emergency help button?") is None
    assert chat_hazard("Help me now! How do I use the emergency help button?") == "other"
    assert chat_hazard("Where is Emergency help? I see smoke!") == "fire"
    assert chat_hazard("How do I log an incident? Someone is injured.") == "medical"


@pytest.mark.parametrize(
    "text",
    [
        "How do I make a Python game?",
        "What is an MQTT broker?",
        "How does Java work?",
        "Write a story about a robot",
        "How do I join a SQL table?",
        "Explain a memory leak in Python",
    ],
)
def test_general_prompts_have_no_unrelated_navigation(text):
    assert topic_for(text) is None


def test_disabled_mqtt_explains_the_actual_workspace_mode(client, live_client):
    request = {"text": "Why is MQTT disabled?"}
    practice = client.post("/api/assistant", json=request).raise_for_status().json()
    live = live_client.post("/api/assistant", json=request).raise_for_status().json()
    assert "Practice workspaces" in practice["answer"]
    assert "./start.sh --mqtt" in live["answer"]
    assert practice["destination"] == live["destination"] == "connections"
    assert all(len(result["findings"]) == 4 for result in (practice, live))


def test_local_guide_handles_a_provider_outage_without_evidence(client):
    result = (
        client.post(
            "/api/assistant", json={"text": "How do I record a note?", "provider": "deepseek"}
        )
        .raise_for_status()
        .json()
    )
    assert result["method"] == "guide"
    assert result["fallback"] == "unconfigured"
    assert result["destination"] == "note"
    assert result["evidence"] == [] and "Save note" in result["answer"]
