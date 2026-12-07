"""Homing missiles, chain arc, charges and weapon switching."""
import unittest
import pygame
from pygame import Vector2

from entities import Boss, Enemy, Meteor, Pickup, Player
from game import Game
from weapons import ArcAttack, Missile, WeaponController, arc_chain


class SpecialWeaponTests(unittest.TestCase):
    """Q/E special weapon rules."""
    def test_three_charges_exclusive_duration_and_shared_cooldown(self):
        player = Player()
        weapons = WeaponController()
        self.assertFalse(weapons.try_activate("missile", 0))
        weapons.try_fire(0, player)
        weapons.charges.update(missile=3, arc=3)
        self.assertTrue(weapons.try_activate("missile", 0))
        self.assertEqual(weapons.ready_at, .4)
        self.assertIsNone(weapons.try_fire(.399, player))
        self.assertIsInstance(weapons.try_fire(.4, player), Missile)
        self.assertFalse(weapons.try_activate("arc", .4))
        self.assertEqual(weapons.charges["arc"], 3)
        weapons.try_fire(9.8, player)
        weapons.expire(9.99)
        self.assertEqual(weapons.active, "missile")
        weapons.expire(10)
        self.assertEqual(weapons.active, "bullet")
        self.assertAlmostEqual(weapons.ready_at, 10.2)
        self.assertIsNone(weapons.try_fire(10.199, player))

    def test_pickup_capacity_and_recharging_during_active(self):
        game = Game(level=2)
        for _ in range(3):
            self.assertTrue(game.collect(Pickup(1, Vector2(), 0, "missile")))
        excess = Pickup(2, Vector2(), 0, "missile")
        self.assertFalse(game.collect(excess))
        self.assertFalse(excess.consumed)
        game.weapons.try_activate("missile", 0)
        self.assertTrue(game.collect(excess))
        self.assertEqual(game.weapons.charges["missile"], 1)

    def test_missile_search_from_own_position_and_turn_limit(self):
        missile = Missile(Vector2(1000, 400), Vector2(1, 0))
        target = Enemy(1, Vector2(1000, 200))
        missile.turn(.125, [target], target.pos)
        self.assertEqual(missile.target_id, 1)
        self.assertAlmostEqual(missile.velocity.angle_to(Vector2(1, 0)), 45)
        before = missile.velocity.copy()
        target.hp = 0
        missile.turn(.1, [target], target.pos)
        self.assertEqual(missile.velocity, before)
        self.assertIsNone(missile.target_id)
        _, _, _, expired = missile.advance(3)
        self.assertTrue(expired)

    def test_explosion_main_target_once_and_other_targets(self):
        game = Game(level=2)
        game.enemies = [Enemy(1, Vector2(200, 200), hp=120), Enemy(2, Vector2(245, 200), hp=120)]
        game.meteors.clear()
        game.input.aim.update(200, 200)
        shot = Missile(Vector2(100, 200), Vector2(1, 0))
        game.resolve_projectile(shot, .3, game.targets)
        self.assertEqual([t.hp for t in game.enemies], [60, 100])
        self.assertFalse(shot.alive)

    def test_arc_locks_anywhere_on_screen_and_chains_nearest_within_200(self):
        # The first target is nearest the aim with no range or facing limit;
        # meteors count like enemies; jumps go to the nearest target within 200 px.
        first = Enemy(1, Vector2(1000, 200))
        meteor = Meteor(2, Vector2(1150, 200))
        third = Enemy(3, Vector2(1150, 380))
        far = Enemy(4, Vector2(100, 650))
        chain = arc_chain(Vector2(990, 210), [far, third, meteor, first])
        self.assertEqual([t.id for t in chain], [1, 2, 3])
        self.assertEqual([t.id for t in arc_chain(Vector2(990, 210), [first, Enemy(5, Vector2(1201, 200))])], [1])
        behind = arc_chain(Vector2(100, 640), [far, first])
        self.assertEqual([t.id for t in behind], [4])

    def test_arc_keeps_locked_target_until_another_is_clearly_nearer(self):
        a, b = Enemy(1, Vector2(600, 300)), Enemy(2, Vector2(900, 300))
        # Aim at 720: A is 120 px away, B 180 px. B is within the 80 px margin, so it stays.
        self.assertEqual(arc_chain(Vector2(720, 300), [a, b])[0].id, 1)
        self.assertEqual(arc_chain(Vector2(720, 300), [a, b], locked_id=2)[0].id, 2)
        # Aim at 700: B is 100 px further than A, beyond the margin, so the beam switches.
        self.assertEqual(arc_chain(Vector2(700, 300), [a, b], locked_id=2)[0].id, 1)

    def test_arc_damage_is_per_second_with_exact_totals(self):
        game = Game(level=2)
        targets = [Enemy(1, Vector2(1000, 500), hp=500), Enemy(2, Vector2(1100, 500), hp=500),
                   Enemy(3, Vector2(1200, 500), hp=500)]
        for _ in range(10):
            game.fire_arc(targets)
        self.assertEqual([500 - t.hp for t in targets], [72, 52, 40])

    def test_holding_fire_keeps_a_continuous_beam(self):
        game = Game(level=2)
        game.wave.queue.clear()
        game.meteors.clear()
        target = Enemy(1, Vector2(1000, 500), hp=500)
        game.enemies = [target]
        game.weapons.charges["arc"] = 3
        game.weapons.try_activate("arc", 0)
        game.input.fire = True
        game.input.aim.update(200, 600)
        game.update(.35)
        self.assertEqual(game.arc_beam, [target])
        self.assertLess(target.hp, 500)
        game.handle_events([pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(200, 600))])
        game.update(.05)
        self.assertEqual(game.arc_beam, [])

    def test_empty_arc_uses_cooldown_and_entry_boss_is_excluded(self):
        weapons = WeaponController()
        weapons.charges["arc"] = 3
        weapons.try_activate("arc", 0)
        result = weapons.try_fire(0, Player(), Vector2(640, 180), [])
        self.assertIsInstance(result, ArcAttack)
        self.assertFalse(result.targets)
        self.assertIsNone(weapons.try_fire(.05, Player()))
        game = Game(level=2)
        boss = Boss(1, game.difficulty)
        boss.pos.update(640, 180)
        self.assertFalse(arc_chain(boss.pos, [boss]))

    def test_drop_random_branches_do_not_depend_on_capacity(self):
        class ChoiceRandom:
            def uniform(self, a, b):
                return (a + b) / 2
            def choice(self, candidates):
                self.asserted = tuple(candidates)
                return candidates[self.index]
        for index, kind in enumerate(("health", "missile", "arc")):
            game = Game(level=2)
            game.phase = "boss_fight"
            game.time = 7
            game.rng = ChoiceRandom()
            game.rng.index = index
            game.weapons.charges.update(missile=3, arc=3)
            game.timed_events()
            self.assertEqual(game.rng.asserted, ("health", "missile", "arc"))
            self.assertEqual(game.pickups[0].kind, kind)

    def test_key_hold_never_queues_second_activation(self):
        import pygame
        game = Game(level=2)
        game.weapons.charges["arc"] = 3
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e)
        game.handle_events([press, press, press])
        self.assertEqual(game.commands, ["arc"])
        game.update(0)
        self.assertEqual(game.weapons.active, "arc")
        game.weapons.charges["arc"] = 3
        game.time = 10
        game.handle_events([press])
        game.update(0)
        self.assertEqual(game.weapons.active, "bullet")
        self.assertEqual(game.weapons.charges["arc"], 3)
