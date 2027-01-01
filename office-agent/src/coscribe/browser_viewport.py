"""A task's browser layout, shared by the draft and the schedule store."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass

from pydantic import BaseModel, Field


class BrowserViewport(BaseModel, frozen=True, extra="forbid", strict=True):
    """CSS pixels, independent of both the screen and browser permissions."""

    width: int = Field(ge=320, le=3840)
    height: int = Field(ge=240, le=2160)

    @classmethod
    def read(cls, value: object) -> BrowserViewport | None:
        return None if value is None else cls.model_validate(value)


# Match the desktop width floor and a cold-start panel's height for new tasks.
DEFAULT_VIEWPORT = BrowserViewport(width=1280, height=768)


@dataclass
class WorkflowTestViewport:
    """One chat test and its agents share a layout, even in separate graph contexts."""

    thread_id: str
    size: BrowserViewport
    used: bool = False


TEST_VIEWPORT: ContextVar[WorkflowTestViewport | None] = ContextVar("test_viewport", default=None)
