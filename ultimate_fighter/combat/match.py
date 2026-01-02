from __future__ import annotations

import random
from typing import List, Optional, Tuple

from ultimate_fighter.model.fighter import Fighter
from ultimate_fighter.model.ability import (
  Ability,
  STAT_POINT_UNIT,
  standard_cost_for,
  cost_multiplier,
  cooldown_multiplier,
  level_multiplier,
)
from ultimate_fighter.model.effects import Effect
from ultimate_fighter.util.mathy import clamp
from ultimate_fighter.util.rps import rps_mod, mind_shift_pair, mind_shift_single
from ultimate_fighter.settings import (
  MATCH_TIME_LIMIT_SECONDS,
  REGEN_PER_ABILITY_SLOT,
  BASE_ENERGY_REGEN,
  HEALING_MULT,
  ABILITY_COST_MULT,
  SPAM_WINDOW_SECONDS,
  SPAM_COST_GROWTH,
  SPAM_MAX_STACKS,
  SPAM_RESIST_PER_ABILITY_SLOT,

  # Combat tricks tuning
  COMBAT_TRICK_ONE_PROC_PER_ATTACK,
  COMBAT_TRICK_ONE_PROC_PER_DAMAGE_INSTANCE,
  COMBAT_TRICK_TIER_MULT,
  CRITICAL_STRIKE_BASE_BONUS,
  EXECUTIONER_BUCKET_STEP,
  EXECUTIONER_BUCKET_BONUS,
  POWER_TO_PATIENT_ATK_ADD,
  POWER_TO_PATIENT_DURATION_TURNS,
  SURE_STRIKE_FLAT_ADD,
  SURE_STRIKE_MAX_STACKS,
  FOLLOW_THROUGH_FLAT_ADD,
  FOLLOW_THROUGH_EXPIRY_TURNS,
  SKILLED_BLOCKING_DAMAGE_MULT,
  STALWART_DEFENSE_PER_BUCKET_ADD,
  STALWART_DEFENSE_DURATION_TURNS,
  DURABILITY_DEF_ADD,
  DURABILITY_DURATION_TURNS,
  EXPOSE_WEAKNESS_DEF_MULT,
  EXPOSE_WEAKNESS_DURATION_TURNS,
  DOUBLE_STRIKE_DAMAGE_MULT,
  PRESS_THE_ADVANTAGE_TIMER_REDUCTION_FRAC,
  DISRUPTING_TEMPO_TIMER_INCREASE_FRAC,
  LAST_DEFIANCE_REVIVE_HP_FRAC,
  REFUSE_COLLAPSE_THRESHOLD_FRAC,
  REFUSE_COLLAPSE_INCOMING_MULT,
  REFUSE_COLLAPSE_DURATION_TURNS,
  PAIN_CONVERSION_AMOUNT,
  PAIN_CONVERSION_DURATION_TURNS,
  SPELL_VS_TARGET_STAT_GENE_PER_SLOT,
  SPELL_VS_TARGET_STAT_GENE_MAX_MULT,
  SPELL_MIND_EVAS_PER_SLOT,
  SPELL_SPD_EVAS_WEIGHT,
  SPELL_HIT_MIN,
  SPELL_HIT_MAX,
  DEFAULT_ABILITY_DURATION_TURNS
)

from ultimate_fighter.model.ability import ability_gene_multiplier


def _norm_rps_label(rps: str) -> str:
  if rps is None:
    return "rock"
  s = str(rps).strip()
  s = s.split(".")[-1]  # handles enums like RPS.PAPER
  s = s.lower()
  if s in ("r", "rock"):
    return "rock"
  if s in ("p", "paper"):
    return "paper"
  if s in ("s", "scissors", "scissor"):
    return "scissors"
  return s


class Match:
  """Real-time sim with turn-derived scheduling.

  - Basic attacks happen on a timer derived from speed.
  - Abilities also run on their own timer (next_fire_time) in seconds, but their cooldown is expressed in *caster turns*.
  - When an ability fires, it supersedes the next basic attack by resetting the attack timer.
  """

  def __init__(self, a: Fighter, b: Fighter):
    self.a = a
    self.b = b
    self.a.reset_for_match()
    self.b.reset_for_match()
    # NEW: reset per-combat ability flags (safety, even if Fighter.reset_for_match forgets)
    for f in (self.a, self.b):
      for ab in f.abilities:
        ab.used_this_match = False
    self._cast_hist: dict[int, list[tuple[float, str]]] = {}
    self.time = 0.0
    self.winner: Optional[Fighter] = None
    self.loser: Optional[Fighter] = None
    self.log: List[str] = []
    self._log(f"Match: {a.name} vs {b.name}")

    # Combat trick proc guards
    self._attack_proc_bucket = set()
    self._damage_proc_bucket = set()

  def _log(self, s: str):
    self.log.append(s)
    if len(self.log) > 9:
      self.log.pop(0)

  # -------------------------
  # Combat trick helpers
  # -------------------------
  def _turns_to_seconds(self, f: Fighter, turns: float) -> float:
    return self._fighter_interval(f) * max(0.0, float(turns))

  def _incoming_damage_mult(self, defender: Fighter) -> float:
    mult = 1.0
    for e in defender.effects:
      if e.kind == "incoming_dmg_mult":
        mult *= e.amount
    return mult

  def _proc(self, f: Fighter, tier: str) -> bool:
    return random.random() < f.combat_trick_proc_chance(tier)

  def _guard_attack_proc(self, attacker: Fighter) -> bool:

    if not COMBAT_TRICK_ONE_PROC_PER_ATTACK:
      return True
    key = (id(attacker), int(self.time * 30))
    if key in self._attack_proc_bucket:
      return False
    self._attack_proc_bucket.add(key)
    return True

  def _guard_damage_proc(self, defender: Fighter) -> bool:

    if not COMBAT_TRICK_ONE_PROC_PER_DAMAGE_INSTANCE:
      return True
    key = (id(defender), int(self.time * 30))
    if key in self._damage_proc_bucket:
      return False
    self._damage_proc_bucket.add(key)
    return True


  # -------------------------
  # Mind reactions (Mind Gene)
  # -------------------------
  def _mind_probs(self, mind_slots: int) -> tuple[float, float]:
    """Return (p_rebound, p_block) for Mind reactions.
    - Mind 10: 10% / 10%
    - Mind 3-9: 5% / 5%
    """
    if mind_slots >= 10:
      return 0.10, 0.10
    return 0.05, 0.05

  def _is_negative_ability_effect(self, ability: Ability, pts_enemy: int) -> bool:
    # By design, enemy component points are negative for enemy/both.
    return pts_enemy < 0

  def _mind_react_to_ability(self, caster: Fighter, target: Fighter, ability: Ability, pts_enemy: int, *, reflected: bool) -> tuple[str, Fighter]:
    """Mind reaction resolution for an incoming ability on 'target'.
    Returns (outcome, new_target) where outcome in {'none','block','rebound'}.
    'new_target' is either original target or caster (for rebound).
    Rules:
      - One reaction per ability cast (we call once per cast, not per component).
      - No ping-pong: if reflected=True, reactions are disabled.
      - Block starts at Mind >= 3 for negative ability effects targeting you.
      - Rebound starts at Mind >= 7 for negative ability effects targeting you.
    """
    if reflected:
      return "none", target
    if target is caster:
      return "none", target
    m = int(getattr(target.genes, "mind_slots", 0) or 0)
    if m < 3:
      return "none", target
    if not self._is_negative_ability_effect(ability, pts_enemy):
      return "none", target

    p_reb, p_blk = self._mind_probs(m)

    # Rebound first (only at Mind >= 7)
    if m >= 7 and random.random() < p_reb:
      self._log(f"{target.name} redirected {ability.name} back at {caster.name}!")
      return "rebound", caster

    # Block (Mind >= 3)
    if random.random() < p_blk:
      self._log(f"{target.name} blocked {caster.name}'s {ability.name}!")
      return "block", target

    return "none", target

  def _mind_react_to_attack(self, attacker: Fighter, defender: Fighter, *, reflected: bool) -> str:
    """Mind reaction resolution for an incoming *basic attack*.
    Returns outcome in {'none','block','rebound'}.
    Rules:
      - No ping-pong: if reflected=True, reactions are disabled.
      - Block starts at Mind >= 5.
      - Rebound starts at Mind >= 9.
    """
    if reflected:
      return "none"
    m = int(getattr(defender.genes, "mind_slots", 0) or 0)
    if m < 5:
      return "none"

    p_reb, p_blk = self._mind_probs(m)

    # Rebound first (Mind >= 9)
    if m >= 9 and random.random() < p_reb:
      self._log(f"{defender.name} redirected {attacker.name}'s attack back at them!")
      return "rebound"

    # Block (Mind >= 5)
    if random.random() < p_blk:
      self._log(f"{defender.name} blocked {attacker.name}'s attack!")
      return "block"

    return "none"

  # -------------------------
  # Main loop
  # -------------------------

  def tick(self, dt: float):
    if self.winner is not None:
      return

    self.time += dt

    # tick effects + energy
    self._tick_fighter(self.a, dt)
    self._tick_fighter(self.b, dt)

    # abilities can fire independently
    self._try_fire_due_abilities(self.a, self.b)
    self._try_fire_due_abilities(self.b, self.a)

    # basic attacks (abilities may also fire on-turn and supersede attacks)
    self._basic_attack(self.a, self.b, dt)
    self._basic_attack(self.b, self.a, dt)

    # decide winner
    if self.a.hp <= 0:
      self.winner, self.loser = self.b, self.a
    elif self.b.hp <= 0:
      self.winner, self.loser = self.a, self.b
    elif self.time >= MATCH_TIME_LIMIT_SECONDS:
      pa = self.a.hp / self.a.max_hp()
      pb = self.b.hp / self.b.max_hp()
      self.winner, self.loser = (self.a, self.b) if pa >= pb else (self.b, self.a)
      self._log("Time limit! Winner by HP%.")
    if self.winner:
      self._log(f"Winner: {self.winner.name}")
      self.winner.post_win_progress()

  # -------------------------
  # Per-fighter ticking
  # -------------------------
  def _spam_cost_multiplier(self, caster: Fighter, ability: Ability) -> float:
    """
    Returns a multiplier >= 1.0 that increases cost when repeating
    the same ability within a short window. High ability gene reduces
    (or can eliminate) the penalty.
    """
    key = id(caster)
    hist = self._cast_hist.setdefault(key, [])

    cutoff = self.time - SPAM_WINDOW_SECONDS
    # keep only recent
    if hist:
      hist[:] = [(t, n) for (t, n) in hist if t >= cutoff]

    stacks = sum(1 for (_t, n) in hist if n == ability.name)
    stacks = min(stacks, SPAM_MAX_STACKS)

    resist = SPAM_RESIST_PER_ABILITY_SLOT * caster.genes.ability_slots
    resist = clamp(resist, 0.0, 1.0)

    effective_stacks = stacks * (1.0 - resist)

    return 1.0 + SPAM_COST_GROWTH * effective_stacks

  def _tick_fighter(self, f: Fighter, dt: float):
    # regen energy slowly (resource only; not a buff/debuff stat)
    regen = BASE_ENERGY_REGEN + f.genes.ability_slots * REGEN_PER_ABILITY_SLOT
    f.energy = min(f.max_energy(), f.energy + regen * dt)

    # tick/decay effects
    for e in list(f.effects):
      if e.kind == "stat_add":
        e.duration -= dt
        if e.duration <= 0:
          f.effects.remove(e)
      else:
        self._process_tick_effect(f, e)

    # remove finished tick effects
    for e in list(f.effects):
      if e.kind == "tick" and e.ticks_remaining <= 0:
        f.effects.remove(e)

  def _process_tick_effect(self, f: Fighter, e: Effect):
    if e.kind != "tick":
      return
    while e.ticks_remaining > 0 and self.time >= e.next_tick_time and e.tick_interval > 0:
      if e.stat == "hp":
        if e.tick_amount >= 0:
          amt = e.tick_amount * HEALING_MULT
          f.hp = min(f.max_hp(), f.hp + amt)
        else:
          f.hp = max(0.0, f.hp + e.tick_amount)
      else:
        f.effects.append(
          Effect(
            stat=e.stat,
            amount=e.tick_amount,
            duration=e.tick_interval,
            is_buff=(e.tick_amount >= 0),
            rps=e.rps,
            kind="stat_add",
          )
        )
      e.ticks_remaining -= 1
      e.next_tick_time += e.tick_interval

  # -------------------------
  # Ability selection / firing
  # -------------------------

  def _fighter_interval(self, f: Fighter) -> float:
    spd = f.effective_stat("spd")
    return 0.9 / max(0.01, spd)

  def _try_fire_due_abilities(self, caster: Fighter, target: Fighter):
    if not caster.abilities:
      return
    max_casts = 2
    casts = 0
    while casts < max_casts:
      ab = self._pick_ability_to_fire(caster, target)
      if ab is None:
        return
      if not ab.can_cast(caster.energy, self.time):
        return
      if self._cast(caster, target, ab):
        casts += 1
      else:
        return

  def _pick_ability_to_fire(self, caster: Fighter, target: Fighter) -> Optional[Ability]:
    due = [ab for ab in caster.abilities if
           self.time >= ab.next_fire_time and caster.energy >= ab.cost * ABILITY_COST_MULT]
    if not due:
      return None

    # NEW: once-per-match limitbreaks should not be selected again
    due = [ab for ab in due if not (ab.modifier == "limitbreak" and getattr(ab, "used_this_match", False))]
    if not due:
      return None

    # 1) triggers in order
    for t in caster.triggers:
      if 0 <= t.ability_index < len(caster.abilities):
        ab = caster.abilities[t.ability_index]
        if ab in due and t.should_fire(caster, target):
          return ab

    # 2) otherwise first due ability in list order
    for ab in caster.abilities:
      if ab in due:
        return ab
    return None

  # -------------------------
  # Casting + resolution
  # -------------------------

  def _schedule_next_fire(self, caster: Fighter, ab: Ability):
    interval = self._fighter_interval(caster)
    ab.next_fire_time = self.time + ab.cd_turns * interval

  def _apply_hp_delta(self, f: Fighter, delta: float):
    if delta >= 0:
      delta *= HEALING_MULT
      f.hp = min(f.max_hp(), f.hp + delta)
    else:
      f.hp = max(0.0, f.hp + delta)

  def _cast(self, caster: Fighter, target: Fighter, ability: Ability) -> bool:
    # NEW: once-per-combat limitbreak hard gate
    if ability.modifier == "limitbreak" and getattr(ability, "used_this_match", False):
      return False

    # limitbreak gating
    if ability.modifier == "limitbreak":
      if (caster.hp / max(1.0, caster.max_hp())) >= 0.40:
        return False

    paid = ability.cost * ABILITY_COST_MULT
    if caster.energy < paid:
      return False

    if not ability.can_cast(caster.energy / ABILITY_COST_MULT, self.time):
      return False

    affects_enemy = ability.mode in ("enemy", "both")

    # Enemy-affecting abilities must pass dodge.
    if affects_enemy:
      acc = caster.effective_stat("acc")
      # Spells are resisted by Mind Gene (optionally with some SPD contribution).
      mind_evas = float(getattr(target.genes, "mind_slots", 0) or 0) * float(SPELL_MIND_EVAS_PER_SLOT)
      spd_evas = float(target.effective_stat("spd")) * float(SPELL_SPD_EVAS_WEIGHT)
      evas = mind_evas + spd_evas

      denom = (acc + evas)
      base = (acc / denom) if denom != 0 else 0.5
      hit = clamp(0.15 + 0.80 * base, SPELL_HIT_MIN, SPELL_HIT_MAX)

      # use speed nature for hit chance (still references the target's SPD nature)
      hit *= rps_mod(_norm_rps_label(ability.rps), _norm_rps_label(target.stat_rps["spd"]))
      hit = clamp(hit, SPELL_HIT_MIN, SPELL_HIT_MAX)

      dodge_cost = 8.0
      if target.energy >= dodge_cost and random.random() < 0.35:
        target.energy = max(0.0, target.energy - dodge_cost)
        hit *= 0.65
        self._log(f"{target.name} tried to dodge {ability.name}!")
      if random.random() > hit:
        paid = ability.cost * ABILITY_COST_MULT
        caster.energy = max(0.0, caster.energy - paid)
        self._schedule_next_fire(caster, ability)
        caster.attack_timer = self._fighter_interval(caster)
        self._log(f"{caster.name} missed {ability.name}!")
        return True


    # Pay resource + schedule cooldown
    paid = ability.cost * ABILITY_COST_MULT
    paid *= self._spam_cost_multiplier(caster, ability)
    if caster.energy < paid:
      return False

    caster.energy = max(0.0, caster.energy - paid)
    self._schedule_next_fire(caster, ability)

    # Supersede attacks: ability firing consumes the action window
    caster.attack_timer = self._fighter_interval(caster)

    # Scaling
    std_cost = standard_cost_for(ability.stat, ability.mode)
    mult_cost = cost_multiplier(ability.cost, std_cost)
    mult_cd = cooldown_multiplier(ability.cd_turns)
    mult_lvl = level_multiplier(ability.level)
    mult_gene = ability_gene_multiplier(caster.genes.ability_slots)

    mult_mod = 1.0
    if ability.modifier == "sacrifice":
      mult_mod *= 1.20
    if ability.modifier == "limitbreak":
      mult_mod *= (1.25 if ability.mode == "both" else 1.50)

    overtime_total_boost = 1.20 if ability.modifier == "overtime" else 1.0

    # 2-point budget
    pts_self = 0
    pts_enemy = 0
    if ability.mode == "self":
      pts_self = 2
    elif ability.mode == "enemy":
      pts_enemy = -2
    else:
      pts_self = 1
      pts_enemy = -1

    unit = STAT_POINT_UNIT[ability.stat]

    # Self component
    if pts_self != 0:
      m_nat = rps_mod(_norm_rps_label(ability.rps), _norm_rps_label(caster.stat_rps[ability.stat]))
      amount = pts_self * unit * mult_cost * mult_cd * mult_lvl * mult_gene * mult_mod * overtime_total_boost * m_nat
      self._apply_component(caster, caster, ability, amount)


    # Enemy component
    if pts_enemy != 0:
      # Mind reaction is evaluated once per ability cast (not per component).
      outcome, new_target = self._mind_react_to_ability(caster, target, ability, pts_enemy, reflected=False)

      if outcome != "block":
        m_nat = rps_mod(_norm_rps_label(ability.rps), _norm_rps_label(caster.stat_rps[ability.stat]))
        mind_delta = caster.genes.mind_slots - target.genes.mind_slots
        m_nat = mind_shift_single(m_nat, mind_delta)
        amount = pts_enemy * unit * mult_cost * mult_cd * mult_lvl * mult_gene * mult_mod * overtime_total_boost * m_nat
        # Target STAT-gene scaling (spells hit harder vs high-stat-gene targets)
        mult_target = 1.0
        if SPELL_VS_TARGET_STAT_GENE_PER_SLOT > 0.0:
          mult_target = 1.0 + float(getattr(new_target.genes, 'stat_slots', 0) or 0) * SPELL_VS_TARGET_STAT_GENE_PER_SLOT
          mult_target = float(clamp(mult_target, 1.0, SPELL_VS_TARGET_STAT_GENE_MAX_MULT))
        amount *= mult_target
        self._apply_component(caster, new_target, ability, amount)

    # Sacrifice penalty: self debuff -1 point on same stat
    if ability.modifier == "sacrifice":
      pen = -1.0 * unit
      if ability.stat == "hp":
        self._apply_hp_delta(caster, pen)
      else:
        dur = self._fighter_interval(caster)
        caster.effects.append(
          Effect(stat=ability.stat, amount=pen, duration=dur, is_buff=False, rps=ability.rps, kind="stat_add")
        )

    ability.gain_xp_and_maybe_level(1.2)

    # NEW: mark limitbreak used (only after a successful cast)
    if ability.modifier == "limitbreak":
      ability.used_this_match = True

    self._log(f"{caster.name} cast {ability.name}!")
    return True

  def _apply_component(self, caster: Fighter, recipient: Fighter, ability: Ability, amount: float):
    # NEW: sacrifice and limitbreak are also delivered as overtime effects
    if ability.modifier in ("overtime", "sacrifice", "limitbreak"):
      tick_interval = self._fighter_interval(recipient)

      # NEW: enforce 2–4 turns for all overtime-style modifiers
      turns = int(getattr(ability, "duration_turns", 0) or random.randint(2, 4))
      turns = int(clamp(turns, 2, 4))

      per_tick = amount / max(1, turns)

      recipient.effects.append(
        Effect(
          stat=ability.stat,
          amount=0.0,
          duration=0.0,
          is_buff=(per_tick >= 0),
          rps=ability.rps,
          kind="tick",
          tick_amount=per_tick,
          tick_interval=tick_interval,
          next_tick_time=self.time + tick_interval,
          ticks_remaining=turns,
        )
      )
      return

    # Instant application (non-overtime)
    if ability.stat == "hp":
      self._apply_hp_delta(recipient, amount)
      return

    dur = self._fighter_interval(recipient) * DEFAULT_ABILITY_DURATION_TURNS
    recipient.effects.append(
      Effect(stat=ability.stat, amount=amount, duration=dur, is_buff=(amount >= 0), rps=ability.rps,
             kind="stat_add")
    )

  # -------------------------
  # Basic attack
  # -------------------------

  def _basic_attack(self, attacker: Fighter, defender: Fighter, dt: float):
    interval = self._fighter_interval(attacker)
    attacker.attack_timer -= dt
    if attacker.attack_timer > 0:
      return
    attacker.attack_timer = interval

    # Follow Through expiry
    if getattr(attacker, "follow_through_turns_left", 0) > 0:
      attacker.follow_through_turns_left -= 1
      if attacker.follow_through_turns_left <= 0:
        attacker.follow_through_bonus = 0.0
        attacker.follow_through_target = ""

    # on-turn ability supersedes attack if due
    ab = self._pick_ability_to_fire(attacker, defender)
    if ab is not None and ab.can_cast(attacker.energy, self.time):
      if self._cast(attacker, defender, ab):
        return

    # -------------------------
    # Basic attack damage
    # -------------------------
    atk = attacker.effective_stat("atk")
    dfn = defender.effective_stat("def")

    raw = max(1.0, atk - 0.85 * dfn)

    att_rps = attacker.stat_rps["atk"]
    mod_def = rps_mod(att_rps, defender.stat_rps["def"])
    mod_hp = rps_mod(att_rps, defender.stat_rps["hp"])

    mind_delta = attacker.genes.mind_slots - defender.genes.mind_slots
    mod_def, mod_hp = mind_shift_pair(mod_def, mod_hp, mind_delta)
    mod = 0.5 * mod_def + 0.5 * mod_hp

    dmg = raw * mod * random.uniform(0.90, 1.10)

    # Sure Strike flat bonus
    dmg += float(getattr(attacker, "sure_strike_flat_bonus", 0.0) or 0.0)

    # Follow Through (consumes on hit)
    # Note: Modernized version is handled by modify_damage_calculated hook
    for t in attacker.combat_tricks():
      dmg = t.modify_damage_calculated(self, attacker, defender, dmg)

    # Mind reactions vs basic attacks (Mind Gene)
    attack_react = self._mind_react_to_attack(attacker, defender, reflected=False)
    if attack_react == "block":
      return
    if attack_react == "rebound":
      # Redirect the entire attack back onto the attacker (no ping-pong).
      defender = attacker

    # Incoming damage multipliers (Refuse Collapse is handled by hook now)
    dmg *= self._incoming_damage_mult(defender)
    for t in defender.combat_tricks():
      dmg = t.modify_damage_taken(self, attacker, defender, dmg)

    # Apply damage
    defender.hp = max(0.0, defender.hp - dmg)

    # Attacker on-hit tricks
    if self._guard_attack_proc(attacker):
      for t in attacker.combat_tricks():
        t.on_hit_landed(self, attacker, defender, dmg)

    # Defender on-damage tricks
    if self._guard_damage_proc(defender):
      for t in defender.combat_tricks():
        t.on_damage_taken(self, attacker, defender, dmg)

    # Lethal / Revive / Death procs
    if defender.hp <= 0:
      for t in defender.combat_tricks():
        if t.on_lethal_damage(self, attacker, defender):
          break


# -------------------------
# Export / analysis helpers
# -------------------------

def preview_ability_effect(caster: Fighter, target: Fighter, ability: Ability) -> dict:
  """Return a deterministic, JSON-serializable preview of what this ability would do *if it hits*.

  This does NOT simulate dodge, spam penalties, or per-match state (like limitbreak gating).
  It is intended for exports and postmortem analysis so you can see what a mage is casting.
  """
  # Scaling (mirrors Match._cast)
  std_cost = standard_cost_for(ability.stat, ability.mode)
  mult_cost = cost_multiplier(ability.cost, std_cost)
  mult_cd = cooldown_multiplier(ability.cd_turns)
  mult_lvl = level_multiplier(ability.level)
  mult_gene = ability_gene_multiplier(caster.genes.ability_slots)

  mult_mod = 1.0
  if ability.modifier == "sacrifice":
    mult_mod *= 1.20
  if ability.modifier == "limitbreak":
    mult_mod *= (1.25 if ability.mode == "both" else 1.50)

  overtime_total_boost = 1.20 if ability.modifier == "overtime" else 1.0

  # 2-point budget
  pts_self = 0
  pts_enemy = 0
  if ability.mode == "self":
    pts_self = 2
  elif ability.mode == "enemy":
    pts_enemy = -2
  else:
    pts_self = 1
    pts_enemy = -1

  unit = STAT_POINT_UNIT[ability.stat]

  def _turn_interval(f: Fighter) -> float:
    # Match._fighter_interval uses effective_stat("spd")
    spd = f.effective_stat("spd")
    return 0.9 / max(0.01, spd)

  def _effect_shape(recipient: Fighter, amount: float) -> dict:
    if ability.modifier in ("overtime", "sacrifice", "limitbreak"):
      turns = int(getattr(ability, "duration_turns", 0) or 0) or 3
      turns = int(clamp(turns, 2, 4))
      per_tick = amount / max(1, turns)
      return {
        "kind": "tick",
        "stat": ability.stat,
        "turns": turns,
        "per_tick": per_tick,
        "tick_interval_s": _turn_interval(recipient),
      }
    # Non-overtime
    if ability.stat == "hp":
      return {"kind": "hp_delta", "amount": amount}
    base_dur_s = _turn_interval(recipient) * Match.BASE_EFFECT_TURNS
    extra_turns = int(getattr(ability, "duration_turns", 0) or 0)
    if extra_turns > 0:
      base_dur_s += _turn_interval(recipient) * extra_turns
    return {"kind": "stat_add", "stat": ability.stat, "amount": amount, "duration_s": base_dur_s}

  out = {
    "ability": {
      "name": ability.name,
      "stat": ability.stat,
      "mode": ability.mode,
      "rps": ability.rps,
      "cost": float(ability.cost),
      "cd_turns": float(ability.cd_turns),
      "modifier": ability.modifier,
      "duration_turns": int(getattr(ability, "duration_turns", 0) or 0),
      "level": int(getattr(ability, "level", 1)),
    },
    "self_component": None,
    "enemy_component": None,
    "sacrifice_penalty": None,
  }

  # Self component
  if pts_self != 0:
    m_nat = rps_mod(_norm_rps_label(ability.rps), _norm_rps_label(caster.stat_rps[ability.stat]))
    amount = pts_self * unit * mult_cost * mult_cd * mult_lvl * mult_gene * mult_mod * overtime_total_boost * m_nat
    out["self_component"] = _effect_shape(caster, amount)

  # Enemy component
  if pts_enemy != 0:
    m_nat = rps_mod(_norm_rps_label(ability.rps), _norm_rps_label(caster.stat_rps[ability.stat]))
    mind_delta = caster.genes.mind_slots - target.genes.mind_slots
    m_nat = mind_shift_single(m_nat, mind_delta)
    amount = pts_enemy * unit * mult_cost * mult_cd * mult_lvl * mult_gene * mult_mod * overtime_total_boost * m_nat
    out["enemy_component"] = _effect_shape(target, amount)

  if ability.modifier == "sacrifice":
    pen = -1.0 * unit
    if ability.stat == "hp":
      out["sacrifice_penalty"] = {"kind": "hp_delta", "amount": pen}
    else:
      out["sacrifice_penalty"] = {
        "kind": "stat_add",
        "stat": ability.stat,
        "amount": pen,
        "duration_s": _turn_interval(caster) * Match.BASE_EFFECT_TURNS,
      }

  return out


# =========================
# TOURNAMENT
# =========================
def run_tournament(fighters: List[Fighter]) -> Tuple[List[Fighter], List[Tuple[str, str]]]:
  """
  Returns placement list (winner first) and bracket results (pairs of names winner->loser per match in order).
  """
  # single-elim bracket
  pool = fighters[:]
  random.shuffle(pool)

  bracket_log = []
  round_pool = pool
  eliminated = []

  while len(round_pool) > 1:
    next_round = []
    for i in range(0, len(round_pool), 2):
      a, b = round_pool[i], round_pool[i + 1]
      m = Match(a, b)
      # simulate quickly (no rendering here)
      t = 0.0
      while m.winner is None and t < MATCH_TIME_LIMIT_SECONDS + 2:
        m.tick(1 / 30)
        t += 1 / 30
      w, l = m.winner, m.loser
      bracket_log.append((w.name, l.name))
      next_round.append(w)
      eliminated.append(l)
    round_pool = next_round

  winner = round_pool[0]
  # Determine placements:
  # Winner, Runner-up = last eliminated (in final), then rest roughly by elimination order (later is better)
  # We'll reconstruct runner-up as last loser in bracket_log
  runner_up_name = bracket_log[-1][1]
  runner_up = next(f for f in fighters if f.name == runner_up_name)

  # Semi-final losers: those eliminated in the round before final are the last two in eliminated excluding runner-up
  # This is approximate but works for our needs.
  # We'll compute placements by "furthest progress": count wins in this tournament via temp mapping from bracket.
  wins_map = {f.name: 0 for f in fighters}
  for w, l in bracket_log:
    wins_map[w] += 1

  sorted_f = sorted(fighters, key=lambda x: (wins_map[x.name], x.hp / x.max_hp()), reverse=True)

  # ensure winner and runner-up are correct in top two
  sorted_f = [f for f in sorted_f if f.name not in (winner.name, runner_up.name)]
  placements = [winner, runner_up] + sorted_f
  return placements, bracket_log