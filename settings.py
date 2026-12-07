"""Central game configuration.

Every tunable number lives here so that difficulty and level differences are
data, not code. Positions and speeds use the 1280x720 logical screen and
seconds of game time.
"""
from pathlib import Path
from dataclasses import dataclass, replace
import math
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT, HUD_HEIGHT = 1280, 720, 64
FPS = 60
LEVELS = (1, 2, 3)
PLAYER_SPEED, PLAYER_RADIUS, PLAYER_HP = 340.0, 14, 100
BACKGROUND = (11, 17, 24)

# Special weapons (Q missiles, E chain arc) replace the basic gun for this long.
SPECIAL_WEAPON_DURATION = 10.0
# The chain arc is a continuous beam. It locks the target nearest the aim
# anywhere on screen and keeps it until another target is clearly nearer the
# aim (by ARC_SWITCH_MARGIN pixels). It then jumps to the nearest unhit target
# within ARC_JUMP pixels, up to three targets. Damage is per second for the
# 1st, 2nd and 3rd target, applied every ARC_TICK seconds.
ARC_DPS = (72, 52, 40)
ARC_JUMP = 200
ARC_SWITCH_MARGIN = 80
ARC_TICK = .1
CYAN = (131, 198, 201)


@dataclass(frozen=True)
class Difficulty:
    """Multipliers and limits that make one difficulty level play differently.

    Attributes:
        id: Stable key used in code and save files ("easy", "standard", "hard").
            Its on-screen name comes from localization, so it is shown in the
            player's language.
        health: Multiplier for enemy and boss hit points.
        movement: Multiplier for enemy and boss movement speed.
        bullet_speed: Multiplier for enemy bullet speed.
        fire_interval: Multiplier for enemy fire interval (lower fires faster).
        damage: Multiplier for damage dealt to the player.
        enemy_cap: Maximum number of regular enemies on screen at once.
        meteor_interval: Seconds between meteor spawns.
        meteor_cap: Maximum number of meteors on screen at once.
    """
    id: str
    health: float
    movement: float
    bullet_speed: float
    fire_interval: float
    damage: float
    enemy_cap: int
    meteor_interval: float
    meteor_cap: int

    def hp(self, base):
        """Scale a base hit-point value, rounded down and never below 1."""
        return max(1, math.floor(base * self.health))

    def hit(self, base):
        """Scale a base damage value, rounded down and never below 1."""
        return max(1, math.floor(base * self.damage))


DIFFICULTIES = {
    "easy": Difficulty(id="easy", health=.8, movement=.8, bullet_speed=.75, fire_interval=1.3,
                       damage=.75, enemy_cap=3, meteor_interval=16 / 3, meteor_cap=2),
    "standard": Difficulty(id="standard", health=1, movement=1, bullet_speed=1, fire_interval=1,
                           damage=1, enemy_cap=5, meteor_interval=4, meteor_cap=3),
    "hard": Difficulty(id="hard", health=1.25, movement=1.2, bullet_speed=1.25, fire_interval=.8,
                       damage=1.2, enemy_cap=8, meteor_interval=8 / 3, meteor_cap=4),
}


class EnemyStats(NamedTuple):
    """Base stats of one enemy type, before difficulty multipliers.

    Attributes:
        hp: Hit points.
        radius: Collision radius in pixels.
        speed: Movement speed in pixels per second.
        fire_interval: Seconds between shots (0 means it never fires).
        bullet_speed: Speed of its bullets in pixels per second.
        bullet_damage: Damage of each bullet.
        score: Points awarded for destroying it.
        energy: Battle energy (out of 1000) awarded for destroying it.
    """
    hp: int
    radius: int
    speed: float
    fire_interval: float
    bullet_speed: float
    bullet_damage: int
    score: int
    energy: int


ENEMY_STATS = {
    "scout": EnemyStats(hp=20, radius=16, speed=180, fire_interval=0, bullet_speed=0,
                        bullet_damage=0, score=100, energy=20),
    "shooter": EnemyStats(hp=50, radius=22, speed=110, fire_interval=1.5, bullet_speed=250,
                          bullet_damage=10, score=200, energy=40),
    "heavy": EnemyStats(hp=120, radius=30, speed=70, fire_interval=2, bullet_speed=200,
                        bullet_damage=15, score=500, energy=80),
}
BOSS_SCORE = 5000
# Each wave is (scouts, shooters, heavies, spawn interval in seconds);
# entry lanes and routes are derived in waves.wave_spawn.
WAVES = (
    (8, 0, 0, .9), (7, 1, 0, .9), (6, 2, 0, .85), (6, 2, 1, .85),
    (5, 3, 1, .8), (5, 3, 2, .8), (4, 4, 2, .75), (4, 4, 2, .75),
    (5, 4, 2, .7), (4, 4, 3, .65), (4, 5, 3, .6), (4, 4, 4, .6),
)


@dataclass(frozen=True)
class LevelConfig:
    """Per-level content: the wave table and the boss's base hit points."""
    waves: tuple
    boss_base_hp: int = 2400


# The tutorial keeps standard enemy stats and lowers pressure through spawn
# density only, so it never changes the difficulty chosen for real levels.
TUTORIAL_DIFFICULTY = replace(DIFFICULTIES["standard"], enemy_cap=2, meteor_interval=8, meteor_cap=1)
TUTORIAL_WAVES = ((6, 0, 0, 1.2), (3, 2, 1, 1.4))
TUTORIAL_TRANSITION = .8
TUTORIAL_PLAYER_POS = (640, 560)
TUTORIAL_ARC_POS = (640, 500)
TUTORIAL_ARC_TARGETS = ((550, 310), (640, 290), (730, 310))

# Level 1 is scripted by TutorialController; level 2 is the original baseline.
# Level 3 has round(118 * 1.2) = 142 enemies, split 75/43/24 in the original
# type ratio and spread over the same 12 waves; intervals, routes and
# on-screen caps are unchanged.
LEVEL_CONFIGS = {
    1: LevelConfig(TUTORIAL_WAVES),
    2: LevelConfig(WAVES),
    3: LevelConfig((
        (10, 0, 0, .9), (8, 1, 0, .9), (7, 2, 0, .85), (7, 2, 1, .85),
        (6, 3, 1, .8), (6, 4, 2, .8), (5, 5, 2, .75), (5, 5, 2, .75),
        (6, 5, 3, .7), (5, 5, 4, .65), (5, 6, 4, .6), (5, 5, 5, .6),
    ), boss_base_hp=3360),
}

