"""Player weapons: shot requests, projectiles, cooldowns and fire support.

Functions here return attack requests and target lists; they never change
global health or score. Game applies the results so that every damage path
goes through one place.
"""
from dataclasses import dataclass
from pygame import Vector2

from geometry import screen_fraction
from settings import ARC_JUMP, ARC_SWITCH_MARGIN, ARC_TICK, SPECIAL_WEAPON_DURATION


def valid_targets(candidates):
    """Filter candidates to those alive and inside the battle area."""
    return [t for t in candidates if t.damageable and t.on_screen]


def nearest_aim(candidates, aim):
    """Sort valid targets by distance to the aim point, breaking ties by id.

    Stable id tie-breaking keeps target choice deterministic and testable.
    """
    return sorted(valid_targets(candidates), key=lambda t: (t.pos.distance_squared_to(aim), t.id))


def arc_chain(aim, candidates, locked_id=None):
    """Choose up to three targets for one tick of the chain-lightning beam.

    Any valid target on screen can be first: enemies, the boss and meteors are
    treated alike. The beam keeps its locked target while it stays valid,
    unless another target is nearer the aim by more than ARC_SWITCH_MARGIN;
    this stops the beam flicking between two targets at similar distances.
    Each further link jumps to the nearest unhit target within ARC_JUMP px.

    Args:
        aim: Mouse aim point.
        candidates: Possible targets (enemies, boss and meteors).
        locked_id: Id of the first target from the previous tick, if any.

    Returns:
        The ordered list of targets hit this tick (possibly empty).
    """
    targets = valid_targets(candidates)
    ordered = nearest_aim(targets, aim)
    if not ordered:
        return []
    first = ordered[0]
    locked = next((t for t in targets if t.id == locked_id), None)
    if locked is not None and locked.pos.distance_to(aim) <= first.pos.distance_to(aim) + ARC_SWITCH_MARGIN:
        first = locked
    chain = [first]
    while len(chain) < 3:
        available = [t for t in targets if t not in chain and t.pos.distance_to(chain[-1].pos) <= ARC_JUMP + 1e-9]
        if not available:
            break
        chain.append(min(available, key=lambda t: (t.pos.distance_squared_to(chain[-1].pos), t.id)))
    return chain


@dataclass
class Projectile:
    """A straight-flying bullet (the textbook's Bullet class).

    Attributes:
        pos: Current position.
        velocity: Pixels per second.
        damage: Damage dealt on hit.
        radius: Collision radius.
        source: "bullet", "missile" or "enemy"; decides who it can hit.
        remaining_range: Distance left before it expires.
        remaining_life: Seconds left before it expires.
        alive: False once it hit something or expired.
    """
    pos: Vector2
    velocity: Vector2
    damage: int = 10
    radius: int = 3
    source: str = "bullet"
    remaining_range: float = 900.0
    remaining_life: float = float("inf")
    alive: bool = True

    def advance(self, dt):
        """Move for one step, clipped at the screen edge and by range/lifetime.

        Returns:
            (start, end, fraction, expired): the segment travelled this step, the
            fraction of the step it covers (for moving targets), and whether the
            projectile ran out of screen, range or lifetime.
        """
        start = self.pos.copy()
        speed = self.velocity.length()
        available = min(dt, self.remaining_life, self.remaining_range / speed if speed else dt)
        end = start + self.velocity * available
        fraction = screen_fraction(start, end)
        end = start.lerp(end, fraction)
        travelled = start.distance_to(end)
        self.pos = end
        self.remaining_range = max(0.0, self.remaining_range - travelled)
        self.remaining_life -= dt
        expired = fraction < 1 or self.remaining_range <= 1e-7 or self.remaining_life <= 1e-7
        return start, end, (available / dt * fraction if dt else 0), expired


class Missile(Projectile):
    """A homing missile with a 3 s lifetime and a capped turn rate."""
    def __init__(self, pos, direction):
        super().__init__(pos, direction * 420, 60, 6, "missile", float("inf"), 3)
        self.target_id = None

    def turn(self, dt, candidates, aim):
        """Steer toward a target, turning at most 360 degrees per second.

        Keeps its current target while it stays valid and within 650 px; otherwise
        picks the target nearest the mouse aim. With no target it flies straight.
        """
        candidates = [t for t in valid_targets(candidates) if self.pos.distance_to(t.pos) <= 650 + 1e-9]
        target = next((t for t in candidates if t.id == self.target_id), None)
        if target is None:
            ordered = nearest_aim(candidates, aim)
            target = ordered[0] if ordered else None
            self.target_id = target.id if target else None
        if target:
            desired = target.pos - self.pos
            if desired.length_squared():
                angle = self.velocity.angle_to(desired)
                angle = (angle + 180) % 360 - 180
                self.velocity = self.velocity.rotate(max(-360 * dt, min(360 * dt, angle)))


@dataclass
class ArcAttack:
    """Result of one chain-lightning tick: the targets it hits, in order."""
    targets: list


class WeaponController:
    """Tracks the active weapon, its cooldown and Q/E charges.

    Missiles and arc replace the basic gun for SPECIAL_WEAPON_DURATION seconds
    after activation and need three charges. The arc "interval" is its damage
    tick: while fire is held it fires every tick, which the renderer shows as one
    continuous beam. Switching weapons never resets the cooldown.
    """
    intervals = {"bullet": .12, "missile": .4, "arc": ARC_TICK}

    def __init__(self):
        self.last_shot_at = None
        self.ready_at = 0.0
        self.active = "bullet"
        self.active_until = 0.0
        self.charges = {"missile": 0, "arc": 0}
        self.failed_until = {"missile": 0.0, "arc": 0.0}
        self.arc_lock = None

    @property
    def interval(self):
        """Cooldown in seconds of the active weapon."""
        return self.intervals[self.active]

    def switch(self, kind):
        """Change weapon, keeping any cooldown left from the last shot."""
        self.active = kind
        if self.last_shot_at is not None:
            self.ready_at = max(self.ready_at, self.last_shot_at + self.interval)

    def expire(self, now):
        """Return to the basic gun once the special weapon's time runs out."""
        if self.active != "bullet" and now + 1e-9 >= self.active_until:
            self.switch("bullet")
            self.active_until = 0
            self.arc_lock = None

    def try_activate(self, kind, now):
        """Spend three charges to activate a special weapon.

        Returns:
            True on success; False (with a short failure flash) if another special
            weapon is active or charges are missing.
        """
        self.expire(now)
        if self.active != "bullet" or self.charges[kind] < 3:
            self.failed_until[kind] = now + .3
            return False
        self.charges[kind] = 0
        self.active_until = now + SPECIAL_WEAPON_DURATION
        self.arc_lock = None
        self.switch(kind)
        return True

    def try_fire(self, now, player, aim=None, targets=()):
        """Fire the active weapon if the cooldown allows.

        Returns:
            A Projectile, Missile or ArcAttack, or None while cooling down.
        """
        if now + 1e-9 < self.ready_at:
            return None
        self.last_shot_at, self.ready_at = now, now + self.interval
        if self.active == "missile":
            return Missile(player.pos + player.direction * 24, player.direction)
        if self.active == "arc":
            chain = arc_chain(aim if aim is not None else player.pos + player.direction * 300, targets, self.arc_lock)
            self.arc_lock = chain[0].id if chain else None
            return ArcAttack(chain)
        return Projectile(player.pos + player.direction * 24, player.direction * 900)


@dataclass
class SupportRound:
    """One lock-on strike round of fire support and its progress flags."""
    number: int
    start: float
    ids: list
    launched: bool = False
    hit: bool = False


class SupportController:
    """Fire support: five lock-on rounds over 7.5 seconds.

    Each round starts every 1.5 s, locks up to three different targets nearest
    the aim, launches at +0.4 s and hits at +0.65 s. Stable ids prevent stale
    references and double hits within one round.
    """
    def __init__(self):
        self.active = False
        self.start_at = 0.0
        self.end_at = 0.0
        self.round_count = 0
        self.rounds = []
        self.failed_until = 0.0

    def start(self, now):
        """Begin a support run. Returns False if one is already active."""
        if self.active:
            return False
        self.active = True
        self.start_at, self.end_at = now, now + 7.5
        self.round_count = 0
        self.rounds.clear()
        return True

    def cancel(self):
        """Stop support immediately and drop pending rounds."""
        self.active = False
        self.rounds.clear()

    def expire(self, now):
        """End support at its deadline. Returns True if it just ended."""
        if self.active and now + 1e-9 >= self.end_at:
            self.cancel()
            return True
        return False

    def deadlines(self):
        """Times of upcoming support events, used by Game to split frames."""
        if not self.active:
            return []
        times = [self.end_at]
        if self.round_count < 5:
            times.append(self.start_at + 1.5 * self.round_count)
        for round_ in self.rounds:
            if not round_.launched:
                times.append(round_.start + .4)
            if not round_.hit:
                times.append(round_.start + .65)
        return times

    def update(self, now, candidates, aim):
        """Advance rounds and return the events that happened.

        Locked targets that died or left the screen before launch are replaced by
        other valid targets when possible.

        Returns:
            A list of (event, round number, target ids) tuples, where event is
            "round", "launch" or "hit".
        """
        if not self.active:
            return []
        events = []
        while self.round_count < 5 and now + 1e-9 >= self.start_at + self.round_count * 1.5:
            ids = [t.id for t in nearest_aim(candidates, aim)[:3]]
            round_ = SupportRound(self.round_count + 1, self.start_at + self.round_count * 1.5, ids)
            self.rounds.append(round_)
            self.round_count += 1
            events.append(("round", round_.number, list(ids)))
        available = nearest_aim(candidates, aim)
        valid_ids = {t.id for t in available}
        for round_ in self.rounds:
            if not round_.launched and now + 1e-9 >= round_.start + .4:
                assigned = set(round_.ids) & valid_ids
                replacement = []
                for target_id in round_.ids:
                    if target_id in valid_ids:
                        replacement.append(target_id)
                    else:
                        new = next((t.id for t in available if t.id not in assigned), None)
                        if new is not None:
                            assigned.add(new)
                            replacement.append(new)
                round_.ids = replacement
                round_.launched = True
                events.append(("launch", round_.number, list(replacement)))
            if not round_.hit and now + 1e-9 >= round_.start + .65:
                round_.hit = True
                events.append(("hit", round_.number, [i for i in round_.ids if i in valid_ids]))
        return events
