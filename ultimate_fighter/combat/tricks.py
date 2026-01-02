from __future__ import annotations

import random
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from ultimate_fighter.combat.match import Match
    from ultimate_fighter.model.fighter import Fighter
    from ultimate_fighter.model.effects import Effect

from ultimate_fighter.settings import (
    COMBAT_TRICK_TIER_MULT,
    CRITICAL_STRIKE_BASE_BONUS,
    EXECUTIONER_BUCKET_STEP,
    EXECUTIONER_BUCKET_BONUS,
    POWER_TO_PATIENT_ATK_ADD,
    POWER_TO_PATIENT_DURATION_TURNS,
    SURE_STRIKE_MAX_STACKS,
    SURE_STRIKE_FLAT_ADD,
    EXPOSE_WEAKNESS_DEF_MULT,
    EXPOSE_WEAKNESS_DURATION_TURNS,
    FOLLOW_THROUGH_FLAT_ADD,
    FOLLOW_THROUGH_EXPIRY_TURNS,
    SKILLED_BLOCKING_DAMAGE_MULT,
    STALWART_DEFENSE_PER_BUCKET_ADD,
    STALWART_DEFENSE_DURATION_TURNS,
    DURABILITY_DEF_ADD,
    DURABILITY_DURATION_TURNS,
    PAIN_CONVERSION_AMOUNT,
    PAIN_CONVERSION_DURATION_TURNS,
    REFUSE_COLLAPSE_THRESHOLD_FRAC,
    REFUSE_COLLAPSE_INCOMING_MULT,
    REFUSE_COLLAPSE_DURATION_TURNS,
    LAST_DEFIANCE_REVIVE_HP_FRAC,
    PRESS_THE_ADVANTAGE_TIMER_REDUCTION_FRAC,
    DISRUPTING_TEMPO_TIMER_INCREASE_FRAC,
    DOUBLE_STRIKE_DAMAGE_MULT,
)


class CombatTrick(ABC):
    def __init__(self, trick_id: str, tier: str):
        self.trick_id = trick_id
        self.tier = tier

    def _proc(self, match: Match, f: Fighter) -> bool:
        return match._proc(f, self.tier)

    # Hooks
    def modify_damage_calculated(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float) -> float:
        return dmg

    def modify_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float) -> float:
        return dmg

    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        """Called for the attacker when they land a hit."""
        pass

    def on_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        """Called for the defender when they take damage."""
        pass

    def on_lethal_damage(self, match: Match, attacker: Fighter, defender: Fighter) -> bool:
        """Called for the defender when HP reaches 0. Return True if revived."""
        return False


class CriticalStrike(CombatTrick):
    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            expr = attacker.stat_expression_level()
            mult = COMBAT_TRICK_TIER_MULT[self.tier]
            bonus_pct = CRITICAL_STRIKE_BASE_BONUS + 0.01 * (1 + mult * (expr - 1))
            extra = dmg * bonus_pct
            defender.hp = max(0.0, defender.hp - extra)
            match._log(f"{attacker.name} Critical Strike!")


class Executioner(CombatTrick):
    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            step = EXECUTIONER_BUCKET_STEP.get(self.tier, 10)
            missing_pct = 100.0 * (defender.max_hp() - defender.hp) / max(1.0, defender.max_hp())
            buckets = int(missing_pct // step)
            if buckets > 0:
                extra = dmg * (buckets * EXECUTIONER_BUCKET_BONUS)
                defender.hp = max(0.0, defender.hp - extra)
                match._log(f"{attacker.name} Executioner!")


class PowerToPatient(CombatTrick):
    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            from ultimate_fighter.model.effects import Effect
            dur = match._turns_to_seconds(attacker, POWER_TO_PATIENT_DURATION_TURNS)
            attacker.effects.append(
                Effect(stat="atk", amount=POWER_TO_PATIENT_ATK_ADD, duration=dur, is_buff=True, rps="none", kind="stat_add")
            )
            match._log(f"{attacker.name} Power to the Patient!")


class SureStrike(CombatTrick):
    def modify_damage_calculated(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float) -> float:
        return dmg + float(getattr(attacker, "sure_strike_flat_bonus", 0.0))

    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            if attacker.sure_strike_stacks < SURE_STRIKE_MAX_STACKS:
                attacker.sure_strike_stacks += 1
                attacker.sure_strike_flat_bonus = attacker.sure_strike_stacks * SURE_STRIKE_FLAT_ADD
                match._log(f"{attacker.name} Sure Strike!")


class ExposeWeakness(CombatTrick):
    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            if defender.genes.mind_slots <= attacker.genes.mind_slots:
                from ultimate_fighter.model.effects import Effect
                dur = match._turns_to_seconds(defender, EXPOSE_WEAKNESS_DURATION_TURNS)
                defender.effects.append(
                    Effect(stat="def", amount=EXPOSE_WEAKNESS_DEF_MULT, duration=dur, is_buff=False, rps="none", kind="stat_mult")
                )
                match._log(f"{attacker.name} Expose Weakness!")


class FollowThrough(CombatTrick):
    def modify_damage_calculated(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float) -> float:
        if getattr(attacker, "follow_through_bonus", 0.0) > 0 and getattr(attacker, "follow_through_target", "") == defender.name:
            dmg += attacker.follow_through_bonus
            # reset state after consuming
            attacker.follow_through_bonus = 0.0
            attacker.follow_through_target = ""
            attacker.follow_through_turns_left = 0
            match._log(f"{attacker.name} Follow Through!")
        return dmg

    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            attacker.follow_through_bonus = FOLLOW_THROUGH_FLAT_ADD
            attacker.follow_through_target = defender.name
            attacker.follow_through_turns_left = FOLLOW_THROUGH_EXPIRY_TURNS
            match._log(f"{attacker.name} Follow Through Ready!")


class SkilledBlocking(CombatTrick):
    def modify_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float) -> float:
        if self._proc(match, defender):
            dmg *= SKILLED_BLOCKING_DAMAGE_MULT
            match._log(f"{defender.name} Skilled Blocking!")
        return dmg


class StalwartDefense(CombatTrick):
    def on_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, defender):
            from ultimate_fighter.model.effects import Effect
            step = EXECUTIONER_BUCKET_STEP.get(self.tier, 10)
            missing_pct = 100.0 * (defender.max_hp() - defender.hp) / max(1.0, defender.max_hp())
            buckets = int(missing_pct // step)
            if buckets > 0:
                amt = buckets * STALWART_DEFENSE_PER_BUCKET_ADD
                dur = match._turns_to_seconds(defender, STALWART_DEFENSE_DURATION_TURNS)
                defender.effects.append(
                    Effect(stat="def", amount=amt, duration=dur, is_buff=True, rps="none", kind="stat_add")
                )
                match._log(f"{defender.name} Stalwart Defense!")


class Durability(CombatTrick):
    def on_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, defender):
            from ultimate_fighter.model.effects import Effect
            dur = match._turns_to_seconds(defender, DURABILITY_DURATION_TURNS)
            defender.effects.append(
                Effect(stat="def", amount=DURABILITY_DEF_ADD, duration=dur, is_buff=True, rps="none", kind="stat_add")
            )
            match._log(f"{defender.name} Durability!")


class PainConversion(CombatTrick):
    def on_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, defender):
            from ultimate_fighter.model.effects import Effect
            stat = random.choice(["atk", "def", "spd"])
            amt = PAIN_CONVERSION_AMOUNT[stat]
            dur = match._turns_to_seconds(defender, PAIN_CONVERSION_DURATION_TURNS)
            defender.effects.append(Effect(stat=stat, amount=amt, duration=dur, is_buff=True, rps="none", kind="stat_add"))
            match._log(f"{defender.name} Pain Conversion!")


class RefuseCollapse(CombatTrick):
    def on_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        # This one is a bit special as it provides a buff AFTER taking damage if HP is low
        if defender.hp / max(1.0, defender.max_hp()) <= REFUSE_COLLAPSE_THRESHOLD_FRAC:
            if self._proc(match, defender):
                from ultimate_fighter.model.effects import Effect
                dur = match._turns_to_seconds(defender, REFUSE_COLLAPSE_DURATION_TURNS)
                defender.effects.append(
                    Effect(stat="hp", amount=REFUSE_COLLAPSE_INCOMING_MULT, duration=dur, is_buff=True, rps="none", kind="incoming_dmg_mult")
                )
                match._log(f"{defender.name} Refuse Collapse!")


class LastDefiance(CombatTrick):
    def on_lethal_damage(self, match: Match, attacker: Fighter, defender: Fighter) -> bool:
        if getattr(defender, "last_defiance_remaining", 0) > 0 and self._proc(match, defender):
            defender.last_defiance_remaining -= 1
            defender.hp = defender.max_hp() * LAST_DEFIANCE_REVIVE_HP_FRAC
            match._log(f"{defender.name} Last Defiance!")
            return True
        return False


class DamageSmoothing(CombatTrick):
    def modify_damage_taken(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float) -> float:
        if self._proc(match, defender):
            cap = 0.22 * defender.max_hp()
            if dmg > cap:
                dmg = cap
                match._log(f"{defender.name} Damage Smoothing!")
        return dmg


class PressTheAdvantage(CombatTrick):
    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            interval = match._fighter_interval(attacker)
            attacker.attack_timer = max(0.0, attacker.attack_timer - interval * PRESS_THE_ADVANTAGE_TIMER_REDUCTION_FRAC)
            match._log(f"{attacker.name} Press the Advantage!")


class DisruptingTempo(CombatTrick):
    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            interval = match._fighter_interval(attacker)
            defender.attack_timer += interval * DISRUPTING_TEMPO_TIMER_INCREASE_FRAC
            match._log(f"{attacker.name} Disrupting Tempo!")


class DoubleStrike(CombatTrick):
    def on_hit_landed(self, match: Match, attacker: Fighter, defender: Fighter, dmg: float):
        if self._proc(match, attacker):
            # Second strike: reduced damage, no recursive procs (simplified)
            dmg2 = dmg * DOUBLE_STRIKE_DAMAGE_MULT
            defender.hp = max(0.0, defender.hp - dmg2)
            match._log(f"{attacker.name} Double Strike!")


TRICK_CLASSES = {
    "critical_strike": CriticalStrike,
    "executioner": Executioner,
    "power_to_patient": PowerToPatient,
    "sure_strike": SureStrike,
    "expose_weakness": ExposeWeakness,
    "follow_through": FollowThrough,
    "skilled_blocking": SkilledBlocking,
    "stalwart_defense": StalwartDefense,
    "durability": Durability,
    "pain_conversion": PainConversion,
    "refuse_collapse": RefuseCollapse,
    "last_defiance": LastDefiance,
    "damage_smoothing": DamageSmoothing,
    "press_the_advantage": PressTheAdvantage,
    "disrupting_tempo": DisruptingTempo,
    "double_strike": DoubleStrike,
}


def get_trick_instance(trick_id: str, tier: str) -> Optional[CombatTrick]:
    cls = TRICK_CLASSES.get(trick_id)
    if cls:
        return cls(trick_id, tier)
    return None
