# -*- coding: utf-8 -*-
"""Optional: generate voice lines with fal.ai MiniMax speech (paid API, needs FAL_KEY).

Each dialogue line may carry  "tts": {"provider": "fal-ai/minimax/speech-2.8-hd", "voice_id": "female-shaonv",
"speed": 1.0, "emotion": "neutral", "pitch": 0}.  Lines that already have an audio file are skipped unless
named with --only.  Any other TTS (or your own recordings) works too: just put the audio file in
audio/lines/ and point the line's "audio" at it, then run  python -m xsheet build <project>.

FAL_KEY is read from the environment, or from a .env file in the project folder or the current folder."""
import json, os, time, urllib.request

from . import project as prj

API = "https://queue.fal.run/"


def key(project_dir="."):
    if os.environ.get("FAL_KEY"):
        return os.environ["FAL_KEY"]
    for p in (os.path.join(project_dir, ".env"), ".env"):
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                if line.strip().startswith("FAL_KEY="):
                    return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit("FAL_KEY not set (environment variable or .env file)")


def _req(url, k, data=None):
    r = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                               headers={"Authorization": f"Key {k}", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=120) as f:
        return json.loads(f.read())


def synth(k, model, text, v):
    payload = {"prompt": text, "voice_setting": {"voice_id": v["voice_id"], "speed": v.get("speed", 1.0), "vol": 1,
               "pitch": v.get("pitch", 0), "emotion": v.get("emotion", "neutral")},
               "language_boost": v.get("language_boost", "auto"), "output_format": "url",
               "audio_setting": {"sample_rate": 44100, "bitrate": 128000, "format": "mp3", "channel": 1}}
    q = _req(API + model, k, payload)
    while True:
        s = _req(q["status_url"], k)
        if s.get("status") == "COMPLETED":
            break
        if s.get("status") in ("FAILED", "ERROR"):
            raise RuntimeError(s)
        time.sleep(1)
    res = _req(q["response_url"], k)
    with urllib.request.urlopen(res["audio"]["url"], timeout=120) as f:
        return f.read()


def run(project_dir, only=None, yes=False):
    P = prj.load(project_dir)
    todo = [ln for ln in P["dialogue"] if ln.get("tts") and ln.get("text") and
            (ln["id"] in only if only else not (ln.get("audio") and os.path.exists(os.path.join(project_dir, ln["audio"]))))]
    if not todo:
        return print("nothing to generate")
    chars = sum(len(ln["text"]) for ln in todo)
    print(f"{len(todo)} lines, {chars} characters (MiniMax speech ~ $0.10 / 1000 characters)")
    if not yes and input("generate? [y/N] ").strip().lower() != "y":
        return
    k = key(project_dir)
    for ln in todo:
        v = ln["tts"]; rel = ln.get("audio") or f'audio/lines/{ln["id"]}_{ln["char"]}.mp3'
        dst = os.path.join(project_dir, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "wb").write(synth(k, v.get("provider", "fal-ai/minimax/speech-2.8-hd"), ln["text"], v))
        ln["audio"] = rel; print("ok", rel)
    prj.save(project_dir, P)
    print("now run: python -m xsheet build", project_dir)
