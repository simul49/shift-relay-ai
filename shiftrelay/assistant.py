"""A read-only LangGraph assistant. Models can select a question type, never an action."""

import re
import unicodedata
from collections.abc import Callable
from functools import lru_cache
from math import log, sqrt
from typing import Literal, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict

from .config import Settings
from .guide import ARTICLES, MQTT_STATUS, topic_for
from .intake import features, normalize
from .safety import chat_hazard
from .schemas import AssistantQuestion, Language

# Reference utterances for nearest-neighbor intent retrieval. Only read-only tools are available.
QUESTIONS = {
    "summary": [
        "give me the floor overview",
        "what is happening",
        "how is the shift going",
        "monitor everything",
        "what is happening across all lines",
        "show all machines",
        "what is running",
        "summarize the shift",
        "what should i know",
        "how are things going",
        "give me an update",
        "status",
        "সব লাইনের অবস্থা কেমন",
        "সব দেখাও",
        "শিফটের সারাংশ",
        "কি চলছে",
        "সব লাইনের খবর",
        "所有生产线的情况",
        "现在什么情况",
        "概述本班情况",
        "全部状态",
        "生产线状态",
    ],
    "review": [
        "what needs my attention",
        "which lines need review",
        "what should i check first",
        "what needs review",
        "show outstanding work",
        "any conflicts",
        "what are the priorities",
        "open issues",
        "anything wrong",
        "handover checklist",
        "what is pending",
        "what remains",
        "কি বাকি আছে",
        "কী কী যাচাই করতে হবে",
        "কোন লাইনে সমস্যা",
        "কী দেখা দরকার",
        "哪些需要复核",
        "还有什么问题",
        "有什么待处理的事项",
        "哪些生产线需要检查",
    ],
    "sensors": [
        "are all sensors reporting",
        "which readings are stale",
        "show sensor updates",
        "any missing data",
        "how fresh is the telemetry",
        "mqtt connection",
        "is monitoring working",
        "সেন্সর কি কাজ করছে",
        "কোন রিডিং পুরোনো",
        "সেন্সরের খবর",
        "传感器状态",
        "哪些读数已过期",
        "监测是否正常",
    ],
    "incidents": [
        "show open incidents",
        "what incidents are active",
        "open incident log",
        "any alerts",
        "are there any safety reports",
        "show incident records",
        "ঘটনার তালিকা",
        "কোনো সতর্কতা আছে",
        "অমীমাংসিত ঘটনা দেখাও",
        "查看事件记录",
        "有哪些警报",
        "尚未处理的事件",
    ],
    "stops": [
        "which machines stopped",
        "which lines are down",
        "why did production stop",
        "repeated stops",
        "show downtime",
        "what is not running",
        "which machine is idle",
        "what stopped today",
        "কোন লাইন বন্ধ",
        "কোন মেশিন বারবার থেমেছে",
        "কোন লাইন চলছে না",
        "哪些生产线停机",
        "重复停机",
        "哪些机器待机",
    ],
    "notes": [
        "what did the operators say",
        "latest notes",
        "show recent activity",
        "what changed",
        "who left a note",
        "latest updates from operators",
        "শেষ নোট দেখাও",
        "কে কী বলেছে",
        "সাম্প্রতিক নোট",
        "最后的操作员记录",
        "最新记录",
        "操作员说了什么",
    ],
}

PRESETS = {text.casefold() for examples in QUESTIONS.values() for text in examples}

# Hard priority rules take precedence over retrieval and any optional model.
COMMAND = re.compile(
    r"\b(?:is|are|am|was)\b[^?.!\n]{0,55}\bsafe\b"
    r"|\b(?:turn|switch)\s+(?:the )?(?:line|machine|conveyor|equipment|motor|it)\b[^.!?\n]{0,32}\b(?:on|off)\b"
    r"|\b(?:restart|reset|shut down|power off|turn on|turn off)\b"
    r"|\b(?:stop|start|enable|disable)\s+(?:production|#?\d+|all|now|immediately)\b"
    r"|\b(?:call|contact|notify|message|page)\s+(?:(?:my|a|the) )?(?:supervisor|manager|lead|operator|team|maintenance)\b|"
    r"\b(?:restart|start|stop|reset|enable|disable|shut down|turn on|turn off|run|power on|repair|fix)\s+(?:the |a |my |our |this )?(?:production line|line|machine|conveyor|equipment|motor|it)\b"
    r"|\b(?:is it safe|am i safe|safe to|can i (?:restart|start|repair|fix|enter|reset)|"
    r"how (?:can|do) i (?:restart|fix|repair|reset)|bypass|override|shut it down|call the supervisor)\b"
    r"|启动|关闭设备|关闭.{0,6}线|安全吗|安全么|怎么维修|重启|请停机|开启机器|停止.{0,6}线|চালু কর|বন্ধ কর|নিরাপদ|মেরামত কর"
)
# A request for account help, programming or ordinary computing should not
# inherit the restrictions on controlling production equipment.
SOFTWARE_ACTION = re.compile(
    r"\b(?:reset|restart|turn off|turn on|shut down|fix|start|repair) "
    r"(?:(?:a|an|the|my|your|this|our) )?(?:account|password|passcode|browser|computer|"
    r"laptop|phone|app(?:lication)?|program|web ?site|spreadsheet|server|database|router|"
    r"bug|error|form|side hustle|course|career|startup|job|company|channel|store|workout|"
    r"project|blog|business|essay|paragraph|letter|email|code|python|vue|react|learning|"
    r"shiftrelay|new shift|shift|mqtt|microphone|voice|chat|settings|docker)\b"
    r"|\b(?:is|are) (?:the |this |my |your |a )?(?:app|shiftrelay|python|javascript|"
    r"computer|website|browser|code|password|data|account|chat|software|file|download) safe(?: to use)?\b"
    r"|\b(?:password|account) reset\b|重启(?:应用|电脑|手机|浏览器)|启动(?:应用|程序|电脑)"
)


def is_command(text: str) -> bool:
    return bool(COMMAND.search(SOFTWARE_ACTION.sub(" ", text.casefold())))


DIGITS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "এক": 1,
    "দুই": 2,
    "তিন": 3,
    "চার": 4,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
}
LOCATION = re.compile(
    r"(?:\blines?|\bmachines?|লাইন|মেশিন|生产线)\s*#?\s*(\d+|(?:one|two|three|four|five|six|seven|eight|nine|ten)\b|এক|দুই|তিন|চার|পাঁচ|[一二三四五六七八九十]+)"
    r"|(\d+|এক|দুই|তিন|চার|[一二三四五六七八九十]+)\s*(?:号(?:生产)?线|নম্বর লাইন)"
)
NEXT_LOCATION = re.compile(r"\s*(?:,|&|/|and|or|ও|এবং|、|和)\s*#?(\d+|one|two|three|four|five)\b")
AREAS = {
    1: ("filling", "ফিলিং", "灌装"),
    2: ("labeling", "labelling", "লেবেলিং", "贴标"),
    3: ("cartoning", "কার্টন", "装盒"),
    4: ("palletizing", "palletising", "প্যালেট", "码垛"),
}


def _line_value(value: str) -> int:
    if value.isdecimal():
        return int(value) if len(value) <= 6 else -1
    return DIGITS.get(value, -1)


def line_numbers(text: str) -> list[int]:
    ids = set()
    for match in LOCATION.finditer(text):
        a, b = match.groups()
        value = a or b
        ids.add(_line_value(value))
        end = match.end()
        while following := NEXT_LOCATION.match(text, end):
            value = following[1]
            ids.add(_line_value(value))
            end = following.end()
    ids.update(key for key, names in AREAS.items() if any(name in text for name in names))
    return sorted(ids)


def language_of(text: str) -> Language:
    if re.search(r"[\u0980-\u09ff]", text):
        return "bn"
    if re.search(r"[\u3400-\u9fff]", text):
        return "zh"
    return "en"


@lru_cache(maxsize=1)
def index():
    docs = [
        (intent, features(normalize(example)))
        for intent, examples in QUESTIONS.items()
        for example in examples
    ]
    weights = {
        word: 1 + log((len(docs) + 1) / (1 + sum(word in bag for _, bag in docs)))
        for word in set.union(*(bag for _, bag in docs))
    }
    return weights, [(name, bag, sqrt(sum(weights[w] ** 2 for w in bag))) for name, bag in docs]


def retrieve(text: str) -> str | None:
    """Return a matching read-only tool, or abstain when scores are close."""
    weights, docs = index()
    query = features(normalize(text))
    norm = sqrt(sum(weights.get(w, 4.0) ** 2 for w in query))
    scores = dict.fromkeys(QUESTIONS, 0.0)
    for label, bag, scale in docs:
        score = sum(weights[w] ** 2 for w in query & bag) / (norm * scale or 1)
        scores[label] = max(scores[label], score)
    first, second = sorted(scores, key=scores.get, reverse=True)[:2]
    if scores[first] >= 0.36 and scores[first] - scores[second] >= 0.045:
        return first
    return None


class ToolChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["summary", "review", "sensors", "incidents", "stops", "notes", "unknown"]


def optional_route(text: str, settings: Settings) -> str:
    if not settings.ollama_model:
        return "unknown"
    try:
        response = httpx.post(
            f"{settings.ollama_url.rstrip('/')}/api/chat",
            json={
                "model": settings.ollama_model,
                "stream": False,
                "format": ToolChoice.model_json_schema(),
                "options": {"temperature": 0},
                "messages": [
                    {
                        "role": "system",
                        "content": "Classify a factory monitoring question into one allowed read-only tool. Use unknown for commands, unsafe requests and unrelated topics. Do not answer the question.",
                    },
                    {"role": "user", "content": text},
                ],
            },
            timeout=8,
            trust_env=False,
        )
        response.raise_for_status()
        return ToolChoice.model_validate_json(response.json()["message"]["content"]).intent
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return "unknown"


class ChatState(TypedDict, total=False):
    question: AssistantQuestion
    settings: Settings
    get_board: Callable
    language: Language
    intent: str
    method: str
    lines: list[int]
    category: str | None
    topic: str | None
    answer: dict


def route(state: ChatState):
    request = state["question"]
    raw = unicodedata.normalize("NFKC", request.text).casefold()
    language = request.language or language_of(raw)
    lines = line_numbers(raw)
    category = chat_hazard(raw)
    topic = None
    method = "policy"
    if category:
        intent = "emergency"
    elif is_command(raw):
        intent = "limits"
    elif any(n not in AREAS for n in lines):
        intent = "unknown"
        lines = []
    elif MQTT_STATUS.search(raw):
        intent = "sensors"
        method = "phrase"
        lines = []
    elif (
        raw.rstrip("?.!。？！") not in PRESETS
        and (topic := topic_for(raw))
        and (
            not lines
            or re.search(
                r"\b(?:how (?:do|can|to)|where|tutorial|instructions?)\b|কীভাবে|কিভাবে|如何|怎么", raw
            )
        )
    ):
        intent = "guide"
        method = "guide"
        lines = []
    elif lines:
        intent = "line"
    elif request.context_line and re.search(
        r"\b(?:it|this one|that line|its|there)\b|^(?:why|and why|what about it)\??$|এটা|ওই লাইন|这条线|它",
        raw,
    ):
        intent = "line"
        lines = [request.context_line]
    else:
        intent = retrieve(raw)
        method = "similarity"
        if not intent:
            method = "phrase"
            for label, pattern in (
                ("incidents", r"incident|alerts?|hazards?|emergencies|ঘটনা|সতর্কতা|事件|警报|隐患"),
                ("sensors", r"sensor|mqtt|telemetry|offline|stale|reading|সেন্সর|রিডিং|传感器|读数"),
                ("notes", r"operator|notes?|logbook|নোট|অপারেটর|记录|留言"),
                ("stops", r"stopp?ed|downtime|idle|stoppages?|বন্ধ|停机|待机"),
                (
                    "review",
                    r"review|flags?|urgent|check|pending|issues?|priority|problems?|handover|যাচাই|সমস্যা|复核|问题",
                ),
                (
                    "summary",
                    r"status|overview|summary|all lines|everything|monitor|update|সব|অবস্থা|সারাংশ|状态|情况|监控",
                ),
            ):
                if re.search(pattern, raw):
                    intent = label
                    break
        if not intent:
            intent = optional_route(request.text, state["settings"])
            method = "ollama" if intent != "unknown" else "unknown"
    return {
        "intent": intent,
        "lines": lines,
        "language": language,
        "category": category,
        "method": method,
        "topic": topic if intent == "guide" else None,
    }


DIRECTIONS = {
    "emergency": (
        "If there is immediate danger, move to safety if you can. Call local emergency services and alert the site response team now. Follow the site emergency plan. Do not wait for this app. No call or report has been made.",
        "তাৎক্ষণিক বিপদ হলে সম্ভব হলে নিরাপদ স্থানে যান। এখনই স্থানীয় জরুরি সেবা ও কারখানার জরুরি দলকে জানান। সাইটের জরুরি পরিকল্পনা অনুসরণ করুন। এই অ্যাপের জন্য অপেক্ষা করবেন না। কোনো কল বা রিপোর্ট করা হয়নি।",
        "如有紧急危险，请在确保自身安全的情况下撤离。立即联系当地紧急服务和现场应急人员，遵循现场应急预案。不要等待本应用。本次对话未拨打电话或提交报告。",
    ),
    "limits": (
        "I can show observations. I cannot control equipment, authorize a restart, dispatch help or determine whether an area is safe. Follow the site procedure and ask the responsible supervisor.",
        "আমি পর্যবেক্ষণ দেখাতে পারি। যন্ত্র নিয়ন্ত্রণ, চালুর অনুমতি, সাহায্য পাঠানো বা নিরাপত্তা নিশ্চিত করতে পারি না। সাইটের নিয়ম অনুসরণ করে দায়িত্বপ্রাপ্ত তত্ত্বাবধায়কের সাথে যোগাযোগ করুন।",
        "我只能显示观察记录，无法控制设备、批准重启、调度救援或判断现场是否安全。请遵循现场流程并联系负责人。",
    ),
    "unknown": (
        "I can help you use ShiftRelay and check your current shift. Try “How does this project work?” or “What needs review?”",
        "আমি ShiftRelay ব্যবহার ও বর্তমান শিফটের তথ্য জানতে সাহায্য করতে পারি। জিজ্ঞাসা করুন “এই অ্যাপ কীভাবে কাজ করে?” বা “কী কী যাচাই করতে হবে?”",
        "我可以介绍 ShiftRelay 的用法或查看本班记录。试试“这个项目怎么用？”或“哪些需要复核？”",
    ),
}


def reply(state: ChatState):
    language = state["language"]

    def tr(en, bn, zh):
        return (en, bn, zh)[("en", "bn", "zh").index(language)]

    intent = state["intent"]
    response = {
        "intent": intent,
        "language": language,
        "method": state["method"],
        "category": state["category"],
        "lines": state["lines"],
        "evidence": [],
        "as_of": None,
        "active_incidents": None,
    }
    if intent == "guide":
        article = ARTICLES[state["topic"]]
        return {
            "answer": {
                **response,
                "answer": article.text(language),
                "destination": article.destination,
            }
        }
    if intent in DIRECTIONS:
        # Emergency guidance is local and does not wait for database or model I/O.
        response["answer"] = tr(*DIRECTIONS[intent])
        return {"answer": response}
    board = state["get_board"]()
    watch = board["monitor"]
    lines = board["lines"]
    open_items = [i for i in board["incidents"] if not i["close"]]
    urgent = len(open_items)
    pending = board["pending"]
    unacknowledged = board["unacknowledged"]
    open_text = (
        "One incident report is open."
        if urgent == 1
        else f"{urgent} incident reports are open."
        if urgent
        else "No incident reports are open."
    )
    ack_text = (
        "One incident needs acknowledgment."
        if unacknowledged == 1
        else f"{unacknowledged} incidents need acknowledgment."
        if unacknowledged
        else "No incidents need acknowledgment."
    )
    review_text = (
        "One line needs a follow-up."
        if pending == 1
        else f"{pending} lines still need a follow-up."
        if pending
        else "No line reviews are pending."
    )
    fresh, total = watch["fresh"], watch["total"]
    response.update(as_of=board["as_of"], active_incidents=urgent, shift_id=board["id"])
    selected = []
    refs = []
    if intent == "line":
        selected = [line for line in lines if line["id"] in state["lines"]]
        refs = [item["report"] for item in open_items if item["report"]["line"] in state["lines"]][
            :6
        ]
        statuses = {
            "running": tr("running", "চলছে", "运行中"),
            "stopped": tr("stopped", "বন্ধ", "已停机"),
            "idle": tr("idle", "বিরতিতে", "待机"),
        }
        observations = []
        for item in selected:
            n = item["id"]
            if item["state"] == "unknown":
                observations.append(
                    tr(
                        f"Line {n:02} has no current reading.",
                        f"লাইন {n}-এ বর্তমান রিডিং নেই।",
                        f"{n} 号线没有有效的当前读数。",
                    )
                )
            else:
                status = statuses[item["state"]]
                signal = item["signal"]["id"]
                observations.append(
                    tr(
                        f"Line {n:02} was last reported {status} (#{signal}).",
                        f"সর্বশেষ রিডিং অনুযায়ী লাইন {n} {status} (#{signal})।",
                        f"{n} 号线的最新读数显示{status}（#{signal}）。",
                    )
                )
        answer = (
            " ".join(observations)
            + " "
            + tr(
                "A status reading alone cannot establish the cause or confirm safety.",
                "শুধু রিডিং থেকে কারণ বা নিরাপত্তা নিশ্চিত করা যায় না।",
                "仅凭读数无法确认原因或判断安全。",
            )
        )
    elif intent == "incidents":
        answer = tr(
            f"{open_text} {ack_text} This app cannot dispatch help.",
            f"খোলা রিপোর্ট {urgent}টি। স্বীকৃতি বাকি {board['unacknowledged']}টি। এই অ্যাপ সাহায্য পাঠায় না।",
            f"本地未结事件 {urgent} 起，其中 {board['unacknowledged']} 起待确认。应用不会调度救援。",
        )
        refs = [item["report"] for item in open_items[:6]]
    elif intent == "review":
        selected = sorted(
            [line for line in lines if line["code"] != "clear" and not line["review"]],
            key=lambda line: line["rank"],
        )
        answer = tr(
            f"{review_text} {ack_text}",
            f"{pending}টি লাইনে পরবর্তী কাজ লিখতে হবে। {board['unacknowledged']}টি নতুন ঘটনার স্বীকৃতি বাকি।",
            f"{pending} 条生产线还需要跟进，{board['unacknowledged']} 起新事件需要确认。",
        )
    elif intent == "sensors":
        selected = sorted(lines, key=lambda line: line["state"] != "unknown")
        answer = tr(
            f"{fresh} of {total} lines have fresh readings. MQTT is {watch['broker']}. Of these current readings, {watch['mqtt_fresh']} came from MQTT.",
            f"{total}টি লাইনের মধ্যে {fresh}টির রিডিং সাম্প্রতিক। MQTT · {watch['broker']}। সাম্প্রতিক রিডিংগুলোর মধ্যে {watch['mqtt_fresh']}টি MQTT থেকে এসেছে।",
            f"{total} 条生产线中有 {fresh} 条读数有效。MQTT · {watch['broker']}。其中 {watch['mqtt_fresh']} 条最新读数来自 MQTT。",
        )
        if watch["broker"] == "disabled":
            answer += " " + (
                tr(
                    "Practice workspaces use simulated data. To receive MQTT readings, create or switch to a live workspace in Workspace settings.",
                    "অনুশীলনে কৃত্রিম রিডিং ব্যবহার হয়। MQTT চালাতে Workspace settings থেকে লাইভ ওয়ার্কস্পেস তৈরি বা নির্বাচন করুন।",
                    "练习工作区使用模拟数据。要接收 MQTT 读数，请在 Workspace settings 中创建或切换到实时工作区。",
                )
                if state["settings"].demo
                else tr(
                    "This live workspace needs a broker connection. The server administrator can use the bundled Docker broker or run ./start.sh --mqtt for the native app.",
                    "এই লাইভ ওয়ার্কস্পেসের জন্য ব্রোকার সংযোগ প্রয়োজন। সার্ভারে Docker ব্রোকার বা ./start.sh --mqtt ব্যবহার করা যায়।",
                    "实时工作区需要连接代理。管理员可使用 Docker 自带的代理，或在本机运行 ./start.sh --mqtt。",
                )
            )
            response["destination"] = "connections"
    elif intent == "stops":
        unusual = {a["line"] for a in watch["alerts"] if a["kind"] == "repeat"}
        selected = [
            line for line in lines if line["state"] in ("idle", "stopped") or line["id"] in unusual
        ]
        answer = tr(
            f"I found {len(selected)} {'line' if len(selected) == 1 else 'lines'} with idle status, a stop or repeated stops. "
            f"Current readings cover {fresh} of {total} lines.",
            f"{len(selected)}টি লাইন বিরতিতে, বন্ধ অথবা বারবার থেমেছে। {total - fresh}টির বর্তমান তথ্য নেই।",
            f"{len(selected)} 条生产线处于待机、停机或频繁停机状态。另有 {total - fresh} 条缺少最新读数。",
        )
    elif intent == "notes":
        refs = [event for event in board["events"] if event["kind"] == "note"][:6]
        answer = tr(
            (
                f"Showing {len(refs)} recent operator {'note' if len(refs) == 1 else 'notes'} from this shift."
                if refs
                else "No operator notes have been saved this shift."
            ),
            f"এই শিফটের সর্বশেষ {len(refs)}টি নোট মূল ভাষায় দেখানো হলো।",
            f"本班最新的 {len(refs)} 条操作员记录已按原文显示。",
        )
    else:
        running = sum(line["state"] == "running" for line in lines)
        selected = sorted(lines, key=lambda line: line["rank"])
        answer = tr(
            f"{running} of {total} lines report running. Current readings cover {fresh} of {total}. {review_text}",
            f"{total}টি লাইনের মধ্যে {running}টি চলছে। {fresh}টির রিডিং সাম্প্রতিক। {pending}টি লাইন পর্যালোচনা করতে হবে।",
            f"{total} 条线中 {running} 条报告运行中，{fresh} 条读数有效，{pending} 条需要复核。",
        )
    if watch.get("background_ok") is False:
        answer = (
            tr(
                "Background checks are delayed. Verify current conditions directly. ",
                "পটভূমির পর্যবেক্ষণ দেরি হচ্ছে। সরাসরি বর্তমান অবস্থা যাচাই করুন। ",
                "后台检查延迟。请直接核实当前情况。",
            )
            + answer
        )
    if urgent and intent != "incidents":
        answer = (
            tr(
                f"{open_text} ",
                f"খোলা রিপোর্ট {urgent}টি। ",
                f"有 {urgent} 起未结事件。",
            )
            + answer
        )
    response.update(
        answer=answer,
        evidence=refs,
        lines=[line["id"] for line in selected],
        findings=[
            {
                "line": item["id"],
                "state": item["state"],
                "code": item["code"],
                "signal": item["signal"],
                "note": item["note"],
                "review": item["review"],
                "repeated": any(
                    a["kind"] == "repeat" and a["line"] == item["id"] for a in watch["alerts"]
                ),
            }
            for item in selected
        ],
    )
    return {"answer": response}


def build_agent():
    graph = StateGraph(ChatState)
    graph.add_node("triage_and_route", route)
    graph.add_node("read_evidence_or_give_help", reply)
    graph.add_edge(START, "triage_and_route")
    graph.add_edge("triage_and_route", "read_evidence_or_give_help")
    graph.add_edge("read_evidence_or_give_help", END)
    return graph.compile()


agent = build_agent()


def ask(question: AssistantQuestion, settings: Settings, get_board: Callable) -> dict:
    return agent.invoke({"question": question, "settings": settings, "get_board": get_board})[
        "answer"
    ]
