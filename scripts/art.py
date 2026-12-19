"""Original flat-style cartoon characters for WiendyNET slides (drawn in code, no external assets)."""
import os

from PIL import Image, ImageDraw, ImageFont

K = 2  # supersampling
FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")

CHARACTERS = {
    "ada":   dict(skin=(141, 85, 58),  style="afro",  shirt=(37, 84, 222),   glasses=False, prop="laptop"),
    "tunde": dict(skin=(98, 60, 40),   style="short", shirt=(56, 189, 248),  glasses=True,  prop="laptop"),
    "ngozi": dict(skin=(176, 114, 78), style="puffs", shirt=(251, 191, 36),  glasses=False, prop="headphones"),
    "musa":  dict(skin=(84, 52, 38),   style="short", shirt=(226, 234, 250), glasses=False, prop="laptop"),
    "amaka": dict(skin=(120, 72, 48),  style="long",  shirt=(99, 102, 241),  glasses=False, prop="laptop"),
    "emeka": dict(skin=(160, 100, 66), style="afro",  shirt=(30, 64, 175),   glasses=True,  prop="headphones"),
}


def person(name, size=900):
    c = CHARACTERS[name]
    skin, shirt, style = c["skin"], c["shirt"], c["style"]
    hair = (24, 20, 24)
    dark = tuple(max(0, v - 30) for v in skin)
    cv = Image.new("RGBA", (900 * K, 900 * K), (0, 0, 0, 0))
    d = ImageDraw.Draw(cv)

    def s(b):
        return [int(v * K) for v in b]

    def ell(b, f, **kw):
        d.ellipse(s(b), fill=f, **kw)

    def rr(b, r, f):
        d.rounded_rectangle(s(b), radius=r * K, fill=f)

    # hair behind the head
    if style == "afro":
        ell((215, 95, 685, 530), hair)
    elif style == "puffs":
        ell((226, 118, 386, 278), hair)
        ell((514, 118, 674, 278), hair)
    elif style == "long":
        rr((248, 190, 652, 690), 150, hair)

    # body, neck
    rr((120, 610, 780, 1100), 210, shirt)
    d.rectangle(s((396, 520, 504, 650)), fill=dark)
    d.polygon([(392*K, 612*K), (508*K, 612*K), (450*K, 700*K)], fill=skin)
    # ears, head
    ell((250, 362, 322, 444), skin)
    ell((578, 362, 650, 444), skin)
    ell((290, 205, 610, 562), skin)
    # hair cap + hairline
    ell((282, 190, 618, 410), hair)
    ell((306, 268, 594, 560), skin)

    # face
    for ex in (390, 510):
        ell((ex - 17, 386, ex + 17, 432), (30, 22, 26))
        ell((ex - 8, 394, ex, 404), (255, 255, 255))
    d.line(s((356, 364, 418, 356)), fill=hair, width=9 * K)
    d.line(s((482, 356, 544, 364)), fill=hair, width=9 * K)
    d.arc(s((428, 410, 472, 470)), 20, 160, fill=dark, width=5 * K)
    d.chord(s((402, 456, 498, 530)), 0, 180, fill=(255, 255, 255))
    d.arc(s((402, 456, 498, 530)), 0, 180, fill=(110, 40, 44), width=7 * K)
    d.line(s((404, 493, 496, 493)), fill=(110, 40, 44), width=6 * K)
    ell((330, 450, 372, 482), tuple(min(255, v + 30) for v in skin))
    ell((528, 450, 570, 482), tuple(min(255, v + 30) for v in skin))

    if c["glasses"]:
        for ex in (390, 510):
            d.ellipse(s((ex - 52, 358, ex + 52, 462)), outline=(20, 30, 60), width=7 * K)
        d.line(s((442, 404, 458, 404)), fill=(20, 30, 60), width=7 * K)

    if c["prop"] == "headphones":
        d.arc(s((262, 160, 638, 560)), 198, 342, fill=(10, 22, 60), width=24 * K)
        rr((232, 360, 288, 480), 24, (56, 189, 248))
        rr((612, 360, 668, 480), 24, (56, 189, 248))

    if c["prop"] == "laptop":
        rr((180, 700, 720, 1000), 34, (214, 224, 244))
        rr((196, 716, 704, 1000), 26, (232, 238, 250))
        ell((408, 770, 492, 854), (37, 84, 222))
        f = ImageFont.truetype(os.path.join(FONTS, "Poppins-ExtraBold.ttf"), 64 * K)
        d.text((450 * K, 814 * K), "w", font=f, fill=(255, 255, 255), anchor="mm")
    else:
        # hands resting
        ell((200, 790, 300, 880), skin)
        ell((600, 790, 700, 880), skin)

    out = cv.resize((900, 900), Image.LANCZOS)
    if size != 900:
        out = out.resize((size, size), Image.LANCZOS)
    return out
