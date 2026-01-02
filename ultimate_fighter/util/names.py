from __future__ import annotations

import random

NAME_SYLLABLES = ["Ka", "Zu", "Mi", "Ra", "Lo", "Ve", "Sha", "Tor", "Zen", "Py", "Rin", "Val", "Kro", "Ari", "No", "Cai"]

def pick_name():
    return "".join(random.choice(NAME_SYLLABLES) for _ in range(random.randint(2, 3)))

