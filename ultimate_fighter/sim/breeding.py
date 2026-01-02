from __future__ import annotations

import random
from typing import Dict, List, Optional

from ultimate_fighter.settings import (
    BASE_SEED_MUTATION_CHANCE,
    TOURNAMENT_SIZE,
    STAT_KEYS,
    COMBAT_TRICK_UNLOCK_LEVELS,
)
from ultimate_fighter.model.fighter import Fighter
from ultimate_fighter.model.genes import Genes
from ultimate_fighter.model.ability import Ability, make_random_ability
from ultimate_fighter.model.trigger import Trigger
from ultimate_fighter.sim.factory import make_random_fighter
from ultimate_fighter.util.mathy import clamp
from ultimate_fighter.util.names import pick_name
from ultimate_fighter.util.rps import RPS


def crossover_int(a: int, b: int) -> int:
    if random.random() < 0.5:
        return a
    return b


def mutate_int(x: int, lo: int, hi: int, chance=BASE_SEED_MUTATION_CHANCE) -> int:
    if random.random() < chance:
        x += random.choice([-1, +1])
    return int(clamp(x, lo, hi))


def breed(parent1: Fighter, parent2: Fighter, child_generation: int) -> Fighter:
    # Genes: fixed 10 slots, but split may recombine and mutate while still summing to 10
    g1 = parent1.genes
    g2 = parent2.genes
    stat_slots = crossover_int(g1.stat_slots, g2.stat_slots)
    ability_slots = crossover_int(g1.ability_slots, g2.ability_slots)
    mind_slots = 10 - stat_slots - ability_slots
    
    # Mutation: adjust split but keep sum=10 and non-negative
    if random.random() < BASE_SEED_MUTATION_CHANCE:
        # shift 1 slot among categories
        categories = ["stat", "ability", "mind"]
        shift_from = random.choice(categories)
        shift_to = random.choice(categories)
        
        if shift_from != shift_to:
            s, a, m = stat_slots, ability_slots, mind_slots
            if shift_from == "stat" and s > 0:
                s -= 1
            elif shift_from == "ability" and a > 0:
                a -= 1
            elif shift_from == "mind" and m > 0:
                m -= 1
            
            if shift_to == "stat":
                s += 1
            elif shift_to == "ability":
                a += 1
            else:
                m += 1
            
            # normalize
            if s + a + m != 10:
                m = 10 - s - a
            stat_slots, ability_slots, mind_slots = s, a, max(0, m)

    # Fix if mind_slots negative due to random selection
    if mind_slots < 0:
        mind_slots = 0
        while stat_slots + ability_slots + mind_slots > 10:
            if ability_slots > 0:
                ability_slots -= 1
            elif stat_slots > 0:
                stat_slots -= 1

    genes = Genes(stat_slots=stat_slots, ability_slots=ability_slots, mind_slots=mind_slots)

    # Stat points: inherit distribution, then re-fit to stat_slots
    def inherited_points(pA: Fighter, pB: Fighter) -> Dict[str, int]:
        pts = {k: 0 for k in STAT_KEYS}
        for k in STAT_KEYS:
            pts[k] = crossover_int(pA.stat_points[k], pB.stat_points[k])
            pts[k] = mutate_int(pts[k], 0, 10)
        
        total = sum(pts.values())
        while total > genes.stat_slots:
            k = random.choice(STAT_KEYS)
            if pts[k] > 0:
                pts[k] -= 1
                total -= 1
        while total < genes.stat_slots:
            pts[random.choice(STAT_KEYS)] += 1
            total += 1
        return pts

    stat_points = inherited_points(parent1, parent2)

    # RPS natures: crossover + occasional mutation
    stat_rps = {}
    for k in STAT_KEYS:
        stat_rps[k] = random.choice([parent1.stat_rps[k], parent2.stat_rps[k]])
        if random.random() < BASE_SEED_MUTATION_CHANCE:
            stat_rps[k] = random.choice(RPS)

    pool = list(parent1.abilities) + list(parent2.abilities)
    random.shuffle(pool)

    def _ability_sig(a: Ability) -> tuple:
        return (
            a.stat,
            a.mode,
            str(a.rps),
            a.modifier,
            int(round(a.cd_turns * 100)),
            int(a.duration_turns),
            int(round(a.cost * 100)),
        )

    def _clone_reset(a: Ability) -> Ability:
        return Ability(
            name=a.name,
            stat=a.stat,
            mode=a.mode,
            rps=a.rps,
            cost=a.cost,
            cd_turns=a.cd_turns,
            modifier=a.modifier,
            duration_turns=a.duration_turns,
            level=1,
            xp=0.0,
            next_fire_time=0.0,
        )

    abilities: List[Ability] = []
    used = set()

    max_abilities = sum(1 for lvl in COMBAT_TRICK_UNLOCK_LEVELS if genes.ability_slots >= lvl)

    if max_abilities > 0:
        for a in pool:
            if len(abilities) >= max_abilities:
                break

            sig = _ability_sig(a)
            if sig in used:
                replacement: Optional[Ability] = None
                for _ in range(40):
                    cand = make_random_ability()
                    csig = _ability_sig(cand)
                    if csig not in used:
                        replacement = cand
                        sig = csig
                        break
                if replacement is None:
                    continue
                abilities.append(replacement)
                used.add(sig)
                continue

            abilities.append(_clone_reset(a))
            used.add(sig)

        while len(abilities) < max_abilities and random.random() < 0.65:
            cand = make_random_ability()
            sig = _ability_sig(cand)
            if sig not in used:
                abilities.append(cand)
                used.add(sig)

    if max_abilities > 0 and not abilities and random.random() < 0.8:
        abilities.append(make_random_ability())

    # Triggers: inherit/mutate, limited by mind_slots
    triggers: List[Trigger] = []
    trig_pool = parent1.triggers + parent2.triggers
    random.shuffle(trig_pool)
    for t in trig_pool:
        if len(triggers) >= genes.mind_slots:
            break
        idx = t.ability_index
        if abilities:
            idx = int(clamp(idx, 0, len(abilities) - 1))
        else:
            idx = -1
        
        threshold = t.threshold
        if random.random() < BASE_SEED_MUTATION_CHANCE:
            threshold = clamp(threshold + random.uniform(-0.15, 0.15), 0.05, 0.95)
        triggers.append(Trigger(t.kind, threshold, idx))

    child = Fighter(
        name=pick_name(),
        generation=child_generation,
        genes=genes,
        stat_points=stat_points,
        stat_rps=stat_rps,
        abilities=abilities,
        triggers=triggers,
        expr_points=(parent1.expr_points + parent2.expr_points + 1) // 2
    )
    return child


def make_next_generation(prev_placements: List[Fighter], gen: int) -> List[Fighter]:
    if not prev_placements:
        return [make_random_fighter(gen) for _ in range(TOURNAMENT_SIZE)]

    top4 = prev_placements[:4]
    winner, runner = top4[0], (top4[1] if len(top4) > 1 else top4[0])
    third, fourth = (top4[2] if len(top4) > 2 else winner), (top4[3] if len(top4) > 3 else runner)

    pool_5_16 = prev_placements[4:TOURNAMENT_SIZE] if len(prev_placements) >= 5 else []
    pool_1_16 = prev_placements[:TOURNAMENT_SIZE]

    offspring: List[Fighter] = []

    # 1) winner x runner (1)
    offspring.append(breed(winner, runner, gen))

    # 2) winner x random among [runner, third, fourth] (2)
    for _ in range(2):
        mate = random.choice([runner, third, fourth])
        offspring.append(breed(winner, mate, gen))

    # 3) runner x random in top4 excluding runner (1)
    offspring.append(breed(runner, random.choice([winner, third, fourth]), gen))

    # 4) third x random in 1-4 excluding self (1)
    offspring.append(breed(third, random.choice([winner, runner, fourth]), gen))

    # 5) fourth x random in 1-4 excluding self (1)
    offspring.append(breed(fourth, random.choice([winner, runner, third]), gen))

    # 6) winner breeds with ranks 5-16 twice
    for _ in range(2):
        if pool_5_16:
            mate = random.choice(pool_5_16)
            offspring.append(breed(winner, mate, gen))

    # 7) runner breeds with ranks 5-16 once
    if pool_5_16:
        mate = random.choice(pool_5_16)
        offspring.append(breed(runner, mate, gen))

    # 8) one totally random pairing from ranks 1-16
    if len(pool_1_16) >= 2:
        p1, p2 = random.sample(pool_1_16, 2)
        offspring.append(breed(p1, p2, gen))

    while len(offspring) < 10:
        p1, p2 = random.sample(top4, 2)
        offspring.append(breed(p1, p2, gen))

    offspring = offspring[:10]

    # Survivors
    survivors: List[Fighter] = []
    if gen != 1 and pool_5_16:
        pick_n = min(2, len(pool_5_16))
        survivors = [s.copy_base() for s in random.sample(pool_5_16, pick_n)]
    
    offspring += survivors

    # Pad with offspring/rookies to TOURNAMENT_SIZE
    rookies_target = 4 if gen != 1 else 0
    
    while len(offspring) < TOURNAMENT_SIZE - rookies_target:
        p1, p2 = random.sample(pool_1_16, 2)
        offspring.append(breed(p1, p2, gen))
    
    while len(offspring) < TOURNAMENT_SIZE:
        offspring.append(make_random_fighter(gen))

    # ensure unique names
    seen = set()
    for f in offspring:
        while f.name in seen:
            f.name = pick_name()
        seen.add(f.name)

    return offspring
