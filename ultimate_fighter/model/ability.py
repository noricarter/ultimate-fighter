from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Literal, Optional

from ultimate_fighter.util.mathy import clamp
from ultimate_fighter.util.rps import RPS, rps_mod

# -------------------------
# Ability design constants
# -------------------------

StatKey = Literal["hp", "atk", "def", "spd", "acc"]
TargetMode = Literal["self", "enemy", "both"]  # buff / debuff / drain
ModifierKind = Literal["none", "cd_plus", "cd_minus", "overtime", "sacrifice", "limitbreak"]

# Derived-stat "one point" units (matches Fighter derived stat formulas)
STAT_POINT_UNIT = {
    "hp": 25.0,
    "atk": 4.0,
    "def": 3.0,
    "spd": 0.10,
    "acc": 0.04,
}

# Naming sound pools (edit freely)
SOUNDS_TYPE = {
    "self": ["Bo", "Zu", "Ra", "Kai", "Vi", "Mo", "Lu", "Sa"],
    "enemy": ["Hex", "Vor", "Grim", "Sha", "Dru", "Mal", "Kra"],
    "both": ["Siph", "Drain", "Leech", "Vamp", "Wyr", "Tide", "Flux"],
}
SOUNDS_STAT = {
    "hp": ["Vita", "Blood", "Pulse", "Mend", "Grain"],
    "atk": ["Fang", "Rend", "Edge", "Bite", "Claw"],
    "def": ["Ward", "Aeg", "Shell", "Bulw", "Stone"],
    "spd": ["Gale", "Swift", "Slip", "Haste", "Rush"],
    "acc": ["Sight", "Aim", "Lock", "Pin", "True"],
}
SOUNDS_RPS = {
    "rock": ["Rok", "Gran", "Bldr", "Ter"],
    "paper": ["Pap", "Skr", "Leaf", "Fibr"],
    "scissors": ["Scis", "Shear", "Cut", "Edge"],
}
SOUNDS_MOD = {
    "cd_plus": ["Oath", "Seal", "Ritual", "Stance"],
    "cd_minus": ["Flick", "Spark", "Twitch", "Snap"],
    "overtime": ["Echo", "Drip", "Chant", "Lingr"],
    "sacrifice": ["Gash", "Tithe", "Bleed", "Ruin"],
    "limitbreak": ["Break", "Fury", "Last", "Rage"],
}


def _deterministic_choice(options: list[str], key: str) -> str:
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()
    idx = int(h[:8], 16) % len(options)
    return options[idx]


def _norm_rps(rps: str) -> str:
    """Normalize RPS labels to lowercase keys used in sound pools and matchup math."""
    if rps is None:
        return "rock"
    s = str(rps).strip()
    s = s.split(".")[-1]  # handles enums like RPS.PAPER -> "PAPER"
    s = s.lower()
    if s in ("r", "rock"):
        return "rock"
    if s in ("p", "paper"):
        return "paper"
    if s in ("s", "scissors", "scissor"):
        return "scissors"
    return s


def build_ability_name(mode: TargetMode, stat: StatKey, rps: str, modifier: ModifierKind, seed_key: str) -> str:
    p1 = _deterministic_choice(SOUNDS_TYPE[mode], seed_key + "|type")
    p2 = _deterministic_choice(SOUNDS_STAT[stat], seed_key + "|stat")
    p3 = _deterministic_choice(SOUNDS_RPS[_norm_rps(rps)], seed_key + "|rps")
    base = f"{p1}{p2}{p3}"
    if modifier != "none":
        p4 = _deterministic_choice(SOUNDS_MOD[modifier], seed_key + "|mod")
        base = f"{base}-{p4}"
    return base


def ability_gene_multiplier(ability_slots: int) -> float:
    """
    Exponential growth with (optional) cap.
    Higher ability_slots => disproportionately stronger abilities.
    """
    from ultimate_fighter.settings import (
        ABILITY_GENE_REF,
        ABILITY_GENE_EXP_RATE,
        ABILITY_GENE_MAX_MULT,
    )

    # How many slots above the baseline
    x = max(0, ability_slots - ABILITY_GENE_REF)

    # Exponential growth: (1 + rate)^x
    mult = (1.0 + ABILITY_GENE_EXP_RATE) ** x

    # Safety cap (tunable). If you truly want uncapped, set ABILITY_GENE_MAX_MULT very high.
    return min(mult, ABILITY_GENE_MAX_MULT)

@dataclass
class Ability:
    # identity
    name: str
    stat: StatKey
    mode: TargetMode          # self/enemy/both
    rps: str                  # rock/paper/scissors

    # economics
    cost: float               # energy cost
    cd_turns: float           # cooldown expressed in *caster turns* (can be fractional)
    modifier: ModifierKind    # special modifier

    # overtime only
    duration_turns: int = 0   # number of target turns to tick (only for overtime-like mods)

    # progression
    level: int = 1
    xp: float = 0.0

    # runtime scheduling (absolute match time in seconds)
    next_fire_time: float = 0.0

    # NEW: runtime per-combat flag (Match should reset this each match)
    used_this_match: bool = False

    # --- computed helpers ---
    def is_buff(self) -> bool:
        return self.mode == "self"

    def is_debuff(self) -> bool:
        return self.mode == "enemy"

    def is_drain(self) -> bool:
        return self.mode == "both"

    def can_cast(self, energy: float, now: float | None = None) -> bool:
        # hard gate: resource
        if energy < self.cost:
            return False

        # hard gate: timing (new system)
        if now is not None and now < self.next_fire_time:
            return False

        return True

    def gain_xp_and_maybe_level(self, amount: float):
        self.xp += amount
        need = 10 + self.level * 6
        while self.xp >= need:
            self.xp -= need
            self.level += 1
            need = 10 + self.level * 6


# -------------------------
# Balance curves / scaling
# -------------------------

def standard_cost_for(stat: StatKey, mode: TargetMode) -> float:
    # HP is swingy; drain tends to be more flexible.
    base = 10.0
    if stat == "hp":
        base += 2.0
    if mode == "both":
        base += 1.0
    return base


def cost_multiplier(cost: float, standard: float) -> float:
    # Curve: more expensive => more effective, but with diminishing returns.
    ratio = max(0.25, cost / max(1e-6, standard))
    return ratio ** 0.80


def cooldown_multiplier(cd_turns: float, standard_turns: float = 3.0) -> float:
    # Curve: longer cooldown => more effective, shorter => less.
    # Mild curve so balance doesn't explode.
    ratio = max(0.25, cd_turns / max(1e-6, standard_turns))
    return ratio ** 0.55


def level_multiplier(level: int) -> float:
    # Gentle growth: +5% per level
    return 1.0 + 0.05 * max(0, level - 1)


# -------------------------
# Random ability generator
# -------------------------

def make_random_ability(seed_key: Optional[str] = None) -> Ability:
    # Decide core identity
    stat: StatKey = random.choice(["hp", "atk", "def", "spd", "acc"])
    mode: TargetMode = random.choices(["self", "enemy", "both"], weights=[0.40, 0.40, 0.20], k=1)[0]
    rps = random.choice(RPS)

    # Modifier 1-in-4 chance
    modifier: ModifierKind = "none"
    if random.random() < 0.25:
        modifier = random.choice(["cd_plus", "cd_minus", "overtime", "sacrifice", "limitbreak"])  # type: ignore

    # Cooldown in caster turns (baseline around 2-5)
    cd_turns = random.uniform(2.0, 5.0)

    # Duration turns for overtime-like effects (TARGET turns)
    # NEW: overtime/sacrifice/limitbreak are always 2–4 turns if they are delivered as ticks
    duration_turns = 0
    if modifier in ("overtime", "sacrifice", "limitbreak"):
        duration_turns = random.randint(2, 4)
        # overtime-like moves tend to be slower on average
        cd_turns = random.uniform(3.0, 6.0)

    # Apply cooldown modifier adjustments
    if modifier == "cd_minus":
        cd_turns *= random.uniform(0.55, 0.80)
    elif modifier == "cd_plus":
        cd_turns *= random.uniform(1.35, 2.0)

    cd_turns = float(clamp(cd_turns, 0.75, 10.0))

    # Energy cost: centered on standard cost, with some variation.
    std = standard_cost_for(stat, mode)
    cost = random.uniform(std * 0.75, std * 1.25)

    # Modifier cost nudges
    if modifier == "cd_plus":
        cost *= 1.10
    elif modifier == "cd_minus":
        cost *= 0.90
    elif modifier == "overtime":
        cost *= 1.05
    elif modifier == "limitbreak":
        cost *= 1.10
    elif modifier == "sacrifice":
        cost *= 1.00

    cost = float(clamp(cost, 3.0, 30.0))

    # Deterministic name from components
    if seed_key is None:
        seed_key = f"{mode}|{stat}|{rps}|{modifier}|{int(cd_turns*10)}|{duration_turns}|{int(cost*10)}"
    name = build_ability_name(mode, stat, rps, modifier, seed_key)

    return Ability(
        name=name,
        stat=stat,
        mode=mode,
        rps=rps,
        cost=cost,
        cd_turns=cd_turns,
        modifier=modifier,
        duration_turns=duration_turns,
        level=1,
        xp=0.0,
        used_this_match=False,  # NEW: explicit init
    )
