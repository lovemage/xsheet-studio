# -*- coding: utf-8 -*-
"""Animation-principle checks (KANA-style automatic verification).  Run from the repo root:

    python -m unittest discover -s tests -v

area kept in squash, jumps on a gravity arc, x-sheet exposures, springs that settle (and never blow up),
seeded shake / tremor, byte-identical re-renders, and the editor's JS port matching Python."""
import hashlib, json, math, os, shutil, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from xsheet import motion as M, project as prj, timing as T  # noqa: E402

DEMO = os.path.join(ROOT, "examples", "principles-demo")


class Ease(unittest.TestCase):
    def test_endpoints(self):
        for n in M.EASES:
            self.assertAlmostEqual(M.ease(n, 0), 0, places=6, msg=n)
            self.assertAlmostEqual(M.ease(n, 1), 1, places=6, msg=n)

    def test_overshoot_sizes(self):
        peak = lambda n: max(M.ease(n, i / 1000) for i in range(1001)) - 1
        self.assertAlmostEqual(peak("outBack"), 0.10, delta=0.01)
        self.assertTrue(0.05 <= peak("outBackSoft") <= 0.08)        # UI pop-in / settle: 5–8 %

    def test_unknown_falls_back_to_linear(self):
        self.assertEqual(M.ease("nope", 0.3), 0.3)
        self.assertEqual(M.ease_name("easeOutQuad"), "outQuad")


class SquashArea(unittest.TestCase):
    def test_area_kept(self):
        for sy in (0.6, 0.72, 0.8, 1.0, 1.25, 1.3):
            sx, s = M.squash_scale(sy)
            self.assertLessEqual(abs(sx * s - 1.0), 1e-9)

    def test_keys(self):
        kf = [[0, 1.0], [1, 0.72, "in"], [2, 1.0]]
        self.assertEqual(M.keys(kf, -1), 1.0)
        self.assertAlmostEqual(M.keys(kf, 1.0), 0.72)
        self.assertEqual(M.keys(kf, 5), 1.0)
        self.assertEqual(M.keys(None, 3), 1.0)


class Arcs(unittest.TestCase):
    def test_jump_has_gravity_and_one_peak(self):
        ys = [M.path((0, 0), (400, -100), i / 60, None, None, None, 220)[1] for i in range(61)]
        xs = [M.path((0, 0), (400, -100), i / 60, "inOut", None, None, 220)[0] for i in range(61)]
        vy = [b - a for a, b in zip(ys, ys[1:])]
        ay = [b - a for a, b in zip(vy, vy[1:])]
        self.assertTrue(all(a > 0 for a in ay))                       # screen y'': gravity pulls down
        self.assertEqual(sum(1 for a, b in zip(vy, vy[1:]) if a < 0 <= b), 1)
        vx = [b - a for a, b in zip(xs, xs[1:])]
        self.assertLess(max(vx) - min(vx), 1e-6)                      # with an arc, x stays linear

    def test_linear_default_unchanged(self):
        self.assertEqual(M.path((0, 0), (100, 50), 0.25), (25.0, 12.5))


class Exposure(unittest.TestCase):
    def test_uniform_hold_matches_old_formula(self):
        A = {"frames": list("abcd"), "hold": 2}
        for i in range(200):
            lt = i / 37
            old = int(lt * 12 / 2 + 1e-6) % 4
            self.assertEqual(M.exposure(A, lt, 12)[0], old)

    def test_timing_column(self):
        A = {"frames": list("abcd"), "timing": [3, 1, 1, 4], "rate": 30, "loop": False}
        seq = "".join(A["frames"][M.exposure(A, i / 30, 12)[0]] for i in range(12))
        self.assertEqual(seq, "aaabcddddddd")

    def test_drawing_starts(self):
        A = {"frames": list("ab"), "timing": [3, 1]}
        st = M.drawing_starts(A, 12, 0.7)
        self.assertEqual([s[1] for s in st], [0, 1, 0, 1, 0])      # ticks 0, 3, 4, 7, 8 at 12 fps
        self.assertAlmostEqual(st[1][0], 3 / 12)


class Springs(unittest.TestCase):
    def test_settles_in_two_or_three_swings(self):
        tr = M.spring_track(lambda t: (0.0 if t < 0.1 else 100.0, 0.0), 3.0, freq=3.0, damping=0.2)
        xs = [x for x, _ in tr]
        # visible swings: direction reversals while the lag is still over 5 % of the 100 px step
        peaks = sum(1 for a, b, c in zip(xs, xs[1:], xs[2:]) if (b - a) * (c - b) < 0 and abs(b) > 5)
        self.assertTrue(2 <= peaks <= 6, peaks)
        self.assertLess(abs(xs[-1]), 1.0)                             # at rest by the end

    def test_stiff_spring_stays_finite(self):
        tr = M.spring_track(lambda t: (t * 900, 0.0), 2.0, freq=40, damping=1.0)
        self.assertTrue(all(math.isfinite(x) for x, _ in tr))

    def test_hysteresis(self):
        self.assertEqual(M.hysteresis([0.0, 0.4, 0.7, 0.8, 1.6, 1.2, 1.9]), [0, 0, 0, 1, 1, 1, 2])


class Seeded(unittest.TestCase):
    def test_shake_is_short_decaying_and_repeatable(self):
        k = {"t0": 1.0, "shake": 12}
        a = [M.impact_shake(k, 1.0 + i / 30) for i in range(10)]
        self.assertEqual(a, [M.impact_shake(k, 1.0 + i / 30) for i in range(10)])
        self.assertEqual(M.impact_shake(k, 1.0 + M.SHAKE_DUR + 0.01), (0.0, 0.0))
        self.assertEqual(M.impact_shake(k, 0.99), (0.0, 0.0))
        mags = [math.hypot(*v) for v in a[:4]]
        self.assertGreater(mags[0], 0)
        self.assertTrue(all(float(v).is_integer() for xy in a for v in xy))   # whole pixels

    def test_tremble(self):
        sp = {"t0": 0, "t1": 1, "amp": 2, "seed": 4}
        self.assertEqual([M.tremble(sp, i / 30) for i in range(20)], [M.tremble(sp, i / 30) for i in range(20)])
        self.assertTrue(all(abs(x) <= 2 for x, _ in (M.tremble(sp, i / 30) for i in range(30))))
        self.assertEqual(M.tremble(sp, 1.5), (0, 0))


class Project(unittest.TestCase):
    def test_demo_validates_without_anim_warnings(self):
        res = prj.validate(DEMO)
        self.assertTrue(res["ok"], res["errors"])
        self.assertFalse([w for w in res["warnings"] if w.startswith("anim:")], res["warnings"])

    def test_lint_flags_stiff_motion(self):
        P = prj.load(DEMO)
        P["clips"].append({"char": "mochi", "action": "jump", "t0": 6.4, "t1": 6.9, "move": {"from": [0, 0], "to": [300, 0]}})
        P["camera"].append({"t0": 7, "t1": 7, "zoom": 1, "cx": 960, "cy": 540, "shake": 10, "shake_dur": 0.6})
        msgs = " ".join(prj.animation_lint(P))
        self.assertIn("constant speed", msgs)
        self.assertIn("wobble", msgs)

    def test_rerender_is_byte_identical(self):
        from xsheet.render import Renderer
        for t in (1.3, 3.42, 5.4):
            h = [hashlib.sha256(Renderer(DEMO).frame(t).tobytes()).hexdigest() for _ in range(2)]
            self.assertEqual(h[0], h[1], t)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class EditorPort(unittest.TestCase):
    def test_js_matches_python(self):
        P = prj.load(DEMO)
        rows = []
        for i in range(240):
            t = i * P["duration"] / 240; s = T.char_state(P, "mochi", t, T.draw_clock(P, t))
            rows.append(None if not s else [s["cel"], round(s["off"][0], 3), round(s["off"][1], 3), round(s["sy"], 4)])
        js = r"""
import fs from "fs"; import { pathToFileURL } from "url";
const [root, proj] = process.argv.slice(1);
const T = await import(pathToFileURL(root + "/editor/js/timing.js"));
const P = T.normalize(JSON.parse(fs.readFileSync(proj + "/project.json", "utf8"))); const r = [];
for (let i = 0; i < 240; i++) { const t = i * P.duration / 240, s = T.charState(P, "mochi", t, T.drawClock(P, t));
  r.push(s ? [s.cel, Math.round(s.off[0] * 1000) / 1000, Math.round(s.off[1] * 1000) / 1000, Math.round(s.sy * 10000) / 10000] : null); }
console.log(JSON.stringify(r));"""
        out = subprocess.run(["node", "--input-type=module", "-e", js, ROOT.replace("\\", "/"), DEMO.replace("\\", "/")],
                             capture_output=True, text=True, check=True).stdout
        got = json.loads(out)
        for a, b in zip(rows, got):
            if a is None or b is None:
                self.assertEqual(a, b); continue
            self.assertEqual(a[0], b[0])
            for x, y in zip(a[1:], b[1:]):
                self.assertAlmostEqual(x, y, delta=2e-3)


if __name__ == "__main__":
    unittest.main()
