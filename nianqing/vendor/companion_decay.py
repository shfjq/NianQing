"""Pure decay subset adapted from proactive_companion core/emotion.py.

Upstream: https://github.com/hongdougao111/astrbot_plugin_proactive_companion
Commit: a5483f6006431ad557def01ed04896fdd8077eda
Copyright (c) 2026 MiniMax261745. SPDX-License-Identifier: MIT.
The full notice is retained in COMPANION_LICENSE.txt beside this file.

Only pure state/decay helpers are included. No storage, scheduler, word-list
analysis or second emotional state source is installed. Docstrings are translated.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

BASE_VALENCE = 0.0
BASE_AROUSAL = 0.3


@dataclass
class EmotionState:
    """Value object consumed and returned by the pure decay function."""

    valence: float = BASE_VALENCE
    arousal: float = BASE_AROUSAL
    updated_at: float = 0.0


def clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def decay(
    state: EmotionState,
    now: float | None = None,
    rate: float = 0.15,
    base_valence: float = BASE_VALENCE,
    base_arousal: float = BASE_AROUSAL,
) -> EmotionState:
    """Return a new state decayed toward its baseline; preserve the input object."""
    now = time.time() if now is None else now
    updated_at = state.updated_at or now
    hours = max(0.0, (now - updated_at) / 3600.0)
    if hours <= 0:
        return EmotionState(state.valence, state.arousal, updated_at)
    factor = math.exp(-rate * hours)
    valence = base_valence + (state.valence - base_valence) * factor
    arousal = base_arousal + (state.arousal - base_arousal) * factor
    return EmotionState(clamp(valence), clamp(arousal, 0.0, 1.0), now)
