"""Game objects: player, enemies, meteors, pickups and the boss.

Entities keep only their own state and movement rules. They do not import the
Game controller or the renderer; damage, scoring and spawning are resolved in
game.py.
"""
from dataclasses import dataclass, field
import math

from pygame import Vector2

from settings import ENEMY_STATS, HEIGHT, HUD_HEIGHT, PLAYER_HP, PLAYER_RADIUS, PLAYER_SPEED, WIDTH


@dataclass
class Player:
    """The player's ship (the textbook's Ship class).

    Attributes:
        pos: Current center position.
        direction: Unit vector the ship faces; bullets leave along it.
        hp: Remaining health, 0-100.
        radius: Collision radius, smaller than the sprite on purpose.
        invulnerable_until: Game time until which new damage is ignored.
        previous: Position at the start of the last step, for swept collision.
    """
    pos: Vector2 = field(default_factory=lambda: Vector2(640, 392))
    direction: Vector2 = field(default_factory=lambda: Vector2(0, -1))
    hp: int = PLAYER_HP
    radius: int = PLAYER_RADIUS
    invulnerable_until: float = 0.0
    previous: Vector2 = field(default_factory=lambda: Vector2(640, 392))

    def update(self, dt: float, movement: Vector2, aim: Vector2) -> None:
        """Move by keyboard input and turn to face the mouse aim.

        Args:
            dt: Step length in seconds.
            movement: Raw input vector; normalized so diagonals are not faster.
            aim: Aim point in screen coordinates.
        """
        self.previous = self.pos.copy()
        if movement.length_squared():
            self.pos += movement.normalize() * PLAYER_SPEED * dt
        self.clamp()
        facing = aim - self.pos
        if facing.length_squared():
            self.direction = facing.normalize()

    def clamp(self) -> None:
        """Keep the ship inside the battle area below the HUD."""
        self.pos.x = max(self.radius, min(WIDTH - self.radius, self.pos.x))
        self.pos.y = max(HUD_HEIGHT + self.radius, min(HEIGHT - self.radius, self.pos.y))


@dataclass
class Enemy:
    """A regular alien ship (the textbook's Alien class).

    Three kinds share this class and differ by stats and movement:
    scouts fly straight, diagonally or in a sway and leave; shooters and heavies
    stop near the top, patrol for a while, fire at the player, then leave.
    Tutorial training targets reuse the class with `training` set.
    """
    id: int
    pos: Vector2
    radius: int = 16
    hp: int = 20
    kind: str = "scout"
    settled: bool = False
    previous: Vector2 = field(init=False)
    speed: float = 180
    route: str = "straight"
    born_at: float = 0
    age: float = 0
    entered: bool = False
    mode: str = "entering"
    hold_until: float = 0
    next_shot: float = float("inf")
    fire_interval: float = float("inf")
    bullet_speed: float = 0
    bullet_damage: int = 0
    horizontal: int = 1
    origin_x: float = field(init=False)
    side_entry: int = 0
    training: bool = False
    training_sway: bool = False

    def __post_init__(self) -> None:
        self.previous = self.pos.copy()
        self.origin_x = self.pos.x

    @property
    def damageable(self) -> bool:
        """True while the enemy can still take damage."""
        return self.hp > 0

    @property
    def on_screen(self):
        """True when the center is inside the battle area (below the HUD)."""
        return 0 <= self.pos.x <= WIDTH and HUD_HEIGHT <= self.pos.y <= HEIGHT

    @property
    def gone(self):
        """True once an enemy that entered the screen has flown off it."""
        return self.entered and not (-self.radius <= self.pos.x <= WIDTH + self.radius
                                    and self.pos.y <= HEIGHT + self.radius)

    def update(self, dt, now, player_pos):
        """Advance movement for one step and report any shots fired.

        Args:
            dt: Step length in seconds.
            now: Current game time.
            player_pos: Player position used to aim shots.

        Returns:
            A list of unit direction vectors, one per bullet to spawn
            (one for shooters, a three-way spread for heavies).
        """
        self.previous = self.pos.copy()
        self.age += dt
        if self.training:
            # Training targets keep real damage and collision but never fire or leave;
            # missile targets sway slightly so the homing is visible.
            if self.training_sway:
                self.pos.x = self.origin_x + 40 * math.sin(self.age)
            return []
        shots = []
        if self.side_entry and self.mode == "entering" and self.kind != "scout":
            destination = Vector2(240 if self.side_entry == 1 else 1040,
                                  180 if self.kind == "shooter" else 150)
            delta = destination - self.pos
            if delta.length() <= self.speed * dt:
                self.pos = destination
                self.begin_hold(now)
            else:
                self.pos += delta.normalize() * self.speed * dt
        elif self.kind == "scout":
            if self.side_entry:
                self.pos += Vector2(self.side_entry, 1).normalize() * self.speed * dt
            elif self.route in ("diagonal_left", "diagonal_right"):
                angle = -25 if self.route == "diagonal_left" else 25
                self.pos += Vector2(0, 1).rotate(angle) * self.speed * dt
            else:
                self.pos.y += self.speed * dt
                if self.route == "sway":
                    self.pos.x = self.origin_x + 70 * math.sin(self.age * math.pi)
        elif self.mode == "entering":
            stop = 180 if self.kind == "shooter" else 150
            self.pos.y = min(stop, self.pos.y + self.speed * dt)
            if self.pos.y >= stop:
                self.begin_hold(now)
        elif self.mode == "holding" and now < self.hold_until:
            if self.kind == "shooter":
                self.pos.x += self.horizontal * self.speed * dt
                if self.pos.x >= 1160 or self.pos.x <= 120:
                    self.pos.x = max(120, min(1160, self.pos.x))
                    self.horizontal *= -1
            else:
                self.pos.x = self.origin_x + 60 * math.sin((now - self.hold_until + 10) * math.pi / 2)
        else:
            self.mode = "leaving"
            self.pos.y += self.speed * dt
        if self.on_screen:
            self.entered = True
        if self.kind != "scout" and self.on_screen and now + 1e-9 >= self.born_at + .5 and now + 1e-9 >= self.next_shot:
            direction = player_pos - self.pos
            if direction.length_squared():
                direction = direction.normalize()
                shots = [direction.rotate(angle) for angle in ((-20, 0, 20) if self.kind == "heavy" else (0,))]
                self.next_shot = now + self.fire_interval
        return shots

    def begin_hold(self, now):
        """Switch from entering to holding and start the hold timer."""
        self.mode = "holding"
        self.hold_until = now + (8 if self.kind == "shooter" else 10)
        self.origin_x = self.pos.x

    @classmethod
    def create(cls, entity_id, kind, pos, difficulty, now, route="straight", side=0):
        """Build an enemy of the given kind with difficulty-scaled stats.

        Args:
            entity_id: Stable unique id.
            kind: "scout", "shooter" or "heavy".
            pos: Spawn position.
            difficulty: Difficulty whose multipliers are applied.
            now: Current game time (first shot comes 0.5 s later).
            route: Scout route name.
            side: 0 for top entry, 1 or -1 for side entry.

        Returns:
            The new Enemy.
        """
        stats = ENEMY_STATS[kind]
        enemy = cls(entity_id, Vector2(pos), stats.radius, difficulty.hp(stats.hp), kind)
        enemy.speed = stats.speed * difficulty.movement
        enemy.fire_interval = (stats.fire_interval * difficulty.fire_interval
                               if stats.fire_interval else float("inf"))
        enemy.bullet_speed = stats.bullet_speed * difficulty.bullet_speed
        enemy.bullet_damage = difficulty.hit(stats.bullet_damage) if stats.bullet_damage else 0
        enemy.born_at, enemy.next_shot = now, now + .5
        enemy.route, enemy.side_entry = route, side
        return enemy


@dataclass
class Meteor:
    """A drifting, rotating rock that blocks bullets and hurts on contact."""
    id: int
    pos: Vector2
    radius: int = 22
    hp: int = 40
    velocity: Vector2 = field(default_factory=lambda: Vector2(0, 120))
    previous: Vector2 = field(init=False)
    angle: float = 0.0

    def __post_init__(self) -> None:
        self.previous = self.pos.copy()

    @property
    def damageable(self) -> bool:
        """True while the meteor still has hit points."""
        return self.hp > 0

    @property
    def on_screen(self):
        """True when the center is inside the battle area (the arc can target it)."""
        return 0 <= self.pos.x <= WIDTH and HUD_HEIGHT <= self.pos.y <= HEIGHT

    def update(self, dt: float) -> None:
        """Drift and rotate for one step."""
        self.previous = self.pos.copy()
        self.pos += self.velocity * dt
        self.angle += 25 * dt


@dataclass
class Pickup:
    """A supply capsule (health, missile charge or arc charge)."""
    id: int
    pos: Vector2
    born_at: float
    kind: str = "health"
    radius: int = 14
    consumed: bool = False

    def update(self, dt):
        """Fall slowly down the screen."""
        self.pos.y += 45 * dt

    def expired(self, now):
        """True once collected, older than 10 seconds, or below the screen."""
        return self.consumed or now + 1e-9 >= self.born_at + 10 or self.pos.y - self.radius > HEIGHT


@dataclass
class Boss:
    """The three-phase mothership.

    The boss enters from the top, then patrols horizontally. Its attack pattern
    changes when its health crosses two thirds and one third; each change starts
    with a one-second transition in which it neither moves nor fires.
    """
    id: int
    difficulty: object
    pos: Vector2 = field(default_factory=lambda: Vector2(640, 4))
    radius: int = 60
    kind: str = "boss"
    hp: int = field(init=False)
    max_hp: int = field(init=False)
    previous: Vector2 = field(init=False)
    entering: bool = True
    settled: bool = False
    phase: int = 1
    transition_until: float = 0
    horizontal: int = 1
    next_round: float = float("inf")
    burst: list = field(default_factory=list)
    next_fan: bool = True
    base_hp: int = 2400

    def __post_init__(self):
        self.max_hp = self.hp = self.difficulty.hp(self.base_hp)
        self.previous = self.pos.copy()

    @property
    def damageable(self):
        """True while alive and finished entering (it is immune while entering)."""
        return self.hp > 0 and not self.entering

    @property
    def on_screen(self):
        """True when the center is inside the battle area."""
        return 0 <= self.pos.x <= WIDTH and HUD_HEIGHT <= self.pos.y <= HEIGHT

    def health_phase(self):
        """Return the phase (1-3) that the current health belongs to."""
        return 1 if self.hp * 3 > self.max_hp * 2 else (3 if self.hp * 3 < self.max_hp else 2)

    def interval(self):
        """Seconds between attack rounds for the current phase and difficulty."""
        return {1: 1.4, 2: 1.1, 3: .9}[self.phase] * self.difficulty.fire_interval

    def reset_schedule(self, now):
        """Schedule the next attack round and clear any pending burst."""
        self.next_round = now + self.interval()
        self.burst.clear()
        self.next_fan = True

    def sync_phase(self, now):
        """Start a phase transition if health has crossed a phase boundary.

        The old attack schedule is cancelled at once. Damage taken during the
        transition cannot push the transition deadline further back.

        Returns:
            True if a transition started on this call.
        """
        if self.damageable and not self.transition_until and self.health_phase() != self.phase:
            self.transition_until = now + 1
            self.burst.clear()
            self.next_round = float("inf")
            return True
        return False

    def warning(self, now):
        """True during the 0.6 s before the next attack round (used for the telegraph)."""
        return self.damageable and not self.transition_until and now + 1e-9 >= self.next_round - .6

    def update(self, dt, now, player_pos):
        """Advance the boss for one step.

        Phase 1 fires a 5-way fan, phase 2 fires three aimed shots in quick
        succession, phase 3 alternates a 7-way fan with the aimed burst.

        Returns:
            A list of unit direction vectors for bullets fired this step.
        """
        self.previous = self.pos.copy()
        if self.hp <= 0:
            return []
        if self.entering:
            self.pos.y = min(180, self.pos.y + 100 * self.difficulty.movement * dt)
            if self.pos.y >= 180:
                self.entering = False
                self.reset_schedule(now)
            return []
        if self.transition_until:
            if now + 1e-9 >= self.transition_until:
                self.phase = self.health_phase()
                self.transition_until = 0
                self.reset_schedule(now)
            return []
        self.pos.x += self.horizontal * 120 * self.difficulty.movement * dt
        if self.pos.x <= 320 or self.pos.x >= 960:
            self.pos.x = max(320, min(960, self.pos.x))
            self.horizontal *= -1
        directions = []
        if now + 1e-9 >= self.next_round:
            if self.phase == 1 or (self.phase == 3 and self.next_fan):
                angles = (-30, -15, 0, 15, 30) if self.phase == 1 else (-45, -30, -15, 0, 15, 30, 45)
                directions.extend(Vector2(0, 1).rotate(a) for a in angles)
            else:
                self.burst.extend((now, now + .05, now + .1))
            if self.phase == 3:
                self.next_fan = not self.next_fan
            self.next_round = now + self.interval()
        while self.burst and self.burst[0] <= now + 1e-9:
            self.burst.pop(0)
            direction = player_pos - self.pos
            directions.append(direction.normalize() if direction.length_squared() else Vector2(0, 1))
        return directions

