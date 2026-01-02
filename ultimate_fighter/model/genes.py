from __future__ import annotations

from dataclasses import dataclass

from ultimate_fighter.util.mathy import clamp

def gene_rgb(genes) -> tuple[int, int, int]:
    r = int(clamp(genes.stat_slots * 25, 0, 255))
    g = int(clamp(genes.ability_slots * 25, 0, 255))
    b = int(clamp(genes.mind_slots * 25, 0, 255))

    # ensure it's not too dark
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if lum < 90:
        r = min(255, r + 60)
        g = min(255, g + 60)
        b = min(255, b + 60)
    return (r, g, b)

# =========================


@dataclass
class Genes:
    stat_slots: int
    ability_slots: int
    mind_slots: int

    def as_tuple(self):
        return (self.stat_slots, self.ability_slots, self.mind_slots)


