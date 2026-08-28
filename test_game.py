import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ["BEATSTRIKE_AUTOQUIT_SECONDS"] = "0.1"

import main


class BeatStrikeGameTests(unittest.TestCase):
    def test_game_builds(self):
        self.assertTrue(hasattr(main, "BeatStrikeGame"))
        self.assertTrue(hasattr(main, "main"))
        self.assertTrue(main.GAME_TITLE)

    def test_game_starts_headlessly(self):
        game = main.BeatStrikeGame()
        game.run()
        self.assertFalse(game.running)


if __name__ == "__main__":
    unittest.main()
