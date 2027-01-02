"""Correlation metadata carried by conversation wire events."""

from typing import Literal, TypedDict


class HistoryReceipt(TypedDict, total=False):
    """The authorised snapshot identity and request outcomes known at that read."""

    view_id: str
    interrupted_reply: bool
    saved_requests: list[str]
    pending_requests: list[str]
    handled_requests: list[str]


class StoppedReceipt(TypedDict, total=False):
    """An explicit Stop or consumed dialogue input may settle without a saved message."""

    stopped_request_id: str
    handled_request_id: str


class HistoryEnvelope(HistoryReceipt):
    """Discriminator for the authorised history and its reconciliation metadata."""

    type: Literal["history"]


class ModelDelta(TypedDict, total=False):
    """Correlate a discarded fragment with the attempt that produced it."""

    attempt_id: str
    reset: bool


class ModelFailure(TypedDict, total=False):
    """Failure reason or identity of a draft rejected before model dispatch."""

    reply_failure: str
    unsent_request_id: str
