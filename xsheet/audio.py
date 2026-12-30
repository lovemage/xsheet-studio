# -*- coding: utf-8 -*-
"""Audio side: the voice is the master clock (voice-locked timing).

  analyze(path)        -> duration + mouth cues from loudness (closed / half / open)
  build(project_dir)   -> fills dur / cues for every dialogue line, optional auto layout, blinks
  mix(project_dir)     -> out/_mix.wav : dialogue + sound effects tied to drawings + rain ambience
                          (+ the live-action plate's own sound when background.audio_gain_db > -60)

Lip-sync engines ("lipsync": {"engine": "v1" | "v2", ...} in project.json; v1 is the default, unchanged):
  v2  broadcast-style, for long narration: RMS envelope with hysteresis (a mouth opens above `open`, only
      closes again below `open_off`), pauses longer than `pause` s snap to closed, every mouth shape is held
      at least `min_hold` drawings (no 1-frame flicker), long vowels flutter open/half."""
import os, subprocess, wave
import numpy as np

from . import project as prj, timing as T
from .prng import mulberry32

SR = 44100


def load(path, channels=1):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", str(channels), "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32).copy()
    return x.reshape(-1, channels) if channels > 1 else x


def cues_from(x, fps=12, open_th=0.55, half_th=0.18):
    """Mouth shape per drawing from RMS loudness, relative to the line's 95th-percentile peak."""
    hop = SR // fps
    rms = np.array([np.sqrt(np.mean(x[i:i + hop] ** 2)) if len(x[i:i + hop]) else 0 for i in range(0, len(x), hop)])
    peak = np.percentile(rms, 95) if len(rms) else 1
    r = rms / (peak or 1)
    cues, prev = [], None
    for k, v in enumerate(r):
        m = "open" if v > open_th else "half" if v > half_th else "closed"
        if m == "open" and prev == "open" and k % 3 == 2:      # long "open" -> flutter so it reads as speech
            m = "half"
        if m != prev:
            cues.append([round(k / fps, 4), m]); prev = m
    if prev != "closed":
        cues.append([round(len(r) / fps, 4), "closed"])
    return cues


LIPSYNC_V2 = {"engine": "v2", "open": 0.64, "open_off": 0.52, "half": 0.18, "half_off": 0.12,
              "pause": 0.18, "min_hold": 2, "flutter": 3}


def cues_v2(x, fps=12, cfg=None):
    """Mouth shape per drawing for long narration (see module doc)."""
    c = {**LIPSYNC_V2, **(cfg or {})}
    hop = SR // fps
    rms = np.array([np.sqrt(np.mean(x[i:i + hop] ** 2)) if len(x[i:i + hop]) else 0 for i in range(0, len(x), hop)])
    if not len(rms):
        return [[0.0, "closed"]]
    peak = np.percentile(rms[rms > 0], 95) if (rms > 0).any() else 1.0
    r = rms / (peak or 1)
    # pauses: runs below the 'half_off' level longer than `pause` seconds are silence
    quiet = r < c["half_off"]
    st = []; prev = "closed"; run_open = 0
    for k, v in enumerate(r):
        if prev == "open":
            m = "open" if v > c["open_off"] else "half" if v > c["half_off"] else "closed"
        elif prev == "half":
            m = "open" if v > c["open"] else "half" if v > c["half_off"] else "closed"
        else:
            m = "open" if v > c["open"] else "half" if v > c["half"] else "closed"
        run_open = run_open + 1 if m == "open" else 0
        if m == "open" and c["flutter"] and run_open > c["flutter"] and run_open % c["flutter"] == 0:
            m = "half"                                         # a held vowel still moves
        st.append(m); prev = m
    n_pause = max(1, int(round(c["pause"] * fps)))
    k = 0
    while k < len(st):                                         # snap real pauses shut
        if quiet[k]:
            j = k
            while j < len(st) and quiet[j]:
                j += 1
            if j - k >= n_pause:
                st[k:j] = ["closed"] * (j - k)
            k = j
        else:
            k += 1
    hold = int(c["min_hold"])
    if hold > 1:                                               # merge runs shorter than min_hold into the previous one
        k = 0
        while k < len(st):
            j = k
            while j < len(st) and st[j] == st[k]:
                j += 1
            if j - k < hold and k > 0:
                st[k:j] = [st[k - 1]] * (j - k)
            k = j
    cues, prev = [], None
    for k, m in enumerate(st):
        if m != prev:
            cues.append([round(k / fps, 4), m]); prev = m
    if prev != "closed":
        cues.append([round(len(st) / fps, 4), "closed"])
    return cues


LIPSYNC_SYL = {"engine": "syllable", "rate": 30, "open": 0.58, "half": 0.2, "silence": 0.09, "min_hold": 2,
               "max_hold": 8, "dip": 0.88}


def cues_syllable(x, cfg=None):
    """Mouth per output frame (30 Hz) following Mandarin syllables: loudness peaks open, the dips between syllables
    fall back to half, breaths / pauses close.  No mouth shape is held longer than max_hold frames while voiced
    (a long vowel still moves) or shorter than min_hold frames (no twitching).  Cue times are on the 1/rate grid."""
    c = {**LIPSYNC_SYL, **(cfg or {})}
    rate = int(c["rate"]); hop = SR // rate
    n = int(np.ceil(len(x) / hop))
    if n == 0:
        return [[0.0, "closed"]]
    rms = np.array([np.sqrt(np.mean(x[i * hop:(i + 1) * hop] ** 2)) if len(x[i * hop:(i + 1) * hop]) else 0.0 for i in range(n)])
    rms = np.convolve(rms, [0.25, 0.5, 0.25], mode="same")
    voiced = rms[rms > 0]
    peak = np.percentile(voiced, 95) if len(voiced) else 1.0
    r = rms / (peak or 1.0)
    st = ["open" if v > c["open"] else "half" if v > c["half"] else "closed" for v in r]
    for k in range(1, n - 1):                    # syllable boundaries: a dip in loudness inside speech
        if r[k] > c["silence"] and r[k] <= r[k - 1] and r[k] <= r[k + 1]:
            lo = max(0, k - 3); hi = min(n, k + 4)
            if r[k] < c["dip"] * r[lo:hi].max():
                st[k] = "half" if st[k] == "open" else ("closed" if st[k] == "half" and r[k] < c["half"] * 1.4 else st[k])
                if k + 1 < n and st[k + 1] == "open" and r[k + 1] < r[k] * 1.08:
                    st[k + 1] = st[k]
    mx = int(c["max_hold"])                       # no frozen mouth while voiced
    k = 0
    while k < n:
        j = k
        while j < n and st[j] == st[k]:
            j += 1
        if st[k] != "closed" and j - k > mx:
            for q in range(k + mx // 2, j - 1, mx):
                alt = "half" if st[k] == "open" else "open"
                st[q] = alt
                if q + 1 < j:
                    st[q + 1] = alt
        k = j
    hold = int(c["min_hold"])
    k = 0
    while k < n:
        j = k
        while j < n and st[j] == st[k]:
            j += 1
        if j - k < hold and k > 0 and not (st[k] == "closed" and r[k] < c["silence"]):
            st[k:j] = [st[k - 1]] * (j - k)
        k = j
    cues, prev = [], None
    for k, m in enumerate(st):
        if m != prev:
            cues.append([round(k / rate, 4), m]); prev = m
    if prev != "closed":
        cues.append([round(n / rate, 4), "closed"])
    return cues


def analyze(path, fps=12, lipsync=None):
    x = load(path)
    if (lipsync or {}).get("engine") == "syllable":
        return {"dur": round(len(x) / SR, 4), "cues": cues_syllable(x, lipsync)}
    if (lipsync or {}).get("engine") == "v2":
        return {"dur": round(len(x) / SR, 4), "cues": cues_v2(x, fps, lipsync)}
    return {"dur": round(len(x) / SR, 4), "cues": cues_from(x, fps)}


def make_blinks(P, seed=7, lo=2.8, hi=5.0):
    """Blink track.  A character with "blink_auto": {"interval": [2.4, 5.2], "double_prob": 0.22,
    "on_pose_change": true, "talking": true} gets natural timing: random gaps, an occasional double blink,
    a blink as the pose / face changes (anticipation), and blinks also while talking."""
    r = mulberry32(seed); out = []
    for cid, C in P["characters"].items():
        if not (C.get("faces") or {}).get("default", {}).get("blink"):
            continue
        BA = C.get("blink_auto")
        if not BA:
            b = 1.0 + 1.5 * r()
            while b < P["duration"] - 0.5:
                out.append({"char": cid, "t": round(b, 3), "frames": 2}); b += lo + (hi - lo) * r()
            continue
        a, z = BA.get("interval", [2.4, 5.2]); dp = float(BA.get("double_prob", 0.22))
        ev = []
        b = 0.6 + 1.2 * r()
        while b < P["duration"] - 0.3:
            ev.append(b)
            if r() < dp:
                ev.append(b + 0.28 + 0.08 * r())
            b += a + (z - a) * r()
        if BA.get("on_pose_change", True):
            for c in P["clips"]:
                if c.get("char") == cid and c["t0"] > 0.2:
                    ev.append(c["t0"] - 0.04)
        ev.sort(); keep = []
        for e in ev:                                          # never two blinks closer than 0.25 s (unless a double)
            if not keep or e - keep[-1] >= 0.25:
                keep.append(e)
        out += [{"char": cid, "t": round(e, 3), "frames": 2} for e in keep]
    return sorted(out, key=lambda e: e["t"])


def build(project_dir, auto_layout=False, lead=1.0, gap=0.35, tail=1.5, blinks=False, log=print):
    P = prj.load(project_dir)
    t = lead
    for ln in P["dialogue"]:
        if not ln.get("audio"):
            continue
        a = analyze(os.path.join(project_dir, ln["audio"]), P["fps"], P.get("lipsync"))
        ln["dur"], ln["cues"] = a["dur"], a["cues"]
        if auto_layout:
            t += ln.get("pre_gap", 0); ln["t"] = round(t, 4); t += ln["dur"] + gap
        log(f'{ln["id"]}: {ln["dur"]:.2f}s, {len(ln["cues"])} cues')
    if auto_layout and P["dialogue"]:
        P["duration"] = round(t - gap + tail, 3)
    if blinks:
        P["blinks"] = make_blinks(P)
    prj.save(project_dir, P)
    return P


# ------------------------------------------------------------------ mix
def _resample(x, rate):
    if abs(rate - 1) < 1e-4:
        return x
    n = int(len(x) / rate)
    return np.interp(np.arange(n) * rate, np.arange(len(x)), x).astype(np.float32)


def rain_bed(n, amt, seed):
    r = np.random.default_rng(seed); x = r.standard_normal(n).astype(np.float32)
    y = np.convolve(x, np.exp(-np.arange(40) * 0.18) * 0.18, "same").astype(np.float32)
    ticks = np.zeros(n, np.float32); idx = r.integers(0, n, int(n / SR * 260 * amt))
    ticks[idx] = r.uniform(-1, 1, len(idx)) * 2.5
    ticks = np.convolve(ticks, np.exp(-np.arange(90) / 12.0), "same").astype(np.float32)
    z = y + ticks * 0.35
    return z / (np.abs(z).max() + 1e-9)


def plate_audio(path, t_in, rate, dur):
    """stereo float32 [n, 2] of the plate's own sound from t_in, played at `rate`; None if it has no audio."""
    af = [] if abs(rate - 1) < 1e-4 else ["-af", f"atempo={rate}"]
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t_in}", "-i", path, "-t", f"{dur * rate}", *af, "-vn",
                        "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        return None
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def char_x(P, cid, t, widths):
    C = P["characters"][cid]
    s = T.char_state(P, cid, t, T.draw_clock(P, t))
    off = s["off"][0] if s else 0
    return C["x"] + off + widths.get(cid, 0) / 2


def mix(project_dir, out=None, P=None):
    P = P or prj.load(project_dir)
    n = int(P["duration"] * SR) + 1
    Lc, Rc = np.zeros(n, np.float32), np.zeros(n, np.float32)
    for ln in P["dialogue"]:
        if not ln.get("audio") or not os.path.exists(os.path.join(project_dir, ln["audio"])):
            continue
        x = load(os.path.join(project_dir, ln["audio"])) * 10 ** (ln.get("gain_db", 0) / 20)
        i = int(ln["t"] * SR); k = max(0, min(len(x), n - i))
        Lc[i:i + k] += x[:k]; Rc[i:i + k] += x[:k]
    # sound effects tied to drawings, panned by where the character is
    from PIL import Image
    widths = {}
    for cid, C in P["characters"].items():
        base = T.base_cel(C) or next(iter(C["cels"]), None)
        if base and os.path.exists(os.path.join(project_dir, C["cels"][base])):
            with Image.open(os.path.join(project_dir, C["cels"][base])) as im:
                widths[cid] = im.width * C["scale"]
    W = P["size"][0]; smp = {}
    for (te, cid, src, gdb, rate) in T.sfx_events(P):
        x = char_x(P, cid, te, widths)
        if not (-150 < x < W + 150):
            continue
        if src not in smp:
            smp[src] = load(os.path.join(project_dir, src))
        s = _resample(smp[src], rate) * 10 ** (gdb / 20)
        pan = min(1, max(0, x / W)); i = int(te * SR); k = max(0, min(len(s), n - i))
        Lc[i:i + k] += s[:k] * np.sqrt(1 - pan); Rc[i:i + k] += s[:k] * np.sqrt(pan)
    bgv = P.get("background")
    if isinstance(bgv, dict) and bgv.get("type") == "video" and bgv.get("audio_gain_db") is not None \
            and float(bgv["audio_gain_db"]) > -60 and os.path.exists(os.path.join(project_dir, bgv["src"])):
        amb = plate_audio(os.path.join(project_dir, bgv["src"]), float(bgv.get("in", 0)), float(bgv.get("rate", 1)),
                          P["duration"])
        if amb is not None:
            g = 10 ** (float(bgv["audio_gain_db"]) / 20); k = min(n, len(amb))
            fade = np.minimum(1, np.arange(k) / (0.25 * SR)) * np.minimum(1, (k - np.arange(k)) / (0.25 * SR))
            Lc[:k] += amb[:k, 0] * g * fade; Rc[:k] += amb[:k, 1] * g * fade
    WX = P["weather"]
    if WX["rain"] > 0:
        g = 10 ** ((WX["rain_db"] + 8 * (WX["rain"] - 0.5)) / 20)
        fade = np.minimum(1, np.arange(n) / SR) * np.minimum(1, (n - np.arange(n)) / SR)
        Lc += rain_bed(n, WX["rain"], 5) * g * fade; Rc += rain_bed(n, WX["rain"], 6) * g * fade
    st = np.clip(np.stack([Lc, Rc], 1), -1, 1)
    out = out or os.path.join(project_dir, "out", "_mix.wav")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with wave.open(out, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((st * 32767).astype("<i2").tobytes())
    return out
