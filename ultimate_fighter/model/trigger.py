from __future__ import annotations

import random
from dataclasses import dataclass

from ultimate_fighter.util.mathy import clamp

@dataclass
class Trigger:
    """Mind-slot conditional: when condition is true, attempt to cast ability index."""
    kind: str
    threshold: float
    ability_index: int

    def should_fire(self, self_f, enemy_f) -> bool:
        if self.ability_index < 0:
            return False
        if self.kind == "self_hp_below":
            return (self_f.hp / self_f.max_hp()) <= self.threshold
        if self.kind == "enemy_hp_below":
            return (enemy_f.hp / enemy_f.max_hp()) <= self.threshold
        if self.kind == "self_energy_above":
            return (self_f.energy / self_f.max_energy()) >= self.threshold
        if self.kind == "enemy_has_buffs":
            return any(e.is_buff for e in enemy_f.effects)
        if self.kind == "self_has_debuffs":
            return any(not e.is_buff for e in self_f.effects)
        if self.kind == "random_pulse":
            return random.random() < self.threshold
        return False


def make_random_trigger(max_ability_index: int) -> Trigger:
    kinds = [
        ("self_hp_below", 0.35),
        ("enemy_hp_below", 0.35),
        ("self_energy_above", 0.70),
        ("enemy_has_buffs", 0.50),
        ("self_has_debuffs", 0.50),
        ("random_pulse", 0.12),
    ]
    kind, th = random.choice(kinds)
    idx = random.randint(0, max(0, max_ability_index))
    return Trigger(kind=kind, threshold=th, ability_index=idx)

