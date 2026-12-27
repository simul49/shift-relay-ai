from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

Language = Literal["en", "bn", "zh"]
State = Literal["running", "idle", "stopped"]
Claim = Literal["running", "idle", "stopped", "unknown", "context"]
Line = Annotated[int, Field(strict=True, ge=1, le=4)]
Category = Literal["fire", "medical", "leak", "equipment", "other"]
EventKey = Annotated[
    str, StringConstraints(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9._:-]+$")
]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\n\r]+$"),
]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
Revision = Annotated[str, StringConstraints(min_length=1, max_length=220)]

LINES = {1: "Filling", 2: "Labeling", 3: "Cartoning", 4: "Palletizing"}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NoteText(Payload):
    text: Body
    language: Language


class Note(NoteText):
    line: Line
    shift_id: int = Field(gt=0)
    operator: Name
    claim: Claim | Literal["auto"] = "auto"
    preview_state: Claim | None = None
    source: Literal["typed", "voice"] = "typed"


class Reading(Payload):
    line: Line
    state: State
    event_id: EventKey
    observed_at: AwareDatetime | None = None


class HazardSignal(Payload):
    line: Line
    category: Category
    text: Body
    observed_at: AwareDatetime
    event_id: EventKey


class IncidentReport(Payload):
    # Zero means a shared area or an unknown location, never an equipment line.
    line: int = Field(strict=True, ge=0, le=4)
    category: Category
    operator: Name
    text: str = Field(default="", max_length=1600)
    event_id: EventKey


class IncidentUpdate(Payload):
    action: Literal["ack", "close"]
    operator: Name
    text: Body
    confirmed: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def require_closure_confirmation(self):
        if self.action == "close" and not self.confirmed:
            raise ValueError(
                "Check the outcome with the responsible person before closing the record."
            )
        return self


class ChatExchange(Payload):
    """Only plain question/answer text. Clients cannot submit system or tool messages."""

    question: str = Field(min_length=1, max_length=6000)
    answer: str = Field(min_length=1, max_length=12000)


class AssistantQuestion(Payload):
    text: str = Field(min_length=1, max_length=6000)
    language: Language | None = None
    context_line: Line | None = None
    provider: Literal["local", "deepseek"] = "local"
    use_shift: bool = Field(default=True, strict=True)
    history: list[ChatExchange] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def check_chat_limits(self):
        if self.provider == "local" and (len(self.text) > 600 or self.history):
            raise ValueError("Local questions use up to 600 characters without chat history.")
        if sum(len(t.question) + len(t.answer) for t in self.history) > 12000:
            raise ValueError("Reduce the earlier conversation to 12,000 characters.")
        return self


class Review(Payload):
    line: Line
    reference: Revision
    operator: Name
    text: Body


class SignOff(Payload):
    revision: Revision
    operator: Name
    incoming: Name
    language: Language = "en"
    message: str = Field(default="", max_length=1600)
