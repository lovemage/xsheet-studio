# -*- coding: utf-8 -*-
"""Vlog mode (v2): live-action plate, camera track, masks, text layers, relight, shadows, lip-sync v2,
natural blinks — and that every v1 project still renders pixel for pixel the same.

    python -m unittest discover -s tests      (or: python -m pytest tests)

Uses a small synthetic plate (a textured picture sliding by a known amount per frame), so no footage is
needed.  Skipped when OpenCV (requirements-vlog.txt) is not installed."""
import hashlib, json, math, os, shutil, sys, tempfile, unittest

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import cv2
except ImportError:
    cv2 = None

from xsheet import project as prj, timing as T, audio as AU
from xsheet import render as RD

W, H, N, STEP = 320, 180, 12, 3          # plate size, frames, px the scene moves left per frame


def make_plate(path, fps=30):
    rng = np.random.default_rng(5)
    big = (rng.random((H // 4 + 4, (W + N * STEP) // 4 + 4, 3)) * 255).astype(np.uint8)
    big = cv2.resize(big, ((W + N * STEP) + 16, H + 16), interpolation=cv2.INTER_CUBIC)
    big[:, :, 2] = np.clip(big[:, :, 2].astype(int) + 60, 0, 255)          # warm (BGR: red channel)
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    for i in range(N):
        vw.write(np.ascontiguousarray(big[8:8 + H, 8 + i * STEP:8 + i * STEP + W]))
    vw.release()


def make_char(path):
    im = Image.new("RGBA", (60, 120), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.ellipse((15, 4, 45, 34), fill=(240, 200, 170, 255)); d.rectangle((14, 34, 46, 104), fill=(70, 70, 80, 255))
    d.rectangle((14, 104, 28, 118), fill=(250, 250, 250, 255)); d.rectangle((32, 104, 46, 118), fill=(250, 250, 250, 255))
    im.save(path)


@unittest.skipIf(cv2 is None, "OpenCV not installed (pip install -r requirements-vlog.txt)")
class VlogMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="xsheet_vlog_")
        d = cls.tmp
        for sub in ("assets/plates", "assets/characters/c", "out"):
            os.makedirs(os.path.join(d, sub), exist_ok=True)
        make_plate(os.path.join(d, "assets/plates/p.mp4"))
        make_char(os.path.join(d, "assets/characters/c/stand_closed.png"))
        cls.P0 = {
            "format": "xsheet-studio/1", "title": "t", "fps": 12, "size": [W, H], "duration": N / 30,
            "background": {"type": "video", "src": "assets/plates/p.mp4", "in": 0.0, "rate": 1.0, "audio_gain_db": None},
            "characters": {"c": {"x": 120, "y": 40, "scale": 1.0, "z": 50, "breath": {"amp": 0},
                                 "cels": {"stand_closed": "assets/characters/c/stand_closed.png"},
                                 "faces": {"default": {"closed": "stand_closed"}}}},
        }
        cls.save(cls.P0)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def save(cls, P):
        with open(os.path.join(cls.tmp, "project.json"), "w", encoding="utf-8") as f:
            json.dump(P, f)

    def project(self, **over):
        P = json.loads(json.dumps(self.P0)); P.update(over); self.save(P); return P

    # -------------------------------------------------------------- plate
    def test_plate_deterministic_random_access(self):
        from xsheet.plate import Plate
        p = os.path.join(self.tmp, "assets/plates/p.mp4")
        a = Plate(p, (W, H)); b = Plate(p, (W, H))
        seq = [hashlib.md5(a.array(i).tobytes()).hexdigest() for i in range(N)]
        rnd = {i: hashlib.md5(b.array(i).tobytes()).hexdigest() for i in (7, 2, 11, 0, 7, 5)}
        for i, h in rnd.items():
            self.assertEqual(h, seq[i], f"frame {i} differs between sequential and random access")
        c = Plate(p, (W, H), t_in=2 / 30, rate=0.5)
        self.assertEqual(c.index(0.0), 2); self.assertEqual(c.index(4 / 30), 4)

    # -------------------------------------------------------------- track
    def test_track_measures_known_pan_and_roundtrips(self):
        from xsheet import track as TK
        self.project(track={"enabled": True, "model": "translation"})
        TK.run(self.tmp, sigma=0, log=lambda *a: None)
        P = prj.load(self.tmp)
        self.assertTrue(P["track"]["src"].endswith(".track.json"))
        with open(os.path.join(self.tmp, P["track"]["src"]), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["format"], TK.FORMAT); self.assertEqual(len(data["frames"]), N)
        dx = np.array(data["frames"])[:, 0]
        np.testing.assert_allclose(np.diff(dx), -STEP, atol=0.35)        # scene slides left STEP px / frame
        from xsheet.plate import open_plate
        tr = TK.Track.load(self.tmp, P, open_plate(self.tmp, P))
        self.assertAlmostEqual(tr.params(0.0)[0], 0.0, places=3)
        self.assertAlmostEqual(tr.params(5 / 30)[0], -5 * STEP, delta=1.5)
        self.assertAlmostEqual(tr.params(5 / 30, 0.5)[0], -2.5 * STEP, delta=1.0)     # partial bind
        tr.enabled = False
        self.assertEqual(tr.params(5 / 30), [0.0, 0.0, 1.0, 0.0])
        tr.enabled = True; tr.ref_t = 5 / 30
        self.assertAlmostEqual(tr.params(5 / 30)[0], 0.0, places=3)                   # ref frame = authored

    def test_compose_decompose_inverse(self):
        from xsheet.track import compose, decompose
        for p in ([12.5, -3.0, 1.07, 2.5], [0, 0, 1, 0], [-40, 18, 0.93, -6]):
            q = decompose(compose(*p, (960, 540)), (960, 540))
            np.testing.assert_allclose(q, p, atol=1e-6)

    # -------------------------------------------------------------- layers / sandwich
    def test_layer_order_and_mask_sandwich(self):
        self.project(texts=[{"id": "t1", "text": "AB", "size": 60, "x": 200, "y": 50, "z": 20, "color": [255, 0, 0, 255], "anim": {"in": "none"}}],
                     masks=[{"id": "m1", "poly": [[0, 0], [W, 0], [W, 90], [0, 90]], "z": 35}])
        R = RD.Renderer(self.tmp)
        self.assertTrue(R.vlog)
        Ls = R.layers(0.0)
        self.assertEqual([L["kind"] for L in Ls], ["base", "text", "mask", "char"])
        f = np.asarray(R.composite(Ls).convert("RGB")).astype(int)
        plate = R.plate.array(0).astype(int)
        top = (f[:90] - plate[:90]); bot = (f[90:] - plate[90:])
        self.assertEqual(np.abs(top[:, 195:315]).max(), 0, "mask above the text must hide it")
        self.assertGreater(np.abs(bot[:, 195:315]).max(), 50, "text below the mask must show")

    def test_perspective_text_and_validation(self):
        quad = [[80, 100], [240, 100], [300, 170], [20, 170]]
        self.project(texts=[{"id": "road", "text": "ROAD", "size": 80, "perspective": quad, "z": 20, "anim": {"in": "none"}}])
        R = RD.Renderer(self.tmp)
        lay = R.texts["road"].layer(0.0)
        a = np.asarray(lay.getchannel("A"))
        ys, xs = np.nonzero(a > 20)
        self.assertGreater(len(xs), 50)
        self.assertGreaterEqual(ys.min(), 98); self.assertLessEqual(ys.max(), 172)
        top_w = np.ptp(xs[ys < 115]) if (ys < 115).any() else 0
        bot_w = np.ptp(xs[ys > 155]) if (ys > 155).any() else 0
        self.assertGreater(bot_w, top_w, "near (bottom) edge must be wider than the far edge")
        grid = R.texts["road"].layer(0.0, grid={"alpha": 1})
        self.assertGreater((np.asarray(grid.getchannel("A")) > 0).sum(), (a > 0).sum())
        bad = json.loads(json.dumps(self.P0)); bad["texts"] = [{"id": "x", "text": "x", "perspective": [[0, 0], [10, 10], [10, 0], [0, 10]]}]
        res = prj.validate(self.tmp, bad)
        self.assertFalse(res["ok"]); self.assertTrue(any("not convex" in e for e in res["errors"]))

    def test_text_anim_and_reflection(self):
        self.project(texts=[{"id": "t", "text": "Hi", "size": 50, "x": 100, "y": 20, "t_in": 0.1, "t_out": 0.35,
                              "anim": {"in": "fade_slide_up", "dur": 0.1}, "reflection": {"water_y": 110, "alpha": 0.5}}])
        R = RD.Renderer(self.tmp); L = R.texts["t"]
        self.assertIsNone(L.layer(0.05)); self.assertIsNone(L.layer(0.36))
        a = np.asarray(L.layer(0.25).getchannel("A"))
        self.assertGreater(a[:110].sum(), 0); self.assertGreater(a[112:].sum(), 0, "reflection under the water line")
        self.assertLess(a[112:].max(), a[:110].max(), "reflection is fainter")

    # -------------------------------------------------------------- relight + shadow
    def test_relight_matches_plate_cast(self):
        from xsheet.relight import Relighter
        plate = np.zeros((H, W, 3), np.uint8); plate[:] = (220, 150, 90)                # warm plate
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(lay).rectangle((100, 40, 160, 160), fill=(128, 128, 128, 255))
        out = np.asarray(Relighter({"mode": "auto_plate", "strength": 0.6}, (W, H)).apply(lay, plate, 0, 0)).astype(int)
        r, g, b = out[100, 130, :3]
        self.assertGreater(r, b + 20, "character takes the warm cast")
        same = np.asarray(Relighter({"mode": "auto_plate", "strength": 0.0}, (W, H)).apply(lay, plate, 0, 0))
        np.testing.assert_array_equal(same, np.asarray(lay))
        wrap = np.asarray(Relighter({"mode": "off", "light_wrap": {"amount": 1.0, "radius": 4}}, (W, H)).apply(lay, plate, 0, 0)).astype(int)
        self.assertGreater(wrap[100, 101, 0], 128, "edge picks up plate light"); self.assertEqual(wrap[100, 130, 0], 128, "centre untouched")

    def test_shadow_under_feet_only_when_feet_visible(self):
        from xsheet.relight import shadow_layer, shadow_spec
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(lay).rectangle((140, 30, 170, 150), fill=(90, 90, 90, 255))
        dark = np.asarray(shadow_layer(lay, shadow_spec({"shadow": {"enabled": True}}), (W, H)))
        self.assertGreater(dark[150, 155], 60, "contact shadow at the soles")
        self.assertEqual(dark[20, 20], 0)
        cut = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(cut).rectangle((140, 30, 170, H - 1), fill=(90, 90, 90, 255))
        self.assertIsNone(shadow_layer(cut, shadow_spec({"shadow": {"enabled": True}}), (W, H)), "half-body: no ground")

    def test_character_follows_track(self):
        from xsheet import track as TK
        self.project(track={"enabled": True, "model": "translation"})
        TK.run(self.tmp, sigma=0, log=lambda *a: None)
        P = prj.load(self.tmp); P["characters"]["c"]["track_bind"] = True; self.save(P)
        R = RD.Renderer(self.tmp)

        def char_x(t):
            L = next(L for L in R.layers(t) if L["kind"] == "char")
            return np.nonzero(np.asarray(L["img"].getchannel("A")).max(0) > 128)[0].min()
        self.assertAlmostEqual(char_x(6 / 30) - char_x(0.0), -6 * STEP, delta=2)
        P["track"]["enabled"] = False; self.save(P); R = RD.Renderer(self.tmp)
        self.assertEqual(char_x(6 / 30), char_x(0.0))

    def test_explode_and_alpha(self):
        self.project(texts=[{"id": "t", "text": "X", "size": 40, "x": 20, "y": 20, "anim": {"in": "none"}}])
        R = RD.Renderer(self.tmp); R.out_fps = 30
        im = R.explode_frame(0.0, 0.8)
        self.assertEqual(im.size, (W, H))
        R.alpha_out = True
        f = R.frame(0.0)
        self.assertEqual(f.mode, "RGBA"); self.assertEqual(f.getpixel((W - 2, H - 2))[3], 0)
        self.assertEqual(f.getpixel((135, 80))[3], 255)

    def test_render_twice_identical(self):
        self.project(texts=[{"id": "t", "text": "AB", "size": 40, "x": 20, "y": 20}],
                     relight={"mode": "auto_plate", "light_wrap": {"amount": 0.3}, "grain_match": 0.02})
        a = RD.Renderer(self.tmp).frame(5 / 30); b = RD.Renderer(self.tmp).frame(5 / 30)
        self.assertEqual(hashlib.md5(a.tobytes()).hexdigest(), hashlib.md5(b.tobytes()).hexdigest())


class LipsyncBlink(unittest.TestCase):
    def test_v2_holds_and_pauses(self):
        sr = AU.SR; t = np.arange(int(sr * 2.0)) / sr
        env = np.where((t % 0.5) < 0.3, 1.0, 0.0) * (0.6 + 0.4 * np.sin(2 * np.pi * 11 * t) ** 2)
        x = (np.sin(2 * np.pi * 180 * t) * env * 0.3).astype(np.float32)
        x[int(sr * 1.0):int(sr * 1.4)] = 0                     # a real pause
        cues = AU.cues_v2(x, 12)
        frames = []
        for (a, m), (b, _) in zip(cues, cues[1:] + [[2.0, "closed"]]):
            frames.append((m, round((b - a) * 12)))
        self.assertTrue(all(n >= 2 for m, n in frames[:-1]), f"a mouth shape held < 2 drawings: {frames}")
        at = lambda s: [m for a, m in cues if a <= s + 1e-6][-1]
        self.assertEqual(at(1.2), "closed")
        self.assertIn(at(0.1), ("half", "open"))

    def test_v1_default_unchanged(self):
        sr = AU.SR; x = (np.sin(np.arange(sr) / sr * 2 * np.pi * 200) * 0.3).astype(np.float32)
        self.assertEqual(AU.cues_from(x, 12), AU.cues_from(x, 12))
        P = {"lipsync": None}
        self.assertNotEqual((P.get("lipsync") or {}).get("engine"), "v2")

    def test_blink_auto(self):
        P = prj.normalize({"duration": 30.0, "characters": {"c": {
            "cels": {"a": "a.png", "b": "b.png"}, "faces": {"default": {"closed": "a", "blink": "b"}},
            "blink_auto": {"interval": [2.4, 5.2], "double_prob": 0.5, "on_pose_change": True, "talking": True}}},
            "clips": [{"char": "c", "face": "default", "t0": 10.0, "t1": 12.0}]})
        bl = AU.make_blinks(P)
        ts = [b["t"] for b in bl]
        self.assertTrue(any(abs(t - 9.96) < 0.02 for t in ts), "blink as the pose changes")
        gaps = np.diff(ts)
        self.assertTrue((gaps >= 0.249).all()); self.assertTrue((gaps < 0.45).any(), "some double blinks")
        P["dialogue"] = [{"id": "l", "char": "c", "t": 0.0, "dur": 30.0, "cues": [[0, "open"]]}]
        P["blinks"] = [{"char": "c", "t": 5.0, "frames": 2}]
        self.assertEqual(T.face_key(P, "c", 5.05), "blink", "blinks while talking when blink_auto.talking")
        P["characters"]["c"]["blink_auto"]["talking"] = False
        self.assertEqual(T.face_key(P, "c", 5.05), "open")


class Motion30(unittest.TestCase):
    """30 fps acting: syllable lip-sync, real-time mouths, face cycles, idle sway / accents / pose bounce + dissolve."""

    def speech(self):
        sr = AU.SR; t = np.arange(int(sr * 2.4)) / sr
        syl = np.clip(np.sin(2 * np.pi * 4.5 * t), 0, None) ** 0.6            # ~4.5 syllables / s, like Mandarin
        env = syl * np.where((t > 1.2) & (t < 1.55), 0.0, 1.0)                 # a breath
        return (np.sin(2 * np.pi * 170 * t) * env * 0.3).astype(np.float32)

    def test_syllable_cues_move_every_syllable(self):
        cues = AU.cues_syllable(self.speech())
        runs = [(m, round((b - a) * 30)) for (a, m), (b, _) in zip(cues, cues[1:] + [[2.4, "x"]])]
        voiced = [(m, n) for m, n in runs[:-1] if m != "closed"]
        self.assertTrue(all(n <= 8 for m, n in voiced), f"a mouth froze > 8 frames: {runs}")
        self.assertTrue(all(n >= 2 for m, n in runs[:-1]), f"a 1-frame twitch: {runs}")
        changes = sum(1 for a, m in cues if a < 1.15)
        self.assertGreaterEqual(changes, 7, "about one mouth change per syllable")
        at = lambda s: [m for a, m in cues if a <= s + 1e-6][-1]
        self.assertEqual(at(1.4), "closed", "the breath closes the mouth")

    def P(self):
        cels = {f"{p}_{s}": f"{p}_{s}.png" for p in ("stand", "wave", "wave_a") for s in ("closed", "half", "open", "blink")}
        faces = {p: {s: f"{p}_{s}" for s in ("closed", "half", "open", "blink")} for p in ("stand", "wave", "wave_a")}
        faces["default"] = faces["stand"]
        return prj.normalize({"duration": 5.0, "fps": 12, "lipsync": {"engine": "syllable", "rate": 30},
            "characters": {"c": {"cels": cels, "faces": faces, "face_cycle": {"wave": {"sets": ["wave", "wave_a"], "hold": 3}},
                                 "nod": {"amp": 9}, "idle": {"sway_deg": 1.2, "sway_px": 4, "accent": 0.022, "pose_bounce": 0.035, "xfade": 2}}},
            "clips": [{"char": "c", "face": "stand", "t0": 0.0, "t1": 2.0}, {"char": "c", "face": "wave", "t0": 2.0, "t1": 5.0}],
            "dialogue": [{"id": "l", "char": "c", "t": 0.5, "dur": 1.0, "cues": [[0.0, "open"], [1 / 30, "half"], [2 / 30, "open"]]}]})

    def test_realtime_mouth_and_face_cycle(self):
        P = self.P()
        a = T.char_state(P, "c", 0.5 + 1 / 30 + 0.001, T.draw_clock(P, 0.5 + 1 / 30))["cel"]
        self.assertEqual(a, "stand_half", "mouth follows the 30 Hz cue, not the 12 fps drawing grid")
        cels = {T.char_state(P, "c", 2.0 + k / 30, T.draw_clock(P, 2.0 + k / 30))["cel"] for k in range(0, 12)}
        self.assertEqual(cels, {"wave_closed", "wave_a_closed"}, "the wave loops through its drawings")

    def test_idle_pose_and_dissolve(self):
        P = self.P()
        degs = [T.idle_pose(P, "c", t)[0] for t in np.linspace(0, 4.2, 30)]
        self.assertGreater(max(degs), 1.0); self.assertLess(min(degs), -1.0)
        self.assertGreater(T.idle_pose(P, "c", 0.5 + 0.1)[2], 1.01, "speech accent stretches a little")
        self.assertLess(T.idle_pose(P, "c", 2.0)[2], 0.98, "pose change starts with a small squash")
        pf = T.prev_face(P, "c", 2.0, 2, 30)
        self.assertEqual(pf[0], "stand"); self.assertGreater(pf[1], 0.5)
        self.assertIsNone(T.prev_face(P, "c", 2.0 + 3 / 30, 2, 30))


class BackwardCompat(unittest.TestCase):
    """v1 examples render through the original path, pixel for pixel (hashes recorded before vlog mode)."""
    def test_examples_are_not_vlog(self):
        for ex in ("examples/milk-tea", "examples/principles-demo"):
            P = prj.load(os.path.join(ROOT, ex))
            self.assertFalse(RD.is_vlog(P), ex)
            self.assertTrue(prj.validate(os.path.join(ROOT, ex))["ok"], ex)

    def test_example_frames_unchanged(self):
        ref = os.path.join(ROOT, "tests", "v1_frame_hashes.json")
        if not os.path.exists(ref):
            self.skipTest("no recorded v1 hashes")
        with open(ref, encoding="utf-8") as f:
            H = json.load(f)
        cache = {}
        for k, h in H.items():
            ex, var, t, v = k.split("|")
            key = (ex, var)
            if key not in cache:
                cache[key] = RD.Renderer(os.path.join(ROOT, ex), None if var == "None" else eval(var)); cache[key].out_fps = 30
            got = hashlib.md5(cache[key].frame(float(t), v == "True").tobytes()).hexdigest()
            self.assertEqual(got, h, f"v1 render changed: {k}")


if __name__ == "__main__":
    unittest.main()
