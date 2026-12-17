import time


class MasterClock:
    """Horloge maître (secondes, temps média) avec gestion de la vitesse de lecture."""

    def __init__(self):
        self._running: bool = False
        self._base_time: float = 0.0
        self._last_monotonic: float = 0.0
        self._speed: float = 1.0
        self._audio = None

    def attach_audio(self, audio_engine):
        self._audio = audio_engine

    @property
    def speed(self) -> float:
        return self._speed

    def set_speed(self, speed: float):
        speed = float(speed)
        if speed <= 0:
            return
        if self._running:
            self.tick()
        self._speed = speed
        self._last_monotonic = time.monotonic()

    @property
    def is_running(self) -> bool:
        return self._running

    def current_time(self) -> float:
        if not self._running:
            return self._base_time
        elapsed = max(0.0, time.monotonic() - self._last_monotonic) * self._speed
        return self._base_time + elapsed

    def tick(self) -> float:
        """Avance l'horloge selon la vitesse courante (recalée en continu sur l'audio)."""
        if not self._running:
            return self._base_time
        now = time.monotonic()
        elapsed = max(0.0, now - self._last_monotonic) * self._speed
        t = self._base_time + elapsed

        if self._audio is not None:
            pos = self._audio.clock_position()
            if pos is not None:
                err = pos - t
                if abs(err) > 0.08:
                    t = pos
                else:
                    t += err * 0.2

        self._base_time = max(0.0, t)
        self._last_monotonic = now
        return self._base_time

    def start(self):
        if not self._running:
            self._last_monotonic = time.monotonic()
            self._running = True

    def pause(self):
        if self._running:
            self.tick()
            self._running = False

    def seek(self, seconds: float):
        self.seek_silent(seconds)
        if self._audio is not None:
            self._audio.seek(self._base_time)

    def seek_silent(self, seconds: float):
        """Repositionne l'horloge sans toucher au son (changement de clip en pleine lecture)."""
        self._base_time = max(0.0, float(seconds))
        self._last_monotonic = time.monotonic()