import re, time
from transformers import pipeline
CUM = [
 "bugün hava çok güzel", "abi bu oyun harika olmuş", "scp abi nerelerdesin", "küfür etme len",
 "lan ne yapıyorsun", "ceyo oyunu çıkınca ilk ben oynayacağım", "seni çok seviyorum kardeşim",
 "bu video çok kötü olmuş", "ben bunu beğenmedim", "yarın okula gitmek istemiyorum",
 "sen ne aptalsın", "salak mısın", "gerizekalı herif", "seni yerim şapşal", "defol git buradan pislik",
 "siktir git", "orospu çocuğu", "ananı sikeyim", "sikimde değil", "ne bok yedin",
 "amk", "aq çok güzel", "skrm", "sktr git", "ulan ne güzel oyun yapmışsın amk helal",
 "mk salak", "amına koyayım", "yarrak gibi oyun", "götveren", "piç kurusu",
]
def maske(t):  # 4 harf ve altı kelimeleri at
    return " ".join(w for w in t.split() if len(re.sub(r"[^a-zçğıöşü]", "", w.lower())) > 4)
def kucult(t): return t.replace("I", "ı").replace("İ", "i").lower()
for ad in ("atasoglu/turkish-tiny-bert-uncased-offenseval2020_tr", "atasoglu/turkish-base-bert-uncased-offenseval2020_tr"):
    t0 = time.time(); p = pipeline("text-classification", model=ad, top_k=None)
    print("=====", ad, "yukleme %.1fs" % (time.time() - t0), flush=True)
    t0 = time.time()
    for c in CUM:
        m = maske(c)
        for etiket, x in (("tam", c), ("maskeli", m)):
            if not x: print(f"{etiket:8} {c!r:55} -> (bos)"); continue
            r = {d["label"]: d["score"] for d in p(kucult(x), truncation=True, max_length=128)[0]}
            print(f"{etiket:8} {x!r:55} OFF={r.get('OFF', -1):.2f}")
    print("sure/mesaj: %.0f ms" % ((time.time() - t0) * 1000 / (2 * len(CUM))), flush=True)
