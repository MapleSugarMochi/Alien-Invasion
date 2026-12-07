"""Game controller: input handling, game rules and state transitions.

Game owns all world state and resolves every rule (movement, waves, damage,
scoring, weapons, support and win/lose). The renderer only reads this state,
so rules can be tested without a window.
"""
from dataclasses import dataclass, field
from functools import partial
import random

import pygame
from pygame import Vector2

from entities import Boss, Enemy, Meteor, Pickup, Player
from geometry import moving_hit
from localization import DEFAULT_LANGUAGE, TEXT, translate
from preferences import DEFAULT_BINDINGS, Preferences, key_name, valid_key
from weapons import ArcAttack, Missile, Projectile, SupportController, WeaponController
from settings import ARC_DPS, ARC_TICK, BOSS_SCORE, DIFFICULTIES, ENEMY_STATS, HEIGHT, HUD_HEIGHT, LEVEL_CONFIGS, LEVELS, TUTORIAL_DIFFICULTY, WIDTH
from waves import WaveController
from tutorial import TutorialController


@dataclass
class InputState:
    """Keys held, mouse aim and fire button, mapped through the key bindings."""
    keys: set[int] = field(default_factory=set)
    aim: Vector2 = field(default_factory=lambda: Vector2(640, 180))
    fire: bool = False
    bindings: dict = field(default_factory=lambda: DEFAULT_BINDINGS.copy())

    @property
    def movement(self) -> Vector2:
        """Movement direction from the bound keys, each axis -1, 0 or 1."""
        return Vector2(int(self.bindings["move_right"] in self.keys) - int(self.bindings["move_left"] in self.keys),
                       int(self.bindings["move_down"] in self.keys) - int(self.bindings["move_up"] in self.keys))

    @property
    def in_battle(self) -> bool:
        """True when the mouse is over the battle area (not the HUD)."""
        return 0 <= self.aim.x <= WIDTH and HUD_HEIGHT <= self.aim.y <= HEIGHT

    @property
    def display_aim(self):
        """Mouse aim clamped into the battle area."""
        return Vector2(max(0, min(WIDTH, self.aim.x)), max(HUD_HEIGHT, min(HEIGHT, self.aim.y)))

    def clear(self) -> None:
        """Release all keys and the fire button (on pause, focus loss, etc.)."""
        self.keys.clear()
        self.fire = False


class Game:
    """Owns the world state and applies every game rule.

    States: main_menu, level_select, settings, playing, paused, victory,
    defeat, tutorial_complete and tutorial_retry. A normal level runs the
    phases waves -> rest -> ... -> meteor_clear -> boss_warning -> boss_entry
    -> boss_fight.

    Args:
        difficulty: Difficulty id for real levels.
        seed: Optional random seed for reproducible runs.
        menu: Start on the main menu instead of in battle.
        language: Display language when no preferences are given.
        preferences: Shared Preferences object (kept across restarts).
        level: Level number 1-3; level 1 is the tutorial.
    """
    def __init__(self, difficulty="standard", seed=None, menu=False, language=DEFAULT_LANGUAGE, preferences=None, level=1) -> None:
        if language not in TEXT:
            raise ValueError(f"Unsupported language: {language}")
        if level not in LEVELS:
            raise ValueError(f"Unsupported level: {level}")
        self.preferences = preferences if preferences is not None else Preferences(language=language)
        self.running = True
        self.state = "main_menu" if menu else "playing"
        self.input = InputState(bindings=self.preferences.bindings)
        self.player = Player()
        self.enemies = []
        self.time = 0.0
        self.weapons = WeaponController()
        self.projectiles = []
        self.enemy_bullets = []
        self.meteors = []
        self.score = self.kills = 0
        self.effects = []
        self.difficulty = TUTORIAL_DIFFICULTY if level == 1 and not menu else DIFFICULTIES[difficulty]
        self.level = level
        self.level_config = LEVEL_CONFIGS[level]
        self.rng = random.Random(seed)
        self._entity_id = 0
        self.wave = WaveController(1, 0, self.level_config.waves)
        self.phase = "waves"
        self.phase_until = 0.0
        self.next_meteor = self.difficulty.meteor_interval
        self.meteor_warning = None
        self.next_drop = 7.0
        self.pickups = []
        self.journal = []
        self.boss = None
        self.selected_difficulty = difficulty
        self.hover = Vector2(-1, -1)
        self.commands = []
        # Targets linked by the arc beam on its latest tick (display and sound
        # read this), and fractional beam damage carried between ticks.
        self.arc_beam = []
        self.arc_carry = {}
        self.energy_units = 0
        self.support = SupportController()
        self.settings_return_state = "main_menu"
        self.editing_binding = None
        self.dragging_slider = None
        self.save_failed = False
        self.ui_time = 0.0
        self.sound_events = []
        # Display-only events for the renderer; never used by rules, the RNG or the journal.
        self.visual_events = []
        self.tutorial = TutorialController(self) if level == 1 and not menu else None

    @property
    def language(self):
        """Current display language (stored in preferences)."""
        return self.preferences.language

    @language.setter
    def language(self, value):
        self.preferences.language = value

    @property
    def sfx_volume(self):
        """Sound-effect volume 0-1 (stored in preferences)."""
        return self.preferences.sfx_volume

    @sfx_volume.setter
    def sfx_volume(self, value):
        self.preferences.sfx_volume = value

    @property
    def music_volume(self):
        """Music volume 0-1 (stored in preferences)."""
        return self.preferences.music_volume

    @music_volume.setter
    def music_volume(self, value):
        self.preferences.music_volume = value

    @property
    def targets(self):
        """Everything the player can damage: enemies plus the boss if alive."""
        return self.enemies + ([self.boss] if self.boss and self.boss.hp > 0 else [])

    def restart(self):
        """Reset the session and return to level select."""
        self.reset_session(self.selected_difficulty, menu=True)
        self.state = "level_select"

    def reset_session(self, difficulty, menu=False, level=None):
        """Rebuild all game state in place, keeping preferences."""
        preferences = self.preferences
        level = self.level if level is None else level
        self.support.cancel()
        self.__init__(difficulty, menu=menu, preferences=preferences, level=level)

    def start_session(self, difficulty, level=None):
        """Start a level with the chosen difficulty and log the start."""
        self.reset_session(difficulty, level=level)
        self.journal.insert(0, {"time": 0.0, "event": "session_start", "difficulty": difficulty, "level": self.level})

    def to_menu(self):
        """Reset the session and show the main menu."""
        self.reset_session(self.selected_difficulty, menu=True)

    def text(self, key, **values):
        """Translate a text key into the current language."""
        return translate(self.language, key, **values)

    def binding_name(self, action):
        """Readable name of the key bound to an action."""
        return key_name(self.preferences.bindings[action])

    def control_rows(self):
        """Rows of the key-binding table and their click areas.

        Mouse aim and left-click fire are fixed and listed for reference only.
        """
        rows = []
        for index, action in enumerate((*DEFAULT_BINDINGS, "aim", "fire")):
            label = self.binding_name(action) if action in DEFAULT_BINDINGS else self.text("mouse_move" if action == "aim" else "mouse_left")
            rows.append((action, self.text("action_" + action), label,
                         pygame.Rect(380, 170 + index * 38, 250, 38)))
        return rows

    def sliders(self):
        """Volume slider names and their click areas."""
        return [("sfx_volume", pygame.Rect(720, 325, 440, 24)),
                ("music_volume", pygame.Rect(720, 435, 440, 24))]

    def save_preferences(self):
        """Save preferences and remember whether saving failed."""
        self.save_failed = not self.preferences.save()

    def set_slider(self, attribute, x):
        """Set a volume from a mouse x position on its slider."""
        rect = next(rect for name, rect in self.sliders() if name == attribute)
        setattr(self, attribute, round(max(0, min(1, (x - rect.left) / rect.width)), 2))

    def open_settings(self):
        """Open settings from the menu, pause screen or level select."""
        if self.state not in ("main_menu", "paused", "level_select"):
            return
        self.settings_return_state = self.state
        self.state = "settings"
        self.input.clear()
        self.commands.clear()
        self.editing_binding = self.dragging_slider = None

    def close_settings(self):
        """Save and return to the screen that opened settings."""
        self.save_preferences()
        self.state = self.settings_return_state
        self.editing_binding = self.dragging_slider = None
        self.input.clear()

    def buttons(self):
        """Buttons for the current screen as (action, label, rect).

        Drawing and click detection use the same list, so hit areas can never
        drift away from what is shown.
        """
        options = {
            "main_menu": [("level_select", "start_game"), ("settings", "settings"), ("quit", "quit")],
            "level_select": [(f"level_{number}", "level_name") for number in LEVELS] +
                            [("easy", "easy"), ("standard", "standard"), ("hard", "hard"), ("menu", "menu")],
            "paused": [("resume", "resume"), ("restart", "restart"), ("settings", "settings"), ("menu", "menu")],
            "settings": [("language_en", "english"), ("language_zh-CN", "chinese"),
                         ("reset_keys", "reset_keys"), ("settings_back", "back")],
            "victory": [("restart", "play_again"), ("menu", "menu")],
            "defeat": [("restart", "retry"), ("menu", "menu")],
            "tutorial_complete": [("tutorial_level_2", "tutorial_go_level_2"),
                                  ("tutorial_restart", "tutorial_restart"), ("tutorial_levels", "tutorial_levels")],
            "tutorial_retry": [("tutorial_retry", "tutorial_retry_button"),
                               ("tutorial_restart", "tutorial_restart"), ("tutorial_levels", "tutorial_levels")],
        }.get(self.state, [])
        if self.state == "playing" and self.tutorial and not self.tutorial.transitioning:
            options = [("tutorial_settings", "settings")]
            if self.tutorial.step == 1:
                options.insert(0, ("tutorial_continue", "tutorial_continue"))
        if self.state == "level_select":
            rects = [pygame.Rect(100 + i * 370, 190, 340, 310) for i in range(len(LEVELS))]
            rects += [pygame.Rect(390 + i * 170, 545, 150, 48) for i in range(3)]
            rects += [pygame.Rect(440, 625, 400, 48)]
        elif self.state == "playing" and self.tutorial:
            rects = [pygame.Rect(1020, 120 + i * 54, 220, 44) for i in range(len(options))]
        elif self.state == "settings":
            rects = [pygame.Rect(700, 205, 230, 48), pygame.Rect(950, 205, 230, 48),
                     pygame.Rect(80, 625, 250, 48), pygame.Rect(920, 625, 280, 48)]
        else:
            rects = [pygame.Rect(440, 380 + i * 65, 400, 48) for i in range(len(options))]
        buttons = [(action, self.text(key, number=int(action.removeprefix("level_")))
                    if key == "level_name" else self.text(key), rect)
                   for (action, key), rect in zip(options, rects)]
        return buttons

    def menu_action(self, action):
        """Carry out a button action for the current screen.

        Actions are looked up in dispatch tables instead of a long if/elif
        chain. Each handler checks that its action is valid on the current
        screen, so a stale click can never change an unrelated state.
        """
        if action.startswith("tutorial_"):
            self._tutorial_action(action)
            return
        handler = self._menu_handlers().get(action)
        if handler:
            handler()
        elif self.state == "settings":
            self._settings_action(action)

    def _menu_handlers(self):
        """Map general button actions to their handlers."""
        handlers = {
            "level_select": self._open_level_select,
            "resume": self.resume,
            "restart": self.restart,
            "menu": self.to_menu,
            "quit": self._quit,
            "settings": self.open_settings,
        }
        handlers.update({difficulty: partial(self._choose_difficulty, difficulty) for difficulty in DIFFICULTIES})
        handlers.update({f"level_{number}": partial(self._enter_level, number) for number in LEVELS})
        return handlers

    def _open_level_select(self):
        """Go from the main menu to level select."""
        if self.state == "main_menu":
            self.state = "level_select"

    def _choose_difficulty(self, difficulty):
        """Select a difficulty on the level select screen."""
        if self.state == "level_select":
            self.selected_difficulty = difficulty

    def _enter_level(self, number):
        """Start a level from the level select screen."""
        if self.state == "level_select":
            self.start_session(self.selected_difficulty, number)

    def _quit(self):
        """Save preferences and stop the main loop."""
        self.save_preferences()
        self.running = False
        self.clear_battle_resources()

    def _settings_action(self, action):
        """Handle language, reset and back buttons on the settings screen."""
        if action in ("language_en", "language_zh-CN"):
            self.language = action.removeprefix("language_")
        elif action == "settings_back":
            self.close_settings()
            return
        elif action == "reset_keys":
            self.preferences.reset_keys()
        else:
            return
        self.editing_binding = None
        self.dragging_slider = None
        self.save_preferences()

    def _tutorial_action(self, action):
        """Handle tutorial buttons; each is valid only on certain screens."""
        if not self.tutorial:
            return
        ended = ("tutorial_retry", "tutorial_complete")
        handlers = {
            "tutorial_continue": (("playing",), lambda: self.tutorial.continue_intro(self)),
            "tutorial_settings": (("playing",), self._tutorial_settings),
            "tutorial_retry": (("tutorial_retry",), lambda: self.tutorial.retry(self, "tutorial_reset")),
            "tutorial_restart": (ended, lambda: self.start_session(self.selected_difficulty, 1)),
            "tutorial_level_2": (ended, lambda: self._leave_tutorial(2)),
            "tutorial_levels": (ended, lambda: self._leave_tutorial(1)),
        }
        states, handler = handlers.get(action, ((), None))
        if self.state in states:
            handler()

    def _tutorial_settings(self):
        """Pause the tutorial and open settings."""
        self.pause()
        self.open_settings()

    def _leave_tutorial(self, selected_level):
        """Return to level select with the given level highlighted."""
        self.reset_session(self.selected_difficulty, menu=True, level=selected_level)
        self.state = "level_select"

    def finish(self, result):
        """End the battle with "victory", "defeat" or "tutorial_complete"."""
        self.state = result
        self.clear_battle_resources()
        self.record(result, score=self.score, kills=self.kills)

    def clear_battle_resources(self):
        """Drop input, pickups, warnings, support and energy when a battle ends."""
        self.input.clear()
        self.commands.clear()
        self.pickups.clear()
        self.meteor_warning = None
        self.support.cancel()
        self.energy_units = 0
        self.arc_beam = []

    def next_id(self):
        """Return a new unique entity id."""
        self._entity_id += 1
        return self._entity_id

    def visual(self, kind, pos, **data):
        """Queue a display-only event for the renderer (never affects rules)."""
        self.visual_events.append({"kind": kind, "time": self.time, "pos": Vector2(pos), **data})
        if len(self.visual_events) > 256:
            del self.visual_events[:-256]

    def record(self, name, **data):
        """Append a timestamped event to the journal used by tests and tools."""
        self.journal.append({"time": round(self.time, 6), "event": name, **data})

    def pause(self):
        """Pause the battle and release all input."""
        self.state = "paused"
        self.input.clear()
        self.commands.clear()

    def resume(self):
        """Resume the battle; the fire button must be pressed again."""
        self.state = "playing"
        self.input.clear()
        self.commands.clear()

    def activate_commands(self):
        """Apply the Q/E/X presses collected this frame.

        Support is handled first so that a key shared by several actions still
        follows the weapon exclusivity and energy rules.
        """
        for command in sorted(self.commands, key=lambda c: c != "support"):
            if command == "support":
                self.try_support()
            elif self.weapons.try_activate(command, self.time):
                self.record("weapon_activate", kind=command)
                if self.tutorial:
                    self.tutorial.on_activation(self, command)
        self.commands.clear()

    def handle_events(self, events) -> None:
        """Translate pygame events into state changes for the current screen.

        Events are routed by type here, then by screen in the handlers below
        (menus, settings, battle and pause), so each screen's input rules sit
        in one small method.
        """
        for event in events:
            if event.type == pygame.QUIT:
                self.menu_action("quit")
            elif event.type == pygame.KEYDOWN:
                if not getattr(event, "repeat", False):
                    self._on_key_down(event.key)
            elif event.type == pygame.KEYUP:
                self.input.keys.discard(event.key)
            elif event.type == pygame.MOUSEMOTION:
                self._on_mouse_motion(event.pos)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self._on_mouse_down(event.pos)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self._on_mouse_up(event.pos)
            elif event.type == pygame.WINDOWFOCUSLOST:
                self._on_focus_lost()

    def _on_key_down(self, key):
        """Send a fresh key press to the current screen's handler."""
        if self.state == "settings":
            self._settings_key(key)
        elif self.state == "playing":
            self._battle_key(key)
        elif self.state == "paused":
            if key == self.preferences.bindings["pause"]:
                self.resume()
        else:
            self._menu_key(key)

    def _settings_key(self, key):
        """Bind the pressed key while rebinding; otherwise Escape leaves settings."""
        if self.editing_binding is not None and valid_key(key):
            self.preferences.bindings[self.editing_binding] = key
            self.editing_binding = None
            self.save_preferences()
        elif self.editing_binding is None and key == pygame.K_ESCAPE:
            self.close_settings()

    def _battle_key(self, key):
        """Track held keys and queue Q/E/X; the pause key applies them, then pauses."""
        fresh = key not in self.input.keys
        self.input.keys.add(key)
        if not fresh:
            return
        for action in ("missile", "arc", "support"):
            if key == self.preferences.bindings[action]:
                self.commands.append(action)
        if key == self.preferences.bindings["pause"]:
            self.activate_commands()
            self.pause()

    def _menu_key(self, key):
        """Keyboard shortcuts on the main menu, level select and result screens."""
        if self.state == "main_menu" and key == pygame.K_RETURN:
            self.menu_action("level_select")
        elif self.state == "level_select":
            if key in (pygame.K_1, pygame.K_2, pygame.K_3):
                self.menu_action(f"level_{key - pygame.K_1 + 1}")
            elif key == pygame.K_RETURN:
                self.menu_action(f"level_{self.level}")
            elif key == pygame.K_ESCAPE:
                self.to_menu()
        elif key == pygame.K_r:
            if self.state in ("defeat", "victory"):
                self.restart()
            elif self.state == "tutorial_retry":
                self.menu_action("tutorial_retry")

    def _on_mouse_motion(self, pos):
        """Move the aim and hover point, and drag a volume slider if one is held."""
        self.input.aim.update(pos)
        self.hover.update(pos)
        if self.state == "settings" and self.dragging_slider:
            self.set_slider(self.dragging_slider, pos[0])

    def _on_mouse_down(self, pos):
        """Left click: fire in battle, otherwise press settings controls or buttons."""
        if self.state == "playing":
            self._battle_click(pos)
        elif not (self.state == "settings" and self._settings_click(pos)):
            self._click_button(pos)

    def _battle_click(self, pos):
        """Press an on-screen tutorial button, or start firing."""
        button = next((action for action, _, rect in self.buttons() if rect.collidepoint(pos)), None)
        if button:
            self.menu_action(button)
        elif not self.tutorial or not self.tutorial.transitioning:
            self.input.fire = True
            self.input.aim.update(pos)

    def _settings_click(self, pos):
        """Start rebinding a key or dragging a slider.

        Returns:
            True if the click was used by the key table or a slider.
        """
        self.editing_binding = None
        for action, _, _, rect in self.control_rows():
            if action in DEFAULT_BINDINGS and rect.collidepoint(pos):
                self.editing_binding = action
                break
        if self.editing_binding is not None:
            return True
        for attribute, rect in self.sliders():
            if rect.inflate(24, 24).collidepoint(pos):
                self.dragging_slider = attribute
                self.set_slider(attribute, pos[0])
                break
        return bool(self.dragging_slider)

    def _click_button(self, pos):
        """Run the action of the button under the mouse, if any."""
        for action, _, rect in self.buttons():
            if rect.collidepoint(pos):
                self.menu_action(action)
                break

    def _on_mouse_up(self, pos):
        """Stop firing and finish any slider drag."""
        self.input.fire = False
        if self.dragging_slider:
            self.set_slider(self.dragging_slider, pos[0])
            self.dragging_slider = None
            self.save_preferences()

    def _on_focus_lost(self):
        """Pause the battle and drop all input when the window loses focus."""
        if self.state == "playing":
            self.pause()
        if self.dragging_slider:
            self.dragging_slider = None
            self.save_preferences()
        self.editing_binding = None
        self.input.clear()

    def update(self, dt: float) -> None:
        """Advance the game by one frame.

        The frame is split into sub-steps of at most 1/60 s, and further at every
        scheduled deadline (next spawn, next shot, support round, weapon expiry,
        boss attack ...). Each event therefore happens at its exact time whatever
        the frame rate. Victory and defeat are judged once at the end of the frame.
        """
        self.ui_time += max(0, dt)
        if self.tutorial and self.tutorial.transitioning and self.state != "playing":
            # Settings animations keep using UI time, but a tutorial transition must
            # pause just like the battle.
            self.tutorial.transition_until += max(0, dt)
        if not self.running or self.state != "playing":
            return
        if self.tutorial and self.tutorial.transitioning:
            self.tutorial.advance_transition(self)
            return
        self.weapons.expire(self.time)
        self.expire_support()
        # Apply X before damage in the same instant so support that has just
        # started does not receive energy from this frame.
        self.activate_commands()
        self.timed_events()
        if self.tutorial and (self.tutorial.transitioning or self.state != "playing"):
            return
        self.update_support()
        self.fire_weapon()
        # Deadline scheduling: consume the whole frame in small steps, cutting a step
        # short at the next scheduled event. Win/lose is judged once at the end.
        remaining = dt
        while remaining > 1e-9:
            step = self._step_length(remaining)
            self._step(step)
            remaining -= step
            if self.tutorial and (self.tutorial.transitioning or self.state != "playing"):
                break
        self._judge_result()

    def _deadlines(self):
        """Game times of every upcoming scheduled event that a step must not skip."""
        deadlines = [self.next_drop]
        deadlines += self.support.deadlines()
        if self.weapons.active != "bullet":
            deadlines.append(self.weapons.active_until)
        if self.phase in ("waves", "rest"):
            deadlines += [self.next_meteor - .6, self.next_meteor]
        if self.phase == "waves":
            if self.wave.queue and len(self.enemies) < self.difficulty.enemy_cap:
                deadlines.append(self.wave.next_spawn)
        if self.phase == "rest":
            deadlines.append(self.phase_until)
        if self.phase == "boss_warning":
            deadlines.append(self.phase_until)
        if self.boss:
            deadlines += [self.boss.next_round, self.boss.transition_until] + self.boss.burst
        deadlines += [enemy.next_shot for enemy in self.enemies if enemy.kind != "scout"]
        return deadlines

    def _step_length(self, remaining):
        """Length of the next sub-step: at most 1/60 s, ending at the next deadline.

        The weapon cooldown counts as a deadline while the fire button is held,
        so shots leave at exactly their interval.
        """
        step = min(remaining, 1 / 60)
        if self.input.fire and self.input.in_battle and self.weapons.ready_at > self.time + 1e-9:
            step = min(step, self.weapons.ready_at - self.time)
        for deadline in self._deadlines():
            if deadline > self.time + 1e-9:
                step = min(step, deadline - self.time)
        return step

    def _judge_result(self):
        """Decide defeat or victory once, after the whole frame has run."""
        if self.player.hp <= 0:
            if self.tutorial:
                self.tutorial.update(self)
            else:
                self.finish("defeat")
        elif self.boss and self.boss.hp <= 0:
            self.finish("victory")

    def _step(self, dt):
        self.time += dt
        self.weapons.expire(self.time)
        # Support covers [start, end): clear it at its deadline first, so damage at
        # that same instant earns energy normally.
        self.expire_support()
        self.player.update(dt, self.input.movement, self.input.display_aim)
        for enemy in self.enemies:
            for direction in enemy.update(dt, self.time, self.player.pos):
                self.enemy_bullets.append(Projectile(enemy.pos.copy(), direction * enemy.bullet_speed,
                                                     enemy.bullet_damage, 4, "enemy", float("inf")))
        if self.boss:
            for direction in self.boss.update(dt, self.time, self.player.pos):
                self.enemy_bullets.append(Projectile(self.boss.pos.copy(), direction * 240 * self.difficulty.bullet_speed,
                                                     self.difficulty.hit(15), 4, "enemy", float("inf")))
            if not self.boss.entering:
                self.phase = "boss_fight"
        for meteor in self.meteors:
            meteor.update(dt)
        self.update_support()
        for projectile in self.projectiles:
            self.resolve_projectile(projectile, dt, self.targets + self.meteors)
        for projectile in self.enemy_bullets:
            self.resolve_projectile(projectile, dt, self.meteors + [self.player])
        self.contacts()
        for enemy in self.enemies:
            if enemy.gone and enemy.hp > 0:
                self.record("enemy_left", id=enemy.id, kind=enemy.kind)
        self.enemies = [e for e in self.enemies if e.hp > 0 and not e.gone]
        self.meteors = [m for m in self.meteors if m.hp > 0 and m.pos.y - m.radius <= HEIGHT
                        and -m.radius <= m.pos.x <= WIDTH + m.radius]
        for pickup in self.pickups:
            pickup.update(dt)
            if not pickup.expired(self.time) and self.player.pos.distance_to(pickup.pos) <= self.player.radius + pickup.radius:
                if self.collect(pickup):
                    self.record("pickup", kind=pickup.kind)
                    self.sound_events.append("pickup")
        self.pickups = [p for p in self.pickups if not p.expired(self.time)]
        self.projectiles = [p for p in self.projectiles if p.alive]
        self.enemy_bullets = [p for p in self.enemy_bullets if p.alive]
        self.effects = [e for e in self.effects if e[0] > self.time]
        self.timed_events()
        self.fire_weapon()

    def timed_events(self):
        """Run time-based rules: supply drops, meteors, waves, rests and boss arrival."""
        if self.tutorial:
            self.tutorial.update(self)
            return
        if self.player.hp <= 0 or (self.boss and self.boss.hp <= 0):
            return
        if self.time + 1e-9 >= self.next_drop:
            self.drop_supply()
        if self.phase in ("waves", "rest"):
            if self.meteor_warning is None and self.time + 1e-9 >= self.next_meteor - .6:
                if len(self.meteors) < self.difficulty.meteor_cap:
                    radius = self.rng.choice((22, 36))
                    self.meteor_warning = (self.next_meteor, self.rng.uniform(radius, WIDTH - radius), radius)
                    self.record("meteor_warning")
                else:
                    self.next_meteor = self.time + self.difficulty.meteor_interval + .6
            if self.meteor_warning and self.time + 1e-9 >= self.meteor_warning[0]:
                _, x, radius = self.meteor_warning
                self.meteors.append(Meteor(self.next_id(), Vector2(x, HUD_HEIGHT - radius), radius,
                                           40 if radius == 22 else 80,
                                           Vector2(self.rng.uniform(-35, 35), self.rng.uniform(100, 140))))
                self.record("meteor_spawn")
                self.meteor_warning = None
                self.next_meteor = self.time + self.difficulty.meteor_interval
        if self.phase == "rest" and self.time + 1e-9 >= self.phase_until:
            self.phase = "waves"
            self.wave = WaveController(self.wave.number + 1, self.time, self.level_config.waves)
        if self.phase == "waves":
            enemy = self.wave.update(self.time, len(self.enemies), self.difficulty, self._entity_id + 1)
            if enemy:
                self.next_id()
                self.enemies.append(enemy)
                self.record("enemy_spawn", id=enemy.id, kind=enemy.kind, wave=self.wave.number)
            if not self.wave.queue and not self.enemies:
                self.record("wave_end", wave=self.wave.number)
                self.phase = "rest" if self.wave.number < 12 else "meteor_clear"
                self.phase_until = self.time + 3
                if self.wave.number == 12:
                    self.meteor_warning = None
        if self.phase == "meteor_clear" and not self.meteors:
            self.phase = "boss_warning"
            self.phase_until = self.time + 1.5
            self.record("boss_warning")
        if self.phase == "boss_warning" and self.time + 1e-9 >= self.phase_until:
            self.boss = Boss(self.next_id(), self.difficulty, base_hp=self.level_config.boss_base_hp)
            self.phase = "boss_entry"
            self.record("boss_spawn")

    def drop_supply(self):
        """Drop one random supply (health, missile or arc) at the top every 7 s.

        The tutorial's combat step and the real levels share this rule and use the
        random generator in the same order.
        """
        x = self.rng.uniform(48, 1232)
        if self.player.pos.distance_to(Vector2(x, 78)) <= 28:
            x = 48 if self.player.pos.x > 640 else 1232
        kind = self.rng.choice(("health", "missile", "arc"))
        self.pickups.append(Pickup(self.next_id(), Vector2(x, 78), self.time, kind))
        self.record("drop", kind=kind)
        self.next_drop += 7

    def fire_weapon(self):
        """Fire the active weapon while the button is held over the battle area."""
        if self.tutorial and (self.tutorial.transitioning or self.tutorial.step == 1 or self.state != "playing"):
            self.arc_beam = []
            return
        firing = (self.player.hp > 0 and not (self.boss and self.boss.hp <= 0)
                  and self.input.fire and self.input.in_battle)
        if not (firing and self.weapons.active == "arc"):
            self.arc_beam = []
        if not firing:
            return
        projectile = self.weapons.try_fire(self.time, self.player, self.input.display_aim,
                                           self.targets + self.meteors)
        if not projectile:
            return
        if self.tutorial:
            self.tutorial.last_fire = self.time
        if isinstance(projectile, ArcAttack):
            self.fire_arc(projectile.targets)
            return
        self.sound_events.append(self.weapons.active)
        self.visual("shot", self.player.pos + self.player.direction * 26,
                    direction=self.player.direction.copy(), weapon=self.weapons.active)
        self.projectiles.append(projectile)

    def fire_arc(self, targets):
        """Apply one tick of the continuous arc beam.

        Damage is per second (ARC_DPS for the 1st, 2nd and 3rd target). Each
        tick adds dps * ARC_TICK to a per-target carry and applies only the whole
        points, so integer health still receives the exact damage per second.
        """
        if targets and not self.arc_beam:
            self.sound_events.append("arc")
        self.arc_beam = list(targets)
        if self.tutorial:
            self.tutorial.on_arc(self, targets)
        linked = {target.id for target in targets}
        self.arc_carry = {key: value for key, value in self.arc_carry.items() if key in linked}
        for target, dps in zip(targets, ARC_DPS):
            carry = self.arc_carry.get(target.id, 0.0) + dps * ARC_TICK
            whole = int(carry + 1e-9)
            if whole:
                self.apply_damage(target, whole, "arc")
            self.arc_carry[target.id] = carry - whole

    def try_support(self):
        """Start fire support if energy is full and none is running.

        Returns:
            True if support started.
        """
        if self.tutorial and self.tutorial.step == 7 and self.tutorial.progress < 5:
            self.support.failed_until = self.time + .3
            return False
        if self.energy_units < 1000 or self.support.active:
            self.support.failed_until = self.time + .3
            return False
        self.energy_units = 0
        self.support.start(self.time)
        self.record("support_start")
        if self.tutorial and self.tutorial.step == 7:
            self.tutorial.support_seen = True
            self.tutorial.objective(self, "support_started")
        return True

    def expire_support(self):
        """End support at its deadline and empty the energy bar."""
        if self.support.expire(self.time):
            self.energy_units = 0
            self.record("support_end")
            if self.tutorial and self.tutorial.step == 7:
                self.tutorial.support_ended = True

    def update_support(self):
        """Apply support events: lock sounds, and damage on hit.

        A hit destroys a regular enemy outright and takes 10% of the boss's maximum
        health.
        """
        for event, number, ids in self.support.update(self.time, self.targets, self.input.display_aim):
            self.record("support_" + event, round=number, targets=ids)
            if event == "hit":
                if ids:
                    self.sound_events.append("support")
                targets = {t.id: t for t in self.targets}
                for target_id in ids:
                    target = targets.get(target_id)
                    if target and target.damageable and target.on_screen:
                        amount = target.max_hp // 10 if isinstance(target, Boss) else target.hp
                        self.apply_damage(target, amount, "support")
                        self.effects.append((self.time + .4, target.pos.copy(), 45))
            elif event == "round" and ids:
                self.sound_events.append("lock")
        if self.support.active:
            self.energy_units = 0

    def collect(self, pickup):
        """Apply a pickup if it would have an effect.

        Full health or three full charges leave the pickup in place.

        Returns:
            True if the pickup was used.
        """
        if pickup.kind == "health":
            if self.player.hp >= 100:
                return False
            self.player.hp = min(100, self.player.hp + 25)
        else:
            if self.weapons.charges[pickup.kind] >= 3:
                return False
            self.weapons.charges[pickup.kind] += 1
        pickup.consumed = True
        self.visual("pickup", pickup.pos, item=pickup.kind)
        if self.tutorial:
            self.tutorial.on_pickup(self, pickup)
        return True

    def resolve_projectile(self, projectile, dt, targets):
        """Move a projectile for one step and resolve its first hit.

        Uses swept collision against every target's motion during the step, so the
        earliest contact wins even at high speed. Missiles also deal splash damage
        to everything within 70 px of the blast.
        """
        if not projectile.alive or not (0 <= projectile.pos.x <= WIDTH and 0 <= projectile.pos.y <= HEIGHT):
            projectile.alive = False
            return
        if isinstance(projectile, Missile):
            projectile.turn(dt, self.targets, self.input.display_aim)
        start, end, fraction, expired = projectile.advance(dt)
        hits = []
        for target in targets:
            if target.hp <= 0 or (isinstance(target, (Enemy, Boss)) and not target.damageable):
                continue
            target_end = target.previous.lerp(target.pos, fraction)
            hit = moving_hit(start, end, target.previous, target_end, target.radius + projectile.radius)
            if hit is not None:
                # Earliest contact wins. At equal times a meteor absorbs an enemy bullet
                # first; stable ids decide any other tie.
                hits.append((hit, getattr(target, "id", 10**9), target))
        if hits:
            t, _, target = min(hits, key=lambda item: (item[0], item[1]))
            projectile.pos = start.lerp(end, t)
            projectile.alive = False
            if projectile.source == "enemy":
                if target is self.player:
                    self.damage_player(projectile.damage)
            else:
                self.apply_damage(target, projectile.damage, projectile.source)
                if isinstance(projectile, Missile):
                    self.sound_events.append("explosion")
                    # The direct target takes the hit only once; others take splash
                    # damage if their circle overlaps the blast circle.
                    for other in self.targets + self.meteors:
                        if other is not target and other.pos.distance_to(projectile.pos) <= 70 + other.radius:
                            self.apply_damage(other, 20, "missile_splash")
                    self.effects.append((self.time + .35, projectile.pos.copy(), 70))
            self.effects.append((self.time + .18, projectile.pos.copy(), 12))
        elif expired:
            projectile.alive = False

    def apply_damage(self, target, amount, source):
        """The single place where damage is applied (unified damage resolution).

        Clamps damage to the remaining hit points, grants battle energy for
        player-weapon damage, triggers boss phase changes and finalizes kills.

        Returns:
            The damage actually dealt.
        """
        if not target.damageable:
            return 0
        actual = min(target.hp, max(1, int(amount)))
        target.hp -= actual
        if isinstance(target, (Enemy, Boss)):
            self.visual("hit", target.pos, id=target.id, source=source)
        elif isinstance(target, Meteor) and target.hp == 0:
            self.visual("meteor_break", target.pos, radius=target.radius)
        if isinstance(target, (Enemy, Boss)) and not self.support.active and source in ("bullet", "missile", "missile_splash", "arc"):
            self.energy_units = min(1000, self.energy_units + actual)
        if isinstance(target, Boss) and target.sync_phase(self.time):
            self.record("boss_transition", hp=target.hp)
            self.visual("boss_phase", target.pos)
            self.sound_events.append("phase")
        if isinstance(target, (Enemy, Boss)) and target.hp == 0:
            self.finalize_kill(target, source)
        return actual

    def finalize_kill(self, target, source="bullet"):
        """Award score, kill count and energy once per destroyed enemy."""
        if target.settled:
            return
        target.settled = True
        stats = ENEMY_STATS.get(target.kind)  # None for the boss
        self.score += stats.score if stats else BOSS_SCORE
        self.kills += 1
        if not self.support.active:
            self.energy_units = min(1000, self.energy_units + (stats.energy if stats else 0))
        self.record("kill", id=target.id, kind=target.kind)
        self.visual("kill", target.pos, id=target.id, enemy=target.kind, radius=target.radius)
        if self.tutorial and isinstance(target, Enemy):
            self.tutorial.on_kill(self, target, source)

    def damage_player(self, amount):
        """Damage the player unless invulnerable; starts 0.8 s of invulnerability.

        Returns:
            True if the damage was applied.
        """
        if self.time + 1e-9 < self.player.invulnerable_until or self.player.hp <= 0:
            return False
        self.player.hp = max(0, self.player.hp - int(amount))
        self.player.invulnerable_until = self.time + .8
        self.sound_events.append("hurt")
        self.visual("hurt", self.player.pos)
        return True

    def contacts(self):
        """Resolve ship-to-ship and ship-to-meteor contact.

        Contact damages the player, destroys a regular enemy, and pushes the
        player out so contact cannot repeat every frame.
        """
        for target in self.targets + self.meteors:
            if target.hp <= 0:
                continue
            difference = self.player.pos - target.pos
            minimum = self.player.radius + target.radius
            if difference.length_squared() > minimum * minimum:
                continue
            accepted = self.damage_player(self.difficulty.hit(25 if isinstance(target, Meteor) else 20))
            if accepted and self.tutorial and self.tutorial.step == 3 and target is self.tutorial.meteor:
                self.tutorial.meteor_contact = True
            if accepted and isinstance(target, Enemy):
                self.apply_damage(target, target.hp, "contact")
            direction = difference.normalize() if difference.length_squared() else Vector2(0, 1)
            self.player.pos += direction * max(32, minimum - difference.length() + .01)
            self.player.clamp()

