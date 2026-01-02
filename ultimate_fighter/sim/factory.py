from __future__ import annotations

import random
from typing import Dict

from ultimate_fighter.model.genes import Genes
from ultimate_fighter.model.fighter import Fighter
from ultimate_fighter.model.ability import Ability, make_random_ability
from ultimate_fighter.model.trigger import Trigger, make_random_trigger
from ultimate_fighter.util.mathy import clamp
from ultimate_fighter.util.names import pick_name
from ultimate_fighter.settings import STAT_KEYS, COMBAT_TRICK_UNLOCK_LEVELS
from ultimate_fighter.util.rps import RPS

def random_gene_split(total_slots=10) -> Genes:
    # bias toward extremes instead of stats
    a = random.random() ** 2
    b = random.random() ** 2
    c = random.random() ** 2
    s = a + b + c
    stat = int(round(total_slots * (a / s)))
    ability = int(round(total_slots * (b / s)))
    mind = total_slots - stat - ability
    return Genes(stat, ability, mind)

def make_random_stat_points(stat_slots: int) -> Dict[str, int]:
    """Allocate random stat points for fighters.

    NOTE: We intentionally do NOT allocate points into the 'energy' stat here.
    Energy is treated as a mage-only resource stat; fighters should not roll it.
    """
    pts = {k: 0 for k in STAT_KEYS}

    # Fighters cannot allocate to energy; keep ACC in the pool.
    alloc_keys = [k for k in STAT_KEYS if k != "energy"]
    if not alloc_keys:
        return pts

    for _ in range(stat_slots):
        pts[random.choice(alloc_keys)] += 1
    return pts

def make_random_stat_rps() -> Dict[str, str]:
    return {k: random.choice(RPS) for k in STAT_KEYS}

def unlock_count_from_slots(slots: int) -> int:
    # Option A: unlocks at 1/3/5/7/9/10 based on gene slots
    return sum(1 for lvl in COMBAT_TRICK_UNLOCK_LEVELS if slots >= lvl)

def make_random_fighter(generation: int) -> Fighter:
    genes = random_gene_split(10)
    f = Fighter(
        name=pick_name(),
        generation=generation,
        genes=genes,
        stat_points=make_random_stat_points(genes.stat_slots),
        stat_rps=make_random_stat_rps(),
        abilities=[],
        triggers=[]
    )
    n_abilities = unlock_count_from_slots(genes.ability_slots)
    for _ in range(n_abilities):
        f.abilities.append(make_random_ability())
    # mind triggers point at existing abilities if possible
    for _ in range(genes.mind_slots):
        if f.abilities and random.random() < 0.70:
            f.triggers.append(make_random_trigger(len(f.abilities) - 1))
    return f

def reconstruct_fighter(data: dict) -> Fighter:
    """Reconstruct a full Fighter instance from a JSON-serialized dict."""
    g_data = data.get("genes", {})
    genes = Genes(
        stat_slots=int(g_data.get("stat", 0)),
        ability_slots=int(g_data.get("ability", 0)),
        mind_slots=int(g_data.get("mind", 0))
    )

    f = Fighter(
        name=data.get("name", "Unknown"),
        generation=int(data.get("generation", 1)),
        genes=genes,
        stat_points=dict(data.get("stat_points", {})),
        stat_rps=dict(data.get("stat_rps", {})),
        expr_points=int(data.get("expr_points", 0))
    )

    # Reconstruct abilities
    for ab_data in data.get("abilities", []):
        ab = Ability(
            name=ab_data.get("name", "Ability"),
            stat=ab_data.get("stat", "hp"),
            mode=ab_data.get("mode", "enemy"),
            rps=ab_data.get("rps", "rock"),
            cost=float(ab_data.get("cost", 10.0)),
            cd_turns=float(ab_data.get("cd_turns", 3.0)),
            modifier=ab_data.get("modifier", "none"),
            duration_turns=int(ab_data.get("duration_turns", 0)),
            level=int(ab_data.get("level", 1)),
            xp=int(ab_data.get("xp", 0))
        )
        f.abilities.append(ab)

    # Reconstruct triggers
    for tr_data in data.get("triggers", []):
        tr = Trigger(
            kind=tr_data.get("kind", "random_pulse"),
            threshold=float(tr_data.get("threshold", 0.5)),
            ability_index=int(tr_data.get("ability_index", -1))
        )
        f.triggers.append(tr)

    # Fighter.reset_for_match() or combat_tricks() will handle trick cache initialization
    return f
