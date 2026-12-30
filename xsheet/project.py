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
      "subtitles":  {show, size, margin},
      # vlog mode (v2) — live-action plate + drawn character:
      "background": {"type": "video", "src": "assets/plates/shot.mp4", "in": 0, "rate": 1, "audio_gain_db": -16},
      "track":   {src, enabled, strength, ref},                     # python -m xsheet track
      "relight": {mode, strength, light_wrap, rim_light, dapple, grain_match},
      "masks":   [{id, src | poly, z, track_bind, feather}],        # python -m xsheet mask
      "texts":   [{id, text, font, size, x, y, z, anim, reflection, perspective, track_bind}]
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
    "water_ripple": None,   # optional: {y_from, y_to, amp, freq, speed}
    "cctv": None,           # optional: {tint_rgb, scanline_alpha, grain, amount}
}
WEATHER_DEFAULT = {"rain": 0.0, "rain_wind": 0.2, "rain_speed": 1.0, "splash": 0.6,
                   "rain_rgb": [210, 220, 235], "rain_db": -30}
# a live-action plate is already graded by the camera: no golden->dusk drift unless "look" asks for it
PLATE_LOOK = {"preset": "plate", "golden_gain": [1, 1, 1], "dusk_gain": [1, 1, 1]}
SUB_DEFAULT = {"show": True, "size": 54, "size2": 36, "margin": 60, "font": None}


def blank(title="New scene", duration=10.0):
    return normalize({"format": FORMAT, "title": title, "fps": 12, "size": [1920, 1080], "duration": duration})


def normalize(P):
    P.setdefault("format", FORMAT); P.setdefault("fps", 12); P.setdefault("size", [1920, 1080])
    P.setdefault("duration", 10.0); P.setdefault("background", None)
    P.setdefault("light", {"rgb": [255, 255, 255], "amount": 0.0})
    bg = P.get("background")
    video = isinstance(bg, dict) and bg.get("type") == "video"
    if video:
        bg.setdefault("in", 0.0); bg.setdefault("rate", 1.0); bg.setdefault("audio_gain_db", None)
    look = P.get("look", {})
    if video and look.get("preset", "dusk") == "dusk" and all(look.get(k, LOOK_DEFAULT[k]) == LOOK_DEFAULT[k]
                                                            for k in ("golden_gain", "dusk_gain")):
        look = {**look, **PLATE_LOOK}           # untouched default drift (e.g. from `xsheet new`): keep the plate as shot
    P["look"] = {**copy.deepcopy(LOOK_DEFAULT), **(PLATE_LOOK if video else {}), **look}
    P["weather"] = {**WEATHER_DEFAULT, **P.get("weather", {})}
    P["subtitles"] = {**SUB_DEFAULT, **P.get("subtitles", {})}
    for k in ("props", "occluders", "clips", "dialogue", "blinks", "camera", "masks", "texts"):
        P.setdefault(k, [])
    if P.get("track"):
        P["track"] = {"enabled": True, "strength": 1.0, "ref": 0.0, **P["track"]}
    P.setdefault("effects", {})
    P["effects"].setdefault("speedlines", [])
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


def inside(folder, rel):
    """real path of rel; ValueError when it leaves folder (a project file must not make the server read other files)"""
    p = os.path.realpath(os.path.join(folder, rel)); root = os.path.realpath(folder); a, b = os.path.normcase(p), os.path.normcase(root)
    if a != b and not a.startswith(b.rstrip(os.sep) + os.sep):
        raise ValueError(f"path outside {os.path.basename(root)}: {rel}")
    return p


def validate(project_dir, P=None):
    """Check project.json references, asset files, and timing bounds. Returns {ok, errors, warnings}."""
    errors, warnings = [], []
    root = os.path.abspath(project_dir)
    if P is None:
        pj = os.path.join(root, "project.json")
        if not os.path.exists(pj):
            return {"ok": False, "errors": [f"missing project.json in {project_dir}"], "warnings": []}
        try:
            P = load(root)
        except Exception as e:
            return {"ok": False, "errors": [f"failed to parse project.json: {e}"], "warnings": []}
    else:
        P = normalize(copy.deepcopy(P))

    def check_file(rel, ctx, warn=False):
        if not rel:
            return
        full = os.path.join(root, rel)
        if not os.path.exists(full):
            (warnings if warn else errors).append(f"missing file for {ctx}: {rel}")

    dur = float(P.get("duration") or 0)
    if dur <= 0:
        errors.append(f"duration must be > 0 (got {dur})")
    bg = P.get("background")
    if isinstance(bg, dict):
        if bg.get("type") != "video":
            errors.append(f"background object needs type 'video' (got {bg.get('type')!r})")
        if not bg.get("src"):
            errors.append("background video has no src")
        else:
            check_file(bg["src"], "background video")
        if float(bg.get("in", 0)) < 0 or float(bg.get("rate", 1)) <= 0:
            errors.append("background video: in must be >= 0 and rate > 0")
    elif bg:
        check_file(bg, "background")
    else:
        warnings.append("no background image set (fine for an --alpha overlay render)")
    errors_v, warnings_v = validate_vlog(root, P)
    errors += errors_v; warnings += warnings_v

    chars = P.get("characters") or {}
    if not chars:
        warnings.append("no characters defined")
    for cid, C in chars.items():
        cels = C.get("cels") or {}
        for cname, rel in cels.items():
            check_file(rel, f"character '{cid}' cel '{cname}'")
        for fname, F in (C.get("faces") or {}).items():
            for mouth, cname in (F or {}).items():
                if cname and cname not in cels:
                    errors.append(f"character '{cid}' face '{fname}.{mouth}' references unknown cel '{cname}'")
        for aname, A in (C.get("actions") or {}).items():
            for cname in (A or {}).get("frames") or []:
                if cname not in cels:
                    errors.append(f"character '{cid}' action '{aname}' references unknown cel '{cname}'")
            sfx = (A or {}).get("sfx")
            if sfx and sfx.get("src"):
                check_file(sfx["src"], f"character '{cid}' action '{aname}' sfx", warn=True)

    gestures = {}                                     # layered hosts: gestures their rig has
    for cid, C in chars.items():
        rig = (C.get("host") or {}).get("rig")
        if not rig:
            continue
        check_file(rig, f"character '{cid}' host rig")
        if not ((C.get("faces") or {}).get("default")):
            warnings.append(f"character '{cid}' is a layered host without preview cels: the editor cannot show it while playing (run host-build)")
        if not os.path.exists(os.path.join(root, rig)):
            continue
        try:
            path = inside(root, rig)
            with open(path, encoding="utf-8") as f:
                J = json.load(f)
            arms = J["arms"]
            if "rest" not in arms:
                raise KeyError("rest")
            gestures[cid] = {g for g, a in arms.items() if g != "rest" and not a.get("tween")}
            for g, a in arms.items():
                for v in a.get("via") or []:
                    if v not in arms:
                        errors.append(f"character '{cid}' host gesture '{g}' goes via unknown drawing '{v}'")
            for L in [J["body"], *J.get("hair", []), *(e for k in ("arms", "eyes", "mouths", "faces") for e in J.get(k, {}).values())]:
                if not os.path.exists(inside(os.path.dirname(path), L["src"])):
                    errors.append(f"missing file for character '{cid}' host layer: {L['src']}")
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
            errors.append(f"character '{cid}' host rig unusable ({type(e).__name__}: {e}) - run host-build again")

    for i, pr in enumerate(P.get("props") or []):
        check_file(pr.get("src"), f"prop '{pr.get('id', i)}'")

    for i, c in enumerate(P.get("clips") or []):
        cid = c.get("char")
        if cid not in chars:
            errors.append(f"clip[{i}] references unknown character '{cid}'")
        else:
            C = chars[cid]
            if "action" in c and c["action"] not in (C.get("actions") or {}):
                errors.append(f"clip[{i}] references unknown action '{c['action']}' on '{cid}'")
            if "face" in c and c["face"] not in (C.get("faces") or {}):
                errors.append(f"clip[{i}] references unknown face '{c['face']}' on '{cid}'")
            if "gesture" in c:
                if not (C.get("host") or {}).get("rig"):
                    errors.append(f"clip[{i}] has a gesture, but '{cid}' is not a layered host")
                elif cid in gestures and c["gesture"] not in gestures[cid]:
                    errors.append(f"clip[{i}] references unknown gesture '{c['gesture']}' on '{cid}' (has: {', '.join(sorted(gestures[cid]))})")
                if c.get("move_style") not in (None, "snap", "smooth"):
                    errors.append(f"clip[{i}] move_style must be 'snap' or 'smooth'")
        t0, t1 = c.get("t0", 0), c.get("t1", 0)
        if t1 <= t0:
            errors.append(f"clip[{i}] has t1 ({t1}) <= t0 ({t0})")
        if t0 < 0 or t1 > dur + 0.05:
            warnings.append(f"clip[{i}] [{t0}, {t1}] extends outside duration {dur}")

    for i, ln in enumerate(P.get("dialogue") or []):
        cid = ln.get("char")
        if cid not in chars:
            errors.append(f"dialogue[{i}] (id={ln.get('id')}) references unknown character '{cid}'")
        check_file(ln.get("audio"), f"dialogue[{i}] (id={ln.get('id')}) audio")
        if ln.get("audio") and not ln.get("cues"):
            warnings.append(f"dialogue[{i}] (id={ln.get('id')}) has audio but no mouth cues — run 'xsheet build'")
        t = ln.get("t", 0); d = ln.get("dur", 0)
        if t + d > dur + 0.1:
            warnings.append(f"dialogue[{i}] (id={ln.get('id')}) ends at {t + d:.2f}s > duration {dur:.2f}s")

    for i, kc in enumerate(P.get("camera") or []):
        t0, t1 = kc.get("t0", 0), kc.get("t1", 0)
        if t1 < t0:
            errors.append(f"camera[{i}] has t1 ({t1}) < t0 ({t0})")

    for i, pr in enumerate(P.get("props") or []):
        F = pr.get("follow")
        if F and F.get("char") not in chars:
            errors.append(f"prop '{pr.get('id', i)}' follow.char references unknown character '{F.get('char')}'")

    warnings += animation_lint(P)
    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}


def _convex(q):
    s = [((q[(i + 1) % 4][0] - q[i][0]) * (q[(i + 2) % 4][1] - q[(i + 1) % 4][1]) -
          (q[(i + 1) % 4][1] - q[i][1]) * (q[(i + 2) % 4][0] - q[(i + 1) % 4][0])) for i in range(4)]
    return all(v > 0 for v in s) or all(v < 0 for v in s)


def validate_vlog(root, P):
    """Checks for the live-action (v2) fields: track, relight, masks, texts, shadows."""
    errors, warnings = [], []
    W, H = P.get("size", [1920, 1080])

    def ex(rel):
        return bool(rel) and os.path.exists(rel if os.path.isabs(rel) else os.path.join(root, rel))
    T = P.get("track")
    if T:
        if not T.get("src"):
            warnings.append("track has no src - run: python -m xsheet track <project>")
        elif not ex(T["src"]):
            warnings.append(f"track file missing: {T['src']} - run: python -m xsheet track <project>")
        if not 0 <= float(T.get("strength", 1)) <= 1:
            warnings.append(f"track.strength {T.get('strength')} outside 0..1")
    binds = list((P.get("characters") or {}).values()) + list(P.get("masks", [])) + list(P.get("texts", []))
    if any(o.get("track_bind") for o in binds) and not (T and T.get("src")):
        warnings.append("some layers have track_bind but the project has no track")
    R = P.get("relight") or {}
    if R and R.get("mode", "off") not in ("off", "auto_plate"):
        errors.append(f"relight.mode must be 'off' or 'auto_plate' (got {R.get('mode')!r})")
    if R.get("mode") == "auto_plate" and not isinstance(P.get("background"), dict):
        warnings.append("relight.mode auto_plate has no video plate to sample (character left as drawn)")
    ids = set()
    for i, m in enumerate(P.get("masks", [])):
        mid = m.get("id")
        if not mid:
            errors.append(f"masks[{i}] has no id")
        elif mid in ids:
            errors.append(f"duplicate mask id '{mid}'")
        ids.add(mid)
        if not m.get("src") and not m.get("poly"):
            errors.append(f"mask '{mid}' needs src (PNG / folder of PNGs) or poly")
        if m.get("src"):
            full = os.path.join(root, m["src"])
            if not os.path.exists(full):
                errors.append(f"missing file for mask '{mid}': {m['src']}")
            elif os.path.isfile(full):
                try:
                    from PIL import Image
                    with Image.open(full) as im:
                        if im.size != (W, H):
                            warnings.append(f"mask '{mid}' is {im.size[0]}x{im.size[1]}, project is {W}x{H} (it will be stretched)")
                except Exception as e:
                    errors.append(f"mask '{mid}' unreadable: {e}")
            elif not any(f.endswith(".png") for f in os.listdir(full)):
                errors.append(f"mask '{mid}' folder has no PNG frames: {m['src']}")
        if float(m.get("feather", 0)) < 0:
            errors.append(f"mask '{mid}' feather must be >= 0")
    ids = set()
    for i, e in enumerate(P.get("texts", [])):
        tid = e.get("id")
        if not tid:
            errors.append(f"texts[{i}] has no id")
        elif tid in ids:
            errors.append(f"duplicate text id '{tid}'")
        ids.add(tid)
        if e.get("font") and not ex(e["font"]):
            warnings.append(f"text '{tid}' font not found: {e['font']} (falls back to a system font)")
        q = e.get("perspective")
        if q is not None:
            ok = isinstance(q, list) and len(q) == 4 and all(isinstance(p, (list, tuple)) and len(p) == 2 for p in q)
            if not ok:
                errors.append(f"text '{tid}' perspective must be 4 points [[x, y], ...] (TL, TR, BR, BL)")
            elif not _convex(q):
                errors.append(f"text '{tid}' perspective quad is not convex (order must be TL, TR, BR, BL)")
        rf = e.get("reflection")
        if rf and not 0 < float(rf.get("water_y", H / 2)) < H:
            errors.append(f"text '{tid}' reflection.water_y outside the frame")
        if e.get("t_out") is not None and float(e["t_out"]) <= float(e.get("t_in", 0)):
            errors.append(f"text '{tid}' t_out <= t_in")
        if (e.get("anim") or {}).get("in") not in (None, "fade", "fade_slide_up", "typewriter", "reveal", "none"):
            warnings.append(f"text '{tid}' unknown anim.in {(e.get('anim') or {}).get('in')!r}")
    for cid, C in (P.get("characters") or {}).items():
        S = C.get("shadow") or {}
        if S.get("enabled") and not 0 < float(S.get("scale_y", 0.26)) <= 1.5:
            warnings.append(f"character '{cid}' shadow.scale_y {S.get('scale_y')} looks wrong (0.15-0.5 typical)")
    return errors, warnings


def animation_lint(P):
    """Warnings (never errors) from docs/animation-principles.md: things that make motion read as stiff,
    floaty or noisy.  Each message starts with 'anim:'."""
    from . import motion as M
    out = []
    chars = P.get("characters") or {}

    def ease_ok(name, ctx):
        if name and not M.known_ease(name):
            out.append(f"anim: {ctx} uses unknown ease '{name}' (falls back to linear); use one of {', '.join(M.EASES)}")

    for i, c in enumerate(P.get("clips") or []):
        if c.get("gesture") and c.get("t1", 0) - c.get("t0", 0) < 0.8:
            out.append(f"anim: clip[{i}] gesture '{c['gesture']}' lasts {c.get('t1', 0) - c.get('t0', 0):.2f}s - arriving takes 0.4 s, hold it 0.4 s more")
        mv = c.get("move")
        if not mv:
            continue
        ease_ok(mv.get("ease"), f"clip[{i}].move")
        for k in ("ease_x", "ease_y"):
            ease_ok(mv.get(k), f"clip[{i}].move.{k}")
        A = ((chars.get(c.get("char")) or {}).get("actions") or {}).get(c.get("action")) or {}
        cycle = A.get("loop", True) and len(A.get("frames") or []) > 1
        still = list(mv.get("from", [0, 0])) == list(mv.get("to", [0, 0])) and not mv.get("arc")
        eased = any(M.ease_name(mv.get(k)) != "linear" for k in ("ease", "ease_x", "ease_y")) or mv.get("arc")
        if not eased and not cycle and not still:
            out.append(f"anim: clip[{i}] slides at constant speed ({c.get('action')} is not a walk/run cycle) — "
                       f"add move.ease (\"inOut\", \"out\", \"outBack\"); linear only suits looping walk cycles")
    for i, pr in enumerate(P.get("props") or []):
        mot = pr.get("motion") or {}
        if mot:
            ease_ok(mot.get("ease"), f"prop '{pr.get('id', i)}'.motion")
            if (mot.get("dx") or mot.get("dy") or mot.get("scale_to") is not None) and not mot.get("arc_y") \
                    and M.ease_name(mot.get("ease")) == "linear" and not mot.get("bob_amp"):
                out.append(f"anim: prop '{pr.get('id', i)}' moves at constant speed in a straight line — add motion.ease or arc_y")
    for kind, objs in (("character", chars.items()), ("prop", ((pr.get("id", i), pr) for i, pr in enumerate(P.get("props") or [])))):
        for oid, O in objs:
            for k in O.get("squash") or []:
                if len(k) > 2:
                    ease_ok(k[2], f"{kind} '{oid}' squash key")
                if not 0.5 <= float(k[1]) <= 1.6:
                    out.append(f"anim: {kind} '{oid}' squash {k[1]} at {k[0]}s is extreme (start from 0.72 landing / 1.25 take-off)")
            for sm in O.get("smear") or []:
                d = float(sm.get("t1", sm.get("t0", 0) + 0.05)) - float(sm.get("t0", 0))
                if d > 0.1:
                    out.append(f"anim: {kind} '{oid}' smear lasts {d:.2f}s — keep it to the fastest 1–2 frames (≤ 0.08 s)")
    for i, k in enumerate(P.get("camera") or []):
        if float(k.get("shake", 0)) > 0:
            d = float(k.get("shake_dur", M.SHAKE_DUR))
            if d > 0.3:
                out.append(f"anim: camera[{i}] shake lasts {d:.2f}s — impact shake should be 0.1–0.25 s or it reads as wobble")
    for i, s in enumerate((P.get("effects") or {}).get("speedlines") or []):
        d = float(s.get("t1", 0)) - float(s.get("t0", 0))
        if d > 0.6:
            out.append(f"anim: speedlines[{i}] stay on for {d:.2f}s — use them on the fastest beat only (0.1–0.4 s)")
    return out
