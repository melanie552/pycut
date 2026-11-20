import time


class MasterClock:
    """Horloge maître (secondes, temps média).

    Quand un moteur audio est attaché et qu'il fournit une position, c'est la
    sortie audio qui pilote le temps (synchro A/V parfaite). Sinon (écran noir,
    média sans audio, fin de l'audio) l'horloge murale `time.monotonic` prend le relais.
    """

    def __init__(self):
        self._running: bool = False
        self._base_time: float = 0.0
        self._last_monotonic: float = 0.0
        self._audio = None

    def attach_audio(self, audio_engine):
        self._audio = audio_engine

    @property
    def is_running(self) -> bool:
        return self._running

    def current_time(self) -> float:
        if not self._running:
            return self._base_time
        return self._base_time + max(0.0, time.monotonic() - self._last_monotonic)

    def tick(self) -> float:
        """Avance l'horloge (extrapolation murale lissée, recalée en douceur sur l'audio)."""
        if not self._running:
            return self._base_time
        now = time.monotonic()
        t = self._base_time + max(0.0, now - self._last_monotonic)
        if self._audio is not None:
            pos = self._audio.clock_position()
            if pos is not None:
                err = pos - t
                if abs(err) > 0.15:
                    t = pos if err > 0 else t  # gros écart : rattrape, ne recule jamais
                else:
                    t += err * 0.05  # correction douce : pas de saccade due aux paliers audio
        self._base_time = max(self._base_time, t)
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
        self._base_time = max(0.0, float(seconds))
        self._last_monotonic = time.monotonic()
        if self._audio is not None:
            self._audio.seek(self._base_time)