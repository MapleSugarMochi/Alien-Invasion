"""Loads sprites, the background and sounds from the project folder.

Paths are resolved relative to the program, never to the working directory.
Rotated and scaled images are cached so drawing stays cheap.
"""
import pygame

from settings import ROOT
from art import icon


class Resources:
    """Owns all loaded images, sounds and the background music player."""
    # Each sprite is a separate file; sizes are bounding boxes and ships keep
    # their aspect ratio inside them.
    sprite_sizes = {"player": (64, 64), "scout": (48, 48), "shooter": (64, 64),
                    "heavy": (96, 96), "boss": (384, 192),
                    "meteor_small": (64, 64), "meteor_large": (96, 96)}
    icon_sizes = {"health": 48, "missile": 48, "arc": 48, "support": 48,
                  "crosshair": 32, "lock": 48, "explosion": 80, "pulse": 18}
    sound_names = ("bullet", "missile", "explosion", "arc", "pickup", "hurt", "lock", "support", "phase", "arc_loop")

    def __init__(self):
        self.images = {}
        for name, size in self.sprite_sizes.items():
            path = ROOT / f"assets/images/craft/{name}.png"
            if not path.is_file():
                raise FileNotFoundError(f"Missing required sprite: {path}")
            source = pygame.image.load(str(path))
            # The mothership art faces down like its reference; rotate it to face up
            # like every other sprite.
            if name == "boss":
                source = pygame.transform.rotate(source, 180)
            if not source.get_flags() & pygame.SRCALPHA:
                raise ValueError(f"Sprite needs an alpha channel: {path}")
            bounds = source.get_bounding_rect(min_alpha=8)
            if not bounds.width or not bounds.height:
                raise ValueError(f"Sprite is empty: {path}")
            source = source.subsurface(bounds)
            factor = min((size[0] - 4) / bounds.width, (size[1] - 4) / bounds.height)
            fitted = pygame.transform.smoothscale(source,
                       (max(1, round(bounds.width * factor)), max(1, round(bounds.height * factor))))
            canvas = pygame.Surface(size, pygame.SRCALPHA)
            canvas.blit(fitted, fitted.get_rect(center=canvas.get_rect().center))
            self.images[name] = canvas
        self.images.update({name: icon(name, size) for name, size in self.icon_sizes.items()})
        path = ROOT / "assets/images/space.png"
        if not path.is_file():
            raise FileNotFoundError(f"Missing required background: {path}")
        self.background = pygame.image.load(str(path))
        self.scaled_images = {}
        self.rotations = {}
        self.sounds = {}
        self.audio_available = pygame.mixer.get_init() is not None
        self.sfx_volume, self.music_volume = .45, .35
        self.music_file = None
        self.warnings = []
        for name in self.sound_names:
            sound_path = ROOT / f"assets/audio/sfx/{name}.wav"
            if not sound_path.is_file():
                raise FileNotFoundError(f"Missing required sound: {sound_path}")
            if self.audio_available:
                self.sounds[name] = pygame.mixer.Sound(str(sound_path))
        if self.audio_available:
            pygame.mixer.set_num_channels(len(self.sound_names))
            # One channel per sound type: rapid repeats replace each other instead
            # of piling up.
            self.channels = {name: pygame.mixer.Channel(i) for i, name in enumerate(self.sound_names)}
        self.music = MusicPlayer(ROOT / "assets/audio/music", self.audio_available, self.warnings)
        self.music_file = next(iter(self.music.tracks.values()), None)
        self.paused = False

    def sprite(self, name, angle=0):
        """Return a sprite rotated by a whole number of degrees (cached)."""
        # Cache whole degrees only so continuous turning cannot grow the cache forever.
        key = (name, round(angle) % 360)
        if key not in self.rotations:
            self.rotations[key] = pygame.transform.rotate(self.images[name], key[1])
        return self.rotations[key]

    def flash_sprite(self, name, angle=0):
        """Return a solid white silhouette of a rotated sprite for hit flashes."""
        key = ("flash", name, round(angle) % 360)
        if key not in self.rotations:
            image = self.sprite(name, angle).copy()
            image.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
            self.rotations[key] = image
        return self.rotations[key]

    def scaled(self, name, size):
        """Return an image scaled to an exact size (cached)."""
        key = (name, size)
        if key not in self.scaled_images:
            self.scaled_images[key] = pygame.transform.smoothscale(self.images[name], size)
        return self.scaled_images[key]

    def play(self, name):
        """Play a sound effect on its own channel at the current volume."""
        if self.audio_available and name in self.sounds:
            self.channels[name].set_volume(self.sfx_volume)
            self.channels[name].play(self.sounds[name])

    def loop(self, name, playing, volume=.7):
        """Keep a looping sound running while `playing` is true, else fade it out.

        Args:
            name: Sound name, e.g. "arc_loop".
            playing: Whether the loop should be audible this frame.
            volume: Loudness relative to the sound-effect volume.
        """
        if not self.audio_available or name not in self.sounds:
            return
        channel = self.channels[name]
        channel.set_volume(self.sfx_volume * volume)
        if playing and not channel.get_busy():
            channel.play(self.sounds[name], loops=-1, fade_ms=60)
        elif not playing and channel.get_busy():
            channel.fadeout(150)

    def set_volumes(self, sfx, music):
        """Set sound-effect and music volume (0-1)."""
        self.sfx_volume, self.music_volume = sfx, music
        self.music.volume = music
        self.music.apply_volume()

    def set_paused(self, paused):
        """Pause or resume every sound effect channel and the music together."""
        if not self.audio_available or paused == self.paused:
            return
        self.paused = paused
        if paused:
            pygame.mixer.pause()
        else:
            pygame.mixer.unpause()
        self.music.set_paused(paused)


class MusicPlayer:
    """Plays one background track at a time and switches between them.

    Tracks are "waves" (waves.ogg, falling back to the older bgm.ogg) and
    "boss" (boss.ogg); any missing file is simply skipped. A change of track
    fades the old one out over FADE seconds, then starts the new one at full
    volume. While the game is paused the music pauses and fades stop advancing.
    """
    FADE = 1.0

    def __init__(self, folder, audio_available, warnings):
        self.tracks = {}
        for name in ("waves", "boss"):
            if (folder / f"{name}.ogg").is_file():
                self.tracks[name] = folder / f"{name}.ogg"
        if "waves" not in self.tracks and (folder / "bgm.ogg").is_file():
            self.tracks["waves"] = folder / "bgm.ogg"
        self.available = audio_available and bool(self.tracks)
        self.warnings = warnings
        self.current = None
        self.fade = 1.0
        self.volume = .35
        self.paused = False

    def apply_volume(self):
        """Set the mixer volume to the music setting times the current fade."""
        if self.available:
            pygame.mixer.music.set_volume(self.volume * self.fade)

    def set_paused(self, paused):
        """Pause or resume the current track where it is."""
        self.paused = paused
        if not self.available:
            return
        if paused:
            pygame.mixer.music.pause()
        else:
            pygame.mixer.music.unpause()

    def update(self, target, dt):
        """Move toward the wanted track.

        Args:
            target: "waves", "boss" or None for silence.
            dt: Seconds since the last update (ignored while paused).
        """
        if not self.available or self.paused:
            return
        target = target if target in self.tracks else None
        if self.current == target:
            self.fade = min(1.0, self.fade + dt / self.FADE)
        elif self.current is not None and self.fade > 0:
            self.fade = max(0.0, self.fade - dt / self.FADE)
        else:
            self._start(target)
        self.apply_volume()

    def _start(self, target):
        """Stop the old track and start the new one (or stay silent) at full volume."""
        pygame.mixer.music.stop()
        self.current, self.fade = None, 1.0
        if target is None:
            return
        try:
            pygame.mixer.music.load(str(self.tracks[target]))
            pygame.mixer.music.play(-1)
            self.current = target
        except pygame.error as error:
            self.warnings.append(f"Could not play {target} music, continuing without it: {error}")
            self.tracks.pop(target, None)
