#!/usr/bin/env python3
"""Render WiendyNET Instagram slides (1080x1350 JPEG) from content/posts.yaml.

Usage:
  python scripts/render.py              # render every post that is missing media
  python scripts/render.py --all        # re-render everything
  python scripts/render.py --only d01-m # render a single post

Text in titles/bodies can highlight words in sky blue with [[double brackets]].
"""
import argparse
import hashlib
import json
import os
import re
import sys

import yaml
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import art
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from fontTools.ttLib import TTFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")
MEDIA = os.path.join(ROOT, "media")
PHOTOS = os.path.join(ROOT, "assets", "photos")
W, H = 1080, 1350
PAD = 90

# WiendyNET palette: navy / royal / sky
NAVY = (7, 22, 60)
NAVY2 = (16, 42, 108)
ROYAL = (37, 84, 222)
SKY = (56, 189, 248)
ICE = (241, 246, 255)
WHITE = (255, 255, 255)
MUTED = (170, 190, 230)
INK = (10, 26, 66)
GREY = (78, 94, 132)
PANEL = (4, 14, 40)
AMBER = (251, 191, 36)

XB, B, SB, R, MONO = ("Poppins-ExtraBold.ttf", "Poppins-Bold.ttf",
                      "Poppins-SemiBold.ttf", "Poppins-Regular.ttf", "JetBrainsMono.ttf")
FALLBACK = {XB: "DejaVuSans-Bold.ttf", B: "DejaVuSans-Bold.ttf", SB: "DejaVuSans-Bold.ttf",
            R: "DejaVuSans.ttf", MONO: "DejaVuSans.ttf"}

# ---------------------------------------------------------------- font helpers
_fonts, _cmaps = {}, {}


def font(name, size):
    key = (name, int(size))
    if key not in _fonts:
        f = ImageFont.truetype(os.path.join(FONTS, name), int(size))
        if name == MONO:
            try:
                f.set_variation_by_axes([500])
            except Exception:
                pass
        _fonts[key] = f
    return _fonts[key]


def has_glyph(name, ch):
    if name not in _cmaps:
        _cmaps[name] = TTFont(os.path.join(FONTS, name)).getBestCmap()
    return ord(ch) in _cmaps[name]


def runs(text, name):
    """Split text into runs, using the fallback font for glyphs Poppins lacks (₦, →)."""
    out, cur, buf = [], None, ""
    for ch in text:
        f = name if (ch == " " or has_glyph(name, ch)) else FALLBACK[name]
        if f != cur and buf:
            out.append((cur, buf))
            buf = ""
        cur = f
        buf += ch
    if buf:
        out.append((cur, buf))
    return out


def tw(text, name, size):
    return sum(font(f, size).getlength(s) for f, s in runs(text, name))


def put(d, x, y, text, name, size, fill):
    """Draw text with its baseline at y. Returns the x after the text."""
    for f, s in runs(text, name):
        fo = font(f, size)
        d.text((x, y), s, font=fo, fill=fill, anchor="ls")
        x += fo.getlength(s)
    return x


# ---------------------------------------------------------------- rich text
def tokenize(text):
    """Return words; each word is a list of (text, is_accent) segments, or '\n'."""
    chars = []
    for part in re.split(r"(\[\[.*?\]\])", str(text)):
        acc = part.startswith("[[")
        if acc:
            part = part[2:-2]
        chars.extend((c, acc) for c in part)
    words, cur = [], []
    for c, a in chars + [(" ", False)]:
        if c in " \n":
            if cur:
                words.append(cur)
                cur = []
            if c == "\n":
                words.append("\n")
            continue
        if cur and cur[-1][1] == a:
            cur[-1] = (cur[-1][0] + c, a)
        else:
            cur.append((c, a))
    return words


def word_w(word, name, size):
    return sum(tw(t, name, size) for t, _ in word)


def wrap(words, name, size, maxw):
    lines, cw, sp = [[]], 0, tw(" ", name, size)
    for w in words:
        if w == "\n":
            lines.append([])
            cw = 0
            continue
        ww = word_w(w, name, size)
        if lines[-1] and cw + sp + ww > maxw:
            lines.append([])
            cw = 0
        if lines[-1]:
            cw += sp
        lines[-1].append(w)
        cw += ww
    return lines


def line_w(line, name, size):
    sp = tw(" ", name, size)
    return sum(word_w(w, name, size) for w in line) + sp * max(0, len(line) - 1)


def fit(text, name, maxw, maxh, smax, smin, lh):
    words = tokenize(text)
    for s in range(smax, smin - 1, -2):
        lines = wrap(words, name, s, maxw)
        if len(lines) * s * lh <= maxh and all(line_w(l, name, s) <= maxw for l in lines):
            return s, lines
    return smin, wrap(words, name, smin, maxw)


def block(d, x, y, text, name, maxw, maxh, smax, smin, fill, accent=SKY, lh=1.2,
          align="left"):
    """Draw wrapped rich text in a box. Returns (bottom_y, size)."""
    s, lines = fit(text, name, maxw, maxh, smax, smin, lh)
    sp = tw(" ", name, s)
    base = y + s * 0.98
    for line in lines:
        lw = line_w(line, name, s)
        xx = x if align == "left" else x + (maxw - lw) / 2
        for i, word in enumerate(line):
            if i:
                xx += sp
            for t, a in word:
                xx = put(d, xx, base, t, name, s, accent if a else fill)
        base += s * lh
    return y + len(lines) * s * lh, s


def block_height(text, name, maxw, maxh, smax, smin, lh=1.2):
    s, lines = fit(text, name, maxw, maxh, smax, smin, lh)
    return len(lines) * s * lh


# ---------------------------------------------------------------- backgrounds
_bg = {}


def dots(img, color, alpha, step=38, r=2, region=None):
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    x0, y0, x1, y1 = region or (0, 0, W, H)
    for yy in range(y0 + step // 2, y1, step):
        for xx in range(x0 + step // 2, x1, step):
            od.ellipse((xx - r, yy - r, xx + r, yy + r), fill=color + (alpha,))
    img.alpha_composite(ov)


def glow(img, cx, cy, rad, color, alpha):
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=color + (alpha,))
    img.alpha_composite(ov.filter(ImageFilter.GaussianBlur(rad * 0.45)))


def bg(kind):
    if kind in _bg:
        return _bg[kind].copy()
    img = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(img)
    if kind == "dark":
        for y in range(H):
            t = y / H
            d.line([(0, y), (W, y)], fill=tuple(int(NAVY[i] + (NAVY2[i] - NAVY[i]) * t) for i in range(3)))
        glow(img, W - 120, 160, 360, ROYAL, 150)
        glow(img, 80, H - 140, 300, SKY, 55)
        dots(img, WHITE, 16)
    elif kind == "royal":
        for y in range(H):
            t = y / H
            d.line([(0, y), (W, y)], fill=tuple(int(ROYAL[i] + (NAVY[i] - ROYAL[i]) * t) for i in range(3)))
        glow(img, W - 60, 120, 380, SKY, 90)
        dots(img, WHITE, 18)
    else:  # light
        d.rectangle((0, 0, W, H), fill=ICE)
        dots(img, ROYAL, 22, region=(W - 360, 0, W, 330))
        glow(img, W + 40, H + 60, 300, SKY, 45)
        d.rectangle((0, 0, 14, H), fill=ROYAL)
    _bg[kind] = img
    return img.copy()


# ---------------------------------------------------------------- chrome
def pill(d, x, y, text, fg, bgc, size=26, outline=None, name=SB, padx=24, h=None):
    h = h or int(size * 1.9)
    w = tw(text, name, size) + padx * 2
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=bgc, outline=outline,
                        width=3 if outline else 0)
    put(d, x + padx, y + h / 2 + size * 0.36, text, name, size, fg)
    return x + w


def tag(d, text, dark=True):
    if not text:
        return
    pill(d, PAD, 96, str(text).upper(), NAVY if dark else WHITE, SKY if dark else ROYAL, size=24)


def logo(d, x, y, dark=True, size=56):
    d.rounded_rectangle((x, y, x + size, y + size), radius=14, fill=ROYAL if dark else NAVY)
    put(d, x + size * 0.2, y + size * 0.74, "w", XB, int(size * 0.62), WHITE)
    put(d, x + size + 16, y + size * 0.7, "Wiendy", B, 30, WHITE if dark else INK)
    put(d, x + size + 16 + tw("Wiendy", B, 30), y + size * 0.7, "NET", B, 30, SKY if dark else ROYAL)


def footer(d, ctx, dark=True):
    y = H - 118
    logo(d, PAD, y, dark)
    total, idx = ctx["total"], ctx["idx"]
    col = MUTED if dark else GREY
    if total > 1 and idx == 1:
        pill(d, W - PAD - 210, y + 2, "Swipe  →", NAVY if dark else WHITE, SKY if dark else ROYAL,
             size=26, padx=30)
    elif total > 1:
        t = f"{idx:02d} / {total:02d}"
        put(d, W - PAD - tw(t, SB, 26), y + 40, t, SB, 26, col)
    else:
        t = ctx["brand"].get("handle", "")
        put(d, W - PAD - tw(t, SB, 26), y + 40, t, SB, 26, col)


def chips(d, x, y, items, maxw, dark=False):
    cx, cy = x, y
    for it in items:
        w = tw(it, SB, 26) + 48
        if cx + w > x + maxw:
            cx, cy = x, cy + 70
        pill(d, cx, cy, it, ROYAL if not dark else SKY, WHITE if not dark else PANEL, size=26,
             outline=ROYAL if not dark else SKY)
        cx += w + 14
    return cy + 52


def code_panel(d, x, y, w, code, maxh, smax=40, smin=22):
    lines = str(code).rstrip("\n").split("\n")
    s = smax
    while s > smin:
        lw = max(tw(l, MONO, s) for l in lines)
        if lw <= w - 80 and len(lines) * s * 1.55 + 110 <= maxh:
            break
        s -= 2
    h = int(len(lines) * s * 1.55 + 110)
    d.rounded_rectangle((x, y, x + w, y + h), radius=28, fill=PANEL, outline=(40, 70, 140), width=2)
    for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        d.ellipse((x + 34 + i * 34, y + 30, x + 54 + i * 34, y + 50), fill=c)
    base = y + 84 + s
    for l in lines:
        st = l.lstrip()
        if st.startswith("#") or st.startswith("//") or st.startswith("--"):
            put(d, x + 40, base, l, MONO, s, (110, 135, 185))
        elif st.startswith("$ "):
            xx = put(d, x + 40, base, l[: l.index("$") + 2], MONO, s, SKY)
            put(d, xx, base, l[l.index("$") + 2:], MONO, s, WHITE)
        else:
            put(d, x + 40, base, l, MONO, s, (225, 235, 255))
        base += s * 1.55
    return y + h


# ---------------------------------------------------------------- templates
# Each template draws its content on a transparent layer `d`; tag + footer go on
# the base (ctx['bd']). render_post then centres the content vertically.
CW = W - PAD * 2


def t_cover(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag"))
    bottom, _ = block(d, PAD, 250, s["title"], XB, CW, 600, 112, 58, WHITE, lh=1.08)
    d.rounded_rectangle((PAD, bottom + 30, PAD + 120, bottom + 42), radius=6, fill=SKY)
    if s.get("sub"):
        block(d, PAD, bottom + 80, s["sub"], R, CW, 260, 44, 30, MUTED, lh=1.35)
    footer(ctx['bd'], ctx)


def t_statement(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag"))
    bottom, _ = block(d, PAD, 250, s["title"], XB, CW, 640, 104, 52, WHITE, lh=1.1, align="center")
    if s.get("sub"):
        block(d, PAD + 30, bottom + 60, s["sub"], R, CW - 60, 300, 42, 28, MUTED, lh=1.35, align="center")
    footer(ctx['bd'], ctx)


def t_point(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag"), dark=False)
    y = 220
    if s.get("n"):
        n = str(s["n"])
        put(d, PAD - 6, y + 150, n, XB, 170 if len(n) <= 2 else 140, ROYAL)
        y += 210
    bottom, _ = block(d, PAD, y, s["title"], B, CW, 300, 76, 44, INK, accent=ROYAL, lh=1.15)
    if s.get("code"):
        bottom = code_panel(d, PAD, bottom + 40, CW, s["code"], 420, 38, 22)
    if s.get("body"):
        bottom, _ = block(d, PAD, bottom + 36, s["body"], R, CW, 380, 44, 30, GREY, accent=ROYAL, lh=1.42)
    if s.get("chips"):
        chips(d, PAD, bottom + 44, s["chips"], CW)
    footer(ctx['bd'], ctx, dark=False)


def t_list(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag"), dark=False)
    bottom, _ = block(d, PAD, 220, s["title"], B, CW, 260, 70, 42, INK, accent=ROYAL, lh=1.15)
    items = s["items"]
    size = 44 if len(items) <= 4 else (40 if len(items) <= 5 else 36)
    y = bottom + 60
    for i, it in enumerate(items):
        top = y
        y, fs = block(d, PAD + 90, top, it, SB, CW - 90, 200, size, 26, INK, accent=ROYAL, lh=1.3)
        cy = top + fs * 0.62
        d.ellipse((PAD, cy - 28, PAD + 56, cy + 28), fill=ROYAL)
        if s.get("numbered"):
            m = str(i + 1)
            put(d, PAD + 28 - tw(m, B, 30) / 2, cy + 11, m, B, 30, WHITE)
        else:
            d.text((PAD + 28, cy), "✓", font=font("DejaVuSans-Bold.ttf", 30), fill=WHITE, anchor="mm")
        y += 34
    footer(ctx['bd'], ctx, dark=False)


def t_code(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag"))
    bottom, _ = block(d, PAD, 220, s["title"], B, CW, 230, 64, 40, WHITE, lh=1.15)
    bottom = code_panel(d, PAD, bottom + 40, CW, s["code"], 640)
    if s.get("note"):
        block(d, PAD, bottom + 44, s["note"], R, CW, 260, 40, 28, MUTED, lh=1.4)
    footer(ctx['bd'], ctx)


def t_quiz(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag", "Quiz time"))
    bottom, _ = block(d, PAD, 210, s["q"], B, CW, 300, 68, 40, WHITE, lh=1.15)
    if s.get("code"):
        bottom = code_panel(d, PAD, bottom + 34, CW, s["code"], 330, 44, 26)
    opts = s.get("options", [])
    y = bottom + 44
    bh = 108
    for i, o in enumerate(opts):
        L = "ABCD"[i]
        d.rounded_rectangle((PAD, y, W - PAD, y + bh), radius=28, fill=(20, 48, 118), outline=(60, 100, 200), width=2)
        d.ellipse((PAD + 24, y + bh / 2 - 31, PAD + 86, y + bh / 2 + 31), fill=SKY)
        put(d, PAD + 55 - tw(L, B, 32) / 2, y + bh / 2 + 12, L, B, 32, NAVY)
        block(d, PAD + 116, y + bh / 2 - 25, o, SB, CW - 146, 60, 38, 24, WHITE, lh=1.2)
        y += bh + 20
    hint = s.get("hint", "Answer on the next slide  →" if ctx["total"] > ctx["idx"] else "Drop your answer in the comments")
    put(d, PAD, y + 46, hint, SB, 32, SKY)
    footer(ctx['bd'], ctx)


def t_answer(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag", "Answer"), dark=False)
    bottom, _ = block(d, PAD, 220, s["answer"], XB, CW, 330, 120, 56, ROYAL, accent=SKY, lh=1.08)
    d.rounded_rectangle((PAD, bottom + 26, PAD + 120, bottom + 38), radius=6, fill=SKY)
    block(d, PAD, bottom + 80, s["body"], R, CW, 520, 44, 30, INK, accent=ROYAL, lh=1.42)
    footer(ctx['bd'], ctx, dark=False)


def t_versus(img, d, s, ctx):
    tag(ctx['bd'], s.get("tag", "This or that"))
    bottom, _ = block(d, PAD, 210, s["q"], B, CW, 260, 66, 40, WHITE, lh=1.15)
    top = bottom + 50
    cw = (CW - 30) / 2
    # measure both cards on a scratch layer, then draw them at equal height
    scratch = ImageDraw.Draw(Image.new("RGBA", (W, H)))
    heights = []
    for side in (s["a"], s["b"]):
        b2, _ = block(scratch, 0, 160, side["title"], B, cw - 68, 240, 50, 32, WHITE, lh=1.15)
        if side.get("body"):
            b2, _ = block(scratch, 0, b2 + 22, side["body"], R, cw - 68, 420, 36, 24, WHITE, lh=1.4)
        heights.append(b2 + 50)
    ch = min(max(heights), H - 330 - top)
    for i, side in enumerate((s["a"], s["b"])):
        x = PAD + i * (cw + 30)
        d.rounded_rectangle((x, top, x + cw, top + ch), radius=36, fill=ROYAL if i == 0 else WHITE)
        L = "A" if i == 0 else "B"
        d.ellipse((x + 34, top + 34, x + 124, top + 124), fill=SKY if i == 0 else ROYAL)
        put(d, x + 79 - tw(L, XB, 50) / 2, top + 98, L, XB, 50, NAVY if i == 0 else WHITE)
        b2, _ = block(d, x + 34, top + 160, side["title"], B, cw - 68, 240, 50, 32,
                      WHITE if i == 0 else INK, lh=1.15)
        if side.get("body"):
            block(d, x + 34, b2 + 22, side["body"], R, cw - 68, top + ch - b2 - 60, 36, 24,
                  (215, 228, 255) if i == 0 else GREY, lh=1.4)
    put(d, PAD, top + ch + 80, s.get("hint", "Comment A or B"), SB, 32, SKY)
    footer(ctx['bd'], ctx)


def t_cta(img, d, s, ctx):
    b = ctx["brand"]
    tag(ctx['bd'], s.get("tag", "Enrolment open"))
    bottom, _ = block(d, PAD, 220, s.get("title", "Ready to start your [[tech career?]]"), XB,
                      CW, 280, 92, 52, WHITE, lh=1.08)
    rows = s.get("rows") or ctx["cta_rows"]
    y = bottom + 50
    for label, value in rows:
        d.rounded_rectangle((PAD, y, W - PAD, y + 124), radius=28, fill=(22, 56, 140))
        put(d, PAD + 36, y + 46, str(label).upper(), SB, 24, SKY)
        block(d, PAD + 36, y + 58, value, B, CW - 72, 50, 38, 24, WHITE, lh=1.1)
        y += 140
    y += 26
    for line in s.get("contact") or [b.get("website", ""), "  ·  ".join(b.get("phones", []))]:
        if line:
            put(d, PAD, y + 36, line, SB, 36, WHITE)
            y += 58
    footer(ctx['bd'], ctx)



# ---------------------------------------------------------------- photo layouts
# A cover or statement slide with `photo: <name>` uses a photo layout when
# assets/photos/<name>.jpg (or .png/.webp) exists; otherwise it falls back to text.
# Optional: `layout: overlay | split | circle`, `focus: [x, y]` (0–1, where the
# face is), `sticker: "text"` (amber badge, top right).

def photo_path(name):
    if not name:
        return None
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".JPG", ".JPEG", ".PNG"):
        p = os.path.join(PHOTOS, str(name) + ext)
        if os.path.exists(p):
            return p
    return None


def cover_crop(path, w, h, focus=(0.5, 0.35)):
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    sc = max(w / im.width, h / im.height)
    im = im.resize((max(w, round(im.width * sc)), max(h, round(im.height * sc))), Image.LANCZOS)
    fx, fy = focus
    x = int(min(max(fx * im.width - w / 2, 0), im.width - w))
    y = int(min(max(fy * im.height - h / 2, 0), im.height - h))
    out = im.crop((x, y, x + w, y + h))
    return out.filter(ImageFilter.UnsharpMask(radius=1.4, percent=55, threshold=2))


def vgrad(img, y0, y1, color, a0, a1, to_bottom=True):
    """Vertical alpha gradient from a0 at y0 to a1 at y1 (and a1 beyond y1)."""
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    lo, hi = (y0, H) if to_bottom else (0, y1)
    for y in range(lo, hi):
        if to_bottom:
            t = 0 if y < y0 else min(1, (y - y0) / max(1, y1 - y0))
        else:
            t = 1 - min(1, max(0, (y - y0) / max(1, y1 - y0)))
            t = 1 - t
        a = int(a0 + (a1 - a0) * t)
        od.line([(0, y), (W, y)], fill=color + (a,))
    img.alpha_composite(ov)


def sticker(img, text, x=None, y=150, angle=8):
    size = 30
    w = int(tw(text, XB, size) + 64)
    h = 76
    st = Image.new("RGBA", (w + 20, h + 20), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st)
    sd.rounded_rectangle((10, 10, 10 + w, 10 + h), radius=h // 2, fill=AMBER)
    put(sd, 42, 10 + h / 2 + size * 0.36, text, XB, size, NAVY)
    st = st.rotate(angle, resample=Image.BICUBIC, expand=True)
    x = W - PAD - st.width + 20 if x is None else x
    img.alpha_composite(st, (int(x), int(y)))


def text_stack(d, s, x, y, maxw, align="left", tmax=100, tmin=54, smax=40, smin=28, measure_only=False):
    """Title + accent bar + sub. Returns total height."""
    dd = ImageDraw.Draw(Image.new("RGBA", (W, H))) if measure_only else d
    bottom, _ = block(dd, x, y, s["title"], XB, maxw, 520, tmax, tmin, WHITE, lh=1.06, align=align)
    bx = x if align == "left" else x + maxw / 2 - 60
    if not measure_only:
        d.rounded_rectangle((bx, bottom + 22, bx + 120, bottom + 34), radius=6, fill=SKY)
    bottom += 56
    if s.get("sub"):
        bottom, _ = block(dd, x, bottom + 10, s["sub"], R, maxw, 220, smax, smin, (220, 230, 250),
                          lh=1.35, align=align)
    return bottom - y


def t_photo_overlay(img, s, ctx):
    img.paste(cover_crop(photo_path(s["photo"]), W, H, tuple(s.get("focus", (0.5, 0.3)))), (0, 0))
    vgrad(img, int(H * 0.28), int(H * 0.68), NAVY, 0, 238)
    vgrad(img, 0, 300, NAVY, 150, 0, to_bottom=False)
    d = ctx["bd"]
    tag(d, s.get("tag"))
    h = text_stack(d, s, PAD, 0, CW, measure_only=True)
    text_stack(d, s, PAD, H - 175 - h, CW)
    if s.get("sticker"):
        sticker(img, s["sticker"])
    footer(d, ctx)


def t_photo_split(img, s, ctx):
    ph_h = 760
    ph = cover_crop(photo_path(s["photo"]), W, ph_h, tuple(s.get("focus", (0.5, 0.35)))).convert("RGBA")
    mask = Image.new("L", (W, ph_h), 0)
    ImageDraw.Draw(mask).polygon([(0, 0), (W, 0), (W, ph_h - 110), (0, ph_h)], fill=255)
    img.paste(ph, (0, 0), mask)
    d = ctx["bd"]
    d.line([(0, ph_h), (W, ph_h - 110)], fill=SKY, width=12)
    vgrad(img, 0, 240, NAVY, 130, 0, to_bottom=False)
    tag(d, s.get("tag"))
    top = ph_h + 10
    h = text_stack(d, s, PAD, 0, CW, tmax=84, tmin=48, smax=36, smin=26, measure_only=True)
    avail = H - 160 - top
    text_stack(d, s, PAD, top + max(0, (avail - h) / 2), CW, tmax=84, tmin=48, smax=36, smin=26)
    if s.get("sticker"):
        sticker(img, s["sticker"], y=ph_h - 250)
    footer(d, ctx)


def t_photo_circle(img, s, ctx):
    d = ctx["bd"]
    tag(d, s.get("tag"))
    h = text_stack(d, s, PAD, 0, CW, align="center", tmax=76, tmin=44, smax=36, smin=26, measure_only=True)
    r = int(max(180, min(280, (H - 160 - 200 - 50 - h) / 2)))
    cx, cy = W // 2, 200 + r
    ph = cover_crop(photo_path(s["photo"]), 2 * r, 2 * r, tuple(s.get("focus", (0.5, 0.35)))).convert("RGBA")
    m = Image.new("L", (2 * r, 2 * r), 0)
    ImageDraw.Draw(m).ellipse((0, 0, 2 * r - 1, 2 * r - 1), fill=255)
    glow(img, cx, cy, r + 40, SKY, 90)
    d.ellipse((cx - r - 16, cy - r - 16, cx + r + 16, cy + r + 16), outline=SKY, width=8)
    img.paste(ph, (cx - r, cy - r), m)
    top = cy + r + 50
    avail = H - 160 - top
    text_stack(d, s, PAD, top + max(0, (avail - h) / 2), CW, align="center", tmax=76, tmin=44, smax=36, smin=26)
    if s.get("sticker"):
        sticker(img, s["sticker"], y=cy + r - 120)
    footer(d, ctx)


PHOTO_LAYOUTS = {"overlay": t_photo_overlay, "split": t_photo_split, "circle": t_photo_circle}



def t_art(img, s, ctx):
    d = ctx["bd"]
    tag(d, s.get("tag"))
    center = s["t"] == "statement"
    al = "center" if center else "left"
    bottom, _ = block(d, PAD, 190, s["title"], XB, CW, 330, 92, 50, WHITE, lh=1.06, align=al)
    bx = W / 2 - 60 if center else PAD
    d.rounded_rectangle((bx, bottom + 18, bx + 120, bottom + 30), radius=6, fill=SKY)
    top = bottom + 56
    if s.get("sub"):
        top, _ = block(d, PAD, top, s["sub"], R, CW, 96, 32, 26, (205, 220, 248), lh=1.3, align=al)
    ch = H - 140 - (top + 20)
    size = int(min(ch * 1.0, 760))
    cx, cy = W // 2, H - 140 - size // 2
    glow(img, cx, cy - 30, int(size * 0.62), ROYAL, 170)
    glow(img, cx, cy, int(size * 0.5), SKY, 70)
    d.ellipse((cx - size * 0.47, cy - size * 0.47 - 20, cx + size * 0.47, cy + size * 0.47 - 20), outline=(56, 189, 248, 120), width=4)
    person = art.person(s["art"], size)
    # soft ground shadow so the cut-off body sits on the footer area
    img.alpha_composite(person, (cx - size // 2, H - 140 - size))
    chips_list = s.get("chips") or []
    ys = [top + 40, top + 130, top + 290, top + 380]
    for i, label in enumerate(chips_list[:4]):
        w = int(tw(label, SB, 28) + 56)
        y = int(min(ys[i], H - 300))
        x = PAD - 10 if i % 2 == 0 else W - PAD + 10 - w
        d.rounded_rectangle((x, y, x + w, y + 62), radius=31, fill=ROYAL, outline=SKY, width=3)
        put(d, x + 28, y + 41, label, SB, 28, WHITE)
    if s.get("sticker"):
        sticker(img, s["sticker"])
    footer(d, ctx)


TEMPLATES = {
    "cover": ("dark", t_cover), "statement": ("dark", t_statement), "point": ("light", t_point),
    "list": ("light", t_list), "code": ("dark", t_code), "quiz": ("dark", t_quiz),
    "answer": ("light", t_answer), "versus": ("dark", t_versus), "cta": ("royal", t_cta),
}


def render_post(post, cfg):
    slides = post["slides"]
    outdir = os.path.join(MEDIA, post["id"])
    os.makedirs(outdir, exist_ok=True)
    for f in os.listdir(outdir):
        if f.endswith(".jpg"):
            os.remove(os.path.join(outdir, f))
    b = cfg["brand"]
    cta_rows = [[c["name"], c["date"]] for c in cfg["offer"]["cohorts"]] + \
               [["Fee", f'{cfg["offer"]["fee"]}  ·  {cfg["offer"]["payment_plan"]}']]
    paths = []
    for i, s in enumerate(slides, 1):
        kind, fn = TEMPLATES[s["t"]]
        ctx = {"idx": i, "total": len(slides), "brand": b, "cta_rows": cta_rows}
        if s.get("art") and s["t"] in ("cover", "statement"):
            img = bg("dark")
            ctx["bd"] = ImageDraw.Draw(img)
            t_art(img, s, ctx)
            p = os.path.join(outdir, f"{i:02d}.jpg")
            img.convert("RGB").save(p, "JPEG", quality=92, optimize=True)
            paths.append(p)
            continue
        if s.get("photo") and photo_path(s["photo"]) and s["t"] in ("cover", "statement"):
            img = bg("dark")
            ctx["bd"] = ImageDraw.Draw(img)
            default = "overlay" if s["t"] == "cover" else "circle"
            PHOTO_LAYOUTS[s.get("layout", default)](img, s, ctx)
            p = os.path.join(outdir, f"{i:02d}.jpg")
            img.convert("RGB").save(p, "JPEG", quality=92, optimize=True)
            paths.append(p)
            continue
        img = bg(s.get("bg", kind))
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ctx["bd"] = ImageDraw.Draw(img)
        fn(img, ImageDraw.Draw(layer), s, ctx)
        box = layer.getbbox()
        if box:
            # centre content between the tag (top) and the footer (bottom)
            region_top, region_bottom = 175, H - 150
            want = (region_top + region_bottom) / 2 - (box[1] + box[3]) / 2
            dy = int(max(region_top - box[1], min(want, region_bottom - box[3])))
            if dy >= 0:
                img.alpha_composite(layer, (0, dy))
            else:
                img.alpha_composite(layer, (0, 0), (0, -dy))
        p = os.path.join(outdir, f"{i:02d}.jpg")
        img.convert("RGB").save(p, "JPEG", quality=92, optimize=True, progressive=False)
        paths.append(p)
    return paths


def load(path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--only")
    a = ap.parse_args()
    cfg = load(os.path.join(ROOT, "config.yaml"))
    posts = load(os.path.join(ROOT, "content", "posts.yaml"))["posts"]
    n = 0
    for p in posts:
        if a.only and p["id"] != a.only:
            continue
        outdir = os.path.join(MEDIA, p["id"])
        h = hashlib.sha256(json.dumps([p["slides"], cfg["brand"], cfg["offer"]], sort_keys=True,
                                      default=str).encode())
        for sl in p["slides"]:
            pp = photo_path(sl.get("photo"))
            if pp:
                h.update(open(pp, "rb").read())
        digest = h.hexdigest()
        hfile = os.path.join(outdir, ".hash")
        same = os.path.exists(hfile) and open(hfile).read().strip() == digest
        if same and not a.all and not a.only:
            continue
        render_post(p, cfg)
        with open(hfile, "w") as fh:
            fh.write(digest)
        n += 1
        print(f"rendered {p['id']} ({len(p['slides'])} slides)")
    print(f"done: {n} post(s) rendered")


if __name__ == "__main__":
    sys.exit(main())
