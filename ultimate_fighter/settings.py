# CONFIG
# =========================
WIDTH, HEIGHT = 1400, 920
FPS = 60

# Layout
MARGIN = 20
LEFT_W = 740          # width of left area (fighter cards + match feed)
BRACKET_W = 520       # width of bracket panel
GAP = 20

TOP_H = 44            # header area height (title)
CARD_H = 220
CARD_GAP = 20

MATCH_TIME_LIMIT_SECONDS = 60  # if stalemate, decide by HP%
TOURNAMENT_SIZE = 16

BASE_SEED_MUTATION_CHANCE = 0.10

# =========================

STAT_KEYS = ["hp", "atk", "def", "spd", "energy", "acc"]

# --- SCORE DIALS ---
# --- Ability ↔ Energy synergy tuning ---
ENERGY_PER_ABILITY_SLOT = 20      # +max energy per ability slot
REGEN_PER_ABILITY_SLOT = 1.1    # +energy regen per second (or per turn) per slot
BASE_ENERGY_REGEN = 0.5
DEFAULT_ABILITY_DURATION_TURNS = 2

# --- Ability economy tuning ---
ABILITY_COST_MULT = 1.50   # +10% cost across the board

# --- Ability gene scaling ---
ABILITY_GENE_REF = 2          # baseline slots where mult = 1.0
ABILITY_GENE_EXP_RATE = 0.12  # 12% per slot above baseline
ABILITY_GENE_MAX_MULT = 4.50  # raise if you want crazier mage dominance.

# --- Healing tuning ---
HEALING_MULT = 0.32   # 1.0 = current behavior; lower = weaker heals

# --- Anti-spam (repeat casting fatigue) ---
SPAM_WINDOW_SECONDS = 8.0       # how far back we count repeats
SPAM_COST_GROWTH = 0.75         # +75% cost per (effective) stack
SPAM_MAX_STACKS = 4             # cap stacks counted

# --- Mage resistance to fatigue ---
SPAM_RESIST_PER_ABILITY_SLOT = 0.5   # each ability slot reduces stacks by 20%

# Spell scaling vs high-STAT-gene targets (tweakable)
# Multiplier applies ONLY to enemy-targeted ability component amounts.
SPELL_VS_TARGET_STAT_GENE_PER_SLOT = 0.5   # +5% per target stat gene slot
SPELL_VS_TARGET_STAT_GENE_MAX_MULT = 1.50   # cap (e.g. 1.40 = +40%)

# Spell hit model: spells are resisted by Mind Gene (instead of dodged by SPD)
SPELL_MIND_EVAS_PER_SLOT = 1.0      # each Mind gene slot counts as this much 'evasion' vs spells
SPELL_SPD_EVAS_WEIGHT = 0.0         # optionally include some SPD in spell evasion (0.0 = ignore SPD)
SPELL_HIT_MIN = 0.05                # absolute floor hit chance for spells
SPELL_HIT_MAX = 0.98                # absolute ceiling hit chance for spells


# =========================
# COMBAT TRICKS (STAT fighters)
# =========================
# Proc chance: 10% + (1 + tier_mult*(expr_level-1))%
COMBAT_TRICK_BASE_PROC = 0.10
COMBAT_TRICK_PROC_PER_LEVEL_BASE = 0.01
COMBAT_TRICK_TIER_MULT = {"primary": 3, "secondary": 2, "tertiary": 1}

# Unlock schedule (expression levels)
COMBAT_TRICK_UNLOCK_LEVELS = [1, 3, 5, 7, 9, 10]
COMBAT_TRICK_UNLOCK_SOURCES = ["primary", "secondary", "tertiary", "primary", "secondary", "primary"]

# Pools by stat focus (at least 3 each)
COMBAT_TRICK_POOLS = {
    "atk": ["critical_strike", "executioner", "power_to_patient", "sure_strike", "follow_through"],
    "def": ["skilled_blocking", "stalwart_defense", "durability", "expose_weakness"],
    "spd": ["double_strike", "press_the_advantage", "disrupting_tempo"],
    "hp":  ["last_defiance", "pain_conversion", "refuse_collapse"],
}

# One proc per attack/damage instance guards (prevents proc storms)
COMBAT_TRICK_ONE_PROC_PER_ATTACK = True
COMBAT_TRICK_ONE_PROC_PER_DAMAGE_INSTANCE = True

# --- Attack tricks ---
CRITICAL_STRIKE_BASE_BONUS = 0.10   # +10% base damage bonus (then scaled by proc formula bonus term)
EXECUTIONER_BUCKET_STEP = {"primary": 5, "secondary": 10, "tertiary": 20}  # missing HP% per bucket
EXECUTIONER_BUCKET_BONUS = 0.05     # +5% dmg per bucket
POWER_TO_PATIENT_ATK_ADD = 2.0
POWER_TO_PATIENT_DURATION_TURNS = 3

SURE_STRIKE_FLAT_ADD = 1.0
SURE_STRIKE_MAX_STACKS = 8

FOLLOW_THROUGH_FLAT_ADD = 4.0
FOLLOW_THROUGH_EXPIRY_TURNS = 2  # expires after N turns if not consumed

# --- Defense tricks ---
SKILLED_BLOCKING_DAMAGE_MULT = 0.70   # reduces incoming damage when it procs
STALWART_DEFENSE_PER_BUCKET_ADD = 1.0 # +DEF per bucket of missing HP
STALWART_DEFENSE_DURATION_TURNS = 3
DURABILITY_DEF_ADD = 2.0
DURABILITY_DURATION_TURNS = 3
EXPOSE_WEAKNESS_DEF_MULT = 0.85       # defender DEF multiplier (disadvantage feel)
EXPOSE_WEAKNESS_DURATION_TURNS = 3

# --- Speed tricks ---
DOUBLE_STRIKE_DAMAGE_MULT = 0.55
PRESS_THE_ADVANTAGE_TIMER_REDUCTION_FRAC = 0.35
DISRUPTING_TEMPO_TIMER_INCREASE_FRAC = 0.35

# --- HP tricks ---
LAST_DEFIANCE_REVIVE_HP_FRAC = 0.40
REFUSE_COLLAPSE_THRESHOLD_FRAC = 0.30
REFUSE_COLLAPSE_INCOMING_MULT = 0.75
REFUSE_COLLAPSE_DURATION_TURNS = 3
PAIN_CONVERSION_AMOUNT = {"atk": 1.0, "def": 1.0, "spd": 0.10}
PAIN_CONVERSION_DURATION_TURNS = 3