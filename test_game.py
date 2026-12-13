import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ["BEATSTRIKE_AUTOQUIT_SECONDS"] = "0.1"

import prototype as main
from timing import SongClock


class FakeTime:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class PrototypeTests(unittest.TestCase):
    def test_game_builds(self):
        self.assertTrue(hasattr(main, "BeatStrikeGame"))
        self.assertTrue(hasattr(main, "main"))
        self.assertTrue(main.GAME_TITLE)

    def test_game_starts_headlessly(self):
        game = main.BeatStrikeGame()
        game.run()
        self.assertFalse(game.running)


class SongClockTests(unittest.TestCase):
    def test_not_started_is_zero(self):
        self.assertEqual(SongClock(FakeTime()).now(), 0.0)

    def test_advances_after_start(self):
        ft = FakeTime()
        c = SongClock(ft)
        c.start()
        ft.t += 2.5
        self.assertAlmostEqual(c.now(), 2.5)

    def test_pause_freezes_and_resume_excludes_gap(self):
        ft = FakeTime()
        c = SongClock(ft)
        c.start()
        ft.t += 1.0
        c.pause()
        ft.t += 10.0          # paused for 10 s
        self.assertAlmostEqual(c.now(), 1.0)
        c.resume()
        ft.t += 0.5
        self.assertAlmostEqual(c.now(), 1.5)

    def test_restart_resets(self):
        ft = FakeTime()
        c = SongClock(ft)
        c.start()
        ft.t += 5
        c.start()
        self.assertAlmostEqual(c.now(), 0.0)


class AudiolessLevelTests(unittest.TestCase):
    """Levels without music used to have a song time stuck at 0."""

    @classmethod
    def setUpClass(cls):
        import fp
        cls.fp = fp
        cls.game = fp.Game()
        cls.game.profile.tutorial_done = True

    def _new_level(self):
        self.game._start_story_level(0)
        lv = self.game._level
        ft = FakeTime()
        lv.sync._clock = SongClock(ft)
        return lv, ft

    def test_level_without_audio_uses_wall_clock(self):
        lv, _ = self._new_level()
        self.assertFalse(lv.sync.audio_driven)

    def test_song_time_advances_and_level_keeps_running(self):
        lv, ft = self._new_level()
        dt = 1 / 60
        while not lv._countdown_done:
            lv.tick_countdown(dt)
            ft.t += dt
        for _ in range(60 * 3):
            ft.t += dt
            lv.update(dt)
        self.assertGreater(lv.sync.pos_s, 2.5)
        self.assertGreater(len(lv.notes), 0)

    def test_pause_does_not_advance_song_time(self):
        lv, ft = self._new_level()
        dt = 1 / 60
        while not lv._countdown_done:
            lv.tick_countdown(dt)
            ft.t += dt
        ft.t += 1.0
        before = lv.sync.snap()
        lv.sync.pause()
        ft.t += 30.0
        lv.sync.resume()
        after = lv.sync.snap()
        self.assertAlmostEqual(after, before, places=3)

    def test_level_terminates(self):
        lv, ft = self._new_level()
        dt = 1 / 60
        while not lv._countdown_done:
            lv.tick_countdown(dt)
            ft.t += dt
        limit = int(120 / dt)
        for _ in range(limit):
            if lv.done:
                break
            ft.t += dt
            lv.update(dt)
        self.assertTrue(lv.done)


class HitWindowTests(unittest.TestCase):
    def test_single_definition_and_ordering(self):
        import bp
        self.assertLess(bp.PERFECT_S, bp.GOOD_S)
        self.assertAlmostEqual(bp.PERFECT_S, bp.PERFECT_WINDOW / bp.PIXELS_PER_SEC)
        self.assertAlmostEqual(bp.GOOD_S, bp.GOOD_WINDOW / bp.PIXELS_PER_SEC)
        judge = bp.HitJudge(6.0)
        self.assertEqual(judge.judge(0.0), "sick")
        self.assertEqual(judge.judge((bp.PERFECT_S + bp.GOOD_S) / 2), "good")
        self.assertIsNone(judge.judge(bp.GOOD_S + 0.01))


class NoMixerTests(unittest.TestCase):
    """Browser builds of pygame may lack pygame.mixer; the game must still run."""

    def test_game_runs_without_pygame_mixer(self):
        import subprocess, sys, textwrap
        code = textwrap.dedent("""
            import os, sys
            os.environ["SDL_VIDEODRIVER"] = "dummy"
            os.environ["SDL_AUDIODRIVER"] = "dummy"
            import pygame
            del pygame.mixer
            sys.modules["pygame.mixer"] = None
            import webcompat
            assert webcompat.ensure_mixer() is False
            import fp
            g = fp.Game()
            for _ in range(10):
                g._frame()
            print("NOMIXER-OK")
        """)
        out = subprocess.run([sys.executable, "-c", code],
                             cwd=os.path.dirname(os.path.abspath(__file__)),
                             capture_output=True, text=True, timeout=120,
                             env={**os.environ, "PYTHONPATH": os.path.dirname(os.path.abspath(__file__))})
        self.assertIn("NOMIXER-OK", out.stdout, out.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
