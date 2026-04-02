# -*- coding: utf-8 -*-
"""Shared models and result helpers for desktop automation."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any


@dataclass
class ActionResult:
    ok: bool
    message: str
    data: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = {"ok": self.ok, "message": self.message}
        if self.data:
            payload.update(self.data)
        return payload


@dataclass
class Bounds:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def to_dict(self) -> dict[str, int]:
        data = asdict(self)
        data["right"] = self.right
        data["bottom"] = self.bottom
        return data


@dataclass
class MatchResult:
    matched: bool
    center: dict[str, int] | None = None
    bbox: dict[str, int] | None = None
    score: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def now_timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")
