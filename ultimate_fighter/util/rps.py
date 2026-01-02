from __future__ import annotations

from .mathy import clamp
import random

RPS = ["Rock", "Paper", "Scissors"]

def rps_mod(att: str, defn: str) -> float:
    """Returns damage/effect modifier based on RPS advantage."""
    if att == defn:
        return 1.0
    if (att == "Rock" and defn == "Scissors") or (att == "Scissors" and defn == "Paper") or (att == "Paper" and defn == "Rock"):
        return 1.25
    return 0.80

def _mod_to_tier(mod: float) -> int:
    # 0.80 disadvantage, 1.0 neutral, 1.25 advantage
    if mod >= 1.15: return 1
    if mod <= 0.90: return -1
    return 0

def _tier_to_mod(tier: int) -> float:
    return 1.25 if tier > 0 else (0.80 if tier < 0 else 1.0)

def mind_shift_pair(mod_a: float, mod_b: float, mind_delta: int) -> Tuple[float, float]:
    """Randomly shifts one of two RPS mods one step per mind point toward the side with higher mind."""
    if mind_delta == 0:
        return mod_a, mod_b
    ta, tb = _mod_to_tier(mod_a), _mod_to_tier(mod_b)
    direction = 1 if mind_delta > 0 else -1
    steps = abs(mind_delta)
    for _ in range(steps):
        if random.random() < 0.5:
            ta = clamp(ta + direction, -1, 1)
        else:
            tb = clamp(tb + direction, -1, 1)
    return _tier_to_mod(ta), _tier_to_mod(tb)

def mind_shift_single(mod: float, mind_delta: int) -> float:
    """Shifts a single RPS mod by up to mind_delta steps (one step per point)."""
    if mind_delta == 0:
        return mod
    t = _mod_to_tier(mod)
    direction = 1 if mind_delta > 0 else -1
    for _ in range(abs(mind_delta)):
        t = clamp(t + direction, -1, 1)
    return _tier_to_mod(t)

# =========================

