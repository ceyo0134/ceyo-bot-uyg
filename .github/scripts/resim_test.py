import asyncio, io, re, sys, time, urllib.request
src = open("bot.py", encoding="utf-8").read()
a = src.index("# ---- Resim filtresi"); b = src.index("MUTE_DK = 2")
ns = {"asyncio": asyncio, "AYAR": {"resim_filtre": True}, "RESIM_TURLERI": ("image/jpeg", "image/png", "image/webp")}
exec(src[a:b], ns)
ns["resim_filtre_yukle"](); assert ns["_resim_filtre"], "resim modeli 1 yuklenemedi"; assert ns["_resim_filtre2"], "resim modeli 2 yuklenemedi"; assert ns["_clip"], "clip yuklenemedi"
from PIL import Image
def indir(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "ceyobot-test/1.0"}), timeout=60).read()
resimler = {}
for ad, u in (("baykus", "https://commons.wikimedia.org/wiki/Special:FilePath/Bubo_bubo_portrait.jpg?width=800"),
              ("bmw", "https://commons.wikimedia.org/wiki/Special:FilePath/BMW_G87_M2_1X7A1837.jpg?width=800")):
    try: resimler[ad] = indir(u)
    except Exception as e: print("indirilemedi", ad, type(e).__name__)
for ad, mod in (("gradyan", "RGB"), ("png", "RGBA")):
    im = Image.new(mod, (300, 200), (200, 120, 60, 255) if mod == "RGBA" else (200, 120, 60)); bio = io.BytesIO(); im.save(bio, "PNG"); resimler[ad] = bio.getvalue()
hata = 0
for ad, veri in resimler.items():
    t0 = time.time(); skor, m1, m2, m3 = ns["_resim_skoru"](veri); ms = (time.time() - t0) * 1000
    ok = 0 <= skor <= 1 and skor < 0.8
    print("OK " if ok else "HATA", f"{ad:8} skor={skor:.3f} m1={m1:.3f} m2={m2:.3f} clip={m3:.3f} {ms:.0f} ms"); hata += not ok
print("HATA SAYISI:", hata, "resim sayisi:", len(resimler)); sys.exit(1 if hata or len(resimler) < 3 else 0)
