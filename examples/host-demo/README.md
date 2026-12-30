# host-demo

Mina twice: a layered host in front (gestures, faces, springs) and a small full-body Mina cut from one motion sheet.
Guide: [docs/host-mode.md](../../docs/host-mode.md) · [English](../../docs/host-mode.en.md)

```bash
pip install -r requirements-vlog.txt
python examples/host-demo/make_project.py     # rebuild everything from assets/characters/mina/raw (no image AI needed)
python -m xsheet render examples/host-demo
```

All pictures of Mina were generated for this repo with Nano Banana 3 (Antigravity CLI and Gemini web). The background is drawn by `make_project.py`.
There is no voice; the mouth cues are made up.
