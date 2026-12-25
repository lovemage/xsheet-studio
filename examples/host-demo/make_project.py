# -*- coding: utf-8 -*-
"""Builds this example from the raw shots:  python examples/host-demo/make_project.py   (from the repo root)

    raw/motion.png  --sheet-->       16 cels of a small full-body Mina (walk, jump, wave)
    raw/*.png|jpg   --host-build-->  the layered host
and writes project.json.  No image AI is needed: the raw shots are in the repo."""
import json, math, os, sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, ROOT)
from xsheet import host_build, project as prj, sheet  # noqa: E402

RAW = os.path.join(HERE, "assets", "characters", "mina", "raw")
LINES = [(0.9, 2.1, "Hi! I'm Mina, a host made of layers.", "嗨！我是 Mina，由圖層組成的主持人。"),
         (3.4, 2.1, "One picture gives sixteen poses.", "一張圖就有十六格連續動作。"),
         (6.0, 2.3, "Arms, hair and face all move on their own.", "手臂、頭髮、臉，各自都能動。"),
         (9.7, 1.7, "So every change is free!", "所以之後怎麼改都免費！")]


def background():
    """a plain studio wall and floor"""
    y, x = np.mgrid[0:1080, 0:1920].astype(np.float32)
    wall = np.array([226, 233, 240], np.float32) - (y / 1080)[..., None] * np.array([26, 20, 12], np.float32)
    glow = np.exp(-(((x - 1340) / 620) ** 2 + ((y - 420) / 460) ** 2))[..., None]; a = wall + glow * np.array([26, 20, 8], np.float32)
    for i, (cx, cy, r, c) in enumerate([(1340, 480, 430, (250, 205, 120)), (330, 250, 150, (178, 205, 226)), (690, 160, 70, (240, 170, 150))]):
        m = np.clip(r - np.hypot(x - cx, y - cy), 0, 1)[..., None] * (0.75 if i == 0 else 0.8); a = a * (1 - m) + np.array(c, np.float32) * m
    m = np.clip(y - 900, 0, 1)[..., None]; a = a * (1 - m) + np.array([150, 170, 190], np.float32) * m
    os.makedirs(os.path.join(HERE, "assets", "bg"), exist_ok=True)
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(os.path.join(HERE, "assets", "bg", "studio.png"), optimize=True)


def cues(d):
    """this example has no voice files, so the mouth follows a made-up syllable rhythm (real projects: xsheet build)"""
    out, t, i = [], 0.0, 0
    while t < d - 0.2:
        out += [[round(t, 3), ("half", "open", "half", "open", "open")[i % 5]], [round(t + (0.13, 0.17, 0.11, 0.2, 0.15)[i % 5], 3), "closed" if i % 3 == 2 else "half"]]
        t += (0.19, 0.24, 0.21, 0.27, 0.2)[i % 5]; i += 1
    return out + [[round(d - 0.12, 3), "closed"]]


def main():
    background()
    P = {"format": prj.FORMAT, "title": "Host demo - a layered host and a motion sheet", "fps": 12, "size": [1920, 1080], "duration": 12.0,
         "background": "assets/bg/studio.png", "light": {"rgb": [255, 255, 255], "amount": 0.0}, "look": {"golden_gain": [1, 1, 1], "dusk_gain": [1, 1, 1]},
         "subtitles": {"show": True, "size": 50, "size2": 34, "margin": 46}, "lipsync": {"rate": 30},
         "characters": {
             "mini": {"name": "Mina (motion sheet)", "x": 330, "y": 460, "scale": 1.0, "z": 30, "breath": {"amp": 0}, "actions": {"wave": {"hold": 2}, "jump": {"timing": [3, 2, 3, 3]}}},
             "mina": {"name": "Mina (layered host)", "x": 908, "y": 22, "scale": 1.0, "z": 60, "breath": {"amp": 0}, "blink_auto": {"talking": True}, "nod": {"amp": 0, "min_gap": 0.8},
                      "host": {"move": "smooth"}}},
         "clips": [
             {"char": "mina", "gesture": "wave", "t0": 0.4, "t1": 2.7}, {"char": "mina", "gesture": "point_up", "t0": 3.3, "t1": 5.4, "move_style": "snap"},
             {"char": "mina", "gesture": "present", "t0": 6.0, "t1": 8.4}, {"char": "mina", "face": "surprised", "t0": 8.6, "t1": 9.4},
             {"char": "mina", "gesture": "thumbs_up", "t0": 9.6, "t1": 12.0, "move_style": "snap"}, {"char": "mina", "face": "laugh", "t0": 11.0, "t1": 12.0},
             {"char": "mini", "action": "walk", "t0": 3.2, "t1": 4.7, "move": {"from": [-780, 0], "to": [0, 0]}},
             {"char": "mini", "action": "wave", "t0": 4.7, "t1": 6.3}, {"char": "mini", "action": "jump", "t0": 6.3, "t1": 7.2}, {"char": "mini", "action": "wave", "t0": 7.2, "t1": 8.2},
             {"char": "mini", "action": "walk", "t0": 8.2, "t1": 11.6, "move": {"from": [0, 0], "to": [1768, 0]}}],
         "dialogue": [{"id": f"L{i + 1}", "char": "mina", "text": en, "text2": zh, "t": t, "dur": d, "cues": cues(d)} for i, (t, d, en, zh) in enumerate(LINES)],
         "blinks": [{"char": "mina", "t": t, "frames": 2} for t in (0.25, 2.9, 5.6, 7.4, 9.45, 10.6)]}
    prj.save(HERE, P)
    sheet.cut(HERE, "mini", os.path.join(RAW, "motion.png"), "4x4", ["walk:8", "jump:4", "wave:4"], height=420, once=["jump"], air=["jump"])
    P = json.load(open(os.path.join(HERE, "project.json"), encoding="utf-8")); P["characters"]["mini"]["actions"]["wave"]["hold"] = 2; prj.save(HERE, P)
    host_build.build(HERE, "mina")


if __name__ == "__main__":
    main()
