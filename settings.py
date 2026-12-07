"""Central game configuration.

Every tunable number lives here so that difficulty and level differences are
data, not code. Positions and speeds use the 1280x720 logical screen and
seconds of game time.
"""
from pathlib import Path
from dataclasses import dataclass, replace
import math

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT, HUD_HEIGHT = 1280, 720, 64
FPS = 60
LEVELS = (1, 2, 3)
PLAYER_SPEED, PLAYER_RADIUS, PLAYER_HP = 340.0, 14, 100
BACKGROUND = (11, 17, 24)
CYAN = (131, 198, 201)


@dataclass(frozen=True)
class Difficulty:
    """Multipliers and limits that make one difficulty level play differently.

    Attributes:
        id: Stable key used in code and save files ("easy", "standard", "hard").
        label: Legacy display name; on-screen text comes from localization.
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
    label: str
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
    "easy": Difficulty("easy", "简单", .8, .8, .75, 1.3, .75, 3, 16 / 3, 2),
    "standard": Difficulty("standard", "标准", 1, 1, 1, 1, 1, 5, 4, 3),
    "hard": Difficulty("hard", "困难", 1.25, 1.2, 1.25, .8, 1.2, 8, 8 / 3, 4),
}
ENEMY_STATS = {
    "scout": (20, 16, 180, 0, 0, 0, 100),
    "shooter": (50, 22, 110, 1.5, 250, 10, 200),
    "heavy": (120, 30, 70, 2, 200, 15, 500),
}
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

