"""
Tests des transitions (sans interface graphique).

Lancement : python tests/test_transitions.py   (ou pytest tests/test_transitions.py)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from src.processing import transitions as trx


def _clips():
    a = {"id": "a", "track_index": 1, "start_time": 0.0, "duration": 4.0, "in_point": 0.0}
    b = {"id": "b", "track_index": 1, "start_time": 4.0, "duration": 2.0, "in_point": 1.0}
    return {"a": a, "b": b}


def test_every_transition_renders():
    a = np.full((90, 160, 3), 30, np.uint8)
    b = np.full((90, 160, 3), 220, np.uint8)
    for info in trx.TRANSITIONS:
        for p in (0.0, 0.5, 1.0):
            out = trx.blend(info.id, a, b, p, info.defaults())
            assert out.shape == a.shape and out.dtype == np.uint8, info.id
        assert np.allclose(trx.blend(info.id, a, b, 0.0, {}), a, atol=2), info.id
        assert np.allclose(trx.blend(info.id, a, b, 1.0, {}), b, atol=2), info.id


def test_window_centered_on_cut():
    clips = _clips()
    tr = trx.new_transition("dissolve", "a", "b", 1.0)
    assert trx.window(tr, clips) == (3.5, 4.5)
    assert trx.max_duration(tr, clips) == 2.0


def test_one_sided_windows():
    clips = _clips()
    assert trx.window(trx.new_transition("dip", None, "a", 1.0), clips) == (0.0, 1.0)
    assert trx.window(trx.new_transition("dip", "b", None, 1.0), clips) == (5.0, 6.0)


def test_validity_follows_clips():
    clips = _clips()
    tr = trx.new_transition("dissolve", "a", "b")
    assert trx.is_valid(tr, clips)
    clips["b"]["start_time"] = 5.0  # un trou entre les clips
    assert not trx.is_valid(tr, clips)
    del clips["a"]
    assert not trx.is_valid(trx.new_transition("dip", "a", None), clips)


def test_find_active_and_handles():
    clips = _clips()
    tr = trx.new_transition("dissolve", "a", "b", 1.0)
    act = trx.find_active([tr], clips, clips["a"], 3.75)
    assert act.driver_is_a and act.other is clips["b"] and abs(act.progress - 0.25) < 1e-9
    assert trx.find_active([tr], clips, clips["a"], 3.0) is None
    # B commence à in_point 1.0 : 0,25 s avant la coupe, on lit son média à 0,75 s
    assert abs(trx.clip_source_time(clips["b"], 3.75) - 0.75) < 1e-9


def test_change_type_keeps_common_params():
    tr = trx.new_transition("wipe", "a", "b")
    tr["params"]["direction"] = "top"
    trx.set_transition_type(tr, "slide")
    assert tr["type"] == "slide" and tr["params"]["direction"] == "top"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
