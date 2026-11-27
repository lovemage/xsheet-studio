# -*- coding: utf-8 -*-
"""project.json — one file describes a whole scene.

    {
      "format": "xsheet-studio/1", "title": "...", "fps": 12, "size": [1920, 1080], "duration": 33.1,
      "background": "assets/bg/shop.png",
      "light":   {"rgb": [255, 214, 178], "amount": 0.3},          # ambient tint multiplied into every cel
      "look":    {...},                                             # grade / dapple / lamps / haze / vignette
      "weather": {"rain": 0, ...},
      "characters": {"<id>": {name, x, y, scale, z, cels, faces, actions, ...}},
      "props":      [{id, src, x, y, scale, z, ...}],
      "occluders":  [{id, poly, z}],                                # parts of the background drawn in front
      "clips":      [{char, action|face, t0, t1, move, flip}],      # what each character does when
      "dialogue":   [{id, char, text, audio, t, dur, cues}],        # cues: [[seconds from line start, mouth]]
      "blinks":     [{char, t, frames}],
      "camera":     [{t0, t1, zoom, cx, cy}],
      "subtitles":  {show, size, margin}
    }
See docs/project-format.md for every field."""
import copy, json, os

FORMAT = "xsheet-studio/1"

LOOK_DEFAULT = {
    "preset": "dusk",
    "golden_gain": [1.05, 1.0, 0.92], "dusk_gain": [0.80, 0.82, 0.96],
    "sun_rgb": [255, 196, 130], "dapple_amount": 0.0, "dapple_box": [0, 0, 960, 1080],
    "lamp_rgb": [255, 190, 120], "lamp_min": 0.0, "lamp_max": 0.0, "lamps": [],
    "saturation": 1.0, "haze": 0.0, "haze_rgb": [175, 182, 195], "vignette": 0.0,
}
WEATHER_DEFAULT = {"rain": 0.0, "rain_wind": 0.2, "rain_speed": 1.0, "splash": 0.6,
                   "rain_rgb": [210, 220, 235], "rain_db": -30}
SUB_DEFAULT = {"show": True, "size": 54, "margin": 60, "font": None}


def blank(title="New scene", duration=10.0):
    return normalize({"format": FORMAT, "title": title, "fps": 12, "size": [1920, 1080], "duration": duration})


def normalize(P):
    P.setdefault("format", FORMAT); P.setdefault("fps", 12); P.setdefault("size", [1920, 1080])
    P.setdefault("duration", 10.0); P.setdefault("background", None)
    P.setdefault("light", {"rgb": [255, 255, 255], "amount": 0.0})
    P["look"] = {**copy.deepcopy(LOOK_DEFAULT), **P.get("look", {})}
    P["weather"] = {**WEATHER_DEFAULT, **P.get("weather", {})}
    P["subtitles"] = {**SUB_DEFAULT, **P.get("subtitles", {})}
    for k in ("props", "occluders", "clips", "dialogue", "blinks", "camera"):
        P.setdefault(k, [])
    P.setdefault("characters", {})
    for cid, C in P["characters"].items():
        C.setdefault("name", cid); C.setdefault("x", 0); C.setdefault("y", 0); C.setdefault("scale", 1.0)
        C.setdefault("z", 50); C.setdefault("cels", {}); C.setdefault("faces", {}); C.setdefault("actions", {})
        C.setdefault("breath", {"period": 3.6, "amp": 2, "phase": 0.0})
        C.setdefault("sub_color", [255, 255, 255])
    resolve_takes(P)
    return P


def resolve_takes(P):
    """A line may carry several recordings: "takes": {"a": {audio, dur, cues}, "b": {...}}.  The speaker's
    character picks one with "take" (e.g. a template that swaps the clerk for a woman also swaps the voice)."""
    for ln in P.get("dialogue", []):
        C = P["characters"].get(ln.get("char"), {})
        tk = (ln.get("takes") or {}).get(C.get("take", "a"))
        if tk:
            ln.update(tk)


def load(project_dir):
    with open(os.path.join(project_dir, "project.json"), encoding="utf-8") as f:
        return normalize(json.load(f))


def save(project_dir, P):
    p = os.path.join(project_dir, "project.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(P, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


# ------------------------------------------------------------------ templates / variants
"""variants.json next to project.json offers ready-made versions of a scene, grouped in slots:

    {"slots": [{"id": "pet", "name": {"zh": "寵物", "en": "Pet"},
                "options": [{"id": "shiba", "name": {...}, "patch": {"characters": {"cat": {"name": "柴犬", "cels": {...}}}}}]}]}

A patch is deep-merged into the project: objects merge, everything else is replaced, and a list of objects that
have an "id" (props, occluders) can be patched by id:  {"props": {"flag": {"src": "..."}}}.
The chosen option per slot is remembered in project["variants"]."""


def merge(dst, patch):
    for k, v in patch.items():
        cur = dst.get(k)
        if isinstance(v, dict) and isinstance(cur, list) and all(isinstance(e, dict) and "id" in e for e in cur):
            for eid, sub in v.items():
                for e in cur:
                    if e["id"] == eid:
                        merge(e, sub)
        elif isinstance(v, dict) and isinstance(cur, dict):
            merge(cur, v)
        else:
            dst[k] = copy.deepcopy(v)
    return dst


def load_variants(project_dir):
    p = os.path.join(project_dir, "variants.json")
    if not os.path.exists(p):
        return {"slots": []}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def patch_files(patch):
    """every asset path mentioned in a patch (to check the option is usable)"""
    out = []
    if isinstance(patch, dict):
        for v in patch.values():
            out += patch_files(v)
    elif isinstance(patch, list):
        for v in patch:
            out += patch_files(v)
    elif isinstance(patch, str) and patch.startswith(("assets/", "audio/")):
        out.append(patch)
    return out


def find_option(V, slot, opt):
    S = next((s for s in V["slots"] if s["id"] == slot), None)
    return S and next((o for o in S["options"] if o["id"] == opt), None)


def apply_variants(P, project_dir, choices):
    """choices: {"slot": "option", ...}.  An option may carry "defaults": {"slot": "option"} — e.g. each script
    comes with its own weather / flag / looks.  Defaults are applied right after it, unless that slot was
    chosen explicitly in `choices` (explicit choices always win)."""
    V = load_variants(project_dir)
    for slot, opt in choices.items():
        O = find_option(V, slot, opt)
        if not O:
            raise SystemExit(f"unknown variant {slot}={opt}")
        merge(P, O.get("patch", {})); P.setdefault("variants", {})[slot] = opt
        for ds, do in O.get("defaults", {}).items():
            if ds in choices:
                continue
            D = find_option(V, ds, do)
            if D and all(os.path.exists(os.path.join(project_dir, f)) for f in patch_files(D.get("patch", {}))):
                merge(P, D.get("patch", {})); P["variants"][ds] = do
    for slot, opt in choices.items():          # explicit choices win over any default applied after them
        merge(P, find_option(V, slot, opt).get("patch", {})); P["variants"][slot] = opt
    return normalize(P)
