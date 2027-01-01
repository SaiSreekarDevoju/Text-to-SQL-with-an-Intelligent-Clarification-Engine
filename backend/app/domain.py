from datetime import date, datetime, timedelta
from enum import Enum
from typing import Literal
from zoneinfo import ZoneInfo
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Filter(Strict):
    field: str = Field(max_length=80)
    op: Literal["eq", "gt", "gte", "lt", "lte", "in"] = "eq"
    value: str | int | float | list[str] = Field()


class Intent(Strict):
    kind: Literal[
        "ranking",
        "aggregate",
        "trend",
        "lookup",
        "comparison",
        "unknown",
        "restricted",
        "unsupported",
    ] = "unknown"
    entity: str | None = None
    metric: str | None = None
    period: str | None = None
    start: date | None = None
    end: date | None = None
    dimension: str | None = None
    direction: Literal["desc", "asc"] = "desc"
    limit: int | None = Field(default=None, ge=1, le=1000)
    filters: list[Filter] = Field(default_factory=list, max_length=12)
    comparison: Literal["previous_period", "previous_year"] | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.start and self.end and self.end <= self.start:
            raise ValueError("End must follow start")
        return self


class Choice(Strict):
    id: str
    label: str
    description: str = ""


class Clarification(Strict):
    field: str
    question: str
    choices: list[Choice] = Field(default_factory=list)
    custom: bool = False


class Decision(Strict):
    status: Literal[
        "clear",
        "needs_clarification",
        "unanswerable",
        "restricted",
        "out_of_scope",
        "invalid",
    ]
    clarification: Clarification | None = None
    reason: str = ""
    defaults: list[str] = Field(default_factory=list)


class State(str, Enum):
    RECEIVED = "RECEIVED"
    ANALYZING = "ANALYZING_INTENT"
    AWAITING = "AWAITING_CLARIFICATION"
    RESOLVED = "INTENT_RESOLVED"
    PLANNING = "PLANNING_QUERY"
    VALIDATING = "VALIDATING_SQL"
    EXECUTING = "EXECUTING_SQL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RESTRICTED = "RESTRICTED"
    UNANSWERABLE = "UNANSWERABLE"
    CANCELLED = "CANCELLED"


TRANSITIONS = {
    State.RECEIVED: {State.ANALYZING, State.CANCELLED},
    State.ANALYZING: {
        State.AWAITING,
        State.RESOLVED,
        State.RESTRICTED,
        State.UNANSWERABLE,
        State.FAILED,
    },
    State.AWAITING: {State.ANALYZING, State.CANCELLED},
    State.RESOLVED: {State.PLANNING, State.FAILED},
    State.PLANNING: {State.VALIDATING, State.FAILED},
    State.VALIDATING: {State.EXECUTING, State.FAILED},
    State.EXECUTING: {State.COMPLETED, State.FAILED},
}


def transition(old, new):
    if new not in TRANSITIONS.get(old, set()):
        raise ValueError(f"Invalid state transition: {old} -> {new}")
    return new


def month_start(d):
    return d.replace(day=1)


def next_month(d):
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def dates_for(intent: Intent, today: date):
    p = intent.period
    if p == "custom":
        if intent.start and intent.end:
            return intent.start, intent.end
        raise ValueError("A start and exclusive end date are required")
    if p == "all_time":
        return None, None
    if p == "today":
        return today, today + timedelta(days=1)
    if p == "yesterday":
        return today - timedelta(days=1), today
    if p == "last_30_days":
        return today - timedelta(days=29), today + timedelta(days=1)
    if p == "last_7_days":
        return today - timedelta(days=6), today + timedelta(days=1)
    if p == "this_month":
        return month_start(today), today + timedelta(days=1)
    if p == "last_month":
        return month_start(month_start(today) - timedelta(days=1)), month_start(today)
    if p == "this_week":
        s = today - timedelta(days=today.weekday())
        return s, today + timedelta(days=1)
    if p == "last_week":
        e = today - timedelta(days=today.weekday())
        return e - timedelta(days=7), e
    if p == "last_year":
        return date(today.year - 1, 1, 1), date(today.year, 1, 1)
    if p == "this_year":
        return date(today.year, 1, 1), today + timedelta(days=1)
    if p == "ytd":
        return date(today.year, 1, 1), today + timedelta(days=1)
    if p == "mtd":
        return month_start(today), today + timedelta(days=1)
    if p in ("this_quarter", "last_quarter"):
        s = date(today.year, ((today.month - 1) // 3) * 3 + 1, 1)
        if p == "last_quarter":
            return date(
                (s - timedelta(days=1)).year,
                ((s - timedelta(days=1)).month - 1) // 3 * 3 + 1,
                1,
            ), s
        return s, today + timedelta(days=1)
    raise ValueError("Unresolved time period")


def local_today(tz):
    return datetime.now(ZoneInfo(tz)).date()
