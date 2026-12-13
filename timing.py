"""Song time source that does not depend on audio playback.

BeatStrike normally reads the song position from ``pygame.mixer.music``. When
a level has no audio (story levels ship without music, and the browser build
can't bundle any), that position is always "not playing", so the song time
would stay at 0 and the notes would never move. ``SongClock`` supplies the same
kind of time from a monotonic wall clock, with pause/resume support.
"""
from __future__ import annotations

import time
from typing import Callable


class SongClock:
    def __init__(self, time_fn: Callable[[], float] = time.perf_counter) -> None:
        self._time_fn = time_fn
        self._start: float | None = None
        self._paused_at: float | None = None
        self._paused_total = 0.0

    @property
    def running(self) -> bool:
        return self._start is not None and self._paused_at is None

    def start(self) -> None:
        """(Re)start from song time 0."""
        self._start = self._time_fn()
        self._paused_at = None
        self._paused_total = 0.0

    def stop(self) -> None:
        self._start = None
        self._paused_at = None
        self._paused_total = 0.0

    def pause(self) -> None:
        if self._start is not None and self._paused_at is None:
            self._paused_at = self._time_fn()

    def resume(self) -> None:
        if self._paused_at is not None:
            self._paused_total += self._time_fn() - self._paused_at
            self._paused_at = None

    def now(self) -> float:
        """Seconds since start(), excluding paused time. 0.0 if not started."""
        if self._start is None:
            return 0.0
        ref = self._paused_at if self._paused_at is not None else self._time_fn()
        return max(0.0, ref - self._start - self._paused_total)
