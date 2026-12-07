# Alien Invasion

**GitHub repository:** https://github.com/MapleSugarMochi/Alien-Invasion

A top-down space shooter written in Python with **pygame**, extended well beyond the classic *Alien Invasion* project into a complete game: three levels (including an eight-step tutorial), three difficulty levels, twelve enemy waves per level, special weapons, an energy-powered fire support strike and a three-phase mothership boss.

## Overview

The player flies a ship freely around the screen, aims with the mouse and holds the left button to fire. Each level sends twelve waves of alien ships that fly in formation, shoot back and hover before leaving, while meteors drift across the battlefield. Supply capsules drop every seven seconds. After the last wave the mothership arrives; destroying it wins the level, and losing all health ends it.

The game has a full menu flow (main menu, level select with difficulty choice, settings, pause, victory and defeat screens), English and Simplified Chinese interfaces, key rebinding, volume control and settings that are saved between runs.

## Install and run

Requirements: **Python 3.13** and **pygame 2.6.1** (listed in `requirements.txt`). Tested on Windows.

From the project folder in PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

All images, sounds and the settings file are found relative to the program, so `main.py` can also be started from another folder by its full path.

## Controls

| Action | Default input |
|---|---|
| Move | W / A / S / D |
| Aim | Mouse (fixed) |
| Fire | Hold left mouse button (fixed) |
| Homing missiles | Q |
| Chain arc | E |
| Fire support | X |
| Pause / resume | Esc |

Keyboard actions can be rebound on the settings screen; the HUD and hints always show the current keys. On level select, keys 1-3 start a level directly and Enter starts the highlighted one. On the victory or defeat screen, R returns to level select.

## Features

- **Free movement and mouse aiming**: the ship moves in eight directions and turns to face the cursor; bullets fly where you aim.
- **Twelve waves per level** of three enemy types:
  - scouts that dive straight, diagonally or in a sway;
  - shooters that hover and fire aimed shots;
  - heavies that hover and fire three-way spreads.
  Each wave has its own formation and entry lanes, and an on-screen cap keeps pressure fair.
- **Meteors** with a 0.6 s warning. They block enemy bullets and hurt on contact.
- **Three-phase boss**: fan spread, then aimed bursts, then both alternating. Each phase change has a short transition, and the boss has its own health bar.
- **Win and lose conditions**: destroy the boss to win; reaching 0 HP is defeat. The result screen shows score, kills and time.
- **Three difficulty levels** (easy, standard, hard). They change enemy health, speed, bullet speed, fire rate, damage, the on-screen cap and meteor frequency.
- **Three levels**:
  - level 1 is the interactive tutorial;
  - level 2 is the base campaign;
  - level 3 has 20% more enemies and a 40% tougher boss.
- **Scoring and HUD**: health, score, active weapon and time left, Q/E charges, support energy, and the current wave and phase.

## Additional features beyond specification

These go beyond the textbook game and the coursework specification:

1. **Eight-step interactive tutorial** (level 1): movement, aim and fire, dodging meteors, health pickups, missiles, chain arc, fire support, then two waves of real combat. Steps pass only on real results; a failed step retries from its own checkpoint.
2. **Homing missiles (Q)**: limited turn rate, re-targeting and 70 px splash damage.
3. **Chain lightning (E)**: while fire is held, a continuous beam locks the target nearest the aim anywhere on screen (enemies, the boss and meteors). It keeps that target until another is clearly nearer the aim, and jumps to up to two more targets within 200 px. Damage is per second (72 / 52 / 40). The bolt ripples smoothly with forks, sparks and a looping electric hum.
4. **Charge system**: three charges activate a special weapon for 10 seconds. Weapons cannot overlap, and switching never resets the fire cooldown.
5. **Battle energy and fire support (X)**: damage fills an energy bar. When full, five lock-on strike rounds hit up to three targets each from off screen.
6. **Random supply drops** every 7 s: health, missile charge or arc charge.
7. **Bilingual interface**: English and Simplified Chinese, switchable in settings, with text that wraps for both scripts.
8. **Key rebinding** with conflict highlighting, separate sound and music volume sliders, and settings saved to `user_settings.json`. Corrupt values fall back to defaults.
9. **Swept collision detection**: fast projectiles are tested along their whole path each step, so they never pass through small targets (`geometry.py`).
10. **Deadline-based frame splitting**: each frame is cut at every scheduled event (spawns, shots, support rounds, weapon expiry), so timing is exact at any frame rate (`Game.update`).
11. **Visual effects layer** (`vfx.py`). Feedback strength is graded by importance, and effects never change the rules. It includes:
    - explosions with debris and hit flashes;
    - engine glows and missile trails;
    - three-layer parallax stars;
    - screen shake, a damage vignette and a health "ghost" bar;
    - boss attack telegraphs and a boss destruction sequence.
12. **Original synthesized sound effects** for every action, each on its own channel.
13. **Pause on focus loss**: input is released when paused, and firing needs a fresh click to resume.
14. **Automated testing**:
    - 87 unit tests;
    - an automated pilot that plays whole levels under the full rules;
    - real-window check tools that save screenshot evidence.

## Mapping to the textbook structure

The project keeps the roles of the textbook *Alien Invasion* classes, split into clearer modules:

| Textbook class | This project |
|---|---|
| `Ship` | `entities.Player` |
| `Alien` | `entities.Enemy` (scout, shooter and heavy), plus `entities.Boss` |
| `Bullet` | `weapons.Projectile` (and `weapons.Missile`) |
| `Settings` | `settings.py` (all numbers, difficulties, waves and levels) |
| `Scoreboard`, `Button` | `render.Renderer` (`draw_hud`, `draw_status` and `draw_buttons`); button areas come from `Game.buttons` |
| `GameStats` | game state in `game.Game` (score, kills, health and phase) |
| `AlienInvasion` (main loop) | `main.run` (loop) and `game.Game` (events and rules) |

## Project structure

| Module | Responsibility |
|---|---|
| `main.py` | Entry point: opens the window and runs the input → update → draw loop at 60 FPS |
| `game.py` | `Game` controller: input handling per screen, game rules, waves, damage, scoring, weapons, support and win/lose |
| `entities.py` | Player, enemies, meteors, pickups and the boss: their state and movement |
| `weapons.py` | Projectiles, homing missiles, chain-arc targeting, weapon cooldowns and charges, fire support rounds |
| `waves.py` | Wave queue and per-wave spawn lanes and routes |
| `tutorial.py` | The eight-step tutorial controller for level 1 |
| `geometry.py` | Swept circle collision and screen clipping |
| `settings.py` | Central configuration: screen, player, difficulties, enemy stats, waves and levels |
| `render.py` | Drawing of menus, battle layers, HUD and overlays; plays sounds |
| `vfx.py` | Display-only effects: glows, particles, explosions, shake and vignette |
| `art.py` | Shared colour palette and procedurally drawn icons |
| `resources.py` | Loading and caching sprites, background and sounds |
| `localization.py` | All on-screen text in English and Simplified Chinese |
| `preferences.py` | Saved language, volumes and key bindings |
| `assets/` | Sprites, background and sound effects (see `assets/manifest.md`) |
| `tests/` | Unit tests for rules, weapons, waves, boss, tutorial, menus, settings, language and effects |
| `tools/` | Automated play-through, real-window checks, sound synthesis and release packaging |
| `docs/` | Design notes, art direction and verification evidence (process notes are partly in Chinese) |

Game rules never depend on drawing: `Game` owns all state, and `Renderer` only reads it. This is why every rule can be tested without opening a window.

## Testing

Run the unit tests (87 tests):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Automated full play-through under the real rules (no wave skipping or invulnerability). It saves a JSON event log and screenshots:

```powershell
.\.venv\Scripts\python.exe tools/play_check.py --level 2 --output docs/evidence/levels/flow-level-2
```

`--level` accepts 1, 2 or 3; `--difficulty`, `--language` and `--realtime` are also available.

Real-window checks (Windows), each of which saves screenshot evidence:

```powershell
.\.venv\Scripts\python.exe tools/check_window.py      # window, input, bounds, quit
.\.venv\Scripts\python.exe tools/check_levels.py      # level entries and flows
.\.venv\Scripts\python.exe tools/check_tutorial.py    # full tutorial via public input
.\.venv\Scripts\python.exe tools/check_settings.py    # rebinding, sliders, saving
.\.venv\Scripts\python.exe tools/check_language.py    # both languages fit on screen
.\.venv\Scripts\python.exe tools/check_resources.py   # sprites and sounds
```

Automated checks cannot replace playing the game for feel, sound and balance.

## Design documents

These process documents were written during development and are mainly in Chinese:

- [Game Design.md](Game%20Design.md): rules, numbers and wave tables.
- [Development Documentation.md](Development%20Documentation.md): architecture, development stages and test plan.
- [docs/progress.md](docs/progress.md): stage-by-stage progress log.
- [docs/acceptance.md](docs/acceptance.md): verification evidence index.

## Assets

- **Sprites and background**: generated for this project, kept as separate transparent PNGs in `assets/images/`.
- **Icons and effects**: drawn in code (`art.py` and `vfx.py`).
- **Sound effects**: original, synthesized by `tools/build_audio.py`.
- **Music** (both CC0, public domain), by MintoDog on OpenGameArt:
  - "Space City" (`assets/audio/music/waves.ogg`) plays in menus, the tutorial and regular waves: https://opengameart.org/content/space-city
  - "Space Battle" (`assets/audio/music/boss.ogg`) plays during the boss fight: https://opengameart.org/content/space-battle

  The waves track fades out when the boss warning appears and the boss track starts as the mothership enters. Music and sound effects pause together with the game.

Sources and specifications are listed in `assets/manifest.md` and `docs/art-direction.md`.

## Release package

```powershell
.\.venv\Scripts\python.exe tools/build_release.py
```

This builds `dist/Alien-Invasion-candidate.zip` with a SHA256 checksum. It contains the source, requirements, assets, tests and docs, but not the local virtual environment.
