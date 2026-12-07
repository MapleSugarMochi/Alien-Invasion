"""Visual effects layer: glows, particles, screen shake and hit feedback.

Effects read Game state and game.visual_events only, and use their own
random generator, so they never change health, timing, the game RNG or the
journal. Feedback strength follows importance:
hit < small kill < heavy kill < boss phase change < boss kill (the peak).
"""
import math
import random
from collections import deque

import pygame
from pygame import Vector2

from art import ARC, CORAL, HEALTH, ICE, LINE, MISSILE, MUTED, PAPER
from settings import HEIGHT, HUD_HEIGHT, WIDTH

# Screen-shake multiplier; set to 0 to turn shake off (reduced motion).
SHAKE_SCALE = 1.0
HIT_FLASH = .06
# Enemy kind -> (explosion radius, duration, shard count, shake in pixels)
KILL_STYLE = {"scout": (40, .42, 7, 0), "shooter": (58, .5, 10, 0), "heavy": (88, .62, 16, 4)}
EMBER = (236, 196, 150)
HOT = (255, 238, 222)
ROCK = (150, 160, 168)
PICKUP_COLORS = {"health": HEALTH, "missile": MISSILE, "arc": ARC}
END_DURATION = 1.8


def ease_out(p):
    """Cubic ease-out for p in [0, 1]: fast start, gentle stop."""
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def scale(color, k):
    """Multiply an RGB color by k, clamped to 0-255."""
    return tuple(max(0, min(255, round(c * k))) for c in color)


class Glow:
    """Pre-rendered radial glows blended additively, cached by radius and brightness."""
    levels = 10

    def __init__(self):
        self.cache = {}

    def surface(self, color, radius, level):
        """Build or fetch a glow surface for a color, radius and brightness level."""
        key = (color, radius, level)
        if key not in self.cache:
            if len(self.cache) > 600:
                self.cache.clear()
            image = pygame.Surface((radius * 2, radius * 2))
            strength = level / self.levels
            for r in range(radius, 0, -1):
                k = strength * (1 - r / radius) ** 2
                pygame.draw.circle(image, scale(color, k), (radius, radius), r)
            self.cache[key] = image
        return self.cache[key]

    def draw(self, target, color, pos, radius, strength):
        """Add a glow of the given strength (0-1) centered at pos."""
        level = round(max(0.0, min(1.0, strength)) * self.levels)
        radius = max(3, int(round(radius / 3) * 3))
        if level <= 0:
            return
        image = self.surface(color, radius, level)
        target.blit(image, (pos[0] - radius, pos[1] - radius), special_flags=pygame.BLEND_ADD)


class Particle:
    """A particle with damped motion computed in closed form.

    Position depends only on age, so particles look the same whatever the
    drawing frame rate.
    """
    __slots__ = ("born", "life", "origin", "velocity", "drag", "drift", "kind", "color", "angle", "spin", "size")

    def __init__(self, born, life, origin, velocity, kind, color, drag=3.0, drift=(0, 0),
                 angle=0.0, spin=0.0, size=6.0):
        self.born, self.life, self.origin = born, life, Vector2(origin)
        self.velocity, self.drag, self.drift = Vector2(velocity), drag, Vector2(drift)
        self.kind, self.color, self.angle, self.spin, self.size = kind, color, angle, spin, size

    def position(self, age):
        """Position after `age` seconds."""
        travel = (1 - math.exp(-self.drag * age)) / self.drag if self.drag else age
        return self.origin + self.velocity * travel + self.drift * age


class VisualEffects:
    """Owns all particles and effect timers and draws them."""
    def __init__(self):
        self.rng = random.Random(2026)
        self.glow = Glow()
        self.vignette = self._build_vignette()
        far = random.Random(11)
        # Three parallax layers: far stars are dim and twinkle, near ones are few,
        # fast and streaked.
        self.star_layers = [
            ([(far.randrange(WIDTH), far.randrange(HEIGHT), far.uniform(0, math.tau)) for _ in range(110)], 5, 1, 0),
            ([(far.randrange(WIDTH), far.randrange(HEIGHT), far.uniform(0, math.tau)) for _ in range(48)], 13, 1, 1),
            ([(far.randrange(WIDTH), far.randrange(HEIGHT), far.uniform(0, math.tau)) for _ in range(16)], 34, 2, 2),
        ]
        self.reset()

    def reset(self):
        """Clear all effects (used when a new session starts)."""
        self.particles = []
        self.bursts = []
        self.flash = {}
        self.shakes = []
        self.trails = {}
        self.smoke_at = {}
        self.arc_spark_at = 0.0
        self.hurt_at = -10.0
        self.last_time = None
        self.hp_ghost = None
        self.boss_ghost = None
        self.spark_next = 0.0
        self.end = None

    @staticmethod
    def _build_vignette():
        small = pygame.Surface((160, 90), pygame.SRCALPHA)
        for y in range(90):
            for x in range(160):
                dx, dy = (x - 79.5) / 80, (y - 44.5) / 45
                d = math.sqrt(dx * dx + dy * dy) / math.sqrt(2)
                a = max(0.0, (d - .42) / .58) ** 1.5
                small.set_at((x, y), (*CORAL, round(255 * min(1, a * 1.4))))
        return pygame.transform.smoothscale(small, (WIDTH, HEIGHT))

    # ------------------------------------------------------------------ update
    def sync(self, game):
        """Consume new visual events and update effect state to the game time."""
        now = game.time
        if self.last_time is None or now < self.last_time - 1e-6:
            self.reset()
            self.last_time = now
        dt = max(0.0, now - self.last_time)
        self.last_time = now
        for event in game.visual_events:
            if event["time"] >= now - 1.0:
                self._spawn(event)
        game.visual_events.clear()
        self.particles = [p for p in self.particles if now - p.born < p.life]
        self.bursts = [b for b in self.bursts if now - b["start"] < b["duration"]]
        self.shakes = [s for s in self.shakes if now - s[0] < s[1]]
        self.flash = {k: v for k, v in self.flash.items() if v > now}
        # Health ghost bar: hold for 0.25 s, then catch up, so the loss is visible.
        hp = game.player.hp
        if self.hp_ghost is None or hp >= self.hp_ghost:
            self.hp_ghost = hp
        elif now - self.hurt_at > .25:
            self.hp_ghost = max(hp, self.hp_ghost - 90 * dt)
        boss = game.boss
        if boss and boss.hp > 0:
            if self.boss_ghost is None or boss.hp >= self.boss_ghost:
                self.boss_ghost = boss.hp
            else:
                self.boss_ghost = max(boss.hp, self.boss_ghost - boss.max_hp * .35 * dt)
            self._boss_sparks(boss, now)
        self._missile_trails(game, now)
        self._arc_sparks(game, now)

    def _spawn(self, event):
        kind, t, pos = event["kind"], event["time"], event["pos"]
        rng = self.rng
        if kind == "hit":
            if event.get("source") == "arc":
                # The beam hits ten times a second; its impact glow and sparks
                # show the contact instead of a strobing white flash.
                return
            self.flash[event["id"]] = t + HIT_FLASH
            for _ in range(2):
                angle = rng.uniform(0, 360)
                self.particles.append(Particle(t, rng.uniform(.12, .2), pos, Vector2(0, 1).rotate(angle) * rng.uniform(160, 260),
                                               "spark", PAPER, drag=8, angle=angle, size=5))
        elif kind == "kill":
            radius, duration, shards, shake = KILL_STYLE.get(event["enemy"], (40, .42, 7, 0))
            self.bursts.append({"kind": "kill", "start": t, "pos": pos, "radius": radius, "duration": duration})
            self._debris(t, pos, shards, (180, 360), (CORAL, MUTED, PAPER))
            for _ in range(shards // 2 + 2):
                angle = rng.uniform(0, 360)
                self.particles.append(Particle(t, rng.uniform(.55, 1.0), pos, Vector2(0, 1).rotate(angle) * rng.uniform(40, 130),
                                               "ember", EMBER, drag=2.2, drift=(0, 18)))
            if event["enemy"] == "heavy":
                for i in range(3):
                    self.bursts.append({"kind": "smoke", "start": t + i * .06, "pos": pos + Vector2(rng.uniform(-18, 18), rng.uniform(-14, 14)),
                                        "radius": 26 + i * 8, "duration": .7})
            if shake:
                self.shakes.append((t, .18, shake))
        elif kind == "meteor_break":
            radius = event["radius"]
            self.bursts.append({"kind": "dust", "start": t, "pos": pos, "radius": radius * 1.6, "duration": .45})
            self._debris(t, pos, 8 if radius < 30 else 12, (90, 220), (ROCK, MUTED, LINE), size=(7, 13))
        elif kind == "hurt":
            self.hurt_at = t
            self.shakes.append((t, .2, 3))
            self.bursts.append({"kind": "ring", "start": t, "pos": pos, "radius": 44, "duration": .28, "color": CORAL})
        elif kind == "shot":
            weapon = event["weapon"]
            self.bursts.append({"kind": "muzzle", "start": t, "pos": pos, "duration": .07 if weapon == "bullet" else .12,
                                "weapon": weapon, "direction": event["direction"]})
        elif kind == "pickup":
            color = PICKUP_COLORS.get(event["item"], ICE)
            self.bursts.append({"kind": "ring", "start": t, "pos": pos, "radius": 48, "duration": .35, "color": color})
            for i in range(6):
                offset = Vector2(rng.uniform(-16, 16), rng.uniform(-6, 6))
                self.particles.append(Particle(t + i * .02, .5, pos + offset, (0, -rng.uniform(60, 110)), "rise", color, drag=1.5, size=7))
        elif kind == "boss_phase":
            self.shakes.append((t, .35, 6))
            self.bursts.append({"kind": "shock", "start": t, "pos": pos, "radius": 320, "duration": .8})
            self.bursts.append({"kind": "shock", "start": t + .12, "pos": pos, "radius": 220, "duration": .7})
            self._debris(t, pos, 18, (200, 420), (CORAL, PAPER, MISSILE))

    def _debris(self, t, pos, count, speed, colors, size=(6, 12)):
        rng = self.rng
        for i in range(count):
            angle = rng.uniform(0, 360)
            self.particles.append(Particle(t, rng.uniform(.4, .8), pos, Vector2(0, 1).rotate(angle) * rng.uniform(*speed),
                                           "shard", colors[i % len(colors)], drag=rng.uniform(2.6, 3.6),
                                           angle=rng.uniform(0, 360), spin=rng.uniform(-540, 540), size=rng.uniform(*size)))

    def _boss_sparks(self, boss, now):
        if boss.phase < 2 or boss.entering:
            self.spark_next = now
            return
        interval = .2 if boss.phase == 2 else .09
        rng = self.rng
        self.spark_next = max(self.spark_next, now - 1)
        while self.spark_next <= now:
            point = boss.pos + Vector2(rng.uniform(-150, 150), rng.uniform(-50, 40))
            for _ in range(2 if boss.phase == 2 else 3):
                angle = rng.uniform(120, 240)
                self.particles.append(Particle(self.spark_next, rng.uniform(.3, .5), point, Vector2(0, -1).rotate(angle) * rng.uniform(140, 260),
                                               "spark", rng.choice((CORAL, MISSILE, PAPER)), drag=4, angle=angle, size=10))
            self.particles.append(Particle(self.spark_next, .18, point, (0, 0), "ember", HOT, drag=1, size=4))
            if boss.phase == 3 and rng.random() < .35:
                self.particles.append(Particle(self.spark_next, .5, point, (0, 20), "ember", EMBER, drag=1, size=4))
            self.spark_next += interval

    def _arc_sparks(self, game, now):
        """Throw small sparks off every target the arc beam is touching."""
        if not game.arc_beam or game.state != "playing":
            self.arc_spark_at = now
            return
        if now - self.arc_spark_at < .05:
            return
        self.arc_spark_at = now
        for target in game.arc_beam:
            if target.hp <= 0:
                continue
            for _ in range(2):
                angle = self.rng.uniform(0, 360)
                self.particles.append(Particle(now, self.rng.uniform(.12, .22), target.pos,
                                               Vector2(0, 1).rotate(angle) * self.rng.uniform(140, 280),
                                               "spark", self.rng.choice((ARC, PAPER, HOT)), drag=7, size=7))

    def _missile_trails(self, game, now):
        alive = set()
        for projectile in game.projectiles:
            if projectile.source != "missile":
                continue
            key = id(projectile)
            alive.add(key)
            # Keep a reference to the missile itself: while it is held, Python
            # cannot reuse its id for a new missile, and the identity check
            # stops a new missile from inheriting an old trail.
            owner, trail = self.trails.get(key, (None, None))
            if owner is not projectile:
                trail = deque(maxlen=14)
                self.trails[key] = (projectile, trail)
                self.smoke_at.pop(key, None)
            if not trail or trail[-1].distance_to(projectile.pos) > 4:
                trail.append(projectile.pos.copy())
            last = self.smoke_at.get(key, now - 1)
            if now - last >= .05:
                self.smoke_at[key] = now
                back = -projectile.velocity.normalize() if projectile.velocity.length_squared() else Vector2(0, 1)
                self.particles.append(Particle(now, .45, projectile.pos + back * 8, back * 24 + Vector2(self.rng.uniform(-10, 10), 0),
                                               "smoke", (52, 66, 76), drag=2, size=self.rng.uniform(1.5, 2.5)))
        for key in list(self.trails):
            if key not in alive:
                del self.trails[key]
                self.smoke_at.pop(key, None)

    # ------------------------------------------------------------------ background
    def draw_stars(self, surface, t):
        """Draw three parallax star layers scrolling at different speeds."""
        for stars, speed, size, layer in self.star_layers:
            for x, y, phase in stars:
                py = (y + t * speed) % HEIGHT
                if layer == 0:
                    k = .55 + .45 * math.sin(t * 1.7 + phase)
                    surface.set_at((x, int(py)), scale((70, 92, 108), .55 + .45 * k))
                elif layer == 1:
                    pygame.draw.circle(surface, (120, 146, 160), (x, int(py)), 1)
                else:
                    # Near-layer streak brightens toward a single-pixel head.
                    for step, color in ((6, (34, 46, 56)), (4, (58, 76, 88)), (2, (104, 128, 142))):
                        pygame.draw.line(surface, color, (x, py - step), (x, py - step + 2))
                    if 0 <= py < HEIGHT:
                        surface.set_at((x, int(py)), (196, 216, 224))

    # ------------------------------------------------------------------ entity attachments
    def thruster(self, surface, enemy, t):
        """Draw an enemy engine flame that shrinks while it hovers."""
        moving = (enemy.pos - enemy.previous).length_squared() > .01
        rear = enemy.pos - Vector2(0, enemy.radius * .72)
        length = (7 + enemy.radius * .28) * (1 + .22 * math.sin(t * 38 + enemy.id * 1.7)) * (1 if moving else .55)
        self.glow.draw(surface, CORAL, rear, enemy.radius * .55, .32)
        tip = rear - Vector2(0, length)
        pygame.draw.line(surface, scale(CORAL, .55), rear, tip, 3)
        pygame.draw.aaline(surface, (243, 200, 188), rear, rear - Vector2(0, length * .55))

    def boss_thrusters(self, surface, boss, t):
        """Draw engine glows behind the mothership hull."""
        # Drawn under the hull so only the glow shows around its edge.
        for dx, dy in ((-110, -70), (0, -86), (110, -70)):
            self.glow.draw(surface, CORAL, boss.pos + Vector2(dx, dy), 34, .3 + .06 * math.sin(t * 9 + dx))

    def flashing(self, entity_id, t):
        """True while an entity is in its hit-flash window."""
        return self.flash.get(entity_id, 0) > t

    def player_glow(self, surface, tail):
        """Draw the player's engine glow."""
        self.glow.draw(surface, ICE, tail, 16, .45)

    def projectile_glow(self, surface, projectile):
        """Draw a projectile's glow, plus the trail for missiles."""
        if projectile.source == "enemy":
            self.glow.draw(surface, CORAL, projectile.pos, 13, .6)
        elif projectile.source == "missile":
            owner, trail = self.trails.get(id(projectile), (None, None))
            trail = trail if owner is projectile else None
            if trail and len(trail) > 1:
                points = list(trail) + [projectile.pos]
                for index, (a, b) in enumerate(zip(points, points[1:])):
                    k = (index + 1) / len(points)
                    pygame.draw.line(surface, scale(MISSILE, .2 + .75 * k), a, b, max(1, round(3 * k)))
            self.glow.draw(surface, MISSILE, projectile.pos, 16, .55)
        else:
            self.glow.draw(surface, ICE, projectile.pos, 9, .4)

    @staticmethod
    def enemy_bullet_core(surface, projectile):
        """Draw a bright core so enemy bullets stand out."""
        pygame.draw.circle(surface, (250, 226, 218), projectile.pos, 2)

    def impact_glow(self, surface, pos, radius, remaining):
        """Draw the glow and ring under a hit or blast effect."""
        duration = .18 if radius <= 12 else .35 if radius == 70 else .4
        p = 1 - remaining / duration
        if radius <= 12:
            self.glow.draw(surface, ICE, pos, 12, .5 * (1 - p))
            return
        color = MISSILE if radius == 70 else ICE
        self.glow.draw(surface, color, pos, radius * .9, .7 * (1 - ease_out(p)))
        if p < .25:
            self.glow.draw(surface, HOT, pos, radius * .45, 1 - p * 4)
        pygame.draw.circle(surface, scale(color, .9 * (1 - p)), pos, max(2, round(radius * (.3 + .8 * ease_out(p)))), 2)

    @staticmethod
    def beam_nodes(game):
        """Muzzle position followed by every arc target that is still alive."""
        targets = [t for t in game.arc_beam if t.hp > 0]
        if not targets:
            return []
        muzzle = game.player.pos + game.player.direction * 26
        return [muzzle] + [Vector2(t.pos) for t in targets]

    def draw_arc_beam(self, surface, game):
        """Draw the continuous chain-lightning beam.

        Each link is a bolt whose sideways offset is a sum of travelling sine
        waves pinned to zero at both ends. The waves move smoothly with game
        time, so the bolt ripples and flows instead of jumping between random
        shapes, and it freezes when the game is paused.
        """
        nodes = self.beam_nodes(game)
        if not nodes:
            return
        t = game.time
        for index, (start, end) in enumerate(zip(nodes, nodes[1:])):
            fade = (1.0, .85, .7)[min(index, 2)]
            self._bolt(surface, start, end, t, index * 3.7, fade)
        self.glow.draw(surface, ARC, nodes[0], 20, .55 + .1 * math.sin(t * 29))
        self.glow.draw(surface, HOT, nodes[0], 9, .5)
        for node in nodes[1:]:
            pulse = .5 + .5 * math.sin(t * 23 + node.x * .05)
            self.glow.draw(surface, ARC, node, 26, .45 + .2 * pulse)
            self.glow.draw(surface, HOT, node, 10, .35 + .25 * pulse)

    @staticmethod
    def _bolt_points(start, end, t, seed, amplitude, speed=1.0):
        """Points of one bolt: smooth travelling waves, zero offset at both ends."""
        direction = end - start
        length = direction.length()
        if length < 1:
            return [start, end]
        along = direction / length
        side = along.rotate(90)
        count = max(8, int(length / 12))
        points = []
        for k in range(count + 1):
            s = k / count
            u = s * length
            envelope = math.sin(math.pi * s) ** .8
            wave = (.55 * math.sin(u * .045 - t * 9 * speed + seed * 1.7)
                    + .28 * math.sin(u * .11 + t * 13 * speed + seed * 4.1)
                    + .12 * math.sin(u * .27 - t * 23 * speed + seed * 2.3)
                    + .05 * math.sin(u * .63 + t * 41 * speed + seed * .7))
            points.append(start + along * u + side * (amplitude * envelope * wave))
        return points

    def _bolt(self, surface, start, end, t, seed, fade):
        """Draw one link: soft glow, outer halo, a second thin strand, bright core and forks."""
        length = start.distance_to(end)
        amplitude = min(20.0, 6 + length * .035)
        main = self._bolt_points(start, end, t, seed, amplitude)
        strand = self._bolt_points(start, end, t * 1.3, seed + 11.3, amplitude * .7, speed=1.4)
        flicker = .88 + .12 * math.sin(t * 37 + seed)
        for point in main[::3]:
            self.glow.draw(surface, ARC, point, 18, .3 * fade * flicker)
        pygame.draw.lines(surface, scale(ARC, .35 * fade), False, main, 7)
        pygame.draw.lines(surface, scale(ARC, .8 * fade * flicker), False, main, 3)
        pygame.draw.aalines(surface, scale(ARC, .75 * fade), False, strand)
        pygame.draw.aalines(surface, scale(HOT, fade * flicker), False, main)
        self._forks(surface, main, t, seed, fade)

    @staticmethod
    def _hash(value):
        """Deterministic pseudo-random number in [0, 1) (no RNG state used)."""
        return (math.sin(value * 12.9898) * 43758.5453) % 1.0

    def _forks(self, surface, points, t, seed, fade):
        """Short side branches that grow and fade on a cycle, so they never pop."""
        if len(points) < 6:
            return
        for slot in range(3):
            period = .32 + .07 * slot
            phase = t / period + slot * .37 + seed
            cycle, q = int(phase), phase % 1.0
            life = math.sin(math.pi * q)
            base = 1000 * slot + cycle + seed * 7
            index = int((.2 + .6 * self._hash(base)) * (len(points) - 1))
            origin = points[index]
            heading = (points[min(index + 1, len(points) - 1)] - points[max(index - 1, 0)])
            if not heading.length_squared():
                continue
            heading = heading.normalize().rotate((1 if self._hash(base + .5) > .5 else -1) * (25 + 30 * self._hash(base + .9)))
            reach = (16 + 26 * self._hash(base + 1.3)) * life
            branch = [origin]
            for step in (1, 2, 3):
                bend = heading.rotate(90) * (4 * math.sin(t * 17 + step * 2.1 + base))
                branch.append(origin + heading * reach * step / 3 + bend * step / 3)
            pygame.draw.aalines(surface, scale(ARC, .9 * life * fade), False, branch)

    def pickup(self, surface, pickup, t):
        """Draw a pickup's breathing ring.

        Returns:
            Whether to draw the icon this frame; it blinks in the last 3 seconds
            before the pickup disappears.
        """
        color = PICKUP_COLORS.get(pickup.kind, ICE)
        breath = .5 + .5 * math.sin(t * 3.2 + pickup.id)
        self.glow.draw(surface, color, pickup.pos, 30, .22 + .16 * breath)
        pygame.draw.circle(surface, scale(color, .45 + .25 * breath), pickup.pos, round(22 + 2 * breath), 1)
        remaining = pickup.born_at + 10 - t
        return remaining > 3 or int(t * (6 if remaining > 1.5 else 10)) % 2 == 0

    def meteor_warning(self, surface, x, t):
        """Draw a pulsing dashed column where a meteor is about to fall."""
        k = .5 + .5 * math.sin(t * 16)
        color = scale(MISSILE, .25 + .4 * k)
        for y in range(HUD_HEIGHT + 6, 300, 18):
            pygame.draw.line(surface, color, (x, y), (x, y + 9))
        self.glow.draw(surface, MISSILE, (x, 122), 20, .25 + .3 * k)

    def boss_telegraph(self, surface, boss, player_pos, t):
        """Draw dashed lines showing where the boss is about to fire."""
        k = max(0.0, min(1.0, (t - (boss.next_round - .6)) / .6))
        origin = boss.pos + Vector2(0, 40)
        if boss.phase == 1 or (boss.phase == 3 and boss.next_fan):
            angles = (-30, -15, 0, 15, 30) if boss.phase == 1 else (-45, -30, -15, 0, 15, 30, 45)
            directions = [Vector2(0, 1).rotate(a) for a in angles]
        else:
            aim = player_pos - origin
            directions = [aim.normalize() if aim.length_squared() else Vector2(0, 1)]
        length = 50 + 150 * ease_out(k)
        color = scale(CORAL, .3 + .55 * k)
        for direction in directions:
            distance = 18
            while distance < length:
                a = origin + direction * distance
                b = origin + direction * min(length, distance + 10)
                pygame.draw.line(surface, color, a, b, 2 if k > .6 else 1)
                distance += 18
        self.glow.draw(surface, CORAL, origin, 26, .25 + .5 * k * (.75 + .25 * math.sin(t * 40)))

    # ------------------------------------------------------------------ explosions and particles
    def draw_bursts(self, surface, t):
        """Draw explosions, rings, smoke, dust and muzzle flashes."""
        for burst in self.bursts:
            age = t - burst["start"]
            if age < 0:
                continue
            p = age / burst["duration"]
            pos, kind = burst["pos"], burst["kind"]
            if kind == "kill":
                self._explosion(surface, pos, burst["radius"], age, p)
            elif kind == "smoke":
                pygame.draw.circle(surface, scale(LINE, 1 - p), pos, round(burst["radius"] * (.5 + .7 * ease_out(p))), 1)
            elif kind == "dust":
                pygame.draw.circle(surface, scale(ROCK, .7 * (1 - p)), pos, round(burst["radius"] * (.4 + .6 * ease_out(p))), 1)
                self.glow.draw(surface, ROCK, pos, burst["radius"], .25 * (1 - p))
            elif kind == "ring":
                pygame.draw.circle(surface, scale(burst["color"], 1 - p), pos, round(8 + burst["radius"] * ease_out(p)), 2)
                self.glow.draw(surface, burst["color"], pos, burst["radius"] * .8, .35 * (1 - p))
            elif kind == "shock":
                radius = round(30 + burst["radius"] * ease_out(p))
                pygame.draw.circle(surface, scale(ICE, 1 - p), pos, radius, 3)
                pygame.draw.circle(surface, scale(PAPER, .6 * (1 - p)), pos, max(1, radius - 6), 1)
                if age < .25:
                    self.glow.draw(surface, HOT, pos, 150, .4 * (1 - age / .25))
            elif kind == "muzzle":
                color = {"bullet": ICE, "missile": MISSILE, "arc": ARC}[burst["weapon"]]
                k = 1 - p
                self.glow.draw(surface, color, pos, 14 if burst["weapon"] == "bullet" else 20, .7 * k)
                direction = burst["direction"]
                side = direction.rotate(90)
                pygame.draw.line(surface, scale(PAPER, k), pos - side * 5 * k, pos + side * 5 * k)
                pygame.draw.line(surface, scale(PAPER, k), pos, pos + direction * 10 * k)

    def _explosion(self, surface, pos, radius, age, p):
        e = ease_out(p)
        if age < .14:
            self.glow.draw(surface, HOT, pos, radius * .7, 1 - age / .14)
        self.glow.draw(surface, CORAL, pos, radius * 1.05, .55 * (1 - e))
        pygame.draw.circle(surface, scale(ICE, .85 * (1 - p)), pos, max(2, round(6 + radius * e)), 3 if radius > 60 else 2)
        reach = radius * (.25 + .75 * e) * .75
        color = scale(CORAL, .35 + .65 * (1 - p))
        for index in range(12):
            direction = Vector2(0, -1).rotate(index * 30 + 11)
            pygame.draw.aaline(surface, color, pos + direction * reach * .55, pos + direction * reach)

    def draw_particles(self, surface, t):
        """Draw shards, sparks, embers, smoke and rising pickup particles."""
        for particle in self.particles:
            age = t - particle.born
            if age < 0:
                continue
            k = 1 - age / particle.life
            pos = particle.position(age)
            if particle.kind == "shard":
                direction = Vector2(0, 1).rotate(particle.angle + particle.spin * age)
                half = direction * particle.size * .5
                pygame.draw.line(surface, scale(particle.color, .3 + .7 * k), pos - half, pos + half, 2)
            elif particle.kind == "spark":
                direction = particle.velocity.normalize() if particle.velocity.length_squared() else Vector2(0, 1)
                pygame.draw.aaline(surface, scale(particle.color, k), pos, pos - direction * particle.size * k)
            elif particle.kind == "ember":
                self.glow.draw(surface, particle.color, pos, 6, .6 * k)
                if 0 <= pos.x < WIDTH and 0 <= pos.y < HEIGHT:
                    surface.set_at((int(pos.x), int(pos.y)), scale(particle.color, k))
            elif particle.kind == "smoke":
                pygame.draw.circle(surface, scale(particle.color, .4 + .6 * k), pos, max(1, round(particle.size * (1 + 1.2 * (1 - k)))))
            elif particle.kind == "rise":
                pygame.draw.line(surface, scale(particle.color, k), pos, pos + Vector2(0, particle.size))

    # ------------------------------------------------------------------ screen
    def shake_offset(self, game):
        """Current screen-shake offset in pixels (0, 0 when disabled)."""
        if not SHAKE_SCALE:
            return (0, 0)
        t = game.time
        x = y = 0.0
        for index, (start, duration, amplitude) in enumerate(self.shakes):
            age = t - start
            if 0 <= age < duration:
                a = amplitude * (1 - age / duration) ** 2
                x += a * math.sin(t * 97 + index * 1.3)
                y += a * math.cos(t * 83 + index * 2.1)
        if self.end:
            elapsed = game.ui_time - self.end["start"]
            amplitude = 3 * (elapsed < 1.05) + 7 * max(0, 1 - abs(elapsed - 1.1) / .5)
            x += amplitude * math.sin(elapsed * 90)
            y += amplitude * math.cos(elapsed * 77)
        return (round(x * SHAKE_SCALE), round(y * SHAKE_SCALE))

    def draw_vignette(self, surface, game):
        """Draw the red screen-edge vignette after damage or at low health."""
        age = game.time - self.hurt_at
        alpha = 0.0
        if 0 <= age < .4:
            alpha = .5 * (1 - age / .4)
        if 0 < game.player.hp <= 25:
            alpha = max(alpha, .14 + .1 * math.sin(game.time * 4))
        if alpha > .01:
            self.vignette.set_alpha(round(255 * alpha))
            surface.blit(self.vignette, (0, 0))

    # ------------------------------------------------------------------ ending
    def begin_end(self, game):
        """Start the ending sequence on victory or defeat.

        Victory plays a chain of explosions over the mothership; defeat explodes
        the player. Uses UI time only and never changes the result.

        Returns:
            The ending state, or None outside victory and defeat.
        """
        if game.state not in ("victory", "defeat"):
            self.end = None
            return None
        if self.end is None:
            if game.state == "victory" and game.boss:
                center, extent, count = game.boss.pos.copy(), (150, 55), 9
            else:
                center, extent, count = game.player.pos.copy(), (16, 16), 3
            rng = random.Random(7)
            blasts = [(i * .11 + rng.uniform(0, .04), center + Vector2(rng.uniform(-extent[0], extent[0]), rng.uniform(-extent[1], extent[1])),
                       rng.uniform(40, 80) if count > 3 else rng.uniform(30, 50)) for i in range(count)]
            final = 1.05 if count > 3 else .35
            self.end = {"start": game.ui_time, "center": center, "blasts": blasts, "final": final,
                        "big": count > 3}
        return self.end

    def end_progress(self, game):
        """Progress of the ending sequence from 0 to 1."""
        if not self.end:
            return 1.0
        return min(1.0, (game.ui_time - self.end["start"]) / END_DURATION)

    def boss_visible(self, game):
        """Return (visible, flash) for the mothership before its final blast."""
        if not self.end or not self.end["big"]:
            return False, False
        elapsed = game.ui_time - self.end["start"]
        return elapsed < self.end["final"], int(elapsed * 14) % 2 == 0

    def draw_end(self, surface, game):
        """Draw the ending explosions."""
        if not self.end:
            return
        elapsed = game.ui_time - self.end["start"]
        for delay, pos, radius in self.end["blasts"]:
            age = elapsed - delay
            if 0 <= age < .55:
                self._explosion(surface, pos, radius, age, age / .55)
        age = elapsed - self.end["final"]
        if 0 <= age < .9:
            big = self.end["big"]
            p = age / .9
            center = self.end["center"]
            if age < .3:
                self.glow.draw(surface, HOT, center, 260 if big else 90, 1 - age / .3)
            for offset, reach in ((0, 420 if big else 140), (.1, 300 if big else 100)):
                q = max(0.0, (age - offset) / .8)
                if 0 < q < 1:
                    pygame.draw.circle(surface, scale(ICE, 1 - q), center, round(20 + reach * ease_out(q)), 3)
            self.glow.draw(surface, CORAL, center, 200 if big else 70, .6 * (1 - ease_out(p)))
            spoke = (120 if big else 50) + (240 if big else 70) * ease_out(p)
            for index in range(24 if big else 12):
                direction = Vector2(0, -1).rotate(index * (15 if big else 30) + 7)
                pygame.draw.aaline(surface, scale(CORAL, 1 - p), center + direction * spoke * .6, center + direction * spoke)
