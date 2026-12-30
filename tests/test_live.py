# -*- coding: utf-8 -*-
"""Live motion (xsheet/live.py): continuous mouth / eyes, head-only motion, hair springs."""
import os, shutil, sys, tempfile, unittest

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from xsheet import live as LV  # noqa: E402

W, H = 200, 300


def drawing(mouth="closed", eyes="open"):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rectangle((40, 20, 160, 290), fill=(180, 190, 230, 255))          # bluish hair block
    d.rectangle((60, 150, 140, 290), fill=(230, 215, 190, 255))         # warm body
    d.ellipse((60, 30, 140, 130), fill=(250, 225, 210, 255))            # face
    for x in (80, 110):
        if eyes == "open":
            d.ellipse((x, 60, x + 12, 80), fill=(40, 60, 120, 255))
        else:
            d.line((x, 76, x + 12, 76), fill=(40, 30, 30, 255), width=2)
    if mouth == "closed":
        d.line((90, 105, 110, 105), fill=(120, 40, 40, 255), width=2)
    else:
        h = 4 if mouth == "half" else 9
        d.ellipse((90, 103 - h, 110, 105 + h), fill=(150, 40, 50, 255))
    return im


def unpad(res):
    im, pad = res
    a = np.asarray(im).astype(int)
    return a[pad:a.shape[0] - pad, pad:a.shape[1] - pad] if pad else a


class FakeR:
    def __init__(self, d, P):
        self.d, self.P, self._c = d, P, {}

    def path(self, rel):
        return os.path.join(self.d, rel)

    def cel(self, cid, name):
        C = self.P["characters"][cid]
        if name not in self._c:
            im = Image.open(self.path(C["cels"][name])).convert("RGBA")
            s = C["scale"]
            self._c[name] = (im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS), (0, 0))
        return self._c[name]


class LiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        for m in ("closed", "half", "open"):
            drawing(m).save(os.path.join(cls.d, f"{m}.png"))
        drawing("closed", "shut").save(os.path.join(cls.d, "blink.png"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def project(self, live):
        return {"fps": 12, "duration": 4.0, "blinks": [{"char": "a", "t": 1.0, "frames": 2}],
                "dialogue": [{"char": "a", "t": 0.5, "dur": 2.0, "cues": [[0.0, "closed"], [0.2, "open"], [0.6, "half"], [1.0, "closed"]]}],
                "characters": {"a": {"scale": 1.0, "cels": {k: f"{k}.png" for k in ("closed", "half", "open", "blink")},
                                     "faces": {"default": {k: k for k in ("closed", "half", "open", "blink")}},
                                     "blink_auto": {"talking": True}, "nod": {"amp": 2, "min_gap": 0.5}, "live": live}}}

    def test_mouth_is_continuous(self):
        P = self.project({})
        vals = [LV.mouth_open(P, "a", t) for t in np.arange(0, 3.5, 1 / 30)]
        self.assertEqual(vals[0], 0.0)
        self.assertGreater(max(vals), 0.95)
        self.assertLess(max(abs(a - b) for a, b in zip(vals, vals[1:])), 0.75)   # no 0 -> 1 pop in one frame
        self.assertLess(vals[-1], 0.02)                                         # closes after the line

    def test_blink_curve(self):
        P = self.project({})
        self.assertEqual(LV.eye_close(P, "a", 0.9), 0.0)
        self.assertAlmostEqual(LV.eye_close(P, "a", 1.1), 1.0)
        mid = LV.eye_close(P, "a", 1.03)
        self.assertTrue(0.0 < mid < 1.0)

    def test_face_morph_between_keys(self):
        P = self.project({"head": {"tilt_deg": 0}})
        lv = LV.Live(FakeR(self.d, P), "a")
        fs = P["characters"]["a"]["faces"]["default"]
        closed = np.asarray(lv.R.cel("a", "closed")[0]).astype(int)
        f0 = np.asarray(lv.face(fs, 0.3)).astype(int)                       # before the line: the closed drawing
        self.assertEqual(np.abs(f0 - closed).max(), 0)
        boxes = lv.face_boxes(fs)
        self.assertIn("mouth", boxes); self.assertIn("eyes", boxes)

    def test_eyes_half_closed_frame(self):
        P = self.project({})
        lv = LV.Live(FakeR(self.d, P), "a")
        fs = P["characters"]["a"]["faces"]["default"]
        o = np.asarray(lv.R.cel("a", "closed")[0]).astype(int); b = np.asarray(lv.R.cel("a", "blink")[0]).astype(int)
        m = np.asarray(lv.face(fs, 1.03)).astype(int)
        bx = lv.face_boxes(fs)["eyes"]
        reg = (slice(bx[1], bx[3]), slice(bx[0], bx[2]))
        self.assertGreater(np.abs(m[reg] - o[reg]).sum(), 0)
        self.assertGreater(np.abs(m[reg] - b[reg]).sum(), 0)

    def test_warp_identity_without_motion(self):
        P = self.project({"head": {"tilt_deg": 0, "turn_px": 0, "nod_px": 0, "accent_deg": 0}})
        lv = LV.Live(FakeR(self.d, P), "a")
        im = lv.R.cel("a", "closed")[0]
        self.assertIs(lv.warp(im, "closed", 1.3)[0], im)

    def test_head_moves_body_stays(self):
        P = self.project({"head": {"pivot": [100, 140], "chin": 130, "neck": 15, "x0": 60, "x1": 140, "tilt_deg": 4, "turn_px": 4}})
        lv = LV.Live(FakeR(self.d, P), "a")
        im = lv.R.cel("a", "closed")[0]
        a = np.asarray(im).astype(int); b = unpad(lv.warp(im, "closed", 1.4))
        self.assertGreater(np.abs(a[30:130] - b[30:130]).sum(), 0)           # head
        self.assertEqual(np.abs(a[200:] - b[200:]).max(), 0)                # body untouched (no hair config)

    def test_hair_springs_start_at_rest_and_swing(self):
        P = self.project({"head": {"pivot": [100, 140], "chin": 130, "x0": 60, "x1": 140},
                          "hair": {"root_y": 130, "tip_y": 290, "min_area": 100}})
        lv = LV.Live(FakeR(self.d, P), "a")
        self.assertAlmostEqual(lv.sway(0.0, 0, 0.0), 0.0, places=6)
        sw = [abs(lv.sway(t, 0, 0.0)) for t in np.arange(0, 4, 0.05)]
        self.assertGreater(max(sw), 0.3)
        im = lv.R.cel("a", "closed")[0]
        a = np.asarray(im).astype(int); b = unpad(lv.warp(im, "closed", 2.0))
        self.assertGreater(np.abs(a[220:, 40:60] - b[220:, 40:60]).sum(), 0)  # hair tips (outside the body) moved

    def test_parts_swing_with_the_hair_springs(self):
        P = self.project({"head": {"pivot": [100, 140], "chin": 130, "x0": 60, "x1": 140, "tilt_deg": 0, "turn_px": 0,
                                   "nod_px": 0, "accent_deg": 0},
                          "parts": [{"name": "scarf", "box": [60, 150, 140, 290], "rgb": {"r": [200, 255], "g": [180, 255], "b": [150, 230]},
                                     "follow": "body", "root_y": 150, "tip_y": 290, "amp": 6.0, "min_area": 50}]})
        lv = LV.Live(FakeR(self.d, P), "a")
        im = lv.R.cel("a", "closed")[0]
        self.assertGreater(lv.part_mask(0, "closed", im).sum(), 100)
        diffs = [np.abs(np.asarray(im).astype(int) - unpad(lv.warp(im, "closed", t)))[250:, 55:145].sum()
                 for t in (0.7, 1.3, 2.1)]
        self.assertGreater(max(diffs), 0)                                     # the body-coloured part moved
        a = np.asarray(im).astype(int); b = unpad(lv.warp(im, "closed", 1.3))
        self.assertEqual(np.abs(a[:20] - b[:20]).max(), 0)                   # nothing else (no head motion)

    def test_head_at_the_top_edge_is_not_cut(self):
        top = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(top)
        d.ellipse((60, 0, 140, 100), fill=(250, 225, 210, 255))             # head touching the cel's top edge
        d.rectangle((60, 120, 140, 290), fill=(230, 215, 190, 255))
        top.save(os.path.join(self.d, "edge.png"))
        P = self.project({"head": {"pivot": [100, 110], "chin": 100, "neck": 15, "x0": 60, "x1": 140,
                                   "tilt_deg": 0, "turn_px": 0, "accent_deg": 0, "nod_px": 0}})
        P["characters"]["a"]["cels"]["edge"] = "edge.png"
        P["characters"]["a"]["live"]["head"]["tilt_deg"] = 6.0
        lv = LV.Live(FakeR(self.d, P), "a")
        im = lv.R.cel("a", "edge")[0]
        out, pad = lv.warp(im, "edge", 1.3)
        self.assertGreater(pad, 0)
        al = np.asarray(out)[..., 3]
        self.assertGreater(int(al[:pad].max()), 0)                           # the tilted head reaches above row 0
        self.assertGreaterEqual(int((al > 128).sum()), int((np.asarray(im)[..., 3] > 128).sum() * 0.98))

    def test_live_check_writes_overlay_and_suggests(self):
        from xsheet import project as prj
        from xsheet.live_check import check
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, "assets"), exist_ok=True)
            for k in ("closed", "half", "open", "blink"):
                shutil.copy2(os.path.join(self.d, f"{k}.png"), os.path.join(d, "assets", f"{k}.png"))
            P = prj.blank("t", 3.0)
            P["characters"] = {"a": {"name": "a", "x": 0, "y": 0, "scale": 1.0, "z": 50,
                                     "cels": {k: f"assets/{k}.png" for k in ("closed", "half", "open", "blink")},
                                     "faces": {"default": {k: k for k in ("closed", "half", "open", "blink")}},
                                     "live": {"hair": {"min_area": 100}}}}
            prj.save(d, P)
            res = check(d)
            cid, dst, warn, sug, stats = res[0]
            self.assertTrue(os.path.exists(dst))
            self.assertIn("pivot", sug["head"])
            self.assertGreater(stats["hair_share"], 0.05)                       # the bluish block is found as hair
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
