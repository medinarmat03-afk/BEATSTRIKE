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
        # Runs in its own process: BeatStrikeGame.run() calls pygame.quit(),
        # which would break every other test that shares this process.
        import subprocess, sys
        here = os.path.dirname(os.path.abspath(__file__))
        code = ("import os; os.environ['BEATSTRIKE_AUTOQUIT_SECONDS']='0.1'; "
                "import prototype as m; g = m.BeatStrikeGame(); g.run(); "
                "print('RAN', g.running)")
        out = subprocess.run([sys.executable, "-c", code], cwd=here, capture_output=True,
                             text=True, timeout=120,
                             env={**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"})
        self.assertIn("RAN False", out.stdout, out.stderr[-1500:])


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


class DialogueSpriteTests(unittest.TestCase):
    """The dialogue sprites used to slide sideways because every frame was
    scaled and centred on its own (slightly different) outline."""

    @classmethod
    def setUpClass(cls):
        import fp
        cls.fp = fp
        cls.game = fp.Game()
        cls.game.profile.tutorial_done = True

    def _screen(self, idx):
        lv = self.fp.STORY_LEVELS[idx]
        self.game._start_story_level(idx)
        return self.fp.DialogueScreen(lv, ["You: hi", lv["enemy"] + ": yo"],
                                      self.game._level.enemy, self.game.sound)

    def test_every_frame_of_a_character_has_the_same_size(self):
        for idx in range(len(self.fp.STORY_LEVELS)):
            ds = self._screen(idx)
            for frames in (ds._pl_idle, ds._pl_pose, ds._en_idle, ds._en_pose):
                # (a character can have no speaking frames if its sheet is missing)
                self.assertLessEqual(len({f.get_size() for f in frames}), 1, ds._lv["enemy"])

    def test_no_blank_frames(self):
        import pygame
        for idx in range(len(self.fp.STORY_LEVELS)):
            ds = self._screen(idx)
            for frames in (ds._pl_idle, ds._pl_pose, ds._en_idle, ds._en_pose):
                for f in frames:
                    self.assertGreater(pygame.mask.from_surface(f).count(), 0)

    def test_head_stays_put_between_frames(self):
        import pygame
        ds = self._screen(3)   # Gojo
        xs = []
        for f in ds._pl_idle:
            top = f.subsurface((0, 0, f.get_width(), f.get_height() // 2))
            xs.append(pygame.mask.from_surface(top).centroid()[0])
        self.assertLess(max(xs) - min(xs), 1.5)


class WebSongPickerTests(unittest.TestCase):
    """Choosing a song from the device in the browser build (JS side faked)."""

    class FakeState:
        def __init__(self, **kw):
            self.state, self.name, self.b64, self.err = "open", "", "", ""
            self.__dict__.update(kw)

    class FakeWindow:
        def __init__(self, st):
            self.bsPick = st
            self.evals = []

        def eval(self, js):
            self.evals.append(js)
            if "bsPick = null" in js:
                self.bsPick = None

    def setUp(self):
        import tempfile, webcompat
        self.wc = webcompat
        self.tmp = tempfile.mkdtemp()
        self._orig = webcompat._js_window
        self.addCleanup(lambda: setattr(webcompat, "_js_window", self._orig))

    def _use(self, st):
        win = self.FakeWindow(st)
        self.wc._js_window = lambda: win
        return win

    def test_safe_name(self):
        f = self.wc._safe_audio_name
        self.assertEqual(f("My Song (feat. X) [Official].MP3"), "My Song feat. X Official.mp3")
        self.assertEqual(f("../../etc/passwd.mp3"), "passwd.mp3")
        self.assertEqual(f("C:\\Users\\me\\track.ogg"), "track.ogg")

    def test_idle_waiting_and_cancel(self):
        self._use(None)
        self.assertEqual(self.wc.web_pick_audio_poll(self.tmp)[0], "idle")
        win = self._use(self.FakeState(state="open"))
        self.assertEqual(self.wc.web_pick_audio_poll(self.tmp)[0], "waiting")
        win.bsPick.state = "cancel"
        self.assertEqual(self.wc.web_pick_audio_poll(self.tmp)[0], "cancel")
        self.assertIsNone(win.bsPick)

    def test_ready_saves_the_file(self):
        import base64, os
        payload = b"ID3fake-audio-bytes"
        win = self._use(self.FakeState(state="ready", name="Cool Song.mp3",
                                       b64=base64.b64encode(payload).decode()))
        status, path = self.wc.web_pick_audio_poll(self.tmp)
        self.assertEqual(status, "ok")
        self.assertEqual(os.path.basename(path), "Cool Song.mp3")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), payload)
        self.assertIsNone(win.bsPick)

    def test_rejects_non_audio(self):
        self._use(self.FakeState(state="ready", name="notes.txt", b64="aGk="))
        status, msg = self.wc.web_pick_audio_poll(self.tmp)
        self.assertEqual(status, "error")
        self.assertIn(".mp3", msg)

    def test_music_library_picks_up_the_new_song(self):
        import fp, os, pygame
        pygame.init()   # an earlier test may have shut pygame down
        g = fp.Game()
        view = fp.MusicLibraryView(g.sound, g.music)
        dest = os.path.join(fp.GAME_DIR, "music", "zz test song.wav")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(b"RIFF....WAVE")
        self.addCleanup(lambda: os.path.exists(dest) and os.remove(dest))
        orig = (fp.IS_WEB, fp.web_pick_audio_start, fp.web_pick_audio_poll)
        def restore(): fp.IS_WEB, fp.web_pick_audio_start, fp.web_pick_audio_poll = orig
        self.addCleanup(restore)
        fp.IS_WEB = True
        fp.web_pick_audio_start = lambda: (True, "Choose a song ...")
        fp.web_pick_audio_poll = lambda d: ("ok", dest)
        view.handle_keydown(pygame.K_u)
        view.update(1 / 60)
        self.assertEqual(view._files[view._sel], dest)
        self.assertIn("Added", view._status)


if __name__ == "__main__":
    unittest.main()
