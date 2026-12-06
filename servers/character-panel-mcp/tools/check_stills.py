"""
tools/check_stills.py -- the episode store and the still repairs, on drawn test pictures and a stand-in bible.
No GPU, no real art, no Klein: the Klein paths (render, box edit, erase) are checked by using them.

Run:  .venv/Scripts/python.exe tools/check_stills.py
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_ok = _fail = 0


def check(label, fn):
    global _ok, _fail
    try:
        fn()
    except Exception as e:
        _fail += 1
        print(f"  FAIL  {label}: {type(e).__name__}: {e}")
    else:
        _ok += 1
        print(f"  PASS  {label}")


def _stills_tests(tmp: str) -> None:
    """episode.py and still_fix.py on drawn test pictures and a stand-in bible: no GPU, no real art."""
    import types

    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    import episode as epi
    import still_fix as fix

    bible = {"ann": {"description": "a woman with short red hair and a calm, composed face; a blue coat",
                     "ref_paths": [os.path.join(tmp, "ann.png")]},
             "bo": {"description": "a man with gray hair and a faintly smug smile; a black suit",
                    "ref_paths": [os.path.join(tmp, "bo.png")]}}
    for cid in bible:
        Image.new("RGB", (80, 200), (240, 240, 240)).save(bible[cid]["ref_paths"][0])
    epi._bible = lambda: types.SimpleNamespace(get_character=lambda cid, project=None: bible.get(cid))
    path = os.path.join(tmp, "ep", "episode.json")
    frames = [{"no": 1, "section": "A", "scene": "hall", "chars": ["ann", "bo"], "prompt": "{place} they talk.",
               "desc": {"bo": "a man with gray hair; a black suit"}},
              {"no": 2, "section": "A", "scene": "hall", "chars": ["ann"], "extras": ["bo"], "prompt": "{place} x"}]
    epi.create(path, "test", "ep", frames, scenes={"hall": {"place": "In a hall;", "room_word": "hall"}},
               style="Soft anime.")

    def prompt_uses_bible_and_desc():
        ep = epi.load(path)
        p = epi.prompt_for(ep, epi.frame(ep, 1))
        assert "short red hair and a calm, composed face" in p, p      # from the bible
        assert "smug" not in p and "gray hair; a black suit" in p, p   # the frame's own desc wins
        p2 = epi.prompt_for(ep, epi.frame(ep, 2))
        assert "only other people in the hall" in p2 and p2.endswith("Soft anime."), p2
    check("prompt: bible descriptions, a frame's desc replaces one", prompt_uses_bible_and_desc)

    def refuses_unknown_cast():
        try:
            epi.create(os.path.join(tmp, "ep2", "episode.json"), "test", "ep2",
                       [{"no": 1, "chars": ["nobody"], "prompt": "x"}])
        except ValueError as e:
            assert "nobody" in str(e)
        else:
            raise AssertionError("a character not in the bible was accepted")
    check("new episode refuses a character not in the bible", refuses_unknown_cast)

    def note_holds_reroll():
        epi.update(path, 1, notes="her hand has six fingers", note_applied=False)
        assert epi.hold_reroll(path, 1) is True
        f = epi.frame(epi.load(path), 1)
        assert f["status"] == "fix" and f["reroll_after_note"], f
        assert epi.summary(path)["notes_to_apply"][0]["no"] == 1
        epi.update(path, 1, note_applied=True)
        assert epi.hold_reroll(path, 1) is False
    check("an unapplied note holds a reroll", note_holds_reroll)

    def unqueue_calls_off_a_render():
        epi.update(path, 2, status="queued", renders=[])
        assert epi.unqueue(path, [2]) == [2]
        f = epi.frame(epi.load(path), 2)
        assert f["status"] == "todo" and f["skip_once"], f
        assert epi.render(path, 2) is None                     # skipped: no GPU call, the mark is used up
        assert not epi.frame(epi.load(path), 2)["skip_once"]
        epi.unqueue(path, [2])
        epi.mark_queued(path, 2)                               # queued again: it must render this time
        assert not epi.frame(epi.load(path), 2)["skip_once"]
        epi.update(path, 2, status="rendering")
        assert epi.unqueue(path, [2]) == []                    # a running render is not touched
        epi.update(path, 2, status="todo")
    check("unqueue: a called-off render is skipped once, a requeue clears it", unqueue_calls_off_a_render)

    def approve_shows_only_approved():
        render = os.path.join(tmp, "ep", "frames", "p01_5.png")
        os.makedirs(os.path.dirname(render), exist_ok=True)
        Image.new("RGB", (64, 36), (10, 20, 30)).save(render)
        epi.attach(path, 1, render)
        f = epi.approve(path, 1)
        assert f["status"] == "approved" and len(f["renders"]) == 1, f
        assert os.path.isfile(os.path.join(tmp, "ep", "approved", "p01.png"))
    check("approve copies to approved/ and leaves only it on the card", approve_shows_only_approved)

    # a textured base (so compression noise exists), an edit (a solid patch), saved as lossy JPEG
    rng = np.random.default_rng(0)
    base = (rng.integers(0, 40, (200, 300, 3)) + np.array([120, 90, 60])).astype(np.uint8)
    base_p = os.path.join(tmp, "base.png")
    Image.fromarray(base).save(base_p)
    ed = Image.fromarray(base.copy())
    ImageDraw.Draw(ed).rectangle((200, 40, 240, 80), fill=(250, 250, 250))
    ed_p = os.path.join(tmp, "edited.jpg")
    ed.save(ed_p, quality=70)

    def author_edit_takes_only_his_change():
        r = fix.take_author_edit(base_p, ed_p, os.path.join(tmp, "taken.png"))
        assert len(r["taken"]) == 1, r
        x0, y0, x1, y1 = r["taken"][0]
        assert x0 <= 202 and x1 >= 238 and y0 <= 42 and y1 >= 78, r
        out = np.asarray(Image.open(r["path"]).convert("RGB"), int)
        assert (out[:, :150] == base[:, :150]).all(), "pixels away from the edit changed"
    check("take_author_edit: only his change, the rest lossless", author_edit_takes_only_his_change)

    # a drawn smile line on skin, with a jaw outline beside it that must not move
    skin = Image.new("RGB", (200, 120), (225, 195, 175))
    d = ImageDraw.Draw(skin)
    d.arc((60, 30, 140, 80), 20, 160, fill=(60, 40, 40), width=2)
    d.line((30, 0, 50, 119), fill=(20, 20, 20), width=2)
    skin_p = os.path.join(tmp, "smile.png")
    skin.save(skin_p)

    def shrink_keeps_curve_and_jaw():
        r = fix.shrink_feature(skin_p, os.path.join(tmp, "smile80.png"), (55, 50, 145, 85), (90, 70, 110, 82), 0.8)
        x0, _, x1, _ = r["feature"]
        out = np.asarray(Image.open(r["path"]).convert("L"), int)
        cols = np.where((out[40:90, 55:145] < 150).any(0))[0]
        w_new, w_old = cols.max() - cols.min(), x1 - x0
        assert abs(w_new / w_old - 0.8) < 0.08, (w_new, w_old)
        src = np.asarray(skin.convert("L"), int)
        assert (out[:, 25:55] == src[:, 25:55]).all(), "the jaw outline beside the smile moved"
    check("shrink_feature: 80% wide, jaw beside it untouched", shrink_keeps_curve_and_jaw)

    # a 'hand': a palm and a thumb on ONE side, on a saturated orange wall, wrist at the bottom
    wall = Image.new("RGB", (200, 200), (200, 120, 40))
    d = ImageDraw.Draw(wall)
    d.rectangle((85, 60, 115, 170), fill=(245, 225, 215))      # palm and fingers, upright
    d.rectangle((55, 110, 85, 122), fill=(245, 225, 215))      # thumb to the LEFT
    hand_p = os.path.join(tmp, "hand.png")
    wall.filter(ImageFilter.GaussianBlur(0.5)).save(hand_p)

    def mirror_moves_thumb_keeps_wrist():
        r = fix.mirror_region(hand_p, os.path.join(tmp, "hand_m.png"), (40, 50, 160, 172), (160, 170), (60, 70))
        out = np.asarray(Image.open(r["path"]).convert("RGB"), int)
        light = out[..., 2] > 150
        assert light[116, 60:80].sum() < 3, "the thumb is still on the left"
        assert light[116, 120:140].sum() > 15, "no thumb on the right"
        assert light[165, 90:110].all(), "the wrist moved"
    check("mirror_region: thumb changes side, wrist stays", mirror_moves_thumb_keeps_wrist)


if __name__ == "__main__":
    tmp = tempfile.mkdtemp(prefix="stills_test_")
    _stills_tests(tmp)
    print()
    print(f"{_ok} passed, {_fail} failed   (artifacts in {tmp})")
    sys.exit(1 if _fail else 0)
