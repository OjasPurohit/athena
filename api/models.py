"""Wire models. No arbitrary dictionaries or raw Cowrie payloads on the wire."""
from datetime import datetime, timezone
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

VERSION = "2.0.0"
Time = Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z$")]
Score = Annotated[float, Field(ge=0, le=1)]
Source = Literal["LIVE", "SYNTHETIC", "OFFLINE"]


def utc(dt=None):
    return (dt or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Problem(Model):
    detail: str


class Health(Model):
    version: str
    uptime_seconds: float
    elasticsearch: Literal["disabled", "connected", "unavailable"]
    elasticsearch_version: str | None
    source: Source


class Event(Model):
    id: str
    session_id: str
    ts: Time
    kind: str
    source: Source
    ip_display: Literal["hashed", "masked", "raw"]
    ip: str
    command: str | None = None


class Playback(Model):
    event_id: str
    ts: Time
    offset_ms: int
    command: str


class Reason(Model):
    feature: str
    direction: Literal["high", "low"]
    weight: Score | None = None


class Features(Model):
    login_attempts_per_min: float
    unique_usernames: int
    session_duration: float
    command_count: int
    failed_login_count: int


class Scores(Model):
    session_id: str
    legacy_composite: Score | None
    rule_triggered: bool | None
    detectors: dict[str, float] | None = None
    tail_ranks: dict[str, Score] | None = None


class Session(Model):
    id: str
    state: Literal["open", "closed", "unknown"]
    source: Source
    first_seen: Time
    last_seen: Time
    events_seen: int
    ip_display: Literal["hashed", "masked", "raw"]
    ip: str
    features: Features
    scores: Scores
    priority: Score
    reasons: list[Reason]
    campaign_id: str | None
    p_value: Score | None = None
    campaign_novelty: Score | None = None
    flag_latency_events: int | None = None
    flag_latency_seconds: float | None = None
    prefix_features: dict[str, float] | None = None
    priority_swings: int | None = None


class Campaign(Model):
    id: str
    members: list[str]
    fingerprint: str
    first_seen: Time
    last_seen: Time
    source: Source


class Sessions(Model):
    items: list[Session]
    next_cursor: str | None


class Campaigns(Model):
    items: list[Campaign]
    next_cursor: str | None


class Budget(Model):
    day: str
    target: int
    used: int
    remaining: int


class Target(Model):
    target: int = Field(ge=0, le=10000, strict=True)


class Entry(Model):
    id: str
    priority: Score
    priority_rank: int
    reasons: list[Reason]


class Snapshot(Model):
    source: Source
    sessions: int
    events: int
    queue: list[Entry]
    budget: Budget
    replay_running: bool
    seq: int


class Evaluation(Model):
    status: Literal["NOT YET MEASURED", "available"]
    measured_at: Time | None = None
    metrics: dict[str, float] = Field(default_factory=dict)


class ReplayRequest(Model):
    dataset_id: Literal["classroom"]
    speed: float = Field(gt=0, le=50, allow_inf_nan=False)


class ReplayStatus(Model):
    running: bool
    source: Source


class Label(Model):
    run_id: str
    session_id: str
    scenario: str
    ts: Time
    source: Literal["SYNTHETIC"]


class Hello(Model):
    type: Literal["hello"]
    protocol_version: Literal["2"]
    token: str = Field(min_length=32, max_length=256)
    resume_from_seq: int | None = Field(default=None, ge=0, strict=True)


class Frame(Model):
    seq: int = Field(ge=0)
    ts: Time


class Welcome(Frame):
    type: Literal["welcome"]
    server_version: str
    seq_now: int


class StateFrame(Frame):
    type: Literal["snapshot"]
    snapshot: Snapshot


class EventFrame(Frame):
    type: Literal["event"]
    event: Event


class SessionFrame(Frame):
    type: Literal["session_update"]
    session: Session


class TriageFrame(Frame):
    type: Literal["triage_update"]
    queue: list[Entry]


class CampaignFrame(Frame):
    type: Literal["campaign_update"]
    campaign: Campaign


class BudgetFrame(Frame):
    type: Literal["budget_update"]
    budget: Budget


class ScoreFrame(Frame):
    type: Literal["model_scores"]
    scores: Scores


class Heartbeat(Frame):
    type: Literal["heartbeat"]


class Error(Frame):
    type: Literal["error"]
    detail: str


Server = Annotated[Union[Welcome, StateFrame, EventFrame, SessionFrame, TriageFrame,
                         CampaignFrame, BudgetFrame, ScoreFrame, Heartbeat, Error],
                   Field(discriminator="type")]
protocol = TypeAdapter(Union[Hello, Server])
