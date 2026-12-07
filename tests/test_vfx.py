"""Visual effects must stay display-only and render every ending without errors."""
import unittest

import pygame
from pygame import Vector2

from entities import Boss, Enemy
from game import Game
from render import Renderer


def run(seconds, draw):
    """Play level 2 with auto-aim, optionally drawing every frame, and return the game."""
    game = Game(level=2, seed=3)
    renderer = Renderer() if draw else None
    surface = pygame.Surface((1280, 720))
    game.input.fire = True
    game.input.aim.update(640, 200)
    for _ in range(int(seconds * 60)):
        if game.enemies:
            game.input.aim.update(min(game.enemies, key=lambda e: e.id).pos)
        game.update(1 / 60)
        if draw:
            renderer.draw(surface, game)
    return game


class VisualEffectsTests(unittest.TestCase):
    """Display-only effects and ending sequences."""
    @classmethod
    def setUpClass(cls):
        pygame.font.init()

    def test_rendering_effects_do_not_change_rules(self):
        # Effects only read state and use their own RNG, so the journal must match
        # whether or not frames are drawn.
        plain, drawn = run(20, False), run(20, True)
        self.assertEqual(plain.journal, drawn.journal)
        self.assertGreater(plain.kills, 0)

    def test_kill_and_hit_emit_visual_events_without_unbounded_growth(self):
        game = Game(level=2)
        enemy = Enemy(1, Vector2(300, 300))
        game.apply_damage(enemy, 5, "bullet")
        game.apply_damage(enemy, 100, "bullet")
        kinds = [event["kind"] for event in game.visual_events]
        self.assertEqual(kinds, ["hit", "hit", "kill"])
        for _ in range(400):
            game.visual("hit", (0, 0), id=1)
        self.assertLessEqual(len(game.visual_events), 256)

    def test_end_sequences_render_with_visible_result(self):
        renderer = Renderer()
        surface = pygame.Surface((1280, 720))
        for result in ("victory", "defeat"):
            game = Game(level=2)
            game.boss = Boss(99, game.difficulty)
            game.boss.hp = 0
            game.finish(result)
            for _ in range(130):
                game.update(1 / 60)
                renderer.draw(surface, game)
            self.assertGreaterEqual(renderer.vfx.end_progress(game), 1.0)
            self.assertEqual([action for action, _, _ in game.buttons()][-1], "menu")


if __name__ == "__main__":
    unittest.main()
