"""python -m xsheet live-check <project> [--char ID] [--pose stand]

Swapping in your own character: shows what live motion (xsheet/live.py) will do with it, before you render.
For every character (or --char) it writes out/live_check_<id>.png — the closed drawing of one pose with

    yellow boxes   where the mouth / the eyes differ between closed / half / open / blink (what gets morphed)
    green          the head area that tilts (pivot = dot, chin = line, x0..x1 = sides)
    magenta        the hair that swings (auto colour rule or your hair mask)
    cyan           "parts" (ribbons, scarf ends …)

and prints a "live" block to paste into project.json, plus warnings (missing drawings, hair rule eating clothes)."""
import json, os

import numpy as np
from PIL import Image, ImageDraw

from . import live as LV


def check(project, char=None, pose=None):
    from .render import Renderer
    R = Renderer(project)
    out = []
    for cid, C in R.P["characters"].items():
        if char and cid != char:
            continue
        faces = C.get("faces") or {}
        if not faces.get("default"):
            out.append((cid, None, ["no face sets: live motion needs faces.default (closed / half / open / blink)"])); continue
        had = "live" in C
        if not had:
            C["live"] = {}
        lv = LV.Live(R, cid)
        fs = faces.get(pose) if pose and faces.get(pose) else faces["default"]
        warn = []
        for st in ("closed", "half", "open", "blink"):
            if not fs.get(st) or fs[st] not in C["cels"]:
                warn.append(f"pose has no '{st}' drawing" + (" (mouth will only open / close)" if st == "half" else ""))
        base = fs.get("closed")
        full = lv.full(base)
        h, w = full.shape[:2]
        boxes = lv.face_boxes(fs, scaled=False)
        if "mouth" not in boxes:
            warn.append("no mouth difference found between closed and half / open: are the mouth drawings aligned?")
        if "eyes" not in boxes:
            warn.append("no eye difference found between closed and blink")
        g = lv.geo()
        img = Image.fromarray(full).convert("RGBA")
        bg = Image.new("RGBA", img.size, (40, 44, 52, 255)); bg.alpha_composite(img)
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        # head weight (green), computed on the full-size drawing
        Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
        fy = 1 - np.clip((Y - g["chin"]) / max(1.0, g["neck"]), 0, 1)
        fe = g["feather"]
        fx = np.clip(np.minimum(X - (g["x0"] - fe), (g["x1"] + fe) - X) / max(1.0, fe), 0, 1)
        wh = (fy * fx * (np.asarray(img)[..., 3] > 0)).astype(np.float32)
        green = np.zeros((h, w, 4), np.uint8); green[..., 1] = 220; green[..., 3] = (wh * 70).astype(np.uint8)
        ov.alpha_composite(Image.fromarray(green, "RGBA"))
        sc_im = R.cel(cid, base)[0]
        stats = {}
        if lv.L["hair"]:
            hm = lv.hair_mask(base, sc_im)
            hm = np.asarray(Image.fromarray((hm * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)) / 255.0
            mag = np.zeros((h, w, 4), np.uint8); mag[..., 0] = 255; mag[..., 2] = 255; mag[..., 3] = (hm * 120).astype(np.uint8)
            ov.alpha_composite(Image.fromarray(mag, "RGBA"))
            opaque = (np.asarray(img)[..., 3] > 128).sum()
            stats["hair_share"] = round(float((hm > 0.5).sum()) / max(1, opaque), 3)
            if stats["hair_share"] > 0.45:
                warn.append(f"hair mask covers {stats['hair_share']:.0%} of the drawing: the colour rule is probably catching "
                            "clothes too -> give \"hair\": {\"mask\": \"hair_{pose}.png\"} or \"hair\": null")
            if stats["hair_share"] < 0.01:
                warn.append("hair mask is empty: dark / warm hair? give a mask PNG, or set \"hair\": null for short hair")
        for k, q in enumerate(lv.L["parts"]):
            pm = lv.part_mask(k, base, sc_im)
            pm = np.asarray(Image.fromarray((pm * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)) / 255.0
            cy = np.zeros((h, w, 4), np.uint8); cy[..., 1] = 255; cy[..., 2] = 255; cy[..., 3] = (pm * 140).astype(np.uint8)
            ov.alpha_composite(Image.fromarray(cy, "RGBA"))
            if pm.max() < 0.5:
                warn.append(f"part '{q.get('name')}' found no pixels: check its box / rgb")
        for name, b in boxes.items():
            d.rectangle(b, outline=(255, 220, 40, 255), width=3); d.text((b[0], b[1] - 14), name, fill=(255, 220, 40, 255))
        px, py = g["pivot"]
        d.ellipse((px - 7, py - 7, px + 7, py + 7), fill=(60, 255, 120, 255))
        d.line((g["x0"], g["chin"], g["x1"], g["chin"]), fill=(60, 255, 120, 255), width=2)
        for x in (g["x0"], g["x1"]):
            d.line((x, 0, x, g["chin"] + g["neck"]), fill=(60, 255, 120, 180), width=2)
        bg.alpha_composite(ov)
        os.makedirs(os.path.join(project, "out"), exist_ok=True)
        dst = os.path.join(project, "out", f"live_check_{cid}.png")
        bg.convert("RGB").save(dst)
        sug = {"head": {"pivot": [round(px), round(py)], "chin": round(g["chin"]), "x0": round(g["x0"]), "x1": round(g["x1"])}}
        sug["hair"] = (C["live"] or {}).get("hair", None) if had else None
        if (C["live"] or {}).get("parts"):
            sug["parts"] = C["live"]["parts"]
        out.append((cid, dst, warn, sug, stats))
        if not had:
            C.pop("live", None)
    for item in out:
        cid, dst, warn = item[0], item[1], item[2]
        print(f"[{cid}] " + (dst or "skipped"))
        for w_ in warn:
            print("  WARN:", w_)
        if len(item) > 3:
            print('  suggested  "live": ' + json.dumps(item[3], ensure_ascii=False))
    return out
