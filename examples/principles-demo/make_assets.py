# -*- coding: utf-8 -*-
"""Draw the assets of the principles demo in code (no AI, no downloads): a deadpan dumpling with a scarf.

    python examples/principles-demo/make_assets.py

Ink-line comic look: thick dark outline, flat fills, one flat shade.  Every cel shares one 300x320 canvas."""
import os
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
INK = (34, 28, 26, 255)
BODY = (250, 236, 205, 255)
SHADE = (226, 204, 168, 255)
W, H = 300, 320


def out(rel):
    p = os.path.join(HERE, rel); os.makedirs(os.path.dirname(p), exist_ok=True); return p


def body(d, arms="down", eyes="open"):
    d.ellipse((92, 268, 140, 300), fill=SHADE, outline=INK, width=7)                 # feet
    d.ellipse((160, 268, 208, 300), fill=SHADE, outline=INK, width=7)
    d.ellipse((50, 70, 250, 290), fill=BODY, outline=INK, width=9)                   # body
    d.chord((58, 78, 242, 282), 20, 160, fill=SHADE)                                 # flat shade band
    d.ellipse((50, 70, 250, 290), outline=INK, width=9)
    if arms == "down":
        d.ellipse((30, 180, 76, 236), fill=BODY, outline=INK, width=7); d.ellipse((224, 180, 270, 236), fill=BODY, outline=INK, width=7)
    elif arms == "up":
        d.ellipse((26, 56, 72, 112), fill=BODY, outline=INK, width=7); d.ellipse((228, 56, 274, 112), fill=BODY, outline=INK, width=7)
    elif arms == "forward":
        d.ellipse((200, 170, 252, 222), fill=BODY, outline=INK, width=7); d.ellipse((222, 196, 274, 248), fill=BODY, outline=INK, width=7)
    if eyes == "open":
        d.ellipse((112, 138, 132, 162), fill=INK); d.ellipse((168, 138, 188, 162), fill=INK)
    elif eyes == "wide":
        for x in (104, 160):
            d.ellipse((x, 128, x + 36, 166), fill=(255, 255, 255, 255), outline=INK, width=6); d.ellipse((x + 12, 140, x + 24, 154), fill=INK)
    elif eyes == "blink":
        d.line((110, 152, 134, 152), fill=INK, width=7); d.line((166, 152, 190, 152), fill=INK, width=7)
    elif eyes == "side":
        d.ellipse((128, 140, 146, 162), fill=INK); d.ellipse((184, 140, 202, 162), fill=INK)
    d.line((136, 196, 164, 196), fill=INK, width=7)                                  # flat mouth: never smiles


def cel(name, **kw):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); body(ImageDraw.Draw(im), **kw)
    im.save(out(f"assets/characters/mochi/{name}.png"))


def main():
    cel("stand_closed"); cel("stand_blink", eyes="blink")
    cel("look_closed", eyes="side"); cel("shock_closed", eyes="wide")
    cel("crouch_01", arms="forward"); cel("jump_01", arms="up"); cel("strain_01", arms="forward", eyes="blink")
    # scarf tail: a separate layer hung on the neck, pivot at its left end
    sc = Image.new("RGBA", (170, 60), (0, 0, 0, 0)); d = ImageDraw.Draw(sc)
    d.rounded_rectangle((6, 14, 160, 46), 14, fill=(214, 58, 52, 255), outline=INK, width=7)
    d.line((120, 16, 120, 44), fill=INK, width=5)
    sc.save(out("assets/props/scarf.png"))
    # background: flat sky, hills, ground, three rock steps
    bg = Image.new("RGBA", (1920, 1080), (150, 205, 235, 255)); d = ImageDraw.Draw(bg)
    d.ellipse((-300, 520, 900, 1100), fill=(126, 182, 120, 255), outline=INK, width=8)
    d.ellipse((700, 560, 2300, 1160), fill=(110, 170, 108, 255), outline=INK, width=8)
    d.rectangle((0, 820, 1920, 1080), fill=(150, 108, 72, 255)); d.line((0, 820, 1920, 820), fill=INK, width=10)
    for x0, top in ((640, 720), (1000, 640)):
        d.rectangle((x0, top, x0 + 260, 822), fill=(176, 170, 158, 255), outline=INK, width=9)
        d.line((x0 + 40, top + 30, x0 + 70, top + 60), fill=INK, width=5)
    bg.save(out("assets/bg/field.png"))
    print("assets written to", HERE)


if __name__ == "__main__":
    main()
