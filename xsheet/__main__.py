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
  audit  <project> [--times T ...] [--json]  code checks: area kept in squash, jump arcs, same render twice (hash)

  Nano Banana 3 hosts and motion sheets (docs/host-mode.md; needs opencv: pip install -r requirements-vlog.txt)
  gen    <project> --char ID [--only SHOT ...] [--backend agy|gemini|print]   draw the shots of shots.json (base picture -> edits)
  host-build <project> --char ID     raw shots -> aligned layers, rig.json, contact sheet; registers the host in project.json
  pose-sheet <out.png> --actions walk:8 jump:4 wave:4   stick-figure grid that tells the image AI every pose
  sheet  <project> --char ID --src sheet.png --grid 4x4 --actions walk:8 jump:4 wave:4   one picture / GIF -> aligned cels + actions
  live-check <project> [--char ID] [--pose P]   show what live motion will move -> out/live_check_<id>.png
  layers <picture> --names "back hair" "body" --yes     Gemini API layer decomposition (transparent full-canvas PNGs)

  board  new|serve|wait|status|reply|check <folder>   review board: scenes, prompts and clips on one page, with notes and approvals

  vlog mode (live-action plate + drawn character; needs: pip install -r requirements-vlog.txt)
  track  <project> [--sigma 0.8] [--debug-video out/track_debug.mp4]   measure the camera move of the plate
  mask   <project> --mode sky|dark|poly|rembg|magenta [--src p.png@t] [--id ID] [--region y0,y1] [--thresh 0.72]   cut layers out of the plate
  render <project> --explode 0.8 | --explode "0:0,1:1,4:1,5:0" [--orbit pitch,yaw]   3D layer breakdown video
  render <project> --alpha        transparent ProRes 4444 .mov (character overlay for any footage)
  render <project> --grid         draw the yellow perspective grid of ground text
  render <project> --hide mask --hide shadow   leave layer kinds / keys out (before/after comparisons)"""
import argparse, json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["board"]:              # lives in the skill folder, so that folder also works on its own
        import runpy
        f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "skills", "notebridge-film", "scripts", "board.py")
        if not os.path.isfile(f):
            sys.exit("NoteBridge is not in this package. Get it from https://github.com/lovemage/xsheet-studio (branch notebridge-film or notebridge-game).")
        return runpy.run_path(f)["main"](argv[1:])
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
    s.add_argument("--explode", default=None, help="3D layer breakdown: a value 0..1 or keyframes 't:v,t:v'")
    s.add_argument("--orbit", default=None, help="extra camera pitch,yaw degrees for --explode")
    s.add_argument("--alpha", action="store_true", help="transparent background -> ProRes 4444 .mov")
    s.add_argument("--grid", action="store_true", help="draw perspective grids of ground text")
    s.add_argument("--hide", action="append", default=[], help="layer kind (mask, text, shadow, char) or key (mask:fg) to leave out")
    s.add_argument("--from", dest="t0", type=float, default=None); s.add_argument("--to", dest="t1", type=float, default=None)
    s.add_argument("--out", default=None, help="output file name inside <project>/out/")
    s.add_argument("--no-subs", dest="subs", action="store_false", help="do not burn subtitles in")
    s = sub.add_parser("track"); s.add_argument("project"); s.add_argument("--sigma", type=float, default=0.8)
    s.add_argument("--debug-video", default=None, help="project-relative mp4 with tracking points + locked grid")
    s = sub.add_parser("mask"); s.add_argument("project"); s.add_argument("--mode", required=True, choices=["sky", "dark", "poly", "rembg", "magenta"])
    s.add_argument("--src", action="append", default=[], help="magenta: AI painting of a plate frame, path[@seconds] (repeatable)")
    s.add_argument("--id", default=None); s.add_argument("--out", default=None)
    s.add_argument("--region", default=None, help="sky: y0,y1[,1] band to keep (1 = everything below y1 is solid)")
    s.add_argument("--thresh", type=float, default=0.72, help="sky: brightness above which bright grey/blue is sky")
    s.add_argument("--temporal", type=int, default=0, help="sky: average this many previous frames (damp flicker)")
    s = sub.add_parser("mix"); s.add_argument("project")
    s = sub.add_parser("tts"); s.add_argument("project"); s.add_argument("--only", nargs="+"); s.add_argument("--yes", action="store_true")
    s = sub.add_parser("validate"); s.add_argument("project"); s.add_argument("--json", action="store_true", dest="as_json")
    s = sub.add_parser("audit"); s.add_argument("target", help="a rendered video, or a project folder")
    s.add_argument("--crop", default=None, help="video: x,y,w,h acting area")
    s.add_argument("--deshake", action="store_true", help="video: remove whole-frame camera shake before measuring")
    s.add_argument("--plot", default=None, help="video: write a motion chart PNG")
    s.add_argument("--times", type=float, nargs="+", help="project: timestamps rendered twice for the determinism check")
    s.add_argument("--json", action="store_true", dest="as_json")
    s = sub.add_parser("live-check", help="your own character + live motion: overlay of what moves, suggested settings")
    s.add_argument("project"); s.add_argument("--char", default=None); s.add_argument("--pose", default=None)
    s = sub.add_parser("gen", help="draw a character's shots with Nano Banana 3 (agy / Gemini API) or print the prompts")
    s.add_argument("project"); s.add_argument("--char", required=True); s.add_argument("--only", nargs="+")
    s.add_argument("--backend", choices=["agy", "gemini", "print"], default="agy"); s.add_argument("--size", choices=["1K", "2K", "4K"], default="1K", help="gemini only")
    s.add_argument("--paste", default=None, metavar="SHOT", help="take the picture on the clipboard as this shot")
    s.add_argument("--redo", action="store_true"); s.add_argument("--yes", action="store_true", help="gemini: accept the cost"); s.add_argument("--jobs", type=int, default=4)
    s = sub.add_parser("layers", help="Gemini API: split one picture into full-canvas transparent layers")
    s.add_argument("picture"); s.add_argument("--names", nargs="+", required=True); s.add_argument("--out", default=None)
    s.add_argument("--size", choices=["1K", "2K", "4K"], default="2K"); s.add_argument("--aspect", default=None); s.add_argument("--yes", action="store_true")
    s = sub.add_parser("host-build", help="raw shots -> layers + rig.json + contact sheet")
    s.add_argument("project"); s.add_argument("--char", required=True)
    s = sub.add_parser("pose-sheet", help="stick-figure pose grid to use as reference picture 1")
    s.add_argument("out"); s.add_argument("--actions", nargs="+", required=True, metavar="NAME:N"); s.add_argument("--cols", type=int, default=4); s.add_argument("--cell", type=int, default=512)
    s = sub.add_parser("sheet", help="cut a motion sheet, GIF or clip into aligned cels and register the actions")
    s.add_argument("project"); s.add_argument("--char", required=True); s.add_argument("--src", required=True)
    s.add_argument("--grid", default="4x4", help="COLSxROWS (pictures only)"); s.add_argument("--actions", nargs="+", required=True, metavar="NAME:N")
    s.add_argument("--height", type=int, default=900, help="figure height in the cels, px"); s.add_argument("--hold", type=int, default=1)
    s.add_argument("--once", nargs="*", default=[], help="actions that do not loop"); s.add_argument("--air", nargs="*", default=[], help="actions whose feet leave the ground (keep the drawn height)")
    sub.add_parser("board", help="review board (handled above)")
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
        r = render(a.project, fps=a.fps, preview=a.preview, variants=ch or None, vertical=a.vertical,
                   explode=a.explode, orbit=a.orbit, alpha=a.alpha, grid=a.grid, hide=a.hide, t0=a.t0, t1=a.t1,
                   out_name=a.out, subs=a.subs)
        if a.preview:
            print("\n".join(r))
    elif a.cmd == "track":
        from .track import run as track_run
        track_run(a.project, sigma=a.sigma, debug_video=a.debug_video)
    elif a.cmd == "mask":
        from .mask import make
        reg = [float(v) for v in a.region.split(",")] if a.region else None
        make(a.project, a.mode, a.id, a.out, a.thresh, reg, temporal=a.temporal, src=a.src)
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
    elif a.cmd == "gen":
        from .gen import run, paste
        if a.paste:
            paste(a.project, a.char, a.paste)
        elif run(a.project, a.char, a.only, a.backend, a.size, a.redo, a.yes, a.jobs):
            sys.exit(1)
    elif a.cmd == "layers":
        from .gen import split_layers
        split_layers(a.picture, a.names, a.out, a.size, a.aspect, a.yes)
    elif a.cmd == "host-build":
        from .host_build import build as host_build
        host_build(a.project, a.char)
    elif a.cmd == "pose-sheet":
        from .sheet import pose_sheet
        print(pose_sheet(a.out, a.actions, a.cols, a.cell))
    elif a.cmd == "sheet":
        from .sheet import cut
        cut(a.project, a.char, a.src, a.grid, a.actions, a.height, a.hold, a.once, a.air)
    elif a.cmd == "live-check":
        from .live_check import check
        check(a.project, a.char, a.pose)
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
