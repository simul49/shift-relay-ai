"""Conservative hazard triage and a shift-independent incident log.

A detected phrase is a prompt for human attention, never proof of danger or
clearance. No language model participates in an emergency decision.
"""

import json
import re
import unicodedata
from copy import deepcopy
from pathlib import Path

from .schemas import Category

# Strip narrow, explicit denials and drill labels, not the rest of a sentence.
# "No smoke, but someone is injured" must still be noticed.
_RULES = json.loads(Path(__file__).with_name("hazards.json").read_text(encoding="utf-8"))
_IGNORE = re.compile(_RULES["ignore"])
_CHAT_REQUEST = re.compile(_RULES["chat_request"])
_HAZARDS: tuple[tuple[Category, re.Pattern], ...] = tuple(
    (category, re.compile(pattern)) for category, pattern in _RULES["hazards"].items()
)


def hazard_in(text: str) -> Category | None:
    clean = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    clean = _IGNORE.sub(" ", " ".join(clean.split()))
    return next((category for category, pattern in _HAZARDS if pattern.search(clean)), None)


def chat_hazard(text: str) -> Category | None:
    """A request for help writing or studying is not itself a distress signal.

    Remove just the conversational prefix and check the entire remaining message.
    Saved operational notes still use the original conservative rules.
    """
    clean = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    return hazard_in(_CHAT_REQUEST.sub(" ", clean))


def incident_log(previous: dict | None, events: list[dict]) -> list[dict]:
    """Replay append-only updates and carry all unfinished reports across shifts."""
    active = {
        i["report"]["id"]: deepcopy(i)
        for i in (previous or {}).get("incidents", [])
        if i["close"] is None
    }
    for event in sorted(events, key=lambda e: e["id"]):
        if event["kind"] == "incident":
            active[event["id"]] = {"report": event, "ack": None, "close": None}
        elif event["kind"] in {"ack", "close"}:
            report_id = int(event["reference"])
            if report_id in active:
                active[report_id][event["kind"]] = event
    return sorted(
        active.values(), key=lambda i: (bool(i["close"]), bool(i["ack"]), -i["report"]["id"])
    )
