"""Drawing and audio feedback (the textbook's Scoreboard and Button roles).

The renderer reads Game state and never changes health, timers or rules.
"""
import math
import os
from pathlib import Path

import pygame
from pygame import Vector2

from settings import CYAN, HEIGHT, HUD_HEIGHT, WIDTH
from resources import Resources
from vfx import VisualEffects
from preferences import DEFAULT_BINDINGS
from art import (CORAL, ICE, INK, LINE, MISSILE, MUTED, PANEL,
                 PANEL_ACTIVE, PAPER, SLATE, corner_frame)


def find_cjk_font():
    """Find a font that can display Chinese text.

    Tries the system font index first. pygame 2.6.1 can raise TypeError while
    reading malformed Windows registry entries; the game must still start, so
    the Windows font folder is checked directly instead.

    Returns:
        A font file path, or None to use pygame's default font.
    """
    try:
        found = pygame.font.match_font(["microsoftyahei", "simhei", "simsun"])
        if found:
            return found
    except Exception:
        pass
    if os.name != "nt":
        return None
    folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in ("msyh.ttc", "msyh.ttf", "simhei.ttf", "simsun.ttc"):
        try:
            if (folder / name).is_file():
                return str(folder / name)
        except OSError:
            continue
    return None


class Renderer:
    """Draws menus, the battle, the HUD and overlays, and plays sounds."""
    def __init__(self) -> None:
        self.font_path = find_cjk_font()
        # The font index may pick the Light file of the family; prefer Regular.
        if self.font_path and Path(self.font_path).name.lower() == "msyhl.ttc":
            regular = Path(self.font_path).with_name("msyh.ttc")
            if regular.is_file():
                self.font_path = str(regular)
        self.font = pygame.font.Font(self.font_path, 20)
        self.large_font = pygame.font.Font(self.font_path, 40)
        self.small_font = pygame.font.Font(self.font_path, 16)
        self.resources = Resources()
        # Scale the background once, keeping its aspect ratio so the planet stays round.
        source = self.resources.background
        factor = max(WIDTH / source.get_width(), HEIGHT / source.get_height())
        scaled = pygame.transform.smoothscale(source,
                    (round(source.get_width() * factor), round(source.get_height() * factor)))
        self.space = pygame.Surface((WIDTH, HEIGHT))
        self.space.blit(scaled, (0, 0))
        self.menu_space = self.space.copy()
        self.menu_space.fill((165, 175, 185), special_flags=pygame.BLEND_RGB_MULT)
        self.overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.overlay.fill((*INK, 220))
        # The battle is drawn on its own layer so screen shake never moves the HUD.
        self.world = pygame.Surface((WIDTH, HEIGHT))
        self.end_layer = pygame.Surface((WIDTH, HEIGHT))
        self.vfx = VisualEffects()
        self.last_ui_time = 0.0

    def text(self, surface, message, pos, color=PAPER, anchor="topleft") -> None:
        """Draw text in the regular font, positioned by the given anchor."""
        rendered = self.font.render(message, True, color)
        surface.blit(rendered, rendered.get_rect(**{anchor: pos}))

    def label(self, surface, message, pos, color=MUTED, anchor="topleft"):
        """Draw text in the small font, positioned by the given anchor."""
        rendered = self.small_font.render(message, True, color)
        surface.blit(rendered, rendered.get_rect(**{anchor: pos}))

    def sprite(self, surface, name, pos, angle=0, flash=0):
        """Draw a sprite centered at pos, optionally with a white hit flash (0-1)."""
        sprite = self.resources.sprite(name, angle)
        surface.blit(sprite, sprite.get_rect(center=pos))
        if flash:
            white = self.resources.flash_sprite(name, angle)
            white.set_alpha(round(255 * flash))
            surface.blit(white, white.get_rect(center=pos))

    def feedback(self, game):
        """Play queued sounds, pick the background track and pause audio with the game."""
        resources = self.resources
        resources.set_volumes(game.sfx_volume, game.music_volume)
        paused = game.state == "paused" or game.state == "settings" and game.settings_return_state == "paused"
        resources.set_paused(paused)
        for sound in set(game.sound_events):
            resources.play(sound)
        game.sound_events.clear()
        # The arc beam hums for as long as it is linked to something.
        resources.loop("arc_loop", game.state == "playing" and bool(game.arc_beam))
        dt = max(0.0, game.ui_time - self.last_ui_time) if game.ui_time >= self.last_ui_time else 0.0
        self.last_ui_time = game.ui_time
        resources.music.update(self.music_for(game), min(dt, .1))

    @staticmethod
    def music_for(game):
        """Which background track the current screen should play.

        Waves music plays in menus, the tutorial and regular waves. It fades out
        when the boss warning appears, the boss track starts as the boss enters,
        and the music fades out on victory or defeat.
        """
        if game.state in ("victory", "defeat"):
            return None
        state = game.settings_return_state if game.state == "settings" else game.state
        if state in ("playing", "paused") and not game.tutorial:
            if game.phase == "boss_warning":
                return None
            if game.phase in ("boss_entry", "boss_fight"):
                return "boss"
        return "waves"

    def draw(self, surface, game) -> None:
        """Draw one complete frame for the current game state.

        Battle frames are built from bottom to top: world layer (moved by
        screen shake), damage vignette, HUD, status text, crosshair, tutorial
        panel, and finally the pause / result overlay.
        """
        if game.state in ("main_menu", "level_select", "settings"):
            self.draw_menu(surface, game)
            return
        vfx = self.vfx
        vfx.sync(game)
        end = vfx.begin_end(game)
        self.draw_world(self.world, game)
        surface.fill(INK)
        surface.blit(self.world, vfx.shake_offset(game))
        vfx.draw_vignette(surface, game)
        self.draw_hud(surface, game)
        self.draw_status(surface, game)
        self.draw_crosshair(surface, game.input.display_aim)
        if game.tutorial and game.state == "playing":
            self.draw_tutorial(surface, game)
            self.draw_buttons(surface, game)
        if game.state != "playing":
            self.draw_overlay(surface, game, end)

    def draw_menu(self, surface, game):
        """Draw the main menu, level select or settings screen."""
        tr = game.text
        surface.blit(self.menu_space, (0, 0))
        self.vfx.draw_stars(surface, game.ui_time)
        title = tr({"main_menu": "title", "level_select": "levels_title", "settings": "settings_title"}[game.state])
        heading = self.large_font.render(title, True, PAPER)
        surface.blit(heading, heading.get_rect(center=(640, 155 if game.state == "main_menu" else 70)))
        if game.state == "main_menu":
            self.sprite(surface, "player", Vector2(640, 290))
            self.text(surface, tr("tagline"), (640, 215), MUTED, anchor="midtop")
            pygame.draw.line(surface, LINE, (580, 348), (700, 348))
        elif game.state == "settings":
            self.draw_controls(surface, game)
            self.draw_settings(surface, game)
        else:
            self.text(surface, tr("level_hint"), (640, 135), MUTED, anchor="midtop")
            self.text(surface, tr("difficulty"), (350, 557), MUTED, anchor="topright")
        self.draw_buttons(surface, game)

    def draw_status(self, surface, game):
        """Draw the level / wave line, the boss health bar and boss warnings."""
        tr = game.text
        phase_key = "boss_approach" if game.phase == "boss_warning" else game.phase
        if game.tutorial:
            self.text(surface, tr("tutorial_status", step=game.tutorial.step,
                                 title=tr(f"tutorial_title_{game.tutorial.step}")), (24, 83))
            self.text(surface, tr("tutorial_label"), (WIDTH - 24, 82), anchor="topright")
        else:
            self.text(surface, tr("wave_status", level=game.level, number=game.wave.number, phase=tr(phase_key)), (24, 83))
            self.text(surface, tr(game.difficulty.id), (WIDTH - 24, 82), anchor="topright")
        if game.boss and game.boss.hp > 0:
            boss = game.boss
            pygame.draw.rect(surface, SLATE, (455, 99, 370, 4))
            ghost = self.vfx.boss_ghost if self.vfx.boss_ghost is not None else boss.hp
            pygame.draw.rect(surface, PAPER, (455, 99, int(370 * ghost / boss.max_hp), 4))
            pygame.draw.rect(surface, CORAL, (455, 99, int(370 * boss.hp / boss.max_hp), 4))
            self.label(surface, tr("boss_status", hp=boss.hp, max_hp=boss.max_hp, phase=boss.phase),
                       (640, 73), PAPER, anchor="midtop")
            if boss.transition_until:
                self.text(surface, tr("phase_transition"), (640, 250), anchor="midtop")
        if game.phase == "boss_warning":
            self.text(surface, tr("boss_warning"), (640, 300), CORAL, anchor="midtop")

    @staticmethod
    def draw_crosshair(surface, aim):
        """Draw the mouse crosshair with an open center."""
        for offset in (-1, 1):
            pygame.draw.line(surface, PAPER, aim + Vector2(offset * 5, 0), aim + Vector2(offset * 11, 0))
            pygame.draw.line(surface, PAPER, aim + Vector2(0, offset * 5), aim + Vector2(0, offset * 11))

    def draw_overlay(self, surface, game, end):
        """Draw the dark overlay, any ending explosions, the message and buttons."""
        tr, vfx = game.text, self.vfx
        if end:
            # During the ending the overlay darkens gradually; text and buttons
            # stay visible and clickable throughout.
            self.overlay.set_alpha(round(150 + 105 * vfx.end_progress(game)))
        else:
            self.overlay.set_alpha(255)
        surface.blit(self.overlay, (0, 0))
        if end:
            # Draw the explosions above the overlay but below the text so they stay bright.
            offset = vfx.shake_offset(game)
            layer = self.end_layer
            layer.fill((0, 0, 0))
            vfx.draw_end(layer, game)
            surface.blit(layer, offset, special_flags=pygame.BLEND_ADD)
        if game.state == "paused":
            self.text(surface, tr("paused", binding=game.binding_name("pause")), (640, 280), anchor="midtop")
        elif game.state == "tutorial_complete":
            self.text(surface, tr("tutorial_complete"), (640, 110), CYAN, anchor="midtop")
            for index in range(8):
                self.text(surface, f"[OK] {tr(f'tutorial_title_{index + 1}')}",
                          (210 + (index // 4) * 520, 170 + (index % 4) * 33))
            self.text(surface, tr("tutorial_summary", seconds=game.time, count=game.tutorial.retries),
                      (640, 325), anchor="midtop")
        elif game.state == "tutorial_retry":
            self.text(surface, tr("tutorial_retry"), (640, 280), anchor="midtop")
            self.text(surface, tr(f"tutorial_title_{game.tutorial.step}"), (640, 330), anchor="midtop")
        else:
            self.text(surface, tr(game.state), (640, 255), anchor="midtop")
            self.text(surface, tr("result", score=game.score, kills=game.kills, seconds=game.time), (640, 330), anchor="midtop")
        self.draw_buttons(surface, game)

    def draw_world(self, surface, game):
        """Draw the battle layer: background, entities, projectiles and effects.

        This layer is drawn to its own surface so screen shake can move it while
        the HUD stays still. Layers go from back to front.
        """
        t = game.time
        surface.blit(self.space, (0, 0))
        self.vfx.draw_stars(surface, t)
        self.draw_ships(surface, game)
        for meteor in game.meteors:
            self.sprite(surface, "meteor_small" if meteor.radius == 22 else "meteor_large", meteor.pos, meteor.angle)
        self.draw_projectiles(surface, game)
        self.draw_effects(surface, game)
        self.draw_support_locks(surface, game)
        self.draw_pickups(surface, game)
        self.draw_player(surface, game)

    def draw_ships(self, surface, game):
        """Draw enemies and the boss with engine glows, hit flashes and attack telegraphs."""
        vfx, t = self.vfx, game.time
        for enemy in game.enemies:
            vfx.thruster(surface, enemy, t)
            self.sprite(surface, enemy.kind, enemy.pos, 180, .8 if vfx.flashing(enemy.id, t) else 0)
        boss = game.boss
        if boss and boss.hp > 0:
            vfx.boss_thrusters(surface, boss, t)
            # The boss is hit constantly, so its flash is weaker to avoid flicker;
            # it flashes harder during a phase transition.
            flash = .45 if boss.transition_until and int(t * 10) % 2 == 0 else .22 if vfx.flashing(boss.id, t) else 0
            self.sprite(surface, "boss", boss.pos, 180, flash)
            if boss.warning(t):
                vfx.boss_telegraph(surface, boss, game.player.pos, t)
        elif boss:
            visible, flash = vfx.boss_visible(game)
            if visible:
                self.sprite(surface, "boss", boss.pos, 180, .6 if flash else 0)

    def draw_projectiles(self, surface, game):
        """Draw player and enemy projectiles with their glows."""
        for projectile in game.projectiles + game.enemy_bullets:
            self.vfx.projectile_glow(surface, projectile)
            self.draw_projectile(surface, projectile)
            if projectile.source == "enemy":
                self.vfx.enemy_bullet_core(surface, projectile)

    def draw_effects(self, surface, game):
        """Draw hit sparks, the chain-lightning beam, explosions and particles."""
        vfx, t = self.vfx, game.time
        for until, pos, radius in game.effects:
            vfx.impact_glow(surface, pos, radius, max(0, until - t))
            self.draw_impact(surface, pos, radius, max(0, until - t))
        vfx.draw_arc_beam(surface, game)
        vfx.draw_bursts(surface, t)
        vfx.draw_particles(surface, t)

    def draw_support_locks(self, surface, game):
        """Draw support lock-on brackets and the incoming strikes from off screen."""
        t = game.time
        targets = {target.id: target for target in game.targets}
        for round_ in game.support.rounds:
            if round_.hit:
                continue
            for target_id in round_.ids:
                target = targets.get(target_id)
                if not target:
                    continue
                progress = max(0, min(1, (t - round_.start) / .4))
                radius = target.radius + 22 - progress * 14
                rect = pygame.Rect(0, 0, radius * 2, radius * 2)
                rect.center = target.pos
                corner_frame(surface, PAPER, rect, 10, 1)
                if round_.launched:
                    flight = max(0, min(1, (t - round_.start - .4) / .25))
                    pos = Vector2(WIDTH + 40, 110).lerp(target.pos, flight)
                    self.vfx.glow.draw(surface, ICE, pos, 14, .6)
                    pygame.draw.line(surface, ICE, pos, pos - Vector2(28, -12), 3)
                    pygame.draw.aaline(surface, PAPER, pos, pos - Vector2(22, -9))

    def draw_pickups(self, surface, game):
        """Draw supply capsules and the warning for the next meteor."""
        t = game.time
        for pickup in game.pickups:
            if self.vfx.pickup(surface, pickup, t):
                self.sprite(surface, pickup.kind, pickup.pos)
        if game.meteor_warning:
            _, x, _ = game.meteor_warning
            self.vfx.meteor_warning(surface, x, t)
            pygame.draw.polygon(surface, MISSILE, [(x - 9, 116), (x + 9, 116), (x, 130)], 1)

    def draw_player(self, surface, game):
        """Draw the player's ship and engine; it blinks while invulnerable."""
        t, end = game.time, self.vfx.end
        player_gone = end is not None and not end["big"] and game.ui_time - end["start"] >= end["final"]
        if not player_gone and (t >= game.player.invulnerable_until or int(t * 18) % 2):
            tail = game.player.pos - game.player.direction * 24
            tip = tail - game.player.direction * (10 + 3 * math.sin(t * 35))
            self.vfx.player_glow(surface, tail)
            pygame.draw.line(surface, ICE, tail, tip, 3)
            pygame.draw.aaline(surface, PAPER, tail, tip)
            self.sprite(surface, "player", game.player.pos, Vector2(0, -1).angle_to(game.player.direction) * -1)
            # The thin ring shows the real collision radius; wings and flame do not count.
            pygame.draw.circle(surface, (91, 126, 139), game.player.pos, game.player.radius, 1)

    def draw_hud(self, surface, game):
        """Draw health, score, weapon status, Q/E charges and support energy."""
        tr = game.text
        pygame.draw.rect(surface, INK, (0, 0, WIDTH, HUD_HEIGHT))
        pygame.draw.line(surface, (26, 36, 45), (24, 63), (WIDTH - 24, 63))
        self.text(surface, tr("hp_score", hp=game.player.hp, score=game.score), (24, 10))
        pygame.draw.rect(surface, SLATE, (24, 46, 214, 3))
        ghost = self.vfx.hp_ghost if self.vfx.hp_ghost is not None else game.player.hp
        pygame.draw.rect(surface, PAPER, (24, 46, round(214 * ghost / 100), 3))
        pygame.draw.rect(surface, CORAL if game.player.hp <= 25 else ICE,
                         (24, 46, round(214 * game.player.hp / 100), 3))
        weapon = (tr("bullet") if game.weapons.active == "bullet" else
                  tr("weapon_status", weapon=tr(game.weapons.active),
                     seconds=max(0, game.weapons.active_until - game.time)))
        self.text(surface, weapon, (277, 10), PAPER)
        self.label(surface, tr("action_fire"), (277, 37), MUTED)
        for index, kind in enumerate(("missile", "arc")):
            x = 600 + 210 * index
            image = self.resources.scaled(kind, (30, 30))
            surface.blit(image, image.get_rect(center=(x + 17, 25)))
            color = (CORAL if game.weapons.failed_until[kind] > game.time else
                     ICE if game.weapons.charges[kind] == 3 else PAPER)
            self.text(surface, game.binding_name(kind), (x + 46, 8), color)
            for charge in range(3):
                rect = pygame.Rect(x + 47 + charge * 13, 41, 5, 10)
                pygame.draw.rect(surface, color if charge < game.weapons.charges[kind] else SLATE, rect)
            if game.weapons.active == kind:
                pygame.draw.line(surface, ICE, (x, 58), (x + 185, 58))
        image = self.resources.scaled("support", (30, 30))
        surface.blit(image, image.get_rect(center=(1027, 25)))
        color = CORAL if game.support.failed_until > game.time else ICE if game.energy_units == 1000 else PAPER
        message = (f"{game.binding_name('support')}  {game.energy_units // 10}%" if not game.support.active else
                   tr("support_status", seconds=max(0, game.support.end_at - game.time)))
        self.text(surface, message, (1054, 8), color)
        pygame.draw.rect(surface, SLATE, (1054, 45, 195, 3))
        amount = (max(0, game.support.end_at - game.time) / 7.5 if game.support.active else game.energy_units / 1000)
        pygame.draw.rect(surface, ICE, (1054, 45, round(195 * amount), 3))

    @staticmethod
    def draw_projectile(surface, projectile):
        """Draw a projectile as a short streak whose width matches its hit radius."""
        color = CORAL if projectile.source == "enemy" else MISSILE if projectile.source == "missile" else ICE
        direction = projectile.velocity.normalize() if projectile.velocity.length_squared() else Vector2(0, -1)
        tail = projectile.pos - direction * (12 if projectile.source == "missile" else 7)
        # A dark outer stroke shows the real width; a short bright core keeps it crisp.
        edge = tuple(round(value * .45) for value in color)
        pygame.draw.line(surface, edge, tail, projectile.pos, projectile.radius * 2)
        pygame.draw.line(surface, color, tail, projectile.pos, max(2, projectile.radius))
        pygame.draw.aaline(surface, PAPER if projectile.source != "enemy" else (243, 200, 188), tail, projectile.pos)

    @staticmethod
    def draw_impact(surface, pos, radius, remaining):
        """Draw an expanding hit spark or blast ring."""
        duration = .18 if radius <= 12 else .35 if radius == 70 else .4
        progress = max(0, min(1, 1 - remaining / duration))
        reach = max(4, round(radius * (.22 + .65 * progress)))
        fade = 1 - progress
        color = tuple(round(value * (.35 + .65 * fade)) for value in CORAL)
        if radius > 12:
            pygame.draw.circle(surface, LINE, pos, reach, 1)
        for index in range(6 if radius <= 12 else 9):
            direction = Vector2(0, -1).rotate(index * 137.5)
            start = Vector2(pos) + direction * reach * .65
            pygame.draw.aaline(surface, color, start, Vector2(pos) + direction * reach)
        if progress < .6:
            pygame.draw.circle(surface, PAPER, pos, max(1, round(3 * fade)))

    def draw_buttons(self, surface, game):
        """Draw the current screen's buttons and level cards."""
        for action, label, rect in game.buttons():
            active = (game.state == "level_select" and action == game.selected_difficulty or
                      action == "language_" + game.language or rect.collidepoint(game.hover))
            pygame.draw.rect(surface, PANEL_ACTIVE if active else PANEL, rect, border_radius=4)
            pygame.draw.rect(surface, ICE if active else LINE, rect, 1, border_radius=4)
            if active:
                pygame.draw.line(surface, ICE, (rect.left + 1, rect.top + 12),
                                 (rect.left + 1, rect.bottom - 12), 2)
            if game.state == "level_select" and action.startswith("level_"):
                number = int(action.removeprefix("level_"))
                heading = self.large_font.render(f"{number:02}", True, PAPER if active else MUTED)
                surface.blit(heading, heading.get_rect(center=(rect.centerx, rect.top + 55)))
                if number == 1:
                    self.sprite(surface, "player", (rect.centerx, rect.top + 135))
                elif number == 2:
                    self.sprite(surface, "scout", (rect.centerx - 42, rect.top + 140), 180)
                    self.sprite(surface, "shooter", (rect.centerx + 36, rect.top + 140), 180)
                else:
                    image = self.resources.scaled("boss", (180, 90))
                    surface.blit(image, image.get_rect(center=(rect.centerx, rect.top + 135)))
                self.text(surface, label, (rect.centerx, rect.top + 180), anchor="midtop")
                self.text(surface, game.text("tutorial_label" if number == 1 else f"level_{number}_note"),
                          (rect.centerx, rect.top + 210), MUTED, anchor="midtop")
                entry = pygame.Rect(rect.left + 24, rect.bottom - 68, rect.width - 48, 44)
                pygame.draw.line(surface, ICE if active else LINE,
                                 (entry.left, entry.top), (entry.right, entry.top))
                self.text(surface, game.text("enter_level"), entry.center, ICE if active else PAPER, anchor="center")
                continue
            text = self.font.render(label, True, PAPER if active else MUTED)
            surface.blit(text, text.get_rect(center=rect.center))

    def wrapped_text(self, surface, message, rect, color=PAPER):
        """Draw text wrapped to a rectangle's width.

        Wraps by measured width so Chinese text and long key names fit.

        Returns:
            The height used in pixels.
        """
        lines, current = [], ""
        for word in message.split(" "):
            candidate = current + (" " if current else "") + word
            if self.font.size(candidate)[0] <= rect.width:
                current = candidate
                continue
            if current:
                lines.append(current)
                current = ""
            for char in word:
                if self.font.size(current + char)[0] > rect.width:
                    lines.append(current)
                    current = ""
                current += char
        if current:
            lines.append(current)
        for index, line in enumerate(lines):
            if (index + 1) * 26 <= rect.height:
                self.text(surface, line, (rect.x, rect.y + index * 26), color)
        return len(lines) * 26

    def draw_tutorial(self, surface, game):
        """Draw the tutorial panel, guide markers and hints."""
        tutorial, tr = game.tutorial, game.text
        panel = pygame.Rect(24, 118, 970, 120)
        pygame.draw.rect(surface, PANEL, panel, border_radius=4)
        pygame.draw.rect(surface, LINE, panel, 1, border_radius=4)
        pygame.draw.line(surface, ICE, (panel.left, panel.top + 12), (panel.left, panel.bottom - 12), 2)
        y = panel.y + 10
        for line in tutorial.lines(game):
            used = self.wrapped_text(surface, line, pygame.Rect(panel.x + 14, y, panel.width - 28, panel.bottom - y))
            y += used + 4
        for enemy in game.enemies:
            if enemy.training:
                pygame.draw.circle(surface, MISSILE, enemy.pos, enemy.radius + 6, 1)
        if tutorial.step == 2 and not tutorial.aim_seen:
            pygame.draw.circle(surface, CYAN, tutorial.aim_target, 25, 2)
        for pickup in game.pickups:
            start = pickup.pos + Vector2(0, -54)
            end = pickup.pos + Vector2(0, -28)
            pygame.draw.line(surface, CYAN, start, end, 2)
            pygame.draw.lines(surface, CYAN, False, [end + Vector2(-6, -7), end, end + Vector2(6, -7)], 2)
        if tutorial.step == 3:
            x = game.meteor_warning[1] if game.meteor_warning else tutorial.meteor.pos.x if tutorial.meteor else None
            if x is not None:
                pygame.draw.rect(surface, (119, 82, 74), (x - 36, 245, 72, HEIGHT - 245), 1)
        if tutorial.step == 6:
            pygame.draw.circle(surface, LINE, (640, 500), 40, 1)
            if game.time - tutorial.progress_at >= 30:
                pygame.draw.circle(surface, LINE, game.player.pos, 300, 1)
        if game.time - tutorial.progress_at >= 30:
            # After a long pause, point toward the goal; never move the player or pass the step.
            destination = game.pickups[0].pos if game.pickups else None
            if destination is None and tutorial.step in (2, 5, 6, 7):
                destination = (Vector2(640, 500) if tutorial.step == 6 else
                               game.enemies[0].pos if game.enemies else tutorial.aim_target)
            if destination is None and tutorial.step == 3 and x is not None:
                destination = Vector2(max(80, x - 180) if x > WIDTH / 2 else min(WIDTH - 80, x + 180), game.player.pos.y)
            if destination is not None:
                direction = destination - game.player.pos
                if direction.length_squared() > 1:
                    direction = direction.normalize()
                    start = game.player.pos + direction * 34
                    end = start + direction * 58
                    side = direction.rotate(90) * 7
                    pygame.draw.line(surface, CYAN, start, end, 2)
                    pygame.draw.lines(surface, CYAN, False, [end - direction * 12 + side, end, end - direction * 12 - side], 2)
        if tutorial.step in (5, 6, 7):
            x = {5: 600, 6: 810, 7: 1010}[tutorial.step]
            corner_frame(surface, ICE, (x - 5, 3, 195 if tutorial.step < 7 else 260, 56), 8)
        conflicting = any(game.preferences.bindings[a] == game.preferences.bindings[b]
                          for a, b in (("move_up", "move_down"), ("move_left", "move_right")))
        notice = "tutorial_conflict" if conflicting else tutorial.notice
        if tutorial.step > 1 and not tutorial.transitioning and game.time - tutorial.progress_at >= 15:
            notice = f"tutorial_help_{tutorial.step}" if not conflicting else notice
        keys = {action: game.binding_name(action) for action in game.preferences.bindings}
        self.wrapped_text(surface, tr(notice, **keys) if notice else "", pygame.Rect(24, 628, 1232, 52), CYAN)
        self.text(surface, tr("tutorial_pause_hint", binding=game.binding_name("pause")), (24, 686))

    def draw_controls(self, surface, game):
        """Draw the key-binding table on the settings screen."""
        pygame.draw.rect(surface, PANEL_ACTIVE, (80, 132, 550, 38))
        self.text(surface, game.text("action_header"), (98, 138), PAPER)
        self.text(surface, game.text("key_header"), (505, 138), PAPER, anchor="midtop")
        conflicts = game.preferences.conflicts()
        for action, label, key, rect in game.control_rows():
            pygame.draw.rect(surface, PANEL, (80, rect.y, 300, rect.height))
            editable = game.state == "settings" and action in DEFAULT_BINDINGS
            selected = game.editing_binding == action
            pygame.draw.rect(surface, PANEL_ACTIVE if selected or editable and rect.collidepoint(game.hover) else PANEL, rect)
            pygame.draw.rect(surface, ICE if selected else LINE, rect, 1)
            pygame.draw.rect(surface, LINE, (80, rect.y, 300, rect.height), 1)
            if action in conflicts:
                # A slow 4 s pulse at 7-13% opacity marks the conflict without harsh flashing.
                alpha = round(18 + 14 * (1 - math.cos(math.tau * game.ui_time / 4)) / 2)
                tint = pygame.Surface(rect.size, pygame.SRCALPHA)
                tint.fill((235, 74, 88, alpha))
                pygame.draw.rect(tint, (235, 74, 88, alpha + 32), tint.get_rect(), 2)
                surface.blit(tint, rect)
            self.text(surface, label, (98, rect.y + 5))
            self.text(surface, game.text("key_prompt") if selected else key, (rect.centerx, rect.y + 5), anchor="midtop")
        self.text(surface, game.text("edit_hint"), (80, 570))

    def draw_settings(self, surface, game):
        """Draw language and volume settings and status messages."""
        pygame.draw.rect(surface, PANEL, (670, 132, 550, 420), border_radius=4)
        pygame.draw.rect(surface, LINE, (670, 132, 550, 420), 1, border_radius=4)
        self.text(surface, game.text("language"), (720, 160), PAPER)
        for attribute, rect in game.sliders():
            self.text(surface, game.text(attribute), (720, rect.y - 38))
            value = getattr(game, attribute)
            self.text(surface, f"{round(value * 100)}%", (1160, rect.y - 38), anchor="topright")
            pygame.draw.line(surface, SLATE, (rect.left, rect.centery), (rect.right, rect.centery), 3)
            x = round(rect.left + value * rect.width)
            pygame.draw.line(surface, ICE, (rect.left, rect.centery), (x, rect.centery), 3)
            pygame.draw.circle(surface, PAPER, (x, rect.centery), 6)
        self.text(surface, game.text("bgm_loaded" if self.resources.music_file else "bgm_missing"), (700, 485), MUTED)
        if not self.resources.audio_available:
            self.text(surface, game.text("audio_unavailable"), (700, 515))
        if game.preferences.conflicts():
            self.text(surface, game.text("conflict_hint"), (700, 565), (200, 154, 158))
        if game.save_failed:
            self.text(surface, game.text("save_failed"), (700, 595), (200, 154, 158))

