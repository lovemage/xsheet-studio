# -*- coding: utf-8 -*-
"""python -m xsheet <command> ...

  serve  <project> [--port 8765]           open the editor for a project folder
  new    <folder> [--title T] [--duration S]  create an empty project
  build  <project> [--layout] [--blinks]   measure voice lines -> durations + mouth cues (+ auto layout, blinks)
  render <project> [--fps 30] [--preview T ...] [--variant slot=option ...] [--vertical]   frames + MP4 into <project>/out/
  mix    <project>                         only the audio mix -> <project>/out/_mix.wav
  tts    <project> [--only ID ...] [--yes]  make voice lines with fal.ai MiniMax (needs FAL_KEY)
  validate <project> [--json]              check project.json files, references, timing (+ 'anim:' principle hints)
  audit  <video.mp4> [--crop x,y,w,h] [--deshake] [--plot png] [--json]   motion curve: constant-speed plateaus, short holds
  audit  <project> [--times T ...] [--json]  code checks: area kept in squash, jump arcs, same render twice (hash)"""
import argparse, json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m xsheet", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve"); s.add_argument("project"); s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")
    s = sub.add_parser("new"); s.add_argument("folder"); s.add_argument("--title", default=None); s.add_argument("--duration", type=float, default=10.0)
    s = sub.add_parser("build"); s.add_argument("project"); s.add_argument("--layout", action="store_true")
    s.add_argument("--lead", type=float, default=1.0); s.add_argument("--gap", type=float, default=0.35)
    s.add_argument("--tail", type=float, default=1.5); s.add_argument("--blinks", action="store_true")
    s = sub.add_parser("render"); s.add_argument("project"); s.add_argument("--fps", type=int, default=30)
    s.add_argument("--preview", type=float, nargs="+")
    s.add_argument("--vertical", action="store_true", help="9:16 output, the camera follows the speaker")
    s.add_argument("--variant", action="append", default=[], metavar="SLOT=OPTION", help="e.g. --variant pet=shiba --variant weather=rainy")
    s = sub.add_parser("mix"); s.add_argument("project")
    s = sub.add_parser("tts"); s.add_argument("project"); s.add_argument("--only", nargs="+"); s.add_argument("--yes", action="store_true")
    s = sub.add_parser("validate"); s.add_argument("project"); s.add_argument("--json", action="store_true", dest="as_json")
    s = sub.add_parser("audit"); s.add_argument("target", help="a rendered video, or a project folder")
    s.add_argument("--crop", default=None, help="video: x,y,w,h acting area")
    s.add_argument("--deshake", action="store_true", help="video: remove whole-frame camera shake before measuring")
    s.add_argument("--plot", default=None, help="video: write a motion chart PNG")
    s.add_argument("--times", type=float, nargs="+", help="project: timestamps rendered twice for the determinism check")
    s.add_argument("--json", action="store_true", dest="as_json")
    a = ap.parse_args(argv)

    if a.cmd == "serve":
        from .server import serve
        serve(a.project, a.port, open_browser=not a.no_browser)
    elif a.cmd == "new":
        from . import project as prj
        if os.path.exists(os.path.join(a.folder, "project.json")):
            sys.exit(f"{a.folder} already has a project.json")
        for d in ("assets/characters", "assets/bg", "assets/props", "assets/sfx", "audio/lines", "out"):
            os.makedirs(os.path.join(a.folder, d), exist_ok=True)
        prj.save(a.folder, prj.blank(a.title or os.path.basename(os.path.abspath(a.folder)), a.duration))
        print(f"created {a.folder}/project.json\nnext: python -m xsheet serve {a.folder}")
    elif a.cmd == "build":
        from .audio import build
        build(a.project, auto_layout=a.layout, lead=a.lead, gap=a.gap, tail=a.tail, blinks=a.blinks)
    elif a.cmd == "render":
        from .render import render
        ch = dict(v.split("=", 1) for v in a.variant)
        r = render(a.project, fps=a.fps, preview=a.preview, variants=ch or None, vertical=a.vertical)
        if a.preview:
            print("\n".join(r))
    elif a.cmd == "mix":
        from .audio import mix
        print(mix(a.project))
    elif a.cmd == "tts":
        from .tts import run
        run(a.project, only=a.only, yes=a.yes)
    elif a.cmd == "validate":
        from . import project as prj
        res = prj.validate(a.project)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            for e in res["errors"]:
                print(f"ERROR: {e}")
            for w in res["warnings"]:
                print(f"WARN:  {w}")
            print("OK" if res["ok"] else f"FAILED ({len(res['errors'])} errors)")
        if not res["ok"]:
            sys.exit(1)
    elif a.cmd == "audit":
        from . import audit as au
        if os.path.isdir(a.target):
            rep = au.audit_project(a.target, a.times)
            print(json.dumps(rep, ensure_ascii=False, indent=2) if a.as_json else au.describe_project(rep))
            if not rep["ok"]:
                sys.exit(1)
        else:
            crop = tuple(int(v) for v in a.crop.split(",")) if a.crop else None
            rep = au.audit(a.target, crop, a.plot, a.deshake)
            print(json.dumps(rep, ensure_ascii=False, indent=2) if a.as_json else au.describe(rep))


if __name__ == "__main__":
    main()
