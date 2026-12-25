# -*- coding: utf-8 -*-
"""Layered host, motion sheets and the image backends (no network: the Gemini API is replaced by a fake)."""
import base64, copy, io, json, os, sys, tempfile, unittest
from unittest import mock

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from xsheet import gen, host, host_build, project as prj, sheet, timing as T  # noqa: E402
from xsheet.render import Renderer  # noqa: E402

DEMO = os.path.join(ROOT, "examples", "host-demo")
RIG = os.path.join(DEMO, "assets", "characters", "mina", "rig", "rig.json")


def png(size=(8, 8), color=(0, 255, 0)):
    b = io.BytesIO(); Image.new("RGB", size, color).save(b, "PNG"); return b.getvalue()


class TestRig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = Renderer(DEMO); cls.H = cls.R.host("mina"); cls.rig = cls.H.rig

    def test_layers_rebuild_the_base_drawing(self):
        """peeled apart and put back together, the host must look like the picture it came from"""
        im = np.asarray(host.to_image(self.rig.render(host.neutral(self.rig))), np.float32); p = host.PAD
        im = im[p:-p, p:-p]; raw = np.asarray(Image.open(os.path.join(DEMO, "assets/characters/mina/raw/base.png")).convert("RGB"), np.float32)
        solid = im[..., 3] > 254
        self.assertGreater(solid.mean(), 0.2)
        self.assertLess(np.abs(im[..., :3] - raw)[solid].mean(), 6.0)

    def test_any_frame_alone_is_the_same(self):
        a = self.R.frame(3.46).tobytes(); R2 = Renderer(DEMO); R2.frame(9.0)
        self.assertEqual(a, R2.frame(3.46).tobytes())

    def test_one_handed_gesture_leaves_the_other_arm(self):
        rest = self.rig.render(host.neutral(self.rig))
        mid = self.rig.render(host.neutral(self.rig, arms=("rest", "wave"), arms_k=0.2, style="snap", dk=0.1))
        x = int(self.rig.piv["neck"][0]) + 60; y = int(self.rig.piv["shoulder_r"][1]) + 200
        self.assertLess(np.abs(rest[y:, x:] - mid[y:, x:]).max(), 0.02)
        self.assertGreater(np.abs(rest[y:, :x - 120] - mid[y:, :x - 120]).max(), 0.3)

    def test_gestures_travel_through_the_in_betweens(self):
        seen = [self.rig.arm_at(("rest", "wave"), "smooth", k)[0] for k in np.linspace(0, 1, 40)]
        self.assertEqual(list(dict.fromkeys(seen)), ["rest", "raise1", "raise2", "wave"])
        back = [self.rig.arm_at(("wave", "rest"), "smooth", k)[0] for k in np.linspace(0, 1, 40)]
        self.assertEqual(list(dict.fromkeys(back)), ["wave", "raise2", "raise1", "rest"])

    def test_beats_and_face(self):
        self.assertEqual([b[1:3] for b in self.H.beats][:2], [("rest", "wave"), ("wave", "rest")])
        self.assertEqual(self.H.state(9.0)["face"], "surprised"); self.assertIsNone(self.H.state(1.0)["face"])

    def test_editor_state_uses_the_still_gesture(self):
        self.assertEqual(T.char_state(self.R.P, "mina", 1.5, 1.5)["cel"], "gesture_wave")


class TestValidate(unittest.TestCase):
    def test_demo_is_clean(self):
        r = prj.validate(DEMO); self.assertEqual((r["errors"], r["warnings"]), ([], []))

    def test_bad_gesture_is_reported(self):
        P = copy.deepcopy(prj.load(DEMO)); P["clips"][0]["gesture"] = "fly"
        P["clips"].append({"char": "mini", "gesture": "wave", "t0": 0, "t1": 1}); P["clips"].append({"char": "mina", "gesture": "wave", "t0": 3, "t1": 3.2, "move_style": "warp"})
        e = "\n".join(prj.validate(DEMO, P)["errors"])
        self.assertIn("unknown gesture 'fly'", e); self.assertIn("'mini' is not a layered host", e); self.assertIn("move_style", e)


class TestSheet(unittest.TestCase):
    def test_pose_sheet_and_cut(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "poses.png"); sheet.pose_sheet(out, ["walk:8", "jump:4", "wave:4"], 4, 128)
            self.assertEqual(Image.open(out).size, (512, 512))
            p = os.path.join(d, "p"); os.makedirs(p); prj.save(p, {**prj.load(DEMO), "characters": {}, "clips": [], "dialogue": [], "blinks": []})
            sheet.cut(p, "m", os.path.join(DEMO, "assets/characters/mina/raw/motion.png"), "4x4", ["walk:8", "jump:4", "wave:4"], height=200, once=["jump"], air=["jump"])
            C = json.load(open(os.path.join(p, "project.json"), encoding="utf-8"))["characters"]["m"]
            self.assertEqual([len(C["actions"][a]["frames"]) for a in ("walk", "jump", "wave")], [8, 4, 4])
            sizes = {Image.open(os.path.join(p, f)).size for f in C["cels"].values()}
            self.assertEqual(len(sizes), 1)

    def test_key_removes_green_and_keeps_colour(self):
        with tempfile.TemporaryDirectory() as d:
            im = Image.new("RGB", (60, 60), (0, 255, 0)); im.paste((200, 120, 40), (20, 20, 40, 40)); f = os.path.join(d, "a.png"); im.save(f)
            a = np.asarray(host_build.key(f)); a = a if a.max() > 1.5 else a * 255
            self.assertLess(a[5, 5, 3], 3); self.assertGreater(a[30, 30, 3], 250); self.assertLess(np.abs(a[30, 30, :3] - [200, 120, 40]).max(), 4)


class TestGen(unittest.TestCase):
    def test_every_ref_exists_and_prompts_say_keep(self):
        folder = os.path.join(DEMO, "assets", "characters", "mina")
        J = json.load(open(os.path.join(folder, "shots.json"), encoding="utf-8"))
        for n in J["shots"]:
            self.assertTrue(gen.find(folder, n), n)
            self.assertGreater(len(gen.prompt_of(J, J["shots"][n])), 60)
            self.assertEqual(gen.ref_paths(folder, J["shots"], J["shots"][n])[1], [])

    def test_api_reads_images_from_the_answer(self):
        ans = {"steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": "ok"}, {"type": "image", "data": base64.b64encode(png()).decode()}]}]}
        self.assertEqual([Image.open(io.BytesIO(b)).size for b in gen.api_images(ans)], [(8, 8)])

    def test_api_needs_a_key(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit):
            gen.call_api({})


if __name__ == "__main__":
    unittest.main()
