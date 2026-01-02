from __future__ import annotations

import pygame
import random
import os
import json
import time
from enum import Enum, auto
from typing import List, Tuple, Optional

from ultimate_fighter.settings import WIDTH, HEIGHT, FPS, TOURNAMENT_SIZE
from ultimate_fighter.sim.factory import make_random_fighter
from ultimate_fighter.sim.tournament import run_tournament
from ultimate_fighter.sim.breeding import make_next_generation
from ultimate_fighter.combat.match import Match
from ultimate_fighter.model.genes import gene_rgb
from ultimate_fighter.util.mathy import clamp
from ultimate_fighter.settings import MATCH_TIME_LIMIT_SECONDS
from ultimate_fighter.ui.renderer import Renderer
class GameState(Enum):
    MENU = auto()
    SETUP_SINGLE = auto()
    SETUP_TOURNAMENT = auto()
    TOURNAMENT = auto()
    MATCH = auto()
    MATCH_FINISHED = auto()
    TOURNAMENT_FINISHED = auto()


class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Ultimate Fighter Autobattler Tournament")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        
        # Initialize Renderer
        self.renderer = Renderer(self.screen)

        self.generation = 1
        self.fighters = []

        self.state = GameState.MENU
        
        # Menu state
        self.menu_options = ["Evolution Tournament", "Single Match (Custom)", "New 16 Bracket (Custom)", "Quit"]
        self.menu_idx = 0
        
        # Setup state
        self.setup_files = []
        self.setup_idx = 0
        self.setup_picked = []
        self.is_custom_mode = False
        
        self.tournament_placements: List[Fighter] = []
        self.bracket_log: List[Tuple[str, str]] = []
        self.match_queue: List[Tuple[Fighter, Fighter]] = []
        self.current_match: Optional[Match] = None
        self.round_fighters: List[Fighter] = []
        self.next_round_fighters: List[Fighter] = []

        self.semifinal_losers: List[Fighter] = []
        self.final_loser: Optional[Fighter] = None

        self.sim_speed = 1.0
        self.paused = False

        # Leaderboard view: 0 = current tournament EP, 1 = all-time EP (Top 16)
        self.leaderboard_view = 0
        self.leaderboard_views = ["Expr Leaderboard", "All-Time EP (Top 16)"]

        # All-time EP tracking
        self._all_time_best: dict[tuple, dict] = {}
        self._all_time_top16: list[dict] = []
        self._update_all_time_ep()

        self._ui_toast: str = ""
        self._ui_toast_until: float = 0.0

        self._ui_toast: str = ""
        self._ui_toast_until: float = 0.0

    def _start_new_tournament(self):
        pool = self.fighters[:]
        random.shuffle(pool)
        self.match_queue = []
        self.round_fighters = pool
        self.next_round_fighters = []
        self.round_size = len(self.round_fighters)
        self.round_index = 0
        self.bracket_log = []
        self.tournament_placements = []
        self._queue_round()
        self.semifinal_losers = []
        self.final_loser = None

    def _queue_round(self):
        self.match_queue = []
        for i in range(0, len(self.round_fighters), 2):
            self.match_queue.append((self.round_fighters[i], self.round_fighters[i+1]))
        self.next_round_fighters = []

    def _begin_next_match(self):
        if not self.match_queue:
            if len(self.round_fighters) == 2:
                winner = self.next_round_fighters[0]
                runner = self.final_loser
                if len(self.semifinal_losers) >= 2:
                    third, fourth = self.semifinal_losers[0], self.semifinal_losers[1]
                else:
                    third, fourth = random.sample([f for f in self.fighters if f not in (winner, runner)], 2)

                winner.expr_points += 4
                if runner: runner.expr_points += 3
                third.expr_points += 1
                fourth.expr_points += 1

                self.tournament_placements = [winner, runner, third, fourth] + [
                    f for f in self.fighters if f not in (winner, runner, third, fourth)
                ]

                if self.is_custom_mode:
                    self.state = GameState.TOURNAMENT_FINISHED
                    return

                self.generation += 1
                self.fighters = make_next_generation(self.tournament_placements, self.generation)
                self._update_all_time_ep()
                self._start_new_tournament()
                return

            self.round_fighters = self.next_round_fighters
            self._queue_round()

        a, b = self.match_queue.pop(0)
        self.current_match = Match(a, b)
        self.state = GameState.MATCH

    def _scan_exports(self):
        export_dir = os.path.join(os.getcwd(), "exports")
        if not os.path.exists(export_dir):
            self.setup_files = []
            return
        files = [os.path.join(export_dir, f) for f in os.listdir(export_dir) if f.endswith(".json")]
        files.sort(key=os.path.getmtime, reverse=True)
        self.setup_files = files

    def _load_fighter_from_json(self, path: str) -> Optional[Fighter]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            # handle both raw fighter objects and the "Hall of Fame" wrapper
            f_data = data.get("fighter") or data
            from ultimate_fighter.sim.factory import reconstruct_fighter
            return reconstruct_fighter(f_data)
        except Exception:
            return None

    def handle_input(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            
            if self.state == GameState.MENU:
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_UP:
                        self.menu_idx = (self.menu_idx - 1) % len(self.menu_options)
                    elif event.key == pygame.K_DOWN:
                        self.menu_idx = (self.menu_idx + 1) % len(self.menu_options)
                    elif event.key == pygame.K_RETURN:
                        opt = self.menu_options[self.menu_idx]
                        if opt == "Evolution Tournament":
                            self.is_custom_mode = False
                            self.fighters = [make_random_fighter(1) for _ in range(TOURNAMENT_SIZE)]
                            self.generation = 1
                            self._start_new_tournament()
                            self.state = GameState.TOURNAMENT
                        elif opt == "Single Match (Custom)":
                            self.is_custom_mode = True
                            self._scan_exports()
                            self.setup_idx = 0
                            self.setup_picked = []
                            self.state = GameState.SETUP_SINGLE
                        elif opt == "New 16 Bracket (Custom)":
                            self.is_custom_mode = True
                            self._scan_exports()
                            self.setup_idx = 0
                            self.setup_picked = []
                            self.state = GameState.SETUP_TOURNAMENT
                        elif opt == "Quit":
                            return False
                continue

            if self.state in (GameState.SETUP_SINGLE, GameState.SETUP_TOURNAMENT):
                max_req = 2 if self.state == GameState.SETUP_SINGLE else TOURNAMENT_SIZE
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_UP:
                        self.setup_idx = (self.setup_idx - 1) % len(self.setup_files) if self.setup_files else 0
                    elif event.key == pygame.K_DOWN:
                        self.setup_idx = (self.setup_idx + 1) % len(self.setup_files) if self.setup_files else 0
                    elif event.key == pygame.K_SPACE:
                        if self.setup_idx in self.setup_picked:
                            self.setup_picked.remove(self.setup_idx)
                        elif len(self.setup_picked) < max_req:
                            self.setup_picked.append(self.setup_idx)
                    elif event.key == pygame.K_RETURN:
                        if len(self.setup_picked) == max_req:
                            chosen_fighters = []
                            for idx in self.setup_picked:
                                f = self._load_fighter_from_json(self.setup_files[idx])
                                if f: chosen_fighters.append(f)
                            
                            if len(chosen_fighters) == max_req:
                                self.fighters = chosen_fighters
                                if self.state == GameState.SETUP_SINGLE:
                                    self._start_new_tournament() # Initialize lists
                                    self.match_queue = [(self.fighters[0], self.fighters[1])]
                                    self.round_fighters = self.fighters
                                    self._begin_next_match()
                                else:
                                    self.generation = 1
                                    self._start_new_tournament()
                                    self.state = GameState.TOURNAMENT
                    elif event.key == pygame.K_ESCAPE:
                        self.state = GameState.MENU
                continue

            # Removed PIT_BETTING and PIT_MARKET handling

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mx, my = event.pos
                for rect, record in list(self._hof_export_buttons):
                    if rect.collidepoint(mx, my):
                        try:
                            path = self._export_hof_record(record)
                            self._toast(f"Exported: {os.path.basename(path)}")
                        except Exception as e:
                            self._toast(f"Export failed: {e}")
                        break
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.state = GameState.MENU
                    return True # Don't quit, just return to menu
                if event.key == pygame.K_SPACE:
                    self.paused = not self.paused
                if event.key == pygame.K_RIGHT:
                    self.sim_speed = clamp(self.sim_speed * 1.25, 0.25, 100.0)
                if event.key == pygame.K_LEFT:
                    self.sim_speed = clamp(self.sim_speed / 1.25, 0.25, 100.0)
                if event.key == pygame.K_q:
                    self.leaderboard_view = (self.leaderboard_view - 1) % len(self.leaderboard_views)
                if event.key == pygame.K_e:
                    self.leaderboard_view = (self.leaderboard_view + 1) % len(self.leaderboard_views)
                if event.key == pygame.K_m:
                    self.state = GameState.MENU
                if event.key == pygame.K_RETURN:
                    placements, bracket = run_tournament(self.fighters)
                    self.tournament_placements = placements
                    if placements and len(placements) >= 4:
                        placements[0].expr_points += 4
                        placements[1].expr_points += 3
                        placements[2].expr_points += 1
                        placements[3].expr_points += 1
                    self.generation += 1
                    self.fighters = make_next_generation(self.tournament_placements, self.generation)
                    self._update_all_time_ep()
                    self._start_new_tournament()
        return True

    def _toast(self, msg: str, seconds: float = 1.8):
        self._ui_toast = msg
        self._ui_toast_until = time.time() + seconds

    def _serialize_fighter_for_export(self, f) -> dict:
        genes = getattr(f, "genes", None)
        out = {
            "name": getattr(f, "name", None),
            "generation": int(getattr(f, "generation", 0)),
            "expr_points": int(getattr(f, "expr_points", 0)),
            "class": (f.class_label() if hasattr(f, "class_label") else None),
            "genes": {
                "stat": int(getattr(genes, "stat_slots", 0)) if genes is not None else 0,
                "ability": int(getattr(genes, "ability_slots", 0)) if genes is not None else 0,
                "mind": int(getattr(genes, "mind_slots", 0)) if genes is not None else 0,
            },
            "stat_points": dict(getattr(f, "stat_points", {}) or {}),
            "stat_rps": dict(getattr(f, "stat_rps", {}) or {}),
            "abilities": [],
            "triggers": [],
            "combat_tricks": [],
        }

        for a in (getattr(f, "abilities", None) or []):
            out["abilities"].append({
                "name": getattr(a, "name", None),
                "stat": getattr(a, "stat", None),
                "mode": getattr(a, "mode", None),
                "rps": getattr(a, "rps", None),
                "cost": float(getattr(a, "cost", 0.0)),
                "cd_turns": float(getattr(a, "cd_turns", 0.0)),
                "modifier": getattr(a, "modifier", None),
                "duration_turns": int(getattr(a, "duration_turns", 0)),
                "level": int(getattr(a, "level", 1)),
                "xp": int(getattr(a, "xp", 0)),
            })

        for t in (getattr(f, "triggers", None) or []):
            out["triggers"].append({
                "kind": getattr(t, "kind", None),
                "threshold": float(getattr(t, "threshold", 0.0)),
                "ability_index": int(getattr(t, "ability_index", -1)),
            })

        if hasattr(f, "combat_tricks"):
            try:
                for t in f.combat_tricks():
                    out["combat_tricks"].append({"id": t.trick_id, "tier": t.tier})
            except Exception:
                pass
        return out

    def _export_hof_record(self, record: dict) -> str:
        snap = record.get("fighter")
        if snap is None:
            raise ValueError("Missing fighter snapshot")
        payload = {
            "ep": int(record.get("ep", 0)),
            "gen": int(record.get("gen", getattr(snap, "generation", 0))),
            "class": record.get("class") or (snap.class_label() if hasattr(snap, "class_label") else "Unknown"),
            "fighter": self._serialize_fighter_for_export(snap),
        }
        export_dir = os.path.join(os.getcwd(), "exports")
        os.makedirs(export_dir, exist_ok=True)
        def _safe(s: str) -> str:
            return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (s or ""))
        ts = time.strftime("%Y%m%d_%H%M%S")
        fname = f"{_safe(payload['fighter'].get('name'))}_{_safe(payload.get('class'))}_EP{payload['ep']}_G{payload['gen']}_{ts}.json"
        path = os.path.join(export_dir, fname)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        try:
            pygame.scrap.init()
            pygame.scrap.put(pygame.SCRAP_TEXT, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        except Exception:
            pass
        return path

    def update(self, dt: float):
        if self.paused:
            return

        if self.state == GameState.MENU:
            pass # No logic needed for static menu
        elif self.state == GameState.TOURNAMENT:
            self._update_tournament(dt)
        elif self.state == GameState.MATCH:
            self._update_match(dt)

        if self.state in (GameState.TOURNAMENT, GameState.MATCH):
            self._update_all_time_ep()

    def _update_tournament(self, dt: float):
        # In tournament state, we just look for the next match to start
        if self.current_match is None:
            self._begin_next_match()

    def _update_match(self, dt: float):
        if self.current_match:
            self.current_match.tick(dt * self.sim_speed)
            if self.current_match.winner:
                w = self.current_match.winner
                l = self.current_match.loser
                self.bracket_log.append((w.name, l.name))
                self.next_round_fighters.append(w)
                if len(self.round_fighters) == 4:
                    self.semifinal_losers.append(l)
                if len(self.round_fighters) == 2:
                    self.final_loser = l
                self.current_match = None
                
                # Resolve match normally
                
                # Determine state transition after match completion
                if self.is_custom_mode:
                    if len(self.fighters) == 2:
                        # This was a single match
                        self.state = GameState.MATCH_FINISHED
                    elif len(self.next_round_fighters) == 1 and len(self.round_fighters) == 2:
                        # This was the final of a custom tournament
                        self.state = GameState.TOURNAMENT_FINISHED
                    else:
                        self.state = GameState.TOURNAMENT
                else:
                    # Evolution mode continues automatically
                    self.state = GameState.TOURNAMENT

    def _name_color_map(self) -> dict[str, tuple[int, int, int]]:
        return {f.name: gene_rgb(f.genes) for f in (self.fighters or [])}

    def _update_all_time_ep(self):
        for f in self.fighters:
            ep = int(getattr(f, "expr_points", 0))
            snap = f.copy_base()
            class_label = snap.class_label()
            if str(class_label).lower() == "unknown":
                continue
            gen = int(snap.generation)
            prev = self._all_time_best.get(class_label)
            if (prev is None or ep > prev["ep"] or (ep == prev["ep"] and gen > prev["gen"])):
                self._all_time_best[class_label] = {
                    "ep": ep,
                    "fighter": snap,
                    "name": snap.name,
                    "gen": gen,
                    "class": class_label,
                    "color": gene_rgb(snap.genes),
                }
        records = sorted(
            self._all_time_best.values(),
            key=lambda r: (r["ep"], r["gen"]),
            reverse=True,
        )
        self._all_time_top16 = records[:16]

    def render(self):
        if self.state == GameState.MENU:
            self.renderer.draw_main_menu(self.menu_options, self.menu_idx)
            pygame.display.flip()
            return
        
        # States handled by renderer
        
        if self.state in (GameState.SETUP_SINGLE, GameState.SETUP_TOURNAMENT):
            max_req = 2 if self.state == GameState.SETUP_SINGLE else TOURNAMENT_SIZE
            title = "Setup: Choose Fighters" if self.state == GameState.SETUP_SINGLE else "Setup: Choose 16 Bracket"
            self.renderer.draw_setup_screen(title, self.setup_files, self.setup_idx, self.setup_picked, max_req)
            pygame.display.flip()
            return

        self.screen.fill((12, 12, 14))
        name_colors = self._name_color_map()

        # header
        gen_str = f"Generation {self.generation}" if self.state == GameState.TOURNAMENT else "Custom Match"
        header = self.renderer.font_big.render(f"Ultimate Fighter Autobattler — {gen_str}", True, (240, 240, 240))
        self.screen.blit(header, (20, 14))
        
        W, H = self.screen.get_size()
        PAD = 20
        LEFT_W = int(W * 0.62)
        RIGHT_X = LEFT_W + PAD
        RIGHT_W = W - RIGHT_X - PAD
        HEADER_H = 80
        HEADER_EXTRA = 30
        CARD_H = 240 + HEADER_EXTRA
        CARD_W = 520
        A_X, A_Y = PAD, HEADER_H
        B_X, B_Y = PAD, A_Y + CARD_H + PAD
        FEED_X, FEED_Y = PAD, B_Y + CARD_H + PAD
        FEED_W, FEED_H = LEFT_W - PAD * 2, H - FEED_Y - PAD
        BRACKET_X, BRACKET_Y = RIGHT_X, HEADER_H
        BRACKET_W, BRACKET_H = RIGHT_W, H - BRACKET_Y - PAD

        m = self.current_match
        self.renderer.draw_log(FEED_X, FEED_Y, FEED_W, FEED_H, m.log if m else [], name_colors)
        
        # Draw bracket and capture export buttons
        self._hof_export_buttons = self.renderer.draw_bracket(
            BRACKET_X, BRACKET_Y, BRACKET_W, BRACKET_H,
            self.bracket_log,
            name_colors,
            self.fighters,
            self._all_time_top16,
            self.leaderboard_view,
            self.leaderboard_views,
            self.sim_speed,
            self.paused,
            self._ui_toast,
            self._ui_toast_until
        )

        # State-specific drawing
        if self.state == GameState.MATCH and m:
            self.renderer.draw_fighter_panel(m.a, "Fighter A", A_X, A_Y, CARD_W, CARD_H)
            self.renderer.draw_fighter_panel(m.b, "Fighter B", B_X, B_Y, CARD_W, CARD_H)
            
            # Loadouts
            mid_x = A_X + 520 + PAD
            mid_w = max(220, RIGHT_X - mid_x - PAD)
            self.renderer.draw_loadout_panel(m.a, "Loadout A", mid_x, A_Y, mid_w, CARD_H)
            self.renderer.draw_loadout_panel(m.b, "Loadout B", mid_x, B_Y, mid_w, CARD_H)
            
            t_str = f"Time: {m.time:.1f}s / {MATCH_TIME_LIMIT_SECONDS}s"
            t_surf = self.renderer.font.render(t_str, True, (210, 210, 210))
            self.screen.blit(t_surf, (W - PAD - t_surf.get_width(), 18))
        elif self.state == GameState.TOURNAMENT:
            t_msg = self.renderer.font_big.render("Tournament in Progress...", True, (150, 150, 150))
            self.screen.blit(t_msg, (A_X + 50, A_Y + 100))
        elif self.state == GameState.MATCH_FINISHED:
            t_msg = self.renderer.font_big.render("MATCH FINISHED", True, (100, 255, 100))
            self.screen.blit(t_msg, (A_X + 50, A_Y + 80))
            hints = self.renderer.font.render("R: replay | M: menu", True, (200, 200, 200))
            self.screen.blit(hints, (A_X + 50, A_Y + 120))
        elif self.state == GameState.TOURNAMENT_FINISHED:
            t_msg = self.renderer.font_big.render("TOURNAMENT FINISHED", True, (255, 215, 100))
            self.screen.blit(t_msg, (A_X + 50, A_Y + 80))
            hints = self.renderer.font.render("B: breed winners | M: menu", True, (200, 200, 200))
            self.screen.blit(hints, (A_X + 50, A_Y + 120))

        pygame.display.flip()

    def run(self):
        running = True
        while running:
            dt = self.clock.tick(FPS) / 1000.0
            running = self.handle_input()
            self.update(dt)
            self.render()
        pygame.quit()


if __name__ == "__main__":
    Game().run()