"""Regular wave queue and spawn positions.

Enemies on screen (including ones still entering) use up the on-screen cap.
When the cap is full the queue waits; spawns are never dropped or bunched.
"""
from collections import deque

from entities import Enemy
from settings import WAVES


class WaveController:
    """Spawns one wave's enemies in order at a fixed interval."""
    def __init__(self, number, now, waves=WAVES):
        self.number = number
        remaining = list(waves[number - 1][:3])
        self.interval = waves[number - 1][3]
        self.queue = deque()
        while any(remaining):
            for index, kind in enumerate(("scout", "shooter", "heavy")):
                if remaining[index]:
                    self.queue.append(kind)
                    remaining[index] -= 1
        self.next_spawn = now
        self.spawned = 0

    def update(self, now, active_count, difficulty, next_id):
        """Return the next enemy if the interval has passed and the cap allows.

        Args:
            now: Current game time.
            active_count: Regular enemies currently on screen.
            difficulty: Difficulty providing the on-screen cap.
            next_id: Id to give the new enemy.

        Returns:
            A new Enemy, or None.
        """
        if not self.queue or now + 1e-9 < self.next_spawn or active_count >= difficulty.enemy_cap:
            return None
        kind = self.queue.popleft()
        index = self.spawned
        self.spawned += 1
        self.next_spawn = now + self.interval
        return wave_spawn(next_id, kind, self.number, index, difficulty, now)


def wave_spawn(entity_id, kind, wave, index, difficulty, now):
    """Create one enemy with the entry lane and route for its wave.

    Lanes and routes are hand-designed per wave (pairs, triples, reversed
    order, side entries) so each wave has a recognisable formation.
    """
    lanes = (160, 352, 544, 736, 928, 1120)
    if wave == 1:
        lanes = (480, 800)
    elif wave in (2, 6):
        lanes = (240, 1040)
    elif wave in (4, 7):
        lanes = (320, 640, 960)
    elif wave == 8:
        lanes = tuple(reversed(lanes))
    x = lanes[index % len(lanes)]
    route, side = "straight", 0
    if wave in (3, 7, 11) or (wave in (9, 12) and index % 2):
        route = "sway"
    elif wave in (2, 5):
        route = "diagonal_left" if x < 640 else "diagonal_right"
    if wave == 4 and kind == "heavy":
        x = 640
    elif wave == 8 and kind == "heavy":
        x = (480, 800)[index // 3 % 2]
    elif wave == 12 and kind == "heavy":
        x = (160, 480, 800, 1120)[index // 3 % 4]
    if wave == 10:
        side = 1 if index % 2 == 0 else -1
    radius = {"scout": 16, "shooter": 22, "heavy": 30}[kind]
    pos = ((-radius if side == 1 else 1280 + radius), 110) if side else (x, 64 - radius)
    return Enemy.create(entity_id, kind, pos, difficulty, now, route, side)
