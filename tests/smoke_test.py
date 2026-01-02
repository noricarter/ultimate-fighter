import sys
import os

# Add the project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from ultimate_fighter.sim.factory import make_random_fighter, reconstruct_fighter
from ultimate_fighter.combat.match import Match
from ultimate_fighter.sim.tournament import run_tournament
from ultimate_fighter.settings import TOURNAMENT_SIZE

def test_match_headless():
    print("Testing headless Match...")
    a = make_random_fighter(1)
    b = make_random_fighter(1)
    m = Match(a, b)
    
    # Run for 10 seconds of sim time
    dt = 1/30
    for _ in range(300):
        m.tick(dt)
        if m.winner:
            break
    print(f"Match result: {m.winner.name if m.winner else 'Still fighting'}")

def test_tournament_headless():
    print("\nTesting headless Tournament...")
    fighters = [make_random_fighter(1) for _ in range(TOURNAMENT_SIZE)]
    placements, bracket = run_tournament(fighters)
    print(f"Tournament winner: {placements[0].name}")
    print(f"Bracket log size: {len(bracket)}")

def test_reconstruction():
    print("\nTesting fighter reconstruction...")
    f1 = make_random_fighter(1)
    # Simulate some stats/abilities
    f1.expr_points = 100
    
    # Simple manual serialization (mirroring game.py logic partially)
    data = {
        "name": f1.name,
        "generation": f1.generation,
        "expr_points": f1.expr_points,
        "genes": {
            "stat": f1.genes.stat_slots,
            "ability": f1.genes.ability_slots,
            "mind": f1.genes.mind_slots
        },
        "stat_points": f1.stat_points,
        "stat_rps": f1.stat_rps,
        "abilities": [
            {
                "name": a.name, "stat": a.stat, "mode": a.mode, "rps": a.rps,
                "cost": a.cost, "cd_turns": a.cd_turns, "modifier": a.modifier,
                "level": a.level, "xp": a.xp
            } for a in f1.abilities
        ],
        "triggers": [
            {"kind": t.kind, "threshold": t.threshold, "ability_index": t.ability_index}
            for t in f1.triggers
        ]
    }
    
    f2 = reconstruct_fighter(data)
    assert f2.name == f1.name
    assert f2.expr_points == f1.expr_points
    assert len(f2.abilities) == len(f1.abilities)
    assert len(f2.combat_tricks()) == len(f1.combat_tricks())
    print("Reconstruction SUCCESS!")

if __name__ == "__main__":
    try:
        test_match_headless()
        test_tournament_headless()
        test_reconstruction()
        print("\nSmoke test PASSED!")
    except Exception as e:
        print(f"\nSmoke test FAILED: {e}")
        sys.exit(1)
