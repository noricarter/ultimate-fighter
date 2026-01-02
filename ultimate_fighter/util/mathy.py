from __future__ import annotations

def clamp(x, a, b):
    return max(a, min(b, x))

def weighted_choice(items: List[Tuple[object, float]]):
    total = sum(w for _, w in items)
    r = random.random() * total
    upto = 0.0
    for item, w in items:
        upto += w
        if upto >= r:
            return item
    return items[-1][0]

