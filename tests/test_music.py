"""Background music choice per screen, fades between tracks and pausing."""
import unittest
from pathlib import Path
from unittest import mock

from entities import Boss
from game import Game
from render import Renderer
from resources import MusicPlayer


class MusicTests(unittest.TestCase):
    """Which track plays where, and how switching and pausing behave."""

    def test_track_follows_screen_and_battle_phase(self):
        game = Game(menu=True)
        self.assertEqual(Renderer.music_for(game), "waves")
        game.start_session("standard", 2)
        self.assertEqual(Renderer.music_for(game), "waves")
        game.phase = "boss_warning"
        self.assertIsNone(Renderer.music_for(game))
        game.phase = "boss_fight"
        self.assertEqual(Renderer.music_for(game), "boss")
        game.pause()
        self.assertEqual(Renderer.music_for(game), "boss")
        game.open_settings()
        self.assertEqual(Renderer.music_for(game), "boss")
        game.close_settings()
        game.resume()
        game.boss = Boss(1, game.difficulty)
        game.finish("victory")
        self.assertIsNone(Renderer.music_for(game))
        tutorial = Game(level=1)
        tutorial.phase = "boss_fight"
        self.assertEqual(Renderer.music_for(tutorial), "waves")

    def test_switch_fades_out_then_starts_new_track_and_pause_freezes(self):
        mixer = mock.MagicMock()
        with mock.patch("pygame.mixer.music", mixer):
            player = MusicPlayer(Path("."), True, [])
            player.tracks = {"waves": Path("waves.ogg"), "boss": Path("boss.ogg")}
            player.available = True
            player.update("waves", 0)
            self.assertEqual((player.current, player.fade), ("waves", 1.0))
            player.update("boss", .4)
            self.assertEqual(player.current, "waves")
            self.assertAlmostEqual(player.fade, .6)
            player.set_paused(True)
            player.update("boss", .5)
            self.assertAlmostEqual(player.fade, .6)
            mixer.pause.assert_called_once()
            player.set_paused(False)
            player.update("boss", .6)
            player.update("boss", .1)
            self.assertEqual((player.current, player.fade), ("boss", 1.0))
            mixer.load.assert_called_with("boss.ogg")
            player.update(None, 1.0)
            player.update(None, 0)
            self.assertIsNone(player.current)

    def test_missing_files_mean_silence(self):
        player = MusicPlayer(Path("no-such-folder"), True, [])
        self.assertFalse(player.available)
        player.update("boss", 1)
        self.assertIsNone(player.current)


if __name__ == "__main__":
    unittest.main()
