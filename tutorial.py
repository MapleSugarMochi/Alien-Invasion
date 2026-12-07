"""Level 1 tutorial: eight scripted steps that teach every control.

Each step is passed only by real play results (real kills, pickups and
activations); the script never fills charges or energy for the player.
"""
from pygame import Vector2

from entities import Enemy, Meteor, Pickup
from settings import (HUD_HEIGHT, HEIGHT, WIDTH, TUTORIAL_ARC_POS,
                      TUTORIAL_ARC_TARGETS, TUTORIAL_PLAYER_POS, TUTORIAL_TRANSITION)
from waves import WaveController
from weapons import WeaponController


class TutorialController:
    """Runs the eight tutorial steps, their checkpoints and retries.

    Steps: 1 movement, 2 aim and fire, 3 dodge meteors, 4 health pickup,
    5 homing missile, 6 chain arc, 7 fire support, 8 two waves of real combat.
    """
    def __init__(self, game):
        self.step = 1
        self.completed = []
        self.retries = 0
        self.transition_until = 0.0
        self.notice = ""
        self.enter(game)

    @property
    def transitioning(self):
        """True during the short pause between steps."""
        return bool(self.transition_until)

    def clear_scene(self, game):
        """Remove all enemies, projectiles and effects from the previous step."""
        game.clear_battle_resources()
        game.enemies.clear()
        game.meteors.clear()
        game.projectiles.clear()
        game.enemy_bullets.clear()
        game.effects.clear()
        game.arc_effects.clear()
        game.sound_events.clear()
        game.boss = None

    def enter(self, game, retry=False):
        """Set up the current step from a clean state.

        Args:
            game: The Game being taught.
            retry: True when restarting the same step from its checkpoint.
        """
        self.clear_scene(game)
        game.weapons = WeaponController()
        game.player.pos.update(TUTORIAL_ARC_POS if self.step == 6 else TUTORIAL_PLAYER_POS)
        game.player.previous = game.player.pos.copy()
        game.player.hp = 75 if self.step == 4 else 100
        game.player.invulnerable_until = 0
        game.input.aim.update(640, 180)
        game.player.direction.update(0, -1)
        game.next_drop = game.next_meteor = float("inf")
        game.phase = "tutorial"
        game.state = "playing"
        self.transition_until = 0
        self.started_at = game.time
        self.progress_at = game.time
        self.progress = 0
        self.aim_origin = game.input.aim.copy()
        self.aim_seen = False
        self.aim_target = Vector2(480, 260)
        self.released_at = None
        self.last_fire = game.time
        self.skill_attempted = self.skill_success = False
        self.support_seen = self.support_ended = False
        self.support_hits = 0
        self.hints_seen = set()
        self.meteor = None
        self.meteor_contact = False
        self.dodge_shift = 0
        self.next_trial = game.time + .8
        if retry:
            game.score, game.kills = self.checkpoint
        else:
            self.checkpoint = (game.score, game.kills)
            self.notice = "tutorial_reset"
        if self.step == 8:
            game.wave = WaveController(1, game.time, game.level_config.waves)
            game.phase = "tutorial_combat"
            game.next_drop = game.time + 7
        game.record("tutorial_step_start", step=self.step, retry=retry, hp=game.player.hp)

    def retry(self, game, reason):
        """Restart the current step and show why it failed."""
        # Restore this step's checkpoint. Meteor dodges already done are kept, and
        # score cannot be farmed by retrying.
        saved = self.progress if self.step == 3 else 0
        self.retries += 1
        game.record("tutorial_retry", step=self.step, reason=reason, count=self.retries)
        self.enter(game, retry=True)
        self.progress = saved
        self.notice = reason
        self.transition_until = game.ui_time + TUTORIAL_TRANSITION
        self.pending_step = self.step

    def complete(self, game):
        """Mark the current step done and start the transition to the next."""
        if self.transitioning or self.step in self.completed:
            return
        self.completed.append(self.step)
        game.record("tutorial_step_end", step=self.step)
        self.notice = "tutorial_step_done"
        self.transition_until = game.ui_time + TUTORIAL_TRANSITION
        self.pending_step = self.step + 1
        game.input.clear()
        game.commands.clear()

    def advance_transition(self, game):
        """Enter the next step, or finish the tutorial, once the transition ends."""
        if game.ui_time + 1e-9 < self.transition_until:
            return
        self.transition_until = 0
        game.input.clear()
        game.commands.clear()
        if self.pending_step > 8:
            game.record("tutorial_complete", steps=list(self.completed), retries=self.retries)
            game.finish("tutorial_complete")
        elif self.pending_step != self.step:
            self.step = self.pending_step
            self.enter(game)

    def objective(self, game, name):
        """Log progress on the current step and reset the help timer."""
        self.progress_at = game.time
        game.record("tutorial_objective", step=self.step, objective=name, progress=self.progress)

    def continue_intro(self, game):
        """Finish step 1 when the player clicks Continue."""
        if self.step == 1 and not self.transitioning:
            self.objective(game, "movement_instructions_read")
            self.complete(game)

    def spawn_target(self, game, kind, pos, sway=False):
        """Spawn a training target that never fires or leaves."""
        enemy = Enemy.create(game.next_id(), kind, pos, game.difficulty, game.time)
        enemy.training = enemy.entered = True
        enemy.training_sway = sway
        enemy.next_shot = float("inf")
        game.enemies.append(enemy)
        game.record("tutorial_target", step=self.step, id=enemy.id, kind=kind)
        return enemy

    def fill_targets(self, game, kind, positions, sway=False):
        """Top up training targets at the given positions."""
        alive = [e for e in game.enemies if e.hp > 0]
        occupied = {round(e.origin_x) for e in alive}
        for pos in positions:
            if len(alive) >= len(positions):
                break
            if pos[0] not in occupied:
                alive.append(self.spawn_target(game, kind, pos, sway))

    def supply(self, game, kind):
        """Place a pickup of the given kind near the player if none is present."""
        if game.pickups:
            return
        x = game.player.pos.x + (140 if game.player.pos.x < WIDTH - 200 else -140)
        y = max(230, min(580, game.player.pos.y - 100))
        pickup = Pickup(game.next_id(), Vector2(x, y), game.time, kind)
        game.pickups.append(pickup)
        game.record("tutorial_supply", step=self.step, kind=kind, id=pickup.id)

    def on_pickup(self, game, pickup):
        """Count a pickup of the kind this step asks for."""
        expected = {4: "health", 5: "missile", 6: "arc"}.get(self.step)
        if expected == pickup.kind:
            self.progress += 1
            self.objective(game, "pickup_" + pickup.kind)

    def on_kill(self, game, target, source):
        """Count kills that match this step's goal (weapon and target)."""
        if not target.training:
            return
        if self.step == 2 and source == "bullet":
            self.progress += 1
            self.objective(game, "bullet_target")
        elif self.step == 5 and source == "missile":
            self.skill_success = True
            self.objective(game, "missile_hit")
        elif self.step == 7:
            if source == "bullet" and target.kind == "heavy":
                self.progress += 1
                self.objective(game, "energy_target")
            elif source == "support":
                self.support_hits += 1
                self.objective(game, "support_hit")

    def on_activation(self, game, kind):
        """Note that the step's special weapon was activated."""
        if (self.step, kind) in ((5, "missile"), (6, "arc")):
            self.skill_attempted = True
            self.objective(game, "activate_" + kind)

    def on_arc(self, game, targets):
        """Count an arc shot that chained across three different targets."""
        if self.step == 6 and len({t.id for t in targets}) == 3:
            self.skill_success = True
            self.objective(game, "arc_three_targets")

    def update_meteor(self, game):
        """Step 3: warn, drop a meteor, and check that the player dodged it."""
        if self.meteor:
            self.dodge_shift = max(self.dodge_shift, abs(game.player.pos.x - self.dodge_origin))
            if self.meteor_contact:
                self.retry(game, "tutorial_meteor_hit")
            elif self.meteor.hp <= 0:
                self.retry(game, "tutorial_meteor_shot")
            elif self.meteor.pos.y - self.meteor.radius > HEIGHT:
                if self.dodge_shift < 70:
                    self.retry(game, "tutorial_meteor_move")
                else:
                    self.progress += 1
                    self.objective(game, "meteor_dodged")
                    self.meteor = None
                    self.next_trial = game.time + .8
                    if self.progress == 3:
                        self.complete(game)
            return
        if game.meteor_warning:
            self.dodge_shift = max(self.dodge_shift, abs(game.player.pos.x - self.dodge_origin))
            due, x, radius = game.meteor_warning
            if game.time + 1e-9 >= due:
                self.meteor = Meteor(game.next_id(), Vector2(x, HUD_HEIGHT - radius))
                game.meteors.append(self.meteor)
                game.meteor_warning = None
                game.record("meteor_spawn")
        elif game.time + 1e-9 >= self.next_trial:
            self.dodge_origin = game.player.pos.x
            self.dodge_shift = 0
            game.meteor_warning = (game.time + .6, max(22, min(WIDTH - 22, self.dodge_origin)), 22)
            game.record("meteor_warning")

    def update_combat(self, game):
        """Step 8: run two real waves with first-time hints."""
        # Show each hint once, the first time its situation appears; never pause combat.
        hints = (("low_hp", game.player.hp <= 50, "tutorial_combat_health_hint"),
                 ("enemy_fire", bool(game.enemy_bullets), "tutorial_combat_fire_hint"),
                 ("weapon_ready", any(n == 3 for n in game.weapons.charges.values()), "tutorial_combat_skill_hint"),
                 ("support_ready", game.energy_units == 1000, "tutorial_combat_support_hint"))
        for name, ready, key in hints:
            if ready and name not in self.hints_seen:
                self.hints_seen.add(name)
                self.notice = key
                self.progress_at = game.time
                game.record("tutorial_hint", step=8, hint=name)
                break
        if game.time + 1e-9 >= game.next_drop:
            game.drop_supply()
        if game.wave.number == 2:
            if game.meteor_warning and game.time + 1e-9 >= game.meteor_warning[0]:
                _, x, _ = game.meteor_warning
                game.meteors.append(Meteor(game.next_id(), Vector2(x, HUD_HEIGHT - 22)))
                game.meteor_warning = None
                game.next_meteor = game.time + 8
                game.record("meteor_spawn")
            elif not game.meteor_warning and game.time + 1e-9 >= game.next_meteor - .6 and not game.meteors:
                game.meteor_warning = (max(game.time + .6, game.next_meteor), game.rng.uniform(22, WIDTH - 22), 22)
                game.record("meteor_warning")
        if game.phase == "tutorial_rest":
            if game.time + 1e-9 < game.phase_until:
                return
            game.wave = WaveController(2, game.time, game.level_config.waves)
            game.phase = "tutorial_combat"
            game.next_meteor = game.time + 8
        enemy = game.wave.update(game.time, len(game.enemies), game.difficulty, game._entity_id + 1)
        if enemy:
            game.next_id()
            game.enemies.append(enemy)
            game.record("enemy_spawn", id=enemy.id, kind=enemy.kind, wave=game.wave.number)
        if not game.wave.queue and not game.enemies:
            game.record("wave_end", wave=game.wave.number)
            if game.wave.number == 1:
                game.phase = "tutorial_rest"
                game.phase_until = game.time + 3
            else:
                self.objective(game, "two_waves_survived")
                self.complete(game)

    def update(self, game):
        """Check the current step's goal once per sub-step.

        Each step has its own small handler, chosen from a dispatch table.
        """
        if self.transitioning or game.state != "playing":
            return
        if game.player.hp <= 0:
            game.state = "tutorial_retry"
            game.clear_battle_resources()
            return
        handler = {2: self.update_aim, 3: self.update_meteor, 4: self.update_health,
                   5: self.update_skill, 6: self.update_skill, 7: self.update_support,
                   8: self.update_combat}.get(self.step)
        if handler:
            handler(game)

    def update_aim(self, game):
        """Step 2: destroy three targets, aim at one, then release the fire button."""
        if game.enemies:
            self.aim_target = game.enemies[0].pos.copy()
        self.aim_seen |= (game.input.aim.distance_to(self.aim_origin) >= 80 and
                          game.input.aim.distance_to(self.aim_target) < 80)
        if self.progress < 3 and not game.enemies:
            self.spawn_target(game, "scout", ((480, 640, 800)[self.progress], 260))
        if self.progress >= 3 and not game.input.fire:
            if self.released_at is None:
                self.released_at = game.time
        else:
            self.released_at = None
        if (self.progress >= 3 and self.aim_seen and self.released_at is not None and
                game.time - self.released_at >= .4 and game.time - self.last_fire >= .4):
            self.objective(game, "release_fire")
            self.complete(game)

    def update_health(self, game):
        """Step 4: pick up a health capsule until health is full."""
        if self.progress and game.player.hp == 100:
            self.complete(game)
        else:
            self.supply(game, "health")

    def skill_targets(self):
        """Training target kind, positions and sway for the missile or arc step."""
        if self.step == 5:
            return "scout", ((480, 260), (800, 260)), True
        return "shooter", TUTORIAL_ARC_TARGETS, False

    def update_skill(self, game):
        """Steps 5 and 6: charge, activate and succeed with the special weapon.

        The step passes only after the weapon's 5 seconds end with a success;
        ending without one restarts the step.
        """
        kind = "missile" if self.step == 5 else "arc"
        if not self.skill_attempted:
            if game.weapons.charges[kind] < 3:
                self.supply(game, kind)
            else:
                self.fill_targets(game, *self.skill_targets())
        elif game.weapons.active == "bullet":
            if self.skill_success:
                self.objective(game, "weapon_restored")
                self.complete(game)
            else:
                self.retry(game, "tutorial_skill_retry")
        elif not self.skill_success:
            self.fill_targets(game, *self.skill_targets())

    def update_support(self, game):
        """Step 7: earn full energy on a heavy target, then run all five support rounds."""
        if self.support_ended:
            if self.support_hits and game.support.round_count == 5:
                self.complete(game)
            else:
                self.retry(game, "tutorial_support_retry")
        elif self.support_seen or (self.progress >= 5 and game.energy_units == 1000):
            self.fill_targets(game, "scout", ((480, 260), (640, 260), (800, 260)))
        elif not game.enemies:
            self.spawn_target(game, "heavy", (640, 260))

    def lines(self, game):
        """Return the instruction lines for the current step.

        Chosen from the real current state; key names are resolved at draw time so
        changes made in settings show immediately.
        """
        tr = game.text
        keys = {action: game.binding_name(action) for action in game.preferences.bindings}
        if self.step == 1:
            return [tr("tutorial_move", **keys), tr("tutorial_move_note")]
        if self.step == 2:
            return [tr("tutorial_shoot" if self.progress < 3 else
                       "tutorial_aim" if not self.aim_seen else "tutorial_release"),
                    tr("tutorial_targets", count=min(3, self.progress), total=3)]
        if self.step == 3:
            return [tr("tutorial_dodge"), tr("tutorial_dodges", count=self.progress)]
        if self.step == 4:
            return [tr("tutorial_health"), tr("tutorial_supply_types")]
        if self.step in (5, 6):
            kind = "missile" if self.step == 5 else "arc"
            key = "tutorial_charge" if game.weapons.charges[kind] < 3 and not self.skill_attempted else "tutorial_use_" + kind
            if self.skill_attempted and self.skill_success:
                key = "tutorial_wait_weapon"
            return [tr(key, weapon=tr(kind), binding=keys[kind]),
                    tr("tutorial_missile_note" if self.step == 5 else "tutorial_arc_note")]
        if self.step == 7:
            return [tr("tutorial_support_active" if game.support.active else
                       "tutorial_support_ready" if game.energy_units == 1000 and self.progress >= 5 else "tutorial_energy", binding=keys["support"]),
                    tr("tutorial_support_rounds", count=game.support.round_count) if self.support_seen else tr("tutorial_energy_note")]
        return [tr("tutorial_combat_note"), tr("tutorial_combat_wave", number=game.wave.number)]
