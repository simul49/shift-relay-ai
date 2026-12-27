"""LangGraph workflow. Only recorded events can supply a line state or a citation."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .schemas import LINES

MINUTE = 60_000


def stop_trends(previous: dict | None, events: list[dict], now: int, stale_minutes: int):
    """Continue observed stop sequences through shift boundaries without replaying old shifts."""
    last = {line["id"]: line["signal"] for line in (previous or {}).get("lines", [])}
    trends = {}
    for number in LINES:
        earlier = (previous or {}).get("stop_trends", {}).get(str(number), {})
        signal = last.get(number)
        since = earlier.get("since")
        if not since and signal and signal["state"] == "stopped":
            # An older signed report has only the last signal, so do not infer an earlier start.
            since = {key: signal[key] for key in ("at", "id")}
        trends[str(number)] = {
            "since": since,
            "recent": [e for e in earlier.get("recent", []) if now - e["at"] <= 30 * MINUTE],
        }

    # The event log is newest first. A gap past the freshness window breaks continuity.
    for event in reversed(events):
        if event["kind"] != "signal":
            continue
        number = event["line"]
        trend = trends[str(number)]
        prior = last.get(number)
        if event["state"] != "stopped":
            trend["since"] = None
        else:
            point = {"id": event["id"], "at": event["at"]}
            new_stop = prior is None or prior["state"] != "stopped"
            if new_stop or event["at"] - prior["at"] >= stale_minutes * MINUTE:
                trend["since"] = point
            if new_stop and now - event["at"] <= 30 * MINUTE:
                trend["recent"].append(point)
        last[number] = event
    return trends


class Evidence(TypedDict, total=False):
    shift_id: int
    timestamp: int
    stale_ms: int
    events: list[dict]
    claims: dict[int, dict]
    signals: dict[int, dict]
    reviews: dict[int, dict]
    lines: list[dict]
    pending: int
    revision: str


def collect_notes(data: Evidence):
    notes, reviews = {}, {}
    for item in data["events"]:
        if item["kind"] == "note" and item["state"] != "context":
            notes[item["line"]] = item
        if item["kind"] == "review" and item["shift_id"] == data["shift_id"]:
            reviews[item["line"]] = item
    return {"claims": notes, "reviews": reviews}


def collect_signals(data: Evidence):
    return {"signals": {e["line"]: e for e in data["events"] if e["kind"] == "signal"}}


def classify(note: dict | None, signal: dict | None, stale: bool) -> str:
    if signal is None:
        return "missing"
    if stale:
        return "stale"
    if note:
        if note["state"] == "unknown":
            return "uncertain"
        if note["state"] != signal["state"]:
            return "mismatch" if signal["at"] >= note["at"] else "pending"
    if signal["state"] in {"stopped", "idle"}:
        return signal["state"]
    return "clear"


RANK = {
    "mismatch": 0,
    "stopped": 1,
    "pending": 2,
    "missing": 3,
    "stale": 4,
    "uncertain": 5,
    "idle": 6,
    "clear": 7,
}


def reconcile(data: Evidence):
    lines = []
    for line, name in LINES.items():
        note = data["claims"].get(line)
        signal = data["signals"].get(line)
        stale = bool(signal and data["timestamp"] - signal["at"] >= data["stale_ms"])
        code = classify(note, signal, stale)
        key = f"{data['shift_id']}:{line}:{code}:{note['id'] if note else 0}:{signal['id'] if signal else 0}"
        review = data["reviews"].get(line)
        if not review or review["reference"] != key:
            review = None
        lines.append(
            {
                "id": line,
                "name": name,
                "signal": signal,
                "note": note,
                "code": code,
                "rank": RANK[code],
                "review": review,
                "reference": key,
                "state": signal["state"] if signal and not stale else "unknown",
            }
        )
    return {"lines": lines}


def summarize(data: Evidence):
    lines = data["lines"]
    last_id = max((event["id"] for event in data["events"]), default=0)
    return {
        "pending": sum(line["code"] != "clear" and not line["review"] for line in lines),
        "revision": f"{data['shift_id']}-{last_id}-"
        + "-".join(str(line["rank"]) for line in lines),
    }


def build_graph():
    graph = StateGraph(Evidence)
    graph.add_node("operator_evidence", collect_notes)
    graph.add_node("telemetry_evidence", collect_signals)
    graph.add_node("reconcile", reconcile)
    graph.add_node("check_reviews", summarize)
    graph.add_edge(START, "operator_evidence")
    graph.add_edge(START, "telemetry_evidence")
    graph.add_edge(["operator_evidence", "telemetry_evidence"], "reconcile")
    graph.add_edge("reconcile", "check_reviews")
    graph.add_edge("check_reviews", END)
    return graph.compile()


workflow = build_graph()


def analyze(shift_id: int, events: list[dict], timestamp: int, stale_minutes: int):
    # Receipt order is only a tie breaker. Late MQTT deliveries cannot replace newer evidence.
    ordered = sorted(events, key=lambda e: (e["at"], e["id"]))
    result = workflow.invoke(
        {
            "shift_id": shift_id,
            "events": ordered,
            "timestamp": timestamp,
            "stale_ms": stale_minutes * 60_000,
        }
    )
    return {k: result[k] for k in ("lines", "pending", "revision")}
