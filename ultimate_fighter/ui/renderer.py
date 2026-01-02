from __future__ import annotations

import pygame
import os
import time
from typing import List, Tuple, Optional, Dict

from ultimate_fighter.settings import (
    MATCH_TIME_LIMIT_SECONDS,
)
from ultimate_fighter.model.genes import gene_rgb
from ultimate_fighter.util.mathy import clamp


class Renderer:
    def __init__(self, screen: pygame.Surface):
        self.screen = screen
        self.font = pygame.font.SysFont("consolas", 18)
        self.font_big = pygame.font.SysFont("consolas", 28, bold=True)
        self._text_cache: Dict[str, List[Tuple[str, Tuple[int, int, int]]]] = {}

    def draw_text_with_name_colors(
        self,
        text: str,
        x: int,
        y: int,
        name_colors: Dict[str, Tuple[int, int, int]],
        default_color: Tuple[int, int, int] = (200, 200, 200),
    ):
        if not text:
            return

        if text in self._text_cache:
            segments = self._text_cache[text]
        else:
            segments = self._compute_text_segments(text, name_colors, default_color)
            if len(self._text_cache) > 500:
                self._text_cache.clear()
            self._text_cache[text] = segments

        cx = x
        for chunk, color in segments:
            surf = self.font.render(chunk, True, color)
            self.screen.blit(surf, (cx, y))
            cx += surf.get_width()

    def _compute_text_segments(
        self, text: str, name_colors: Dict[str, Tuple[int, int, int]], default_color: Tuple[int, int, int]
    ) -> List[Tuple[str, Tuple[int, int, int]]]:
        if not name_colors:
            return [(text, default_color)]

        names = sorted(name_colors.keys(), key=len, reverse=True)
        segments = []
        i = 0
        n = len(text)

        while i < n:
            hit_name = None
            hit_pos = None

            for nm in names:
                pos = text.find(nm, i)
                if pos == -1:
                    continue
                if hit_pos is None or pos < hit_pos:
                    hit_pos = pos
                    hit_name = nm
                    if hit_pos == i:
                        break

            if hit_name is None:
                segments.append((text[i:], default_color))
                break

            if hit_pos > i:
                segments.append((text[i:hit_pos], default_color))

            segments.append((hit_name, name_colors.get(hit_name, default_color)))
            i = hit_pos + len(hit_name)
        
        return segments

    def draw_bar(self, x: int, y: int, w: int, h: int, frac: float):
        frac = clamp(frac, 0.0, 1.0)
        pygame.draw.rect(self.screen, (50, 50, 50), (x, y, w, h))
        pygame.draw.rect(self.screen, (200, 200, 200), (x, y, int(w * frac), h))

    def draw_fighter_panel(self, f, label, x, y, w, h):
        pygame.draw.rect(self.screen, (30, 30, 35), (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, (80, 80, 90), (x, y, w, h), width=2, border_radius=10)
        
        # Label
        self.screen.blit(self.font_big.render(label, True, (200, 200, 200)), (x + 12, y + 10))
        
        # Name
        name_surf = self.font_big.render(f.name, True, gene_rgb(f.genes))
        self.screen.blit(name_surf, (x + 12, y + 50))
        
        # Class
        class_surf = self.font.render(f"({f.class_label()})", True, (160, 160, 160))
        self.screen.blit(class_surf, (x + 12, y + 80))

        # EP
        ep_surf = self.font.render(f"EP: {f.expr_points}", True, (240, 210, 100))
        self.screen.blit(ep_surf, (x + w - ep_surf.get_width() - 12, y + 55))

        BAR_W = w - 24
        self._draw_bar(x + 12, y + 115, BAR_W, 20, f.hp / f.max_hp(), (180, 40, 40), f"HP: {int(f.hp)}/{int(f.max_hp())}")
        self._draw_bar(x + 12, y + 145, BAR_W, 20, f.energy / f.max_energy(), (40, 100, 180), f"Energy: {int(f.energy)}/{int(f.max_energy())}")

        # Stats
        sy = y + 180
        stats = [
            (f"ATK: {f.effective_stat('atk'):.1f}", (255, 100, 100)),
            (f"DEF: {f.effective_stat('def'):.1f}", (100, 150, 255)),
            (f"SPD: {f.effective_stat('spd'):.2f}", (100, 255, 150)),
            (f"ACC: {f.effective_stat('acc'):.2f}", (255, 200, 100)),
        ]
        for i, (txt, color) in enumerate(stats):
            col = i % 2
            row = i // 2
            self.screen.blit(self.font.render(txt, True, color), (x + 15 + col * 120, sy + row * 25))

    def _draw_bar(self, x, y, w, h, fill_perc, color, text):
        pygame.draw.rect(self.screen, (40, 40, 45), (x, y, w, h))
        if fill_perc > 0:
            pygame.draw.rect(self.screen, color, (x, y, int(w * clamp(fill_perc, 0, 1)), h))
        t_surf = self.font.render(text, True, (220, 220, 220))
        self.screen.blit(t_surf, (x + 5, y + (h - t_surf.get_height()) // 2))

    def draw_loadout_panel(self, f, label, x, y, w, h):
        pygame.draw.rect(self.screen, (30, 30, 35), (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, (80, 80, 90), (x, y, w, h), width=2, border_radius=10)
        self.screen.blit(self.font_big.render(label, True, (200, 200, 200)), (x + 12, y + 10))
        
        # Abilities
        yy = y + 50
        self.screen.blit(self.font.render("Abilities:", True, (180, 180, 180)), (x + 12, yy))
        yy += 25
        for a in f.abilities:
            self.screen.blit(self.font.render(f"- {a.name} L{a.level}", True, (220, 220, 220)), (x + 20, yy))
            yy += 22
        
        # Traits - Positioned dynamically
        yy = max(yy + 8, y + 145) # Ensure at least a decent gap if many abilities, or fixed start if few
        self.screen.blit(self.font.render("Combat Traits:", True, (180, 180, 180)), (x + 12, yy))
        yy += 25
        tricks = []
        if hasattr(f, "combat_tricks"):
            try:
                tricks = f.combat_tricks() if callable(f.combat_tricks) else f.combat_tricks
            except Exception:
                tricks = []
        for t in tricks:
            tid = t.trick_id.replace("_", " ")
            self.screen.blit(self.font.render(f"- {tid} ({t.tier[0].upper()})", True, (150, 150, 170)), (x + 20, yy))
            yy += 20
            # Safety break to prevent overflow
            if yy > y + h - 25:
                break

    def draw_bracket(
        self,
        x: int, y: int, w: int, h: int,
        bracket_log: List[Tuple[str, str]],
        name_colors: Dict[str, Tuple[int, int, int]],
        fighters: List,
        all_time_top16: List[Dict],
        leaderboard_view: int,
        leaderboard_views: List[str],
        sim_speed: float,
        paused: bool,
        toast: str,
        toast_until: float,
    ) -> List[Tuple[pygame.Rect, Dict]]:
        pygame.draw.rect(self.screen, (20, 20, 24), (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, (70, 70, 80), (x, y, w, h), width=2, border_radius=10)

        PAD_IN = 12
        CONTROLS_H = 170
        BRACKET_LOG_H = 190
        LEADER_H = h - CONTROLS_H - BRACKET_LOG_H

        bracket_rect = pygame.Rect(x, y, w, BRACKET_LOG_H)
        leader_rect = pygame.Rect(x, y + BRACKET_LOG_H, w, LEADER_H)
        controls_rect = pygame.Rect(x, y + BRACKET_LOG_H + LEADER_H, w, CONTROLS_H)

        # Dividers
        pygame.draw.line(self.screen, (70, 70, 80), (x + PAD_IN, leader_rect.top), (x + w - PAD_IN, leader_rect.top), 1)
        pygame.draw.line(self.screen, (70, 70, 80), (x + PAD_IN, controls_rect.top), (x + w - PAD_IN, controls_rect.top), 1)

        # Bracket Log
        self.screen.blit(self.font_big.render("Bracket Log", True, (230, 230, 230)), (bracket_rect.x + PAD_IN, bracket_rect.y + 10))
        yy = bracket_rect.y + 55
        line_h = 24
        max_lines = max(0, int((bracket_rect.bottom - 14 - yy) / line_h))
        show = bracket_log[-max_lines:] if max_lines > 0 else []
        for wname, lname in show:
            self.draw_text_with_name_colors(f"{wname} > {lname}", bracket_rect.x + PAD_IN, yy, name_colors)
            yy += line_h

        # Leaderboard
        title = leaderboard_views[leaderboard_view] if leaderboard_views else "Leaderboard"
        self.screen.blit(self.font_big.render(title, True, (230, 230, 230)), (leader_rect.x + PAD_IN, leader_rect.y + 10))

        yy = leader_rect.y + 52
        line_h = 22
        max_lines = max(0, int((leader_rect.bottom - 14 - yy) / line_h))

        hof_export_buttons = []
        if leaderboard_view == 0:
            top = sorted(fighters, key=lambda f: getattr(f, "expr_points", 0), reverse=True)
            for f in top[:max_lines]:
                gene_trip = f"{f.genes.stat_slots}/{f.genes.ability_slots}/{f.genes.mind_slots}"
                line = f"{f.name}  EP:{getattr(f, 'expr_points', 0)}  G{f.generation}  ({gene_trip})"
                self.draw_text_with_name_colors(line, leader_rect.x + PAD_IN, yy, name_colors)
                yy += line_h
        else:
            for r in all_time_top16[:max_lines]:
                snap = r.get("fighter")
                name = r.get("name") or (snap.name if snap else "Unknown")
                gen = r.get("gen") if r.get("gen") is not None else (snap.generation if snap else 0)
                cls = r.get("class") or (snap.class_label() if snap and hasattr(snap, "class_label") else "Unknown")
                color = r.get("color") or (gene_rgb(snap.genes) if snap else (200, 200, 200))
                ep = int(r.get("ep", 0))

                left = f"{name} ({cls})"
                left_surf = self.font.render(left, True, color)
                self.screen.blit(left_surf, (leader_rect.x + PAD_IN, yy))
                right = f"  EP:{ep}  G{int(gen)}"
                right_surf = self.font.render(right, True, (200, 200, 200))
                self.screen.blit(right_surf, (leader_rect.x + PAD_IN + left_surf.get_width(), yy))

                btn_size = 14
                btn_rect = pygame.Rect(leader_rect.right - PAD_IN - btn_size, yy + 3, btn_size, btn_size)
                pygame.draw.rect(self.screen, (200, 200, 200), btn_rect, width=1, border_radius=2)
                self.screen.blit(self.font.render("C", True, (200, 200, 200)), (btn_rect.x + 3, btn_rect.y - 2))
                hof_export_buttons.append((btn_rect, r))
                yy += line_h

        # Controls
        self.screen.blit(self.font_big.render("Controls", True, (230, 230, 230)), (controls_rect.x + PAD_IN, controls_rect.y + 10))
        yy = controls_rect.y + 42
        lines = [
            "SPACE: pause/resume",
            "LEFT/RIGHT: sim speed",
            f"Q/E: switch view  M: menu",
            f"ESC: quit",
            f"Speed: {sim_speed:.2f}x  {'(paused)' if paused else ''}",
        ]
        for s in lines:
            self.screen.blit(self.font.render(s, True, (200, 200, 200)), (controls_rect.x + PAD_IN, yy))
            yy += 22

        if toast and time.time() < toast_until:
            toast_surf = self.font.render(toast, True, (200, 200, 200))
            self.screen.blit(toast_surf, (controls_rect.right - PAD_IN - toast_surf.get_width(), controls_rect.bottom - 24))

        return hof_export_buttons

    def draw_main_menu(self, options: List[str], selected_idx: int):
        self.screen.fill((10, 10, 12))
        W, H = self.screen.get_size()
        
        title = self.font_big.render("ULTIMATE FIGHTER: REBORN", True, (255, 215, 100))
        self.screen.blit(title, (W // 2 - title.get_width() // 2, H // 4))
        
        yy = H // 2
        for i, opt in enumerate(options):
            color = (255, 215, 100) if i == selected_idx else (180, 180, 180)
            prefix = "> " if i == selected_idx else "  "
            surf = self.font_big.render(prefix + opt, True, color)
            self.screen.blit(surf, (W // 2 - 150, yy))
            yy += 40

    def draw_setup_screen(self, title: str, files: List[str], selected_idx: int, picked_indices: List[int], max_required: int):
        self.screen.fill((12, 12, 14))
        t_surf = self.font_big.render(title, True, (230, 230, 230))
        self.screen.blit(t_surf, (40, 40))
        W, H = self.screen.get_size()
        
        instructions = f"Chosen: {len(picked_indices)} / {max_required} | SPACE to pick | ENTER to start | ESC to cancel"
        self.screen.blit(self.font.render(instructions, True, (180, 180, 180)), (40, 70))
        
        yy = 120
        line_h = 24
        max_files = (H - 160) // line_h
        
        start_idx = max(0, selected_idx - max_files // 2)
        end_idx = min(len(files), start_idx + max_files)
        
        for i in range(start_idx, end_idx):
            fpath = files[i]
            fname = os.path.basename(fpath)
            
            color = (255, 255, 255) if i == selected_idx else (120, 120, 120)
            if i in picked_indices:
                color = (100, 255, 100) if i == selected_idx else (0, 200, 0)
            
            prefix = "[X] " if i in picked_indices else "[ ] "
            if i == selected_idx:
                prefix = "> " + prefix
            else:
                prefix = "  " + prefix
                
            self.screen.blit(self.font.render(prefix + fname, True, color), (60, yy))
            yy += line_h

    def draw_log(self, x: int, y: int, w: int, h: int, match_log: List[str], name_colors: Dict[str, Tuple[int, int, int]]):
        pygame.draw.rect(self.screen, (20, 20, 24), (x, y, w, h), border_radius=10)
        pygame.draw.rect(self.screen, (70, 70, 80), (x, y, w, h), width=2, border_radius=10)
        self.screen.blit(self.font_big.render("Match Feed", True, (230, 230, 230)), (x + 12, y + 10))

        yy = y + 50
        line_h = 22
        show = match_log[-int((h - 70) / line_h):]
        for line in show:
            self.draw_text_with_name_colors(line, x + 12, yy, name_colors)
            yy += line_h
