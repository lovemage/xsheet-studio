# -*- coding: utf-8 -*-
"""Layered host, motion sheets and the image backends (no network: the Gemini API is replaced by a fake)."""
import base64, copy, http.client, io, json, os, sys, tempfile, threading, unittest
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


    def test_swinging_arm_is_not_cut_off(self):
        """the hanging hand travels > 100 px in a snap: every pixel of it must still be there"""
        S = host.neutral(self.rig, arms=("rest", "point_up"), arms_k=0.29, style="snap", dk=0.0)
        G = self.rig.J["arms"]["rest"]; a, x, y = self.rig.arm("rest", *self.rig.arm_at(S["arms"], "snap", 0.29)[1:], S)
        self.assertGreater(float(a[..., 3].sum()) / float(self.rig.pic(G)[0][..., 3].sum()), 0.97)

    def test_snap_back_to_rest_goes_down(self):
        self.assertLess(self.rig.arm_at(("wave", "rest"), "snap", 0.2)[1], 0)
        self.assertGreater(self.rig.arm_at(("rest", "wave"), "snap", 0.2)[1], 0)

    def test_crossed_arms_rise_into_place(self):
        rig = host.Rig(RIG); rig.J["arms"]["present"]["side"] = "C"; S = host.neutral(rig, arms=("rest", "present"))
        row = lambda act: (lambda a, x, y: (a[..., 3].sum(1) * (np.arange(a.shape[0]) + y)).sum() / a[..., 3].sum())(*rig.arm("present", act, 0.0, S))
        self.assertGreater(row(-0.28), row(0.0) + 20)          # still below its place while landing

    def beats(self, *clips):
        P = prj.load(DEMO); P["clips"] = [{"char": "mina", "gesture": g, "t0": a, "t1": b} for g, a, b in clips]
        return [(round(b[0], 2), b[1], b[2]) for b in Renderer(DEMO, P=P).host("mina").beats]

    def test_gestures_without_a_gap_do_not_pass_through_rest(self):
        self.assertEqual(self.beats(("wave", 1, 2.0833), ("present", 2.0833333333, 4)), [(1, "rest", "wave"), (2.08, "wave", "present"), (4, "present", "rest")])
        self.assertEqual(self.beats(("wave", 1, 3), ("present", 3.2, 5))[1], (3.2, "wave", "present"))

    def test_a_change_waits_for_the_one_before(self):
        b = self.beats(("wave", 1, 3), ("present", 1.1, 2.5))
        self.assertEqual(b[1], (1.46, "wave", "present"))
        self.assertTrue(all(x[2] == y[1] and y[0] - x[0] >= 0.459 for x, y in zip(b, b[1:])), b)

    def test_host_without_preview_cels_is_still_drawn(self):
        P = prj.load(DEMO); C = P["characters"]["mina"]; a = Renderer(DEMO, P=copy.deepcopy(P)).frame(1.5).tobytes()
        C["cels"] = {}; C["faces"] = {}
        self.assertEqual(a, Renderer(DEMO, P=P).frame(1.5).tobytes())

    def test_rig_cannot_leave_the_project(self):
        P = prj.load(DEMO); P["characters"]["mina"]["host"]["rig"] = "../../README.md"
        with self.assertRaises(ValueError):
            Renderer(DEMO, P=P).host("mina")


class TestValidate(unittest.TestCase):
    def test_demo_is_clean(self):
        r = prj.validate(DEMO); self.assertEqual((r["errors"], r["warnings"]), ([], []))

    def test_bad_gesture_is_reported(self):
        P = copy.deepcopy(prj.load(DEMO)); P["clips"][0]["gesture"] = "fly"
        P["clips"].append({"char": "mini", "gesture": "wave", "t0": 0, "t1": 1}); P["clips"].append({"char": "mina", "gesture": "wave", "t0": 3, "t1": 3.2, "move_style": "warp"})
        e = "\n".join(prj.validate(DEMO, P)["errors"])
        P = prj.load(DEMO); P["characters"]["mina"]["host"]["rig"] = "../../README.md"
        self.assertIn("path outside", "\n".join(prj.validate(DEMO, P)["errors"]))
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


    def test_key_uses_the_transparency_of_palette_pictures(self):
        with tempfile.TemporaryDirectory() as d:
            im = Image.new("RGBA", (60, 60), (0, 0, 0, 0)); im.paste((200, 120, 40, 255), (20, 20, 40, 40)); f = os.path.join(d, "a.png")
            im.quantize(16, method=Image.Quantize.FASTOCTREE).save(f); a = host_build.key(f)
            self.assertLess(a[5, 5, 3], 0.05); self.assertGreater(a[30, 30, 3], 0.95)


class TestGen(unittest.TestCase):
    def project(self, d, shots):
        f = os.path.join(d, "assets", "characters", "a"); os.makedirs(os.path.join(f, "raw"))
        with open(os.path.join(f, "shots.json"), "w") as h:
            json.dump({"shots": shots}, h)
        return f

    def test_redo_stops_at_a_failed_reference(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.project(d, {"base": {"prompt": "x"}, "b": {"ref": ["base"], "do": "y"}, "c": {"ref": ["b"], "do": "z"}})
            for n in ("base", "b", "c"):
                Image.new("RGB", (4, 4)).save(os.path.join(f, "raw", n + ".png"))
            calls = []

            def fail(*a, **k):
                calls.append(1); raise ValueError("bad answer")
            with mock.patch.dict(gen.BACKENDS, {"agy": fail}):
                self.assertEqual(sorted(gen.run(d, "a", redo=True)), ["b", "base", "c"])
            self.assertEqual(len(calls), 1)

    def test_names_and_refs_stay_in_the_project(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.project(d, {"../../x": {"prompt": "x"}})
            with self.assertRaises(SystemExit):
                gen.load_shots(f)
            with self.assertRaises(SystemExit):
                gen.ref_paths(f, {}, {"ref": ["../../../../secret.png"]})

    def test_two_takes_in_one_second_are_both_kept(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.project(d, {"base": {"prompt": "x"}})
            for i in range(4):
                p = os.path.join(d, "n.png"); Image.new("RGB", (4, 4), (i, 0, 0)).save(p); gen.store(p, f, "base")
            self.assertEqual(len(os.listdir(os.path.join(f, "raw", "takes"))), 3)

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


class TestServer(unittest.TestCase):
    """the editor's local server, on a free port"""
    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        from xsheet import server
        cls.State = server.State; server.State.root = os.path.realpath(DEMO); server.State.vlogP = server.State.R = None
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H); threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def ask(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=60)
        c.request(method, path, body, headers or {}); r = c.getresponse(); d = r.read(); c.close(); return r.status, d

    def test_host_picture_and_errors(self):
        s, d = self.ask("GET", "/api/host?char=mina&t=1.5&w=640")
        self.assertEqual((s, Image.open(io.BytesIO(d)).size), (200, (640, 360)))
        self.assertEqual([self.ask("GET", "/api/host?" + q)[0] for q in ("char=mina&t=x", "char=mina&t=nan", "char=nobody", "char=mini")], [400, 400, 404, 404])

    def test_bad_state_and_foreign_pages_are_refused(self):
        self.assertEqual(self.ask("POST", "/api/vlog/state", "[]")[0], 400)
        self.assertEqual(self.ask("POST", "/api/vlog/state", json.dumps({"characters": {"a": {"host": {"rig": "../../../x/rig.json"}}}}))[0], 400)
        self.assertEqual(self.ask("POST", "/api/vlog/state", "{}", {"Origin": "https://example.com"})[0], 403)
        self.assertEqual(self.ask("GET", "/p/../../README.md")[0], 404)


if __name__ == "__main__":
    unittest.main()
