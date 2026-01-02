from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import List, Dict, TYPE_CHECKING

from ultimate_fighter.model.genes import Genes
from ultimate_fighter.model.effects import Effect
from ultimate_fighter.model.ability import Ability, make_random_ability
from ultimate_fighter.model.trigger import Trigger, make_random_trigger
from ultimate_fighter.util.mathy import clamp
from ultimate_fighter.settings import (
    STAT_KEYS,
    ENERGY_PER_ABILITY_SLOT,
    COMBAT_TRICK_UNLOCK_LEVELS,
    COMBAT_TRICK_UNLOCK_SOURCES,
    COMBAT_TRICK_POOLS,
    COMBAT_TRICK_BASE_PROC,
    COMBAT_TRICK_PROC_PER_LEVEL_BASE,
    COMBAT_TRICK_TIER_MULT,
)


def unlocked_count(gene_value: int) -> int:
    """Return how many unlock thresholds are met for a given gene value.

    Uses the same cadence as combat tricks (COMBAT_TRICK_UNLOCK_LEVELS).
    Example: gene_value=10 -> 6 (levels 1,3,5,7,9,10).
    """
    try:
        gv = int(gene_value)
    except Exception:
        gv = 0
    return sum(1 for lvl in COMBAT_TRICK_UNLOCK_LEVELS if gv >= lvl)


def _clone_ability_exact(a: Ability) -> Ability:
    # Clone an ability exactly but reset runtime scheduling.
    return Ability(
        name=a.name,
        stat=a.stat,
        mode=a.mode,
        rps=a.rps,
        cost=a.cost,
        cd_turns=a.cd_turns,
        modifier=a.modifier,
        duration_turns=a.duration_turns,
        level=a.level,
        xp=a.xp,
        next_fire_time=0.0,
    )


@dataclass
class Fighter:
    name: str
    generation: int
    genes: Genes

    # Points invested in stats (driven by stat_slots)
    stat_points: Dict[str, int] = field(default_factory=dict)
    stat_rps: Dict[str, str] = field(default_factory=dict)

    abilities: List[Ability] = field(default_factory=list)
    triggers: List[Trigger] = field(default_factory=list)

    # runtime combat values
    hp: float = 0.0
    energy: float = 0.0
    effects: List[Effect] = field(default_factory=list)

    attack_timer: float = 0.0
    wins: int = 0
    expr_points: int = 0

    def copy_base(self) -> "Fighter":
        # A shallow "genetic" copy without runtime state
        f = Fighter(
            name=self.name,
            generation=self.generation,
            genes=Genes(self.genes.stat_slots, self.genes.ability_slots, self.genes.mind_slots),
            stat_points=dict(self.stat_points),
            stat_rps=dict(self.stat_rps),
            abilities=[_clone_ability_exact(a) for a in self.abilities],
            triggers=[Trigger(t.kind, t.threshold, t.ability_index) for t in self.triggers],
            expr_points=self.expr_points,
        )
        # Recompute tricks for the new copy to ensure they are fresh instances
        f._combat_tricks_cache = f._compute_combat_tricks()
        return f

    # ---------- Derived Stats ----------
    def max_hp(self) -> float:
        return 100 + self.stat_points["hp"] * 25

    def atk_power(self) -> float:
        return 12 + self.stat_points["atk"] * 4

    def def_power(self) -> float:
        return 6 + self.stat_points["def"] * 3

    def spd_power(self) -> float:
        return 1.0 + self.stat_points.get("spd", 0) * 0.10

    def speed(self) -> float:
        return self.spd_power()

    def max_energy(self) -> float:
        base = 50 + self.stat_points.get("energy", 0) * 15
        return base + self.genes.ability_slots * ENERGY_PER_ABILITY_SLOT

    def acc_power(self) -> float:
        return 0.55 + self.stat_points.get("acc", 0) * 0.04

    def accuracy(self) -> float:
        return self.acc_power()

    def effective_stat(self, key: str) -> float:
        # Apply stat_add effects to derived stats (HP max is NOT buffed; HP is healed directly).
        base = {
            "hp": self.max_hp(),
            "atk": self.atk_power(),
            "def": self.def_power(),
            "spd": self.spd_power(),
            "energy": self.max_energy(),
            "acc": self.acc_power(),
        }[key]

        if key == "hp":
            return base  # max hp never changes

        add = 0.0
        mult = 1.0
        for e in self.effects:
            if e.stat != key:
                continue
            if e.kind == "stat_add":
                add += e.amount
            elif e.kind == "stat_mult":
                mult *= e.amount

        # keep sane bounds
        if key == "acc":
            return clamp((base + add) * mult, 0.10, 0.98)
        if key == "spd":
            # user rule: spd can't drop below 0.5
            return clamp((base + add) * mult, 0.50, 5.0)
        if key in ("atk", "def"):
            return max(1.0, (base + add) * mult)
        if key == "energy":
            return max(1.0, (base + add) * mult)
        return (base + add) * mult

    def class_label(self) -> str:
        """
        Returns a deterministic class name for the fighter based on (stat, ability, mind) genes.
        """
        s = int(self.genes.stat_slots)
        a = int(self.genes.ability_slots)
        m = int(self.genes.mind_slots)

        CLASS_NAMES = {
            (10, 0, 0): "Juggernaut",
            (9, 1, 0): "Executioner",
            (9, 0, 1): "Relentless",
            (8, 2, 0): "Weapon Master",
            (8, 1, 1): "Combat Savant",
            (8, 0, 2): "Iron Will",
            (7, 3, 0): "Battle Adept",
            (7, 2, 1): "Combat Planner",
            (7, 1, 2): "Pressure Brawler",
            (7, 0, 3): "Mind-Braced Bruiser",
            (6, 4, 0): "Warblade",
            (6, 3, 1): "Striker-Controller",
            (6, 2, 2): "Balanced Duelist",
            (6, 1, 3): "Counterpuncher",
            (6, 0, 4): "Tactical Enforcer",
            (5, 5, 0): "Spellsword",
            (5, 4, 1): "Frontline Caster",
            (5, 3, 2): "Skirmish Captain",
            (5, 2, 3): "Adaptive Fighter",
            (5, 1, 4): "Mind Duelist",
            (5, 0, 5): "Pure Duelist",
            (4, 6, 0): "Arc Knight",
            (4, 5, 1): "Spell-Backed Fighter",
            (4, 4, 2): "Versatile Bruiser",
            (4, 3, 3): "True Hybrid",
            (4, 2, 4): "Trick-Backed Fighter",
            (4, 1, 5): "Mind-First Striker",
            (4, 0, 6): "Tactical Assassin",
            (3, 7, 0): "Battlemage",
            (3, 6, 1): "Aggressive Caster",
            (3, 5, 2): "Tempo Skirmisher",
            (3, 4, 3): "Opportunist",
            (3, 3, 4): "Wildcard",
            (3, 2, 5): "Counter Specialist",
            (3, 1, 6): "Mind Hunter",
            (3, 0, 7): "Pressure Controller",
            (2, 8, 0): "Spellblade Initiate",
            (2, 7, 1): "War Caster",
            (2, 6, 2): "Spell Technician",
            (2, 5, 3): "Control Skirmisher",
            (2, 4, 4): "Dual-Core Hybrid",
            (2, 3, 5): "Disruption Skirmisher",
            (2, 2, 6): "Cerebral Generalist",
            (2, 1, 7): "Adaptive Controller",
            (2, 0, 8): "Mind Weaver",
            (1, 9, 0): "Channeler",
            (1, 8, 1): "Arcanist",
            (1, 7, 2): "Hex Specialist",
            (1, 6, 3): "Lockdown Caster",
            (1, 5, 4): "Psychic Mage",
            (1, 4, 5): "Trick Caster",
            (1, 3, 6): "Controller",
            (1, 2, 7): "Rulebreaker",
            (1, 1, 8): "Tactician",
            (1, 0, 9): "Reflex Savant",
            (0, 10, 0): "Archcaster",
            (0, 9, 1): "Psionic Mage",
            (0, 8, 2): "Mindflame",
            (0, 7, 3): "Manipulator Mage",
            (0, 6, 4): "Control Caster",
            (0, 5, 5): "Mage-Mind Hybrid",
            (0, 4, 6): "Mind Sorcerer",
            (0, 3, 7): "Disruptor",
            (0, 2, 8): "Mind-Assisted Caster",
            (0, 1, 9): "Cognitive Caster",
            (0, 0, 10): "Reality Bender",
        }
        return CLASS_NAMES.get((s, a, m), "Unknown")

    def reset_for_match(self):
        self.hp = self.max_hp()
        self.energy = self.max_energy()
        self.effects = []
        self.attack_timer = 0.0
        for a in self.abilities:
            a.next_fire_time = 0.0

        # Combat tricks runtime state
        # Combat tricks are derived from genes + invested stats.
        # Cache them so exports (copy_base) can include them, and so they don't randomize every match.
        if getattr(self, "_combat_tricks_cache", None) is None:
            self._combat_tricks_cache = self._compute_combat_tricks()
        self.sure_strike_stacks = 0
        self.sure_strike_flat_bonus = 0.0
        self.follow_through_bonus = 0.0
        self.follow_through_target = ""
        self.follow_through_turns_left = 0
        self.last_defiance_remaining = self._last_defiance_uses()

    # ---------- Combat tricks ----------
    @staticmethod
    def _unlock_count_from_slots(slots: int) -> int:
        # Option A: unlocks at 1/3/5/7/9/10 based on the *gene slot axis*.
        return sum(1 for lvl in COMBAT_TRICK_UNLOCK_LEVELS if slots >= lvl)

    def stat_expression_level(self) -> int:
        # Fighters/tricks scale off STAT gene slots, not EP.
        return int(clamp(self.genes.stat_slots, 0, 10))

    def ability_expression_level(self) -> int:
        # Mages/abilities scale off ABILITY gene slots, not EP.
        return int(clamp(self.genes.ability_slots, 0, 10))
    def _stat_focus_order(self) -> list[str]:
        # Focus is based on INVESTED points, not derived stat values.
        # Fighters care about combat-relevant stats; energy is mage-only.
        keys = ["atk", "acc", "def", "hp", "spd"]
        vals = [(k, int(self.stat_points.get(k, 0))) for k in keys]

        # Stable tie-breaker by STAT_KEYS order (so behavior is deterministic).
        order_idx = {k: i for i, k in enumerate(STAT_KEYS)}
        vals.sort(
            key=lambda kv: (kv[1], -order_idx.get(kv[0], 0)),
            reverse=True,
        )
        return [k for k, _ in vals]

    def _compute_combat_tricks(self) -> list:
        """Compute combat tricks for this fighter.

        Rules:
        - Total number of tricks is driven by STAT gene slots via COMBAT_TRICK_UNLOCK_LEVELS.
        - Each unlocked slot is assigned to a tier source via COMBAT_TRICK_UNLOCK_SOURCES.
        - Primary/Secondary/Tertiary each draw from their stat's pool (3 tricks per pool).
        - We avoid duplicates; repeated draws from the same tier fill in the remaining tricks
          (so a full-stat fighter naturally completes the whole primary set, then most of secondary, etc.).
        """
        from ultimate_fighter.combat.tricks import get_trick_instance

        stat_slots = int(self.genes.stat_slots)
        n_unlocks = unlocked_count(stat_slots)
        if n_unlocks <= 0:
            return []

        focus = self._stat_focus_order()
        focus = [s for s in focus if s != "energy"]

        primary = focus[0] if len(focus) > 0 else "atk"
        secondary = focus[1] if len(focus) > 1 else None
        tertiary = focus[2] if len(focus) > 2 else None

        chosen: dict[str, set[str]] = {k: set() for k in (primary, secondary, tertiary) if k}

        def _pick_from_pool(stat: str, *, deterministic: bool) -> str | None:
            pool = list(COMBAT_TRICK_POOLS.get(stat, []) or [])
            if not pool:
                return None
            remaining = [tid for tid in pool if tid not in chosen.get(stat, set())]
            if not remaining:
                return None
            if deterministic:
                return remaining[0]
            return random.choice(remaining)

        unlocked = []

        for i in range(min(n_unlocks, len(COMBAT_TRICK_UNLOCK_SOURCES))):
            tier = COMBAT_TRICK_UNLOCK_SOURCES[i]
            stat = primary if tier == "primary" else (secondary if tier == "secondary" else tertiary)
            if not stat:
                continue

            deterministic = (tier == "primary")
            tid = _pick_from_pool(stat, deterministic=deterministic)
            if tid is None:
                continue

            chosen.setdefault(stat, set()).add(tid)
            instance = get_trick_instance(tid, tier)
            if instance:
                unlocked.append(instance)

        return unlocked

    def combat_tricks(self) -> list:
        """Return this fighter's combat tricks."""
        cache = getattr(self, "_combat_tricks_cache", None)
        if cache is None:
            cache = self._compute_combat_tricks()
            self._combat_tricks_cache = cache
        return cache or []

    def combat_trick_proc_chance(self, tier: str) -> float:
        expr = self.stat_expression_level()
        mult = COMBAT_TRICK_TIER_MULT.get(tier, 1)
        return clamp(COMBAT_TRICK_BASE_PROC + (COMBAT_TRICK_PROC_PER_LEVEL_BASE * (1 + mult * (expr - 1))), 0.0, 0.95)

    def _last_defiance_uses(self) -> int:
        # Uses based on the best tier of Last Defiance the fighter has.
        best = None
        rank = {"tertiary": 0, "secondary": 1, "primary": 2}
        for t in self.combat_tricks():
            if t.trick_id != "last_defiance":
                continue
            if best is None or rank[t.tier] > rank[best.tier]:
                best = t
        if not best:
            return 0
        return {"primary": 3, "secondary": 2, "tertiary": 1}[best.tier]

    # ---------- Progression ----------
    def post_win_progress(self):
        self.wins += 1

        # award growth: small stat points + ability xp
        total_pts = sum(self.stat_points.values())
        if total_pts < self.genes.stat_slots:
            # Fighters should not invest in energy via progression.
            alloc_keys = [k for k in STAT_KEYS if k != "energy"]
            self.stat_points[random.choice(alloc_keys)] += 1

        # Recompute combat tricks when stat investment changes (focus can shift).
        self._combat_tricks_cache = self._compute_combat_tricks()

        # ability XP for existing abilities
        for a in self.abilities:
            a.gain_xp_and_maybe_level(3.0)

        # hard cap: keep total abilities in sync with combat-trick cadence
        max_abilities = unlocked_count(self.genes.ability_slots)
        if len(self.abilities) > max_abilities:
            # keep the strongest/most-invested abilities (by level then xp)
            self.abilities.sort(key=lambda ab: (ab.level, ab.xp), reverse=True)
            del self.abilities[max_abilities:]

        # chance to learn a new ability if ability slots allow
        if len(self.abilities) < unlocked_count(self.genes.ability_slots) and random.random() < 0.50:
            self.abilities.append(make_random_ability())

        # If mind slots allow, maybe add/upgrade triggers (keep at most mind_slots triggers)
        if self.genes.mind_slots > 0 and random.random() < 0.40:
            if len(self.triggers) < self.genes.mind_slots:
                self.triggers.append(make_random_trigger(max(0, len(self.abilities) - 1)))
            else:
                # mutate one trigger a little
                t = random.choice(self.triggers)
                t.threshold = clamp(t.threshold + random.uniform(-0.10, 0.10), 0.05, 0.95)