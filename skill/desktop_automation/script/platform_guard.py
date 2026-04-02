# -*- coding: utf-8 -*-
"""Platform guard helpers for desktop automation."""

from __future__ import annotations

import platform

from .safety import fail


WINDOWS_ONLY_MESSAGE = "desktop_automation supports Windows only."


def ensure_windows() -> None:
    if platform.system().lower() != "windows":
        raise RuntimeError(WINDOWS_ONLY_MESSAGE)


def windows_only_failure(extra_message: str | None = None) -> dict:
    message = WINDOWS_ONLY_MESSAGE if not extra_message else f"{WINDOWS_ONLY_MESSAGE} {extra_message}"
    return fail(message, platform=platform.system())
