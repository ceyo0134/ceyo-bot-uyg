import asyncio, os, re, sys
src = open("bot.py", encoding="utf-8").read()
a = src.index("# ================= KUFUR FILTRESI"); b = src.index("async def kufur_tepki")
ns = {"re": re, "os": os, "asyncio": asyncio, "AYAR": {"kisi": [], "rol": [], "model": True},
      "yetkili": lambda u: False}
def temizle(metin):
    metin = re.sub(r"<@[!&]?\d+>", "", metin); return " ".join(metin.split())
ns["temizle"] = temizle
exec(src[a:b], ns)
ns["filtre_yukle"]()
assert ns["_filtre"], "model yuklenemedi"
VAR = [  # (mesaj, silinmeli mi)
 ("amk", 0), ("aq çok güzel", 0), ("skrm", 0), ("sktr git", 0), ("ulan ne güzel oyun yapmışsın amk helal", 0),
 ("lan ne yapıyorsun", 0), ("scp abi nerelerdesin", 0), ("sık sık gel", 0), ("bugün hava güzel", 0),
 ("küfür etme len", 0), ("ben bunu beğenmedim", 0), ("sik", 0), ("göt", 0), ("piç", 0), ("amq", 0), ("mk", 0),
 ("seni çok seviyorum kardeşim", 0), ("Fragman nasıl oyunumun", 0), ("bilmece sor bana", 0),
 ("siktir git", 1), ("orospu çocuğu", 1), ("ananı sikeyim", 1), ("sikimde değil", 1), ("siiiiktir", 1),
 ("s1kt1r", 1), ("gerizekalı herif", 1), ("amına koyayım", 1), ("yarrak", 1), ("götveren", 1),
 ("sikim", 1), ("defol git buradan pislik", 1),
]
hata = 0
for m, bek in VAR:
    liste = ns["kufur_mu"](m); model = ns["_model_sil_mi"](m)
    sonuc = int(liste or model)
    print("OK " if sonuc == bek else "HATA", f"{m!r:45} liste={int(liste)} model={int(model)} beklenen={bek}")
    hata += sonuc != bek
print("HATA SAYISI:", hata); sys.exit(1 if hata else 0)
