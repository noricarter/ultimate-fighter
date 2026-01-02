import random
from typing import List, Tuple

from ultimate_fighter.model.fighter import Fighter
from ultimate_fighter.combat.match import Match
from ultimate_fighter.settings import MATCH_TIME_LIMIT_SECONDS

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
                m.tick(1/30)
                t += 1/30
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

