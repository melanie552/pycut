"""
Tests du moteur audio (sans interface graphique).

Lancement : python tests/test_audio.py   (ou pytest tests/test_audio.py)

Un fichier WAV de test (sinus 440 Hz) est créé dans un dossier temporaire, et
le cache de décodage est redirigé vers ce dossier.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from src.processing import audio_engine as ae
from src.processing import effect_stack as fx
from src.processing import transitions as trx
from src.processing.audio_effects import AUDIO_EFFECTS, apply_audio_effect
from src.processing.exporter import write_audio_file

RATE = ae.SAMPLE_RATE
_TMP = Path(tempfile.mkdtemp(prefix="pycut_audio_"))
ae.AUDIO_CACHE._dir = _TMP / "cache"


def _sine_file(name: str = "sinus.wav", seconds: float = 4.0, amplitude: float = 0.5) -> str:
    path = _TMP / name
    if not path.exists():
        t = np.arange(int(seconds * RATE)) / RATE
        wave = (np.sin(2 * np.pi * 440 * t) * amplitude * 32767).astype(np.int16)
        write_audio_file(str(path), np.stack([wave, wave], axis=1))
    return str(path)


def _clip(**extra) -> dict:
    clip = {
        "id": extra.pop("id", "c1"),
        "name": "sinus",
        "file_path": _sine_file(),
        "track_index": 0,
        "start_time": 0.0,
        "duration": 2.0,
        "in_point": 0.0,
    }
    clip.update(extra)
    return clip


AUDIO_TRACK = [{"type": "audio", "name": "Audio 1"}]


def _render(clips, tracks=None, transitions=None, start=0.0, duration=2.0) -> np.ndarray:
    pcm = ae.render_range(clips, tracks or AUDIO_TRACK, transitions or [], start, duration)
    return pcm.astype(np.float32) / 32767.0


def _peak(pcm: np.ndarray) -> float:
    return float(np.abs(pcm).max()) if len(pcm) else 0.0


def test_plain_clip_is_rendered():
    out = _render([_clip()])
    assert out.shape == (2 * RATE, 2)
    assert abs(_peak(out) - 0.5) < 0.01


def test_clip_position_on_timeline():
    out = _render([_clip(start_time=1.0, duration=1.0)], duration=3.0)
    assert _peak(out[: RATE - 10]) == 0.0
    assert _peak(out[RATE + 10 : 2 * RATE - 10]) > 0.45
    assert _peak(out[2 * RATE + 10 :]) == 0.0


def test_volume_in_decibels():
    clip = _clip()
    ae.clip_audio(clip)["params"]["volume"] = -6.0
    assert abs(_peak(_render([clip])) - 0.5 * 10 ** (-6 / 20)) < 0.01


def test_volume_keyframes():
    clip = _clip()
    audio = ae.clip_audio(clip)
    fx.set_keyframe(audio, "volume", 0.0, ae.VOLUME_MIN_DB)
    fx.set_keyframe(audio, "volume", 2.0, 0.0)
    out = _render([clip])
    assert _peak(out[:2000]) < 0.01
    assert _peak(out[-3000:]) > 0.4


def test_muted_detached_and_track_flags():
    muted = _clip()
    ae.clip_audio(muted)["muted"] = True
    assert _peak(_render([muted])) == 0.0
    assert _peak(_render([_clip(audio_detached=True)])) == 0.0
    assert _peak(_render([_clip()], [{"type": "audio", "muted": True}])) == 0.0
    tracks = [{"type": "audio"}, {"type": "audio", "solo": True}]
    assert _peak(_render([_clip(track_index=0)], tracks)) == 0.0
    assert _peak(_render([_clip(track_index=1)], tracks)) > 0.4


def test_track_volume():
    out = _render([_clip()], [{"type": "audio", "volume": -12.0}])
    assert abs(_peak(out) - 0.5 * 10 ** (-12 / 20)) < 0.01


def test_balance_full_left():
    clip = _clip()
    ae.clip_audio(clip)["params"]["pan"] = -100.0
    out = _render([clip])
    assert _peak(out[:, 0]) > 0.45 and _peak(out[:, 1]) == 0.0


def test_crossfade_on_transition():
    a = _clip(id="a", start_time=0.0, duration=2.0, in_point=0.0)
    b = _clip(id="b", start_time=2.0, duration=2.0, in_point=0.0)
    tr = trx.new_transition("dissolve", "a", "b", 1.0)
    out = _render([a, b], transitions=[tr], duration=4.0)
    # En fondu enchaîné à puissance constante, le son ne disparaît jamais
    window = out[int(1.5 * RATE) : int(2.5 * RATE)]
    rms = np.sqrt(np.mean(window.reshape(-1, 2 * 441) ** 2, axis=1))
    assert rms.min() > 0.2


def test_fade_from_black_on_single_clip():
    clip = _clip()
    tr = trx.new_transition("dissolve", None, "c1", 1.0)
    out = _render([clip], transitions=[tr])
    assert _peak(out[:200]) < 0.01 and _peak(out[RATE + 100 :]) > 0.45


def test_every_audio_effect_runs():
    for info in AUDIO_EFFECTS:
        clip = _clip(effects=[fx.new_instance(info.id)])
        out = _render([clip], duration=1.0)
        assert out.shape == (RATE, 2), info.id
        assert np.isfinite(out).all(), info.id


def test_audio_effects_are_ignored_by_video_render():
    frame = np.full((54, 96, 3), 120, np.uint8)
    stack = fx.resolve([fx.new_instance("audio_echo"), fx.new_instance("audio_gain")], 0, 0, 1)
    assert stack == []
    assert (fx.render(frame, stack) == frame).all()


def test_numpy_effects():
    pcm = np.full((1000, 2), 0.5, np.float32)
    assert abs(apply_audio_effect("audio_gain", pcm, {"gain": -6.0}).max() - 0.5 * 10 ** (-6 / 20)) < 1e-3
    swapped = apply_audio_effect("audio_channels", np.stack([np.ones(10), np.zeros(10)], 1).astype(np.float32))
    assert swapped[:, 0].max() == 0 and swapped[:, 1].min() == 1
    loud = apply_audio_effect("audio_saturation", pcm, {"drive": 30.0, "output": 0.0, "mode": "hard"})
    assert loud.max() <= 1.0 + 1e-6


def test_peak_and_normalize_target():
    peak = ae.clip_peak_db(_clip())
    assert abs(peak - 20 * np.log10(0.5)) < 0.1


def test_remaining_pieces_after_reattach():
    sound = _clip(start_time=5.0, in_point=0.0, duration=30.0)
    # Le morceau de vidéo rattaché utilise le média de 10 à 20 s
    assert ae.remaining_pieces(sound, 10.0, 20.0) == [(5.0, 0.0, 10.0), (25.0, 20.0, 10.0)]
    assert ae.remaining_pieces(sound, 0.0, 10.0) == [(15.0, 10.0, 20.0)]
    assert ae.remaining_pieces(sound, 0.0, 30.0) == []


def test_link_group_survives_old_format():
    assert ae.link_group({"id": "v", "audio_detached": True}) == "v"
    assert ae.link_group({"id": "a", "linked_to": "v"}) == "v"
    assert ae.link_group({"id": "x", "link_group": "g", "linked_to": "v"}) == "g"
    assert ae.link_group({"id": "y"}) is None


def test_old_project_clip_without_audio_settings():
    clip = _clip()
    clip.pop("audio", None)
    assert ae.clip_audio(clip)["params"]["volume"] == 0.0
    assert ae.is_clip_audible(clip)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
