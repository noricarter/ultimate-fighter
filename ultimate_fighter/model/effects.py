from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

EffectKind = Literal["stat_add", "stat_mult", "incoming_dmg_mult", "tick"]

@dataclass
class Effect:
    """A combat effect.

    - kind="stat_add": additive modifier to a derived stat for `duration` seconds.
    - kind="tick": applies `tick_amount` every `tick_interval` seconds for `ticks_remaining` ticks.
      Used for overtime abilities. For non-HP stats, each tick applies a short-lived stat_add pulse.
    """
    stat: str
    amount: float
    duration: float
    is_buff: bool
    rps: str

    # new fields (backward-compatible defaults)
    kind: EffectKind = "stat_add"

    tick_amount: float = 0.0
    tick_interval: float = 0.0
    next_tick_time: float = 0.0
    ticks_remaining: int = 0
