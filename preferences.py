"""Player preferences: language, volumes and key bindings.

Only the real game entry point loads from disk; tests and check tools use
in-memory defaults so they never touch the player's settings file.
"""
from collections import Counter
from dataclasses import dataclass, field
import json

import pygame

from localization import DEFAULT_LANGUAGE, TEXT
from settings import ROOT

PREFERENCES_PATH = ROOT / "user_settings.json"
DEFAULT_BINDINGS = {
    "move_up": pygame.K_w,
    "move_down": pygame.K_s,
    "move_left": pygame.K_a,
    "move_right": pygame.K_d,
    "missile": pygame.K_q,
    "arc": pygame.K_e,
    "support": pygame.K_x,
    "pause": pygame.K_ESCAPE,
}


def key_name(key):
    """Readable name for a pygame key code, e.g. "W", "F1" or "Escape"."""
    name = pygame.key.name(key)
    return name.upper() if len(name) == 1 or name.startswith("f") and name[1:].isdigit() else name.title()


def valid_key(key):
    """True if the value is a real pygame key code."""
    try:
        return type(key) is int and key > 0 and bool(pygame.key.name(key))
    except (ValueError, OverflowError):
        return False


@dataclass
class Preferences:
    """Saved player settings with safe defaults."""
    language: str = DEFAULT_LANGUAGE
    sfx_volume: float = .45
    music_volume: float = .35
    bindings: dict = field(default_factory=lambda: DEFAULT_BINDINGS.copy())
    path: object = None

    @classmethod
    def load(cls, path=PREFERENCES_PATH):
        """Read settings from JSON, ignoring any invalid or missing values.

        Returns:
            A Preferences object; defaults are used if the file is unreadable.
        """
        result = cls(path=path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            return result
        if not isinstance(data, dict):
            return result
        if isinstance(data.get("language"), str) and data["language"] in TEXT:
            result.language = data["language"]
        for name in ("sfx_volume", "music_volume"):
            value = data.get(name)
            if type(value) in (int, float) and 0 <= value <= 1:
                setattr(result, name, value)
        bindings = data.get("bindings")
        if isinstance(bindings, dict):
            for action in DEFAULT_BINDINGS:
                if valid_key(bindings.get(action)):
                    result.bindings[action] = bindings[action]
        return result

    def save(self):
        """Write settings atomically (temporary file, then replace).

        Returns:
            True on success or when there is no file path; False on an OS error.
        """
        if self.path is None:
            return True
        data = {"language": self.language, "sfx_volume": self.sfx_volume,
                "music_volume": self.music_volume, "bindings": self.bindings}
        temporary = self.path.with_suffix(".json.tmp")
        try:
            temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            temporary.replace(self.path)
        except OSError:
            return False
        return True

    def reset_keys(self):
        # Update in place: InputState holds a reference to this same dict.
        """Restore default key bindings."""
        self.bindings.clear()
        self.bindings.update(DEFAULT_BINDINGS)

    def conflicts(self):
        """Return the actions whose key is also bound to another action."""
        counts = Counter(self.bindings.values())
        return {action for action, key in self.bindings.items() if counts[key] > 1}
