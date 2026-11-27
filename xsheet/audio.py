# -*- coding: utf-8 -*-
"""Audio side: the voice is the master clock (voice-locked timing).

  analyze(path)        -> duration + mouth cues from loudness (closed / half / open)
  build(project_dir)   -> fills dur / cues for every dialogue line, optional auto layout, blinks
  mix(project_dir)     -> out/_mix.wav : dialogue + sound effects tied to drawings + rain ambience"""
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


def analyze(path, fps=12):
    x = load(path)
    return {"dur": round(len(x) / SR, 4), "cues": cues_from(x, fps)}


def make_blinks(P, seed=7, lo=2.8, hi=5.0):
    r = mulberry32(seed); out = []
    for cid, C in P["characters"].items():
        if not (C.get("faces") or {}).get("default", {}).get("blink"):
            continue
        b = 1.0 + 1.5 * r()
        while b < P["duration"] - 0.5:
            out.append({"char": cid, "t": round(b, 3), "frames": 2}); b += lo + (hi - lo) * r()
    return sorted(out, key=lambda e: e["t"])


def build(project_dir, auto_layout=False, lead=1.0, gap=0.35, tail=1.5, blinks=False, log=print):
    P = prj.load(project_dir)
    t = lead
    for ln in P["dialogue"]:
        if not ln.get("audio"):
            continue
        a = analyze(os.path.join(project_dir, ln["audio"]), P["fps"])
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
