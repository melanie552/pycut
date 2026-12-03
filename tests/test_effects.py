"""
Tests du moteur d'effets (sans interface graphique).

Lancement : python tests/test_effects.py   (ou pytest tests/test_effects.py)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from src.processing import effect_stack as fx
from src.processing.effects_catalog import AVAILABLE_EFFECTS


def _frame(h=270, w=480):
    rng = np.random.default_rng(0)
    return rng.integers(0, 256, (h, w, 3), dtype=np.uint8)


def test_every_effect_renders():
    frame = _frame()
    for info in AVAILABLE_EFFECTS:
        out = fx.render(frame, fx.resolve([fx.new_instance(info.id)], 0.5, 0.5, 5.0))
        assert out.shape == frame.shape and out.dtype == np.uint8, info.id


def test_disabled_effect_is_skipped():
    inst = fx.new_instance("invert")
    inst["enabled"] = False
    assert fx.resolve([inst], 0, 0, 1) == []


def test_keyframes_interpolation():
    inst = fx.new_instance("blur")
    fx.set_keyframe(inst, "radius", 0.0, 0.0)
    fx.set_keyframe(inst, "radius", 2.0, 20.0)
    assert fx.value_at(inst, "radius", 1.0) == 10.0
    assert fx.value_at(inst, "radius", -1.0) == 0.0
    assert fx.value_at(inst, "radius", 5.0) == 20.0
    inst["interp"]["radius"] = "hold"
    assert fx.value_at(inst, "radius", 1.9) == 0.0


def test_removing_last_keyframe_freezes_value():
    inst = fx.new_instance("blur")
    fx.set_keyframe(inst, "radius", 1.0, 33.0)
    assert fx.remove_keyframe(inst, "radius", 1.0)
    assert not fx.is_animated(inst, "radius")
    assert inst["params"]["radius"] == 33.0


def test_legacy_project_format():
    clip = fx.normalize_clip({"effect_id": "grayscale", "start_time": 0, "duration": 2})
    assert fx.is_adjustment_clip(clip)
    assert clip["effects"][0]["effect_id"] == "grayscale"
    media = fx.normalize_clip({"file_path": "a.mp4", "effects": ["blur", "inconnu"]})
    assert [e["effect_id"] for e in media["effects"]] == ["blur"]


def test_adjustment_stack_order_and_range():
    low = {"kind": "adjustment", "track_index": 1, "start_time": 0, "duration": 4,
           "effects": [fx.new_instance("sepia")]}
    high = {"kind": "adjustment", "track_index": 0, "start_time": 2, "duration": 4,
            "effects": [fx.new_instance("invert")]}
    assert [e.effect_id for e in fx.adjustment_stack([high, low], 3.0)] == ["sepia", "invert"]
    assert [e.effect_id for e in fx.adjustment_stack([high, low], 5.0)] == ["invert"]


def test_presets_create_fresh_instances():
    a, b = fx.preset_effects("Vintage"), fx.preset_effects("Vintage")
    assert a and {e["uid"] for e in a}.isdisjoint(e["uid"] for e in b)


def test_fade_reaches_black():
    frame = np.full((108, 192, 3), 200, np.uint8)
    inst = fx.new_instance("fade", {"fade_in": 1.0, "fade_out": 0.0})
    assert fx.render(frame, fx.resolve([inst], 0.0, 0.0, 5.0)).max() == 0
    assert (fx.render(frame, fx.resolve([inst], 2.0, 2.0, 5.0)) == frame).all()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
