"""Gelen / giden kişi kartı: ortada profil fotoğrafı, altında ad ve yazı."""
import io
import math
import os
import random
import unicodedata

from PIL import Image, ImageDraw, ImageFilter, ImageFont

G, Y = 1000, 560
KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "yazi")
TEMA = {
    "gelen": {"ust": (9, 44, 52), "alt": (6, 16, 30), "renk": [(255, 196, 61), (32, 201, 151)],
              "konfeti": [(255, 196, 61), (32, 201, 151), (255, 107, 107), (120, 200, 255)],
              "baslik": "Hoşgeldin sefa getirdin"},
    "giden": {"ust": (52, 26, 34), "alt": (18, 12, 24), "renk": [(255, 138, 92), (214, 64, 98)],
              "konfeti": [], "baslik": "Güle güle, yine bekleriz"},
    "atilan": {"ust": (176, 10, 18), "alt": (92, 0, 8), "renk": [(255, 255, 255), (255, 45, 45)],
               "konfeti": [], "baslik": "Geri gelme işin olmaz"},
}


def _yazi(ad, boy):
    return ImageFont.truetype(os.path.join(KLASOR, f"Poppins-{ad}.ttf"), boy)


def okunur(metin, yedek=""):
    """Süslü harfleri düzleştirir, yazı tipinde olmayan işaretleri (emoji vb.) atar."""
    f = _yazi("Bold", 40)
    yok = bytes(f.getmask("\uffff"))
    m = "".join(c for c in unicodedata.normalize("NFKC", metin) if c == " " or (c.isprintable() and bytes(f.getmask(c)) not in (yok, b"")))
    m = " ".join(m.split())
    return m if any(c.isalnum() for c in m) else yedek


def _gecis(g, y, a, b, capraz=False):
    """a renginden b rengine yumuşak geçiş."""
    m = Image.linear_gradient("L").resize((g, y))
    if capraz:
        m = Image.blend(m, Image.linear_gradient("L").rotate(90).resize((g, y)), 0.5)
    return Image.composite(Image.new("RGB", (g, y), b), Image.new("RGB", (g, y), a), m)


def _daire(boy):
    m = Image.new("L", (boy * 4, boy * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, boy * 4 - 1, boy * 4 - 1), fill=255)
    return m.resize((boy, boy), Image.LANCZOS)


def _sigdir(d, metin, ad, boy, en):
    f = _yazi(ad, boy)
    while boy > 26 and d.textlength(metin, font=f) > en:
        boy -= 2
        f = _yazi(ad, boy)
    while len(metin) > 2 and d.textlength(metin, font=f) > en:
        metin = metin[:-2].rstrip("…") + "…"
    return metin, f


def _bos_profil(boy):
    """Fotoğrafı olmayan ya da indirilemeyenler için sade siluet."""
    b = boy * 2
    im = Image.new("RGB", (b, b), (58, 78, 94))
    d = ImageDraw.Draw(im)
    d.ellipse((b * .33, b * .2, b * .67, b * .54), fill=(150, 170, 184))
    d.ellipse((b * .16, b * .62, b * .84, b * 1.3), fill=(150, 170, 184))
    return im.resize((boy, boy), Image.LANCZOS)


def kart_ciz(tur, isim, alt_yazi, profil=None, tohum=0):
    """PNG baytlarını döndürür. profil: resim baytları ya da None."""
    t = TEMA[tur]
    im = _gecis(G, Y, t["ust"], t["alt"])
    cx, cy, cap = G // 2, 196, 232

    # profilin arkasında yumuşak ışık
    isik = Image.new("L", (G // 4, Y // 4), 0)
    ImageDraw.Draw(isik).ellipse(((cx - 230) // 4, (cy - 230) // 4, (cx + 230) // 4, (cy + 230) // 4), fill=95)
    isik = isik.filter(ImageFilter.GaussianBlur(24)).resize((G, Y), Image.BICUBIC)
    im = Image.composite(Image.new("RGB", (G, Y), t["renk"][1]), im, isik)

    # konfeti: ortadaki profil ve yazı alanına girmez
    r = random.Random(tohum)
    kat = Image.new("RGBA", (G * 2, Y * 2), (0, 0, 0, 0))
    k = ImageDraw.Draw(kat)
    n = 0
    while t["konfeti"] and n < 46:
        x, y = r.uniform(24, G - 24), r.uniform(20, 330)
        if math.hypot(x - cx, y - cy) < 185:
            continue
        n += 1
        renk = r.choice(t["konfeti"]) + (r.randint(130, 235),)
        b, aci = r.uniform(5, 10), r.uniform(0, math.pi)
        if n % 3 == 0:
            k.ellipse([2 * (x - b / 2), 2 * (y - b / 2), 2 * (x + b / 2), 2 * (y + b / 2)], fill=renk)
        else:
            ux, uy, vx, vy = b * math.cos(aci), b * math.sin(aci), -b * .4 * math.sin(aci), b * .4 * math.cos(aci)
            k.polygon([(2 * (x + s * ux + q * vx), 2 * (y + s * uy + q * vy)) for s, q in ((1, 1), (1, -1), (-1, -1), (-1, 1))], fill=renk)
    kat = kat.resize((G, Y), Image.LANCZOS)
    im.paste(kat, (0, 0), kat)

    # renkli halka + boşluk + profil
    dis = cap + 28
    im.paste(_gecis(dis, dis, *t["renk"], capraz=True), (cx - dis // 2, cy - dis // 2), _daire(dis))
    ara = cap + 12
    im.paste(t["alt"], (cx - ara // 2, cy - ara // 2, cx - ara // 2 + ara, cy - ara // 2 + ara), _daire(ara))
    try:
        p = Image.open(io.BytesIO(profil)).convert("RGBA")
        zemin = Image.new("RGBA", p.size, (40, 52, 64, 255))
        p = Image.alpha_composite(zemin, p).convert("RGB").resize((cap, cap), Image.LANCZOS)
    except Exception:
        p = _bos_profil(cap)
    if tur != "gelen":
        p = Image.blend(p, p.convert("L").convert("RGB"), 0.75)
    im.paste(p, (cx - cap // 2, cy - cap // 2), _daire(cap))

    d = ImageDraw.Draw(im)
    isim, f = _sigdir(d, isim, "Bold", 54, G - 120)
    d.text((cx, 378), isim, font=f, fill=(255, 255, 255), anchor="mm")
    baslik, f = _sigdir(d, t["baslik"], "Bold", 42, G - 120)
    d.text((cx, 442), baslik, font=f, fill=t["renk"][0], anchor="mm")
    alt, f = _sigdir(d, alt_yazi, "Medium", 26, G - 120)
    d.text((cx, 502), alt, font=f, fill=(196, 212, 222), anchor="mm")
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()
