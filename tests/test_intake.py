import httpx
import pytest
from conftest import config

from shiftrelay.intake import interpret
from shiftrelay.schemas import NoteText


@pytest.mark.parametrize(
    ("lang", "text", "state"),
    [
        ("en", "Line 1 is running again.", "running"),
        ("en", "not running", "stopped"),
        ("en", "Production is on standby.", "idle"),
        ("en", "Machine is not stopped.", "unknown"),
        ("en", "Is the line running?", "unknown"),
        ("en", "Running or stopped", "unknown"),
        ("en", "It was running earlier.", "unknown"),
        ("en", "Machine should be running soon.", "unknown"),
        ("en", "runnning", "running"),
        ("en", "Operator on a break.", "unknown"),
        ("en", "...", "unknown"),
        ("bn", "মেশিন চালু আছে।", "running"),
        ("bn", "লাইন ৩ আবার চলছে।", "running"),
        ("bn", "লাইন ৩ চলছে না।", "stopped"),
        ("bn", "লাইন বন্ধ হয়ে গেছে।", "stopped"),
        ("bn", "লাইন বিরতিতে আছে।", "idle"),
        ("bn", "মেশিন কি চলছে?", "unknown"),
        ("bn", "চলছে নাকি বন্ধ", "unknown"),
        ("zh", "三号线恢复生产。", "running"),
        ("zh", "产线没有运行。", "stopped"),
        ("zh", "机器待机。", "idle"),
        ("zh", "机器没有停机。", "unknown"),
        ("zh", "已经停机了吗？", "unknown"),
        ("zh", "准备重新启动", "unknown"),
        ("zh", "三号线可能已停止", "unknown"),
    ],
)
def test_languages(lang, text, state):
    assert interpret(NoteText(language=lang, text=text), config())[0] == state


def test_local_only_by_default(monkeypatch):
    monkeypatch.setattr(
        httpx, "post", lambda *a, **kw: pytest.fail("Unexpected model network call")
    )
    assert interpret(NoteText(language="en", text="Belts silent."), config())[0] == "unknown"


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ('{"state":"stopped","quote":"Belts silent"}', "stopped"),
        ('{"state":"stopped","quote":"motor failure"}', "unknown"),
        ('{"state":"idle","quote":" "}', "unknown"),
        ('{"state":"red","quote":"Belts silent"}', "unknown"),
        ("Invalid JSON", "unknown"),
    ],
)
def test_optional_model_requires_quote(monkeypatch, reply, expected):
    def answer(url, **kwargs):
        assert url.endswith("/api/chat")
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"message": {"content": reply}}
        )

    monkeypatch.setattr(httpx, "post", answer)
    predicted, _ = interpret(
        NoteText(language="en", text="Belts silent."), config(ollama_model="example")
    )
    assert predicted == expected


def test_optional_model_outage_is_reviewable(monkeypatch):
    def unavailable(*args, **kwargs):
        raise httpx.ConnectTimeout("Not connected")

    monkeypatch.setattr(httpx, "post", unavailable)
    predicted, _ = interpret(
        NoteText(language="en", text="Belts silent."), config(ollama_model="example")
    )
    assert predicted == "unknown"
