# -*- coding: utf-8 -*-
"""Christmas-episode additions: 3D ring text (回る文字) and the magenta matte key."""
import os, sys, unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from xsheet.text_layer import TextLayer  # noqa: E402
from xsheet import mask as MK  # noqa: E402


class RingText(unittest.TestCase):
    def ring(self, **kw):
        e = {"id": "r", "text": "ABCDEFGHIJKL", "size": 40, "color": [255, 255, 0, 255], "t_in": 0.0,
             "anim": {"in": "none"}, "ring": {"cx": 400, "cy": 300, "rx": 150, "ry": 30, "speed_deg": 90, **kw}}
        return TextLayer(".", e, (800, 600))

    def test_back_half_hidden(self):
        a = np.asarray(self.ring().layer(0.5).getchannel("A"))
        ys = np.nonzero(a > 40)[0]
        self.assertTrue(len(ys) > 0)
        # letters only on the front (lower) arc: nothing well above the ellipse centre line
        self.assertLess((ys < 300 - 30).sum(), 0.02 * len(ys))

    def test_debug_shows_back(self):
        a0 = (np.asarray(self.ring().layer(0.5).getchannel("A")) > 40).sum()
        a1 = (np.asarray(self.ring(debug_show_back=True).layer(0.5).getchannel("A")) > 10).sum()
        self.assertGreater(a1, a0)

    def test_spins(self):
        l0, l1 = np.asarray(self.ring().layer(0.0)), np.asarray(self.ring().layer(0.4))
        self.assertGreater(np.abs(l0.astype(int) - l1.astype(int)).mean(), 0.5)


class MagentaKey(unittest.TestCase):
    def test_key(self):
        rgb = np.zeros((40, 60, 3), np.uint8); rgb[:] = (40, 120, 60)
        rgb[:20] = (255, 0, 255)                                 # painted sky
        m = MK.magenta_key(rgb)
        self.assertTrue((m[:20] < 10).all()); self.assertTrue((m[20:] > 245).all())

    def test_white_tree_survives(self):
        rgb = np.zeros((10, 10, 3), np.uint8); rgb[:] = (250, 250, 250)   # a white tree the sky key would eat
        self.assertTrue((MK.magenta_key(rgb) > 245).all())


if __name__ == "__main__":
    unittest.main()
