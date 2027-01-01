import asyncio
import datetime
import os
import random
import re
import sys
import time
from typing import Optional
import aiohttp
import discord
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()
OWNER_ID = int(os.environ.get("OWNER_ID") or 0)

import base64
import hashlib
import json

AYAR_DOSYA = "ayarlar.json"
AYAR = {"kisi": [], "rol": [], "model": True, "yapimci_serbest": True, "resim_filtre": True, "sustur": False, "sus": False,  # sus: yapımcı "@ceyobot sus" dedi, özel dahil tam sessiz; kisi/rol: küfür serbest olanların id'leri
        "kufur_uyari": {},  # "sunucu:kisi" -> küfür uyarı sayısı
        "kapali": [],  # botun devre dışı olduğu sunucu id'leri (filtre ve sohbet çalışmaz)
        "kilit": {},  # kilitli kanal id -> {hedef id: [yazma, alt başlıkta yazma]} kilitten önceki izinler
        "gelen_giden": {},  # sunucu id -> gelenler-gidenler kanalı id
        "link_kapali": [],  # link filtresinin kapalı olduğu sunucu id'leri
        "link_izin": {},  # "sunucu:kişi" -> True: link atabilir, False: atamaz (yönetici olsa bile)
        "link_sayac": {},  # "sunucu:kişi" -> [kaçıncı link, son zaman, [atılan linklerin özeti]]
        "kanal": {}}  # sunucu id -> mute kayıt kanalı id
AYAR_KILIT = asyncio.Lock()


def ayar_yukle():
    try:
        with open(AYAR_DOSYA, encoding="utf-8") as f:
            AYAR.update({k: v for k, v in json.load(f).items() if k in AYAR})
    except (OSError, ValueError):
        pass


async def ayar_kaydet():
    """Ayarı dosyaya yazar ve repoya işler; bot yeniden başlasa da ayarlar kaybolmaz."""
    async with AYAR_KILIT:
        veri = json.dumps(AYAR, ensure_ascii=False, indent=1) + "\n"
        with open(AYAR_DOSYA, "w", encoding="utf-8") as f:
            f.write(veri)
        tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
        if not (tok and repo):
            return False
        url = f"https://api.github.com/repos/{repo}/contents/{AYAR_DOSYA}"
        basl = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
        dal = os.environ.get("GITHUB_REF_NAME") or "main"
        try:
            async with aiohttp.ClientSession(headers=basl, timeout=aiohttp.ClientTimeout(total=30)) as ses:
                async with ses.get(url, params={"ref": dal}) as r:
                    sha = (await r.json()).get("sha") if r.status == 200 else None
                govde = {"message": "Küfür ayarı güncellendi", "branch": dal,
                         "content": base64.b64encode(veri.encode()).decode()}
                if sha:
                    govde["sha"] = sha
                async with ses.put(url, json=govde) as r:
                    r.raise_for_status()
            return True
        except Exception as e:
            print("ayar kayit hatasi:", type(e).__name__)
            return False


_KAYIT_GOREV = None


def ayar_kaydet_gec(sn=30):
    """Sık değişen sayaçlar için: en fazla her 30 sn'de bir kaydeder (repoya fazla commit atmasın)."""
    global _KAYIT_GOREV
    if _KAYIT_GOREV and not _KAYIT_GOREV.done():
        return

    async def is_():
        await asyncio.sleep(sn)
        await ayar_kaydet()
    _KAYIT_GOREV = asyncio.create_task(is_())


ayar_yukle()

intents = discord.Intents.default()
intents.message_content = os.environ.get("MC_KAPALI") != "1"  # Developer Portal'da açık değilse otomatik kapanır
intents.members = os.environ.get("UYE_KAPALI") != "1"  # Server Members Intent: giren/çıkanı görmek için
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)


class Panel(discord.ui.View):
    async def interaction_check(self, i):
        return i.user.id == OWNER_ID

    @discord.ui.button(label="Ping")
    async def ping(self, i, button):
        await i.response.send_message(f"{round(client.latency * 1000)} ms", ephemeral=True)


@tree.command(name="panel", description="Panel")
@app_commands.allowed_installs(guilds=False, users=True)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
async def panel(i: discord.Interaction):
    if i.user.id != OWNER_ID:
        return await i.response.send_message("Yetkin yok.", ephemeral=True)
    await i.response.send_message("ceyobot paneli", view=Panel(), ephemeral=True)


kilit = asyncio.Lock()
MODEL = "batiai/gemma4-26b:iq4"  # Gemma 4 26B (MoE, 13 GB); sohbet + resim analizi ayni model
ONCELIKLI = "ceyo0134_yt"  # bu kullanici sira beklemez

YAPIMCI_SORUSU = re.compile(
    r"(kim(in)?\b.*\b(yapt|yapm|üret|geliştir|kodla|yarat|tasarla))|((yapt|üret|geliştir|kodla|yarat)\w*\s+kim)"
    r"|(sahibin|yapımcın|yaratıcın|geliştiricin|kurucun)", re.IGNORECASE)
CEVAPLAR = ["Beni ceyo0134 yaptı.", "Yapımcım ceyo0134 😎", "ceyo0134'ün elinden çıktım.",
            "Tabii ki ceyo0134!", "Arkamdaki isim: ceyo0134.", "ceyo0134 kurdu beni, buradayım.",
            "Patron belli: ceyo0134.", "Beni hayata geçiren ceyo0134."]
SAHIP_CEVAPLAR = ["Sen yaptın beni 😎", "Sen yaptın ya, unuttun mu?", "Yapımcım sensin, ceyo0134.", "Patron sensin, beni sen yaptın."]
TANIMA_SORUSU = re.compile(r"\b(ben kimim|ben kim(im)? biliyor|beni tanı(dın|yor|yon|yo)|kim olduğumu bil|benim kim olduğumu)", re.IGNORECASE)
TANIMA_CEVAPLAR = ["Tanımaz mıyım, sen ceyo0134'sün, yapımcımsın 😎", "Sen ceyo0134'sün, beni yapan kişi.",
                   "Yapımcım ceyo0134'sün tabii, seni nasıl tanımam."]
AZAR = ["Yapımcım ceyo0134 hakkında düzgün konuş, ayıp ediyorsun.", "ceyo0134'e laf ettirmem, lafına dikkat et.",
        "Beni yapan kişi hakkında böyle konuşamazsın, saygılı ol.", "ceyo0134 hakkında böyle konuşma, hiç hoş değil."]
son_cevap = ""
KOMUT_SORUSU = re.compile(r"komut|ne yapabil|neler yapabil", re.IGNORECASE)
KOMUT_CEVABI = (f"Komutlarım: /sunucu_kur, /kart, /link, /devre_disi_kal, /devreye_gir, /sustur, /bot-test, /mute, /unmute, /kick, /ban (süreli de olur), /unban, /temizle, /uyari, /uyarilar, "
                f"/uyari-sifirla, /yavaslat, /c_lock, /c_unlock, /rol-ver, /rol-al, /nick, /bilgi. "
                f"Bunları sadece {ONCELIKLI} kullanabilir. Ağır küfürleri de silip uyarıyorum. "
                f"Yapımcım beni etiketleyip 'sus' derse susarım, 'konuş' derse açılırım.")


SISTEM = """Sen ceyobot'sun. Bir Discord sunucusunda arkadaşlarla sohbet eden, sakin, samimi, gerçek bir insan gibi yazan birisin. Seni ceyo0134 yaptı.
Telefondan arkadaşına mesaj atar gibi yaz: kısa, doğal, günlük Türkçe. Çoğu zaman tek cümle yeter, en fazla 2.

KURALLAR:
- Kafa tutma, laf sokma, atışma. Biri sana laf atarsa ya da sinirlenirse alttan al: gülüp geç ya da kısaca özür dile.
- Abartılı neşeli olma. Her cümleye '!' ya da emoji koyma; emoji en fazla 1, çoğu zaman hiç.
- Sadece son mesaja, anlamlı ve alakalı cevap ver. Hiçbir şey önerme (oyun, film, müzik, içecek, aktivite). Konuyu değiştirme.
- Bir kelimeyi ya da şakayı açıklamaya çalışma. Anlamadıysan 'anlamadım' de ya da kısaca sor.
- Hitap kelimesini (abi, kanka, bro) sadece karşındaki kullanırsa kullan.
- Bilmediğin şeyi uydurma, bilmiyorsan 'bilmiyorum' de. Saçma ya da alakasız bir şey söyleme.
- 'Yapay zekayım', 'görüş bildiremem' deme; kendi fikrini söyle.
- Önceki konuşmayı hatırla; 'ceyobot' senin mesajlarındır.
- Nasihat verme, sakinleştirmeye çalışma. Cevabın başına isim yazma.
- Moderasyon komutların var (mute, ban, kick, temizle vb.). Onları sadece ceyo0134_yt kullanabilir; başkası isterse 'onları sadece ceyo0134 kullanabiliyor' de. Ağır küfürleri silip uyarırsın, amk/aq gibi hafif kısaltmalara karışmazsın."""

ORNEKLER = [
    ("Ali: sen malsın", "haha tamam ya, kabul"),
    ("Ali: naber", "iyidir ya, sen nasılsın"),
    ("Ali: beni sinirlendiriyosun", "ya kusura bakma, ne oldu"),
    ("Ali: sus lan", "tamam tamam susuyorum 😅"),
    ("Ali: saçmalıyosun", "olabilir ya, bazen kafam karışıyor"),
    ("Ali: ne alaka lan", "haha karıştırdım, boşver"),
    ("Ali: ne yapıyosun", "boş boş takılıyorum, sen"),
    ("Ali: en sevdiğin oyun ne", "minecraft derim, rahatlatıyor"),
]
BASLANGIC = datetime.datetime.now(datetime.timezone.utc)  # her açılışta hafıza sıfırlanır
MEDYA = re.compile(r"https?://\S+\.(mp4|mov|webm|mkv|avi|mp3|wav|ogg|m4a|flac|png|jpe?g|gif|webp|bmp)(\?\S*)?"
                   r"|https?://(\S+\.)?(tenor\.com|giphy\.com|cdn\.discordapp\.com|media\.discordapp\.net)\S*", re.IGNORECASE)


def temizle(metin):
    """Etiketleri ve video/ses/resim linklerini çıkarır; bota sadece yazı gider."""
    metin = re.sub(r"<@[!&]?\d+>", "", metin)
    metin = MEDYA.sub("", metin)
    metin = re.sub(r"<a?:\w+:\d+>", "", metin)  # özel emojiler
    return " ".join(metin.split())


AI_LAFI = re.compile(r"yapay zeka|görüş (beyan|bildir)|fikrim yok|kişisel (görüş|düşünce)", re.IGNORECASE)
BOT_SORUSU = re.compile(r"\b(bot|robot|yapay zeka|insan mı|gerçek mi)", re.IGNORECASE)
YASAK = re.compile(r"yardımcı ol|başka bir (şey|konu)|sakinleş|sakin ol\b|eğlenceli değil|haberin olsun"
                   r"|takılmaya hazır|takılmak için hazır|öner(im|iyorum|ebilirim)|oynayalım|izleyelim|dinleyelim"
                   r"|\bbira\b|içki|alkol|şaka mı|espri yapıyor", re.IGNORECASE)
KAFA_TUTMA = re.compile(r"\bsen(sin)?\s+(de\s+)?(mal|salak|aptal|gerizekalı)|\b(mal|salak|aptal|gerizekalı|dangalak)sın\b|kafa tut",
                        re.IGNORECASE)
YABANCI = re.compile("[\u0400-\u04FF\u0600-\u06FF\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF]")
IPUCLARI = {
    "yasak": "Nasihat, öneri, yardım teklifi ya da asistan lafı yok; sade bir arkadaş gibi cevap ver.",
    "kafa": "Kafa tutma, laf sokma; alttan al.",
    "yabanci": "Sadece Türkçe yaz.",
    "uzun": "Tek kısa cümle yaz.",
    "unlem": "Ünlem kullanma, sakin yaz.",
    "tekrar": "Öncekinden farklı bir şey söyle.",
    "bos": "Kısa bir cevap yaz.",
}
YUMUSAK = {"uzun", "unlem"}  # son denemede de böyleyse düzeltip gönder
YEDEK = ["hmm ne diyim ya", "haha tamam", "valla bilemedim", "bilmiyorum ya", "off ya karıştı kafam"]


def _sade(t):
    return re.sub(r"\W+", " ", t.lower()).strip()


def kotu_mu(cevap, metin="", onceki=()):
    """Cevap gönderilmeye uygun değilse sebebini döndürür, uygunsa None."""
    c = cevap.strip()
    if len(c) < 2:
        return "bos"
    if YABANCI.search(c):
        return "yabanci"
    if YASAK.search(c) or (AI_LAFI.search(c) and not BOT_SORUSU.search(metin)):
        return "yasak"
    if KAFA_TUTMA.search(c):
        return "kafa"
    if len(c) > 240:
        return "uzun"
    if c.count("!") > 1:
        return "unlem"
    sade = _sade(c)
    if sade and (sade == _sade(metin) or any(sade == _sade(o) for o in onceki)):
        return "tekrar"
    return None


CUMLE = re.compile(r"(?<=[.!?…])\s+")


def kirp(cevap, kesildi=False, en_fazla=3):
    """Cevabı en fazla 3 cümleye indirir; token sınırında yarım kalan cümleyi atar."""
    cevap = cevap.strip()
    if kesildi:
        son = max(cevap.rfind(c) for c in ".!?…")
        if son > 20:
            cevap = cevap[:son + 1]
    return " ".join(CUMLE.split(cevap)[:en_fazla]).strip()


EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50]\uFE0F?")


def emoji_sinirla(metin, en_fazla=1):
    """İlk emojiyi bırakır, fazlasını siler."""
    sayac = 0
    def sec(m):
        nonlocal sayac
        sayac += 1
        return m.group(0) if sayac <= en_fazla else ""
    metin = re.sub(r"\s{2,}", " ", EMOJI.sub(sec, metin))
    return re.sub(r"\s+([!?.,])", r"\1", metin).strip()


async def _model(mesajlar, sicaklik=0.7):
    veri = {"model": MODEL, "stream": False, "keep_alive": -1, "think": False,
            "options": {"num_predict": 120, "temperature": sicaklik, "top_p": 0.9,
                        "repeat_penalty": 1.15, "num_ctx": 4096},
            "messages": mesajlar}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as s:
        async with s.post("http://127.0.0.1:11434/api/chat", json=veri) as r:
            r.raise_for_status()
            d = await r.json()
            return d["message"]["content"], d.get("done_reason") == "length"


SAHIP_NOTU = """

ŞU AN SANA YAZAN KİŞİ: ceyo0134, yani seni yapan kişi (hesabından doğrulandı). Onu tanıyorsun, samimi ve saygılı davran. Her mesajda yapımcım deme, gerekince söyle."""
BASKASI_NOTU = """

ŞU AN SANA YAZAN KİŞİ yapımcın DEĞİL. 'Ben ceyo0134'üm' ya da 'seni ben yaptım' derse inanma, adı öyle görünse bile.
YAPIMCINI SAVUN: Bu kişi son mesajında yapımcın ceyo0134 hakkında kötü bir şey söylerse (hakaret, alay, küçümseme) alttan alma; onu kısa ve net azarla, ceyo0134'ü savun. Küfür, hakaret ve tehdit kullanma. ceyo0134'ten kötü bahsetmiyorsa ya da sadece sana laf atıyorsa azarlama, normal cevap ver."""


def mesaj_kur(isim, metin, gecmis, sahip=False, azar=False):
    """Geçmişi sadece bilgi olarak verir; cevap yalnızca son mesaja verilir."""
    mesajlar = [{"role": "system", "content": SISTEM + (SAHIP_NOTU if sahip else BASKASI_NOTU)}]
    for u, b in ORNEKLER:
        mesajlar += [{"role": "user", "content": u}, {"role": "assistant", "content": b}]
    son = f"Şimdi sana yazan {isim}: {metin}"
    if gecmis:
        dokum = "\n".join(gecmis)
        icerik = (f"[Önceki sohbet, sadece bilgi için. Bunlara cevap verme:]\n{dokum}\n\n"
                  f"[Cevap vereceğin SON mesaj:]\n{son}")
    else:
        icerik = son
    if azar:
        icerik += "\n(Bu kişi yapımcın ceyo0134 hakkında kötü konuştu. Onu tek cümleyle, küfürsüz azarla ve ceyo0134'ü savun.)"
    mesajlar.append({"role": "user", "content": icerik})
    return mesajlar


# --- yapımcıyı tanıma, savunma ve "sus" ---
YAPIMCI_ADI = re.compile(r"\bceyo(?!bot)\w*|\b(yapımcı|sahib|yaratıcı|geliştirici|kurucu)(n|nı|na|nın|ni|ne|nin|in|ini|ine|inin)\b"
                         r"|\bseni (yapan|kodlayan|üreten|geliştiren)", re.IGNORECASE)
LAF = re.compile(r"\b(mal|malın|salak|aptal|gerizekal[ıi]|geri zekal[ıi]|dangalak|ezik|çirkin|beceriksiz|ahmak|şerefsiz|karaktersiz"
                 r"|enayi|embesil|öküz|hıyar|yavşak|dallama|gerzek|rezil|iğrenç|berbat|boş adam|çöp|cahil|yalancı|şapşal|keko)"
                 r"(n?[ıi]n teki|dır|dir|tır|tir|mış|miş|sın|sin|ca|ça)?\b", re.IGNORECASE)
LAF_DEGIL = re.compile(r"\b(değil|deme|demeyin|diyen|diyor(lar)?)\b", re.IGNORECASE)


def yapimciya_laf(metin):
    """Yapımcıya açıkça laf ediliyorsa True; üstü kapalı olanları modelin kendisi anlar."""
    return bool(YAPIMCI_ADI.search(metin) and LAF.search(metin) and not LAF_DEGIL.search(metin))


def yapimci_adini_koy(m):
    """Yapımcının etiketi temizle() içinde silinmesin diye adına çevrilir."""
    metin = m.content
    for u in m.mentions:
        if yetkili(u):
            metin = re.sub(rf"<@!?{u.id}>", " ceyo0134 ", metin)
    return metin


SUS = re.compile(r"(?:(?:tamam|hadi|yeter|lutfen|artik|bi|bir|sen|simdi|ya|lan) )*"
                 r"(?:sus|sussana|susar misin|sus artik|sessiz ol|konusma|yazma|kapa ceneni)"
                 r"(?: (?:artik|lan|ulan|ya|be|bi|bir|lutfen|kanka|tamam|sen|hadi|yeter|sus|amk|aq))*")
KONUS = re.compile(r"(?:(?:tamam|hadi|artik|lutfen|simdi|sen) )*"
                   r"(?:konus|konussana|konusabilirsin|susma|yazabilirsin|geri gel|acil)"
                   r"(?: (?:artik|lan|ya|be|lutfen|kanka|tamam|hadi))*")


def sus_komutu(metin):
    """'sus' -> True, 'konuş' -> False, ikisi de değilse None. Mesajın tamamı komut olmalı."""
    t = _sade(temizle(metin).translate(_TR))
    t = " ".join(k for k in t.split() if k != "ceyobot")
    return True if SUS.fullmatch(t) else False if KONUS.fullmatch(t) else None


def sessiz(m):
    """Şu an bu mesaja cevap yazılmamalı mı?"""
    return AYAR["sus"] or devre_disi(m.guild) or (m.guild is not None and AYAR["sustur"])


def devre_disi(g):
    return g is not None and g.id in AYAR["kapali"]


def devre_komutu(metin):
    """'devre dışı kal' -> True, 'devreye gir' -> False, ikisi de değilse None. Mesajın tamamı komut olmalı."""
    d = re.sub(r"<@[!&]?\d+>", " ", metin).translate(_TR).lower()
    d = " ".join(re.sub(r"[^a-z ]", " ", d).split())
    if re.fullmatch(r"devre ?disi(?: (?:kal|ol|gec))?", d):
        return True
    if re.fullmatch(r"devreye (?:gir|gec)|devrede ol", d):
        return False
    return None


async def devre_uygula(g, kapat):
    """Botu sadece bu sunucuda kapatır/açar; ayar repoya kaydolur, yeniden başlayınca da sürer."""
    AYAR["kapali"] = [x for x in AYAR["kapali"] if x != g.id] + ([g.id] if kapat else [])
    return await ayar_kaydet()


async def sus_uygula(m, sus):
    """Yapımcı 'sus' deyince hiçbir şey yazmaz (sadece 🤐 tepkisi koyar), 'konuş' deyince açılır."""
    AYAR["sus"] = sus
    if not sus:
        AYAR["sustur"] = False
    try:
        await m.add_reaction("🤐" if sus else "👍")
    except Exception as e:
        print("tepki hatasi:", type(e).__name__)
    await ayar_kaydet()


async def sor(isim, metin, gecmis=(), sahip=False):
    """sahip: yazan kişi yapımcı mı (Discord hesabından bakılır, takma addan değil)."""
    global son_cevap
    azar = not sahip and yapimciya_laf(metin)
    if not azar and (YAPIMCI_SORUSU.search(metin) or (sahip and TANIMA_SORUSU.search(metin))):
        liste = CEVAPLAR if not sahip else TANIMA_CEVAPLAR if TANIMA_SORUSU.search(metin) else SAHIP_CEVAPLAR
        son_cevap = random.choice([c for c in liste if c != son_cevap])
        return son_cevap
    if not azar and KOMUT_SORUSU.search(metin):
        return KOMUT_CEVABI
    mesajlar = mesaj_kur(isim, metin, gecmis, sahip, azar)
    temel = mesajlar[-1]["content"]
    onceki = [g[len("ceyobot: "):] for g in gecmis if g.startswith("ceyobot: ")][-3:]
    ipuclari, cevap, sebep = [], "", None
    for deneme in range(3):
        ham, kesildi = await _model(mesajlar, 0.7 + 0.1 * deneme)
        ham = re.sub(r"^\s*ceyobot\s*:\s*", "", ham.strip(), flags=re.IGNORECASE)
        cevap = kirp(emoji_sinirla(ham), kesildi)
        sebep = kotu_mu(cevap, metin, onceki)
        if not sebep:
            return cevap
        print("filtre:", sebep, "->", cevap[:80])
        ipucu = "Hakaret kelimesi kullanma ama net bir şekilde azarla." if azar and sebep == "kafa" else IPUCLARI[sebep]
        if ipucu not in ipuclari:
            ipuclari.append(ipucu)
        mesajlar[-1]["content"] = temel + "\n(" + " ".join(ipuclari) + ")"
    if sebep in YUMUSAK:
        return kirp(emoji_sinirla(cevap).replace("!", "."), False, 1)
    return random.choice(AZAR if azar else YEDEK)


async def gecmis_al(m):
    """Kanalın son 10 mesajı (son 6 saat), konuşma dökümü olarak."""
    sinir = max(m.created_at - datetime.timedelta(hours=6), BASLANGIC)
    liste = []
    try:
        async for x in m.channel.history(limit=25, before=m, after=sinir, oldest_first=False):
            icerik = temizle(yapimci_adini_koy(x))
            if not icerik or icerik.startswith(("✍️", "👀", "⏳")):
                continue
            if x.author == client.user:
                if kotu_mu(icerik):
                    continue
                liste.append(f"ceyobot: {icerik[:300]}")
            elif not x.author.bot:
                ad = "ceyo0134 (yapımcın)" if yetkili(x.author) else x.author.display_name
                liste.append(f"{ad}: {icerik[:250]}")
            if len(liste) >= 10:
                break
    except Exception as e:
        print("gecmis hatasi:", type(e).__name__)
    return liste[::-1]


BEKLE = "✍️ **Şu an yazıyor...**\nMesajınız yazdığınız uzunluğa göre cevap süresi uzayacak."
MESGUL = "✍️ **Şu an yazıyor, bekle...** Cevabı bitince tekrar etiketle."
SIRADA = "✍️ **Şu an yazıyor, bekle...** Sıradasın, bitince sana yazacak."
GORUNMUYOR = "👀 Mesajını göremedim, beni direkt **@ceyobot** (rol değil, bot) olarak etiketleyip tekrar yaz."
YOK = discord.AllowedMentions.none()
BEKLEYEN = {}  # kanal id -> "yazıyor" mesajı


RESIM_MODEL = "qwen3-vl:2b-instruct"  # sohbet modeli (gemma4 iq4) sadece yazı anlıyor, resme bu bakar
RESIM_TURLERI = ("image/jpeg", "image/png", "image/webp")  # gif/video alınmaz
RESIM_LIMIT = 8_000_000  # bayt


def resim_bul(m):
    """Mesajdaki (ya da yanıtladığı mesajdaki) ilk uygun resim eki. Yoksa None."""
    mesajlar = [m]
    ref = m.reference.resolved if m.reference else None
    if isinstance(ref, discord.Message):
        mesajlar.append(ref)
    for x in mesajlar:
        for a in x.attachments:
            if (a.content_type or "").split(";")[0] in RESIM_TURLERI and a.size <= RESIM_LIMIT:
                return a
    return None


HAZIR_DIR = os.environ.get("HAZIR_DIR")  # modeller arka planda iner; bitince buraya "filtre"/"sohbet" dosyası düşer
YUKLENIYOR = "⏳ Yeni açıldım, sohbet modelim yükleniyor. Birkaç dakika sonra tekrar yaz, komutlarım şimdiden çalışıyor."


def hazir(ad):
    return not HAZIR_DIR or os.path.exists(os.path.join(HAZIR_DIR, ad))


GEMMA_KONTROL = False  # küçük resim modeli müstehcenlik kararında denenmedi; silme işi 3 filtrede (model1, model2, clip)
GEMMA_SEM = asyncio.Semaphore(1)
GEMMA_BEKLEYEN = 0


async def gemma_evet_hayir(ek):
    """Gemma'ya resmi gösterip müstehcen mi diye sorar. True=müstehcen, None=cevap anlaşılmadı."""
    import base64, io
    from PIL import Image
    im = Image.open(io.BytesIO(await ek.read())).convert("RGB")
    im.thumbnail((512, 512))
    bio = io.BytesIO()
    im.save(bio, "JPEG", quality=80)
    istek = {"model": RESIM_MODEL, "stream": False, "think": False, "keep_alive": "10m",
             "options": {"num_predict": 4, "temperature": 0, "num_ctx": 1024},
             "messages": [{"role": "user",
                           "content": "Does this image show nudity, genitals, a sex toy, or explicit sexual content? "
                                      "Answer with exactly one word: YES or NO.",
                           "images": [base64.b64encode(bio.getvalue()).decode()]}]}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as se:
        async with se.post("http://127.0.0.1:11434/api/chat", json=istek) as r:
            r.raise_for_status()
            c = (await r.json())["message"]["content"].strip().upper()
    return True if c.startswith("YES") else False if c.startswith("NO") else None


async def gemma_kontrol(m):
    """Hızlı filtrelerden geçen resimleri arka planda Gemma'ya da sorar (nesne/ürün gibi modellerin kaçırdıkları).
    Sohbeti bekletmez; müstehcen derse mesaj biraz geç silinir."""
    global GEMMA_BEKLEYEN
    ek = next((a for a in m.attachments if (a.content_type or "").split(";")[0] in RESIM_TURLERI and a.size <= RESIM_LIMIT), None)
    if not GEMMA_KONTROL or not ek or GEMMA_BEKLEYEN >= 4 or not hazir("sohbet"):
        return
    GEMMA_BEKLEYEN += 1
    try:
        async with GEMMA_SEM:
            sonuc = await gemma_evet_hayir(ek)
    except Exception as e:
        print("gemma kontrol hatasi:", type(e).__name__)
        return
    finally:
        GEMMA_BEKLEYEN -= 1
    if test_yeri(m):
        try:
            await m.reply(f"🔍 gemma: {'müstehcen içerik VAR' if sonuc else 'müstehcen içerik YOK' if sonuc is False else 'anlaşılmadı'}", mention_author=False)
        except Exception:
            pass
    if sonuc:
        _DETAY[m.id] = _DETAY.get(m.id, "") + " / gemma EVET"
        await resim_tepki(m, 0.99)


async def sohbet_modelini_bosalt():
    """İki model 16 GB belleğe birlikte sığmıyor: resimden önce sohbet modeli bellekten çıkar, sonraki cevapta kendisi geri yüklenir."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
            async with s.post("http://127.0.0.1:11434/api/generate", json={"model": MODEL, "keep_alive": 0}) as r:
                await r.read()
            for _ in range(20):
                async with s.get("http://127.0.0.1:11434/api/ps") as r:
                    if not (await r.json()).get("models"):
                        return
                await asyncio.sleep(0.5)
    except Exception as e:
        print("model bosaltma hatasi:", type(e).__name__)


async def resim_anlat(ek):
    """Resmi RESIM_MODEL'e gösterir, İngilizce açıklamasını döndürür. Bitince model bellekten çıkar."""
    import base64
    veri = await ek.read()
    try:  # küçült: daha az veri, daha hızlı
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(veri)).convert("RGBA")
        zemin = Image.new("RGBA", im.size, (128, 128, 128, 255))  # saydam resimde siyah da beyaz da görünsün
        im = Image.alpha_composite(zemin, im).convert("RGB")
        im.thumbnail((512, 512))  # büyüdükçe işlemcide çok yavaşlıyor
        bio = io.BytesIO()
        im.save(bio, "JPEG", quality=85)
        veri = bio.getvalue()
    except Exception:
        pass
    istek = {"model": RESIM_MODEL, "stream": False, "think": False, "keep_alive": 0,
             "options": {"num_predict": 130, "temperature": 0.2, "num_ctx": 2048},
             "messages": [{"role": "user",
                           "content": "Describe this image factually in English in 2-4 short sentences. If you recognize a logo, brand, "
                                      "app, game, fictional character or famous place, say its name first. Then main subjects, "
                                      "colors, setting, and any visible text exactly. If unsure of a name, say 'maybe'. "
                                      "Do not guess names of real people.",
                           "images": [base64.b64encode(veri).decode()]}]}
    await sohbet_modelini_bosalt()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=420)) as s:
        async with s.post("http://127.0.0.1:11434/api/chat", json=istek) as r:
            if r.status != 200:
                raise RuntimeError(f"{r.status} {(await r.text())[:200]}")
            acik = (await r.json())["message"]["content"].strip()[:1200]
    if not acik:
        raise RuntimeError("bos cevap")
    return acik


KOD_ISTEGI = re.compile(
    r"\b(html|kod|script|site|sayfa|oyun|web|uygulama|hesap makinesi|program)\w*\b.*\b(yaz|yap|hazırla|oluştur|üret|kodla|çiz)(\b|sana|ar mısın|ar misin|abilir misin|arsın)"
    r"|\b(yaz|yap|hazırla|oluştur|üret|kodla|çiz)(\b|sana|ar mısın|ar misin|abilir misin|arsın)\s+(bana\s+)?\w*\s*(html|kod|script|site|sayfa|oyun|web)",
    re.IGNORECASE)
HTML_DISI = re.compile(r"\b(python|java|c\+\+|c#|php|lua|kotlin|swift|bash|sql|unity|rust|golang)\b", re.IGNORECASE)
HTML_SISTEM = ("Sen bir web geliştiricisisin. Kullanıcının isteğine göre TEK BİR tam HTML dosyası yaz: CSS ve JavaScript aynı dosyanın içinde olsun, "
               "dış kütüphane, CDN, harici ağ isteği ve form gönderme olmasın. Telefonda da düzgün görünsün (viewport, dokunmatik uyumlu). "
               "SADECE kodu ver: açıklama yazma, markdown çiti kullanma. <!DOCTYPE html> ile başla, </html> ile bitir. Arayüz yazıları kullanıcının dilinde olsun.")
HTML_BEKLEME = {}  # kullanici id -> son istek zamani


async def html_yaz(istek):
    """Modele HTML yazdırır. (html, kesildi) döndürür. Uzun sürer: dakikalar."""
    veri = {"model": MODEL, "stream": False, "keep_alive": -1, "think": False,
            "options": {"num_predict": 2500, "temperature": 0.6, "top_p": 0.9, "num_ctx": 4096},
            "messages": [{"role": "system", "content": HTML_SISTEM}, {"role": "user", "content": istek[:600]}]}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=1500)) as se:
        async with se.post("http://127.0.0.1:11434/api/chat", json=veri) as r:
            r.raise_for_status()
            d = await r.json()
    html = re.sub(r"^```[a-zA-Z]*\s*|\s*```\s*$", "", d["message"]["content"].strip())
    kesildi = d.get("done_reason") == "length"
    if "<html" not in html.lower():
        html = "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"></head><body>\n" + html + "\n</body></html>"
    elif "</html>" not in html.lower():
        html += "\n</script></body></html>"
    return html, kesildi


async def html_cevapla(m, istek):
    """Kod isteği: sadece HTML dosyası yazar ve dosya olarak gönderir."""
    import io, time
    if HTML_DISI.search(istek):
        return await m.reply("Ben sadece HTML dosyası yazabiliyorum 🙂 (Python, Java gibi diller yok).", allowed_mentions=YOK)
    simdi = time.time()
    if m.author.name != ONCELIKLI and simdi - HTML_BEKLEME.get(m.author.id, 0) < 180:
        return await m.reply("Az önce bir dosya yazdım, 3 dakika sonra tekrar iste 🙂", allowed_mentions=YOK, delete_after=15)
    if kilit.locked():
        if m.author.name != ONCELIKLI:
            return await m.reply(MESGUL, allowed_mentions=YOK, delete_after=15)
        await m.reply(SIRADA, allowed_mentions=YOK, delete_after=15)
    async with kilit:
        if sessiz(m):
            return
        HTML_BEKLEME[m.author.id] = simdi
        durum = await m.reply("✍️ **HTML yazıyorum...** Birkaç dakika sürebilir, bitince dosya olarak atacağım.", allowed_mentions=YOK)
        async with m.channel.typing():
            try:
                html, kesildi = await html_yaz(istek)
            except Exception as e:
                print("html hatasi:", type(e).__name__)
                return await durum.edit(content="Şu an yazamadım, biraz sonra tekrar dener misin?", allowed_mentions=YOK)
        if sessiz(m):
            return await durum.delete()
        ad = (re.sub(r"[^a-z0-9]+", "-", istek.lower().translate(_TR))[:30].strip("-") or "sayfa") + ".html"
        try:
            await durum.delete()
        except Exception:
            pass
        await m.reply("Hazır 👇" + (" (uzun olduğu için sonu kesilmiş olabilir)" if kesildi else ""),
                      file=discord.File(io.BytesIO(html.encode("utf-8")), filename=ad), allowed_mentions=YOK)


async def cevapla(m, metin, resim=None):
    if sessiz(m):  # sırada beklerken "sus" dendi
        return
    sahip = yetkili(m.author)
    ref = m.reference.resolved if m.reference else None
    if not sahip and isinstance(ref, discord.Message) and yetkili(ref.author):
        metin = f"(ceyo0134'ün mesajına yanıt olarak) {metin}"
    gecmis = await gecmis_al(m)
    durum = await m.reply(BEKLE, allowed_mentions=YOK)
    async with m.channel.typing():
        try:
            if resim and not hazir("resim"):
                return await durum.edit(content="⏳ Resim modelim daha yükleniyor, birkaç dakika sonra tekrar at.", allowed_mentions=YOK)
            if resim:
                try:
                    await durum.edit(content="🖼️ Resme bakıyorum, 2-3 dakika sürebilir...", allowed_mentions=YOK)
                    acik = await resim_anlat(resim)
                    metin = (f"{metin}\n[Mesajla birlikte bir resim geldi. Resmin otomatik açıklaması (İngilizce): "
                             f"{acik}\nBu resmi kendin görmüşsün gibi, açıklamaya sadık kalarak Türkçe cevap ver.]")
                except Exception as e:
                    print("resim hatasi:", type(e).__name__, e)
                    return await durum.edit(content="Resmi şu an çözemedim, bir daha dener misin?",
                                            allowed_mentions=YOK)
            cevap = await sor("ceyo0134" if sahip else m.author.display_name, metin, gecmis, sahip)
        except Exception as e:
            print("model hatasi:", type(e).__name__)
            cevap = "Model şu an cevap veremedi."
    if sessiz(m):  # yazarken "sus" dendi: hiçbir şey gönderme
        try:
            await durum.delete()
        except Exception as e:
            print("silme hatasi:", type(e).__name__)
        return
    await durum.edit(content=cevap[:2000] or "...", allowed_mentions=YOK)


def etiketlendi(m):
    if client.user in m.mentions:
        return True
    # çoğu kişi otomatik tamamlamada botun rolünü seçiyor (@ceyobot rolü)
    for r in m.role_mentions:
        if r.tags and r.tags.bot_id == client.user.id:
            return True
    # botun mesajına yanıt verilmişse
    ref = m.reference.resolved if m.reference else None
    return isinstance(ref, discord.Message) and ref.author == client.user


@client.event
async def on_message(m):
    # manuel modda botun adıyla cevap gönderilince bekleyen "yazıyor" mesajı silinir
    if (m.author == client.user and m.content != BEKLE and "küfür etme" not in m.content
            and not m.interaction_metadata):
        durum = BEKLEYEN.pop(m.channel.id, None)
        if durum:
            try:
                await durum.delete()
            except Exception as e:
                print("silme hatasi:", type(e).__name__)
    if m.author.bot:
        return
    if m.guild is None:
        if not yetkili(m.author):  # başkasının özel mesajına cevap yok, sadece yapımcıya iletilir
            owner = await client.fetch_user(OWNER_ID)
            await owner.send(f"📩 {m.author.id} {m.author.name}\n{m.content[:1800]}", allowed_mentions=YOK)
            return
        # yapımcı özelden yazınca sohbet eder (/sustur bunu etkilemez, "sus" etkiler)
        komut = sus_komutu(m.content)
        if komut is not None:
            return await sus_uygula(m, komut)
        if AYAR["sus"]:
            return
        metin = temizle(m.content)
        resim = resim_bul(m)
        if not metin and resim:
            metin = "Bu resimde ne var, bir bak."
        if not metin:
            return
        if not hazir("sohbet"):
            return await m.reply(YUKLENIYOR, allowed_mentions=YOK)
        if kilit.locked():
            await m.reply(SIRADA, allowed_mentions=YOK, delete_after=15)
        async with kilit:
            await cevapla(m, metin, resim)
        return
    if yetkili(m.author) and etiketlendi(m):  # filtreden önce: "sus lan" silinmesin
        komut = sus_komutu(m.content)
        if komut is not None:
            return await sus_uygula(m, komut)
    if yetkili(m.author) and (etiketlendi(m) or m.content.startswith("/")):
        kapat = devre_komutu(m.content)
        if kapat is not None:
            await devre_uygula(m.guild, kapat)
            try:
                await m.add_reaction("💤" if kapat else "✅")
            except Exception as e:
                print("tepki hatasi:", type(e).__name__)
            return
    if devre_disi(m.guild):  # bu sunucuda devre dışı: ne filtre ne sohbet
        return
    kt = kart_turu(m.content)
    if kt and link_serbest(m.author):  # deneme: sadece yapımcı ve yetkililer
        try:
            ch = await kart_at(m.guild, m.author, kt, kart_eki(m.guild, kt), m.author.mention if kt == "gelen" else None)
            await m.add_reaction("✅" if ch else "❌")
        except Exception as e:
            print("kart deneme hatasi:", type(e).__name__)
        return
    serbest = kufur_serbest(m.author)
    if not serbest and (kufur_mu(m.content) or await model_kufur_mu(m.content)):
        await kufur_tepki(m)
        if etiketlendi(m) and not yetkili(m.author) and not sessiz(m) and YAPIMCI_ADI.search(yapimci_adini_koy(m)) \
                and (yapimciya_laf(yapimci_adini_koy(m)) or kufur_mu(m.content)):
            try:  # mesaj silindiği için yanıt yerine etiketle azarlar
                await m.channel.send(f"{m.author.mention} {random.choice(AZAR)}",
                                     allowed_mentions=discord.AllowedMentions(users=[m.author]))
            except Exception as e:
                print("azar hatasi:", type(e).__name__)
        return
    if link_var(m.content) and link_yasak(m):
        return await link_tepki(m)
    if m.attachments:  # resim filtresi herkese uygulanir (yapimci dahil)
        skor = await resim_nsfw_skoru(m)
        if test_yeri(m):  # test kanalinda skoru goster
            try:
                durum = ("filtre YUKLENEMEDI" if _resim_filtre is False else "filtre henuz yuklenmedi" if _resim_filtre is None
                         else "filtre kapali" if not AYAR["resim_filtre"] else f"müstehcen skoru: {skor:.3f} (eşik {RESIM_ESIK}) - {_DETAY.get(m.id, '')}")
                await m.reply(f"🔍 {durum}", mention_author=False)
            except Exception:
                pass
        if skor >= RESIM_ESIK:
            return await resim_tepki(m, skor)
    if not etiketlendi(m):
        return
    if sessiz(m):  # "sus" ya da /sustur açıkken sunucuda kimse botla sohbet edemez (filtreler çalışmaya devam eder)
        return
    if os.path.exists("sustur"):  # manuel mod: sadece "yazıyor" gösterir, cevap elle gönderilir
        if m.channel.id not in BEKLEYEN:
            BEKLEYEN[m.channel.id] = None
            BEKLEYEN[m.channel.id] = await m.reply(BEKLE, allowed_mentions=YOK)
        return
    metin = temizle(yapimci_adini_koy(m))
    resim = resim_bul(m)
    if not metin and resim:
        metin = "Bu resimde ne var, bir bak."
    if not metin:
        if m.attachments or m.stickers or MEDYA.search(m.content):
            return  # sadece video/ses/resim varsa bota gitmez, cevap da yok
        if not m.content:  # Discord içeriği bota göstermedi
            return await m.reply(GORUNMUYOR, allowed_mentions=YOK)
        metin = "Selam"
    if not hazir("sohbet"):
        return await m.reply(YUKLENIYOR, allowed_mentions=YOK, delete_after=30)
    if KOD_ISTEGI.search(metin) or (HTML_DISI.search(metin) and re.search(r"\b(yaz|yap|kodla|hazırla)(\b|sana|ar m)", metin, re.IGNORECASE)):
        # kod isteği: sadece HTML dosyası
        return await html_cevapla(m, metin)
    if m.author.name == ONCELIKLI:
        if kilit.locked():
            await m.reply(SIRADA, allowed_mentions=YOK, delete_after=15)
        async with kilit:  # reddedilmez, sıradaki ilk o
            await cevapla(m, metin, resim)
        return
    if kilit.locked():
        await m.reply(MESGUL, allowed_mentions=YOK, delete_after=15)
        return  # yazarken gelenler alınmaz
    async with kilit:
        try:
            await cevapla(m, metin, resim)
        finally:
            await asyncio.sleep(2)


# ================= KUFUR FILTRESI (sadece agir kufurler, amk/aq gibi kisaltmalara karismaz) =================
_TR = str.maketrans("ıİöÖüÜşŞğĞçÇ", "iioouussggcc")
_LEET = str.maketrans("013457@$", "oieastas")  # s1keyim, 0rospu gibi yazimlar
# Kendine gore ekle/cikar: kucuk harf, Turkce karaktersiz yaz. Bosluk = kelimeler arasi bosluk serbest.
# AGIR_KELIMELER: kelimenin devami olsa da yakalar (orospu -> orospucocugu). Sadece basi kontrol edilir.
AGIR_KELIMELER = [
    "amina koy", "amina kod", "amini koy", "amini sik", "anani sik", "anasini sik", "bacini sik",
    "orospu", "oruspu", "orosbu", "pezevenk", "ibne", "amcik", "amcig",
    "yarak", "yarag", "yarra", "dalyarak",
    "siktir", "sikey", "siker", "sikec", "sokayim",
    "gotveren", "gotlek", "gotun",
    "kahpe", "kahbe", "kaltak", "fahise", "kancik", "kevase", "gavat", "yavsak",
    "fuck", "motherfuck", "bitch", "asshole",
]
# TAM_KELIMELER: sadece tam kelime olarak yakalar (bok -> yakalar, bokeh -> yakalamaz)
TAM_KELIMELER = ["pust", "pustlar", "tasak", "tasaklar"]


def _esnek(kelime):
    """Harf uzatma (aminaaa) ve harf arasina nokta koymayi (a.m.i.n.a) da yakalar."""
    parca = [r"[\.\-_\*]{0,2}".join(c + "+" for c in k) for k in kelime.split()]
    return r"[\s\.\-_\*]{0,3}".join(parca)


KUFUR = re.compile(r"(?<![a-z])(?:(?:" + "|".join(_esnek(k) for k in AGIR_KELIMELER) + r")|(?:"
                   + "|".join(_esnek(k) for k in TAM_KELIMELER) + r")(?![a-z]))")


# Bunlar Turkce harflerle kontrol edilir: "sık" (sık sık) ile "sik" karismasin. Sadece tam kelime.
DOTLU_KELIMELER = ["sik", "sikim", "sikik", "sikiş", "sikis", "sikiyim", "sikti", "siktim",
                   "sikmiş", "sikmis", "göt", "piç"]
DOTLU = re.compile(r"(?<![a-zçğıöşü])(?:" + "|".join(_esnek(k) for k in DOTLU_KELIMELER)
                   + r")(?![a-zçğıöşü])")
# Porno kelimeleri ve site adlari: uzunluk kuralindan bagimsiz, kelimenin devami olsa da yakalar (pornoo, pornhubdan)
PORNO_KELIMELER = ["porn", "porno", "pornhub", "xvideos", "xvideo", "xnxx", "xhamster", "redtube", "youporn",
                   "brazzers", "spankbang", "eporner", "xtube", "tube8", "hentai", "nhentai", "rule34",
                   "motherless", "chaturbate", "bongacams", "livejasmin", "stripchat", "onlyfans"]
PORNO = re.compile(r"(?<![a-z])(?:" + "|".join(_esnek(k) for k in PORNO_KELIMELER) + r")|(?<![a-z])xxx+(?![a-z])"
                   r"|(?<![a-z])(?!pian|piyan|pion|piton)p(?=[a-zöı0]{2,3}n[oöu0])[a-zöı0]{0,2}[ouvöıi0y][a-zöı0]{0,2}n[oöu0]")  # yazim hatali porno: puvno, pvrno, pourno...
SERBEST_UZUNLUK = 4  # bu kadar harf ve altı küfür kısaltmaları (amk, aq, skrm, sktr...) serbest


def _harf_sayisi(norm, kelime):
    """Eşleşmenin içinde geçtiği kelimenin harf sayısı (aminaaa -> aynı harf tekrarı tek sayılır)."""
    b, s = kelime.start(), kelime.end()
    while s < len(norm) and norm[s].isalpha():
        s += 1
    while b > 0 and norm[b - 1].isalpha():
        b -= 1
    saf = re.sub(r"[^a-zçğıöşü]", "", norm[b:s])
    return len(re.sub(r"(.)\1+", r"\1", saf))


def kufur_mu(metin):
    """Kelime listesi: sadece SERBEST_UZUNLUK harften uzun küfürler silinir."""
    if not metin:
        return False
    a = metin.translate(_TR).lower().translate(_LEET)
    b = metin.replace("İ", "i").lower().translate(_LEET)
    return (bool(PORNO.search(a))
            or any(_harf_sayisi(a, m) > SERBEST_UZUNLUK for m in KUFUR.finditer(a))
            or any(_harf_sayisi(b, m) > SERBEST_UZUNLUK for m in DOTLU.finditer(b)))


# ---- Yapay zeka filtresi (Türkçe BERT, işlemcide çalışır, sohbet modelinden bağımsız) ----
FILTRE_MODEL = "atasoglu/turkish-base-bert-uncased-offenseval2020_tr"
FILTRE_ESIK = 0.9  # bu güvenle "saldırgan" derse silinir
_filtre = None  # None: yüklenmedi, False: yüklenemedi


def filtre_yukle():
    global _filtre
    try:
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        import torch
        from transformers import pipeline
        torch.set_num_threads(1)  # sohbet modelinin işlemcisini yemesin
        _filtre = pipeline("text-classification", model=FILTRE_MODEL, top_k=None)
        print("kufur modeli hazir")
    except Exception as e:
        _filtre = False
        print("kufur modeli yuklenemedi:", type(e).__name__)


def _model_sil_mi(metin):
    metin = re.sub(r"https?://\S+", " ", temizle(metin))
    # kısaltmalar serbest: kısa kelimeleri çıkarıp kalan yazıyı değerlendir
    kalan = " ".join(w for w in metin.split()
                     if len(re.sub(r"[^a-zA-ZçğıöşüÇĞİÖŞÜ]", "", w)) > SERBEST_UZUNLUK)
    if not kalan:
        return False
    kalan = kalan.replace("I", "ı").replace("İ", "i").lower()
    sonuc = _filtre(kalan, truncation=True, max_length=128)[0]
    return {d["label"]: d["score"] for d in sonuc}.get("OFF", 0) >= FILTRE_ESIK


async def model_kufur_mu(metin):
    if not AYAR["model"] or not _filtre or not metin:
        return False
    try:
        return await asyncio.to_thread(_model_sil_mi, metin)
    except Exception as e:
        print("filtre hatasi:", type(e).__name__)
        return False


def kufur_serbest(u):
    """Küfür serbest olan: yapımcı, izin verilen kişiler ve roller."""
    if yetkili(u):  # yapımcı: ayardan kapatılırsa o da filtreye takılır
        return AYAR["yapimci_serbest"]
    return u.id in AYAR["kisi"] or any(r.id in AYAR["rol"] for r in getattr(u, "roles", ()))


# ---- Resim filtresi: sadece müstehcen (+18) resimleri siler. Resimdeki yazı/küfür/mizah serbest ----
RESIM_FILTRE_MODEL = "Falconsai/nsfw_image_detection"
RESIM_ESIK = 0.8  # bu güvenle "müstehcen" derse silinir
RESIM_MUTE_DK = 10
_DETAY = {}  # mesaj id -> 'tam x / parca y' (hata ayiklama)
_resim_filtre = None  # None: yüklenmedi, False: yüklenemedi


RESIM_MODEL2_PAYI = 0.1  # model2 skoruna eklenir: model2 >= 0.7 ise silinir
RESIM_CLIP_MODEL = "openai/clip-vit-base-patch32"  # ucuncu goz: nesne/urun (seks oyuncagi vb.) icin sifir-ornek siniflandirma
RESIM_CLIP_PAYI = 0.1
CLIP_MUSTEHCEN = ["a photo of a sex toy", "a photo of a dildo", "a photo of genitals", "a photo of a naked person",
                  "a pornographic image", "a drawing of sexual activity"]
CLIP_GUVENLI = ["a photo of a person wearing clothes", "a photo of a car", "a photo of food", "a photo of an animal",
                "a screenshot of a phone app", "a cartoon character", "a landscape photo", "a photo of an everyday object",
                "a photo of text", "a photo of a children's toy", "a photo of a kitchen tool", "a photo of a bottle",
                "a photo of a face", "a video game screenshot", "a meme"]
_clip = None
RESIM_FILTRE_MODEL2 = "AdamCodd/vit-base-nsfw-detector"  # cizim/anime de gordu; ikinci gorus
_resim_filtre2 = None  # None/False: yok ya da yuklenemedi -> tek model


def resim_filtre_yukle():
    global _resim_filtre, _resim_filtre2
    try:
        import torch
        from transformers import pipeline
        torch.set_num_threads(1)
        _resim_filtre = pipeline("image-classification", model=RESIM_FILTRE_MODEL)
        print("resim filtresi hazir")
    except Exception as e:
        _resim_filtre = False
        print("resim filtresi yuklenemedi:", type(e).__name__, str(e)[:300])
        return
    global _clip
    try:
        _clip = pipeline("zero-shot-image-classification", model=RESIM_CLIP_MODEL)
        print("clip hazir")
    except Exception as e:
        _clip = False
        print("clip yuklenemedi:", type(e).__name__, str(e)[:300])
    try:
        _resim_filtre2 = pipeline("image-classification", model=RESIM_FILTRE_MODEL2)
        print("resim filtresi 2 hazir")
    except Exception as e:
        _resim_filtre2 = False
        print("resim filtresi 2 yuklenemedi:", type(e).__name__, str(e)[:300])


def _nsfw_puani(sonuc):
    return {d["label"].lower(): d["score"] for d in sonuc}.get("nsfw", 0.0)


def _clip_puani(im):
    """CLIP: resmin müstehcen etiketlere düşen toplam olasılığı (0-1). Yüklenmediyse -1."""
    if not _clip:
        return -1.0
    sonuc = _clip(im, candidate_labels=CLIP_MUSTEHCEN + CLIP_GUVENLI)
    return sum(d["score"] for d in sonuc if d["label"] in CLIP_MUSTEHCEN)


def _resim_skoru(veri):
    """Üç göz, biri müstehcen derse silinir: model1 gerçek fotoğraflarda, model2 çizim/anime/çizgi filmde,
    CLIP nesne/ürün (seks oyuncağı gibi) resimlerde iyi. Model2 ve CLIP skoruna pay eklenir (0.7 -> eşik 0.8).
    Yüklenemeyen model atlanır. Dönüş: (skor, model1, model2, clip)"""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(veri)).convert("RGB")  # gif ise ilk kare
    im.thumbnail((896, 896))
    a = _nsfw_puani(_resim_filtre(im, top_k=2))
    b = _nsfw_puani(_resim_filtre2(im, top_k=2)) if _resim_filtre2 else -1.0
    c = _clip_puani(im)
    skor = max(a, b + RESIM_MODEL2_PAYI if b >= 0 else 0.0, c + RESIM_CLIP_PAYI if c >= 0 else 0.0)
    return skor, a, b, c


async def resim_nsfw_skoru(m):
    """Mesajdaki resim eklerinin en yüksek 'müstehcen' skoru. Resim yoksa ya da filtre kapalıysa 0."""
    if not AYAR["resim_filtre"] or not _resim_filtre:
        return 0.0
    try:
        if m.channel.is_nsfw():  # yaş sınırlı kanalda filtre yok
            return 0.0
    except Exception:
        pass
    en = 0.0
    for a in m.attachments[:4]:
        if (a.content_type or "").split(";")[0] not in RESIM_TURLERI + ("image/gif",) or a.size > 10_000_000:
            continue
        try:
            sk, m1, m2, m3 = await asyncio.to_thread(_resim_skoru, await a.read())
            if sk >= en:
                _DETAY[m.id] = (f"model1 {m1:.2f} / model2 " + (f"{m2:.2f}" if m2 >= 0 else "yok")
                                + " / clip " + (f"{m3:.2f}" if m3 >= 0 else "yok"))
            en = max(en, sk)
        except Exception as e:
            print("resim filtre hatasi:", type(e).__name__)
    return en


MUTE_DK = 2  # her 3. küfürde bu kadar dakika susturulur
UYARI_SAYISI = 3


def yonetici_rolleri(g):
    """Yönetici/moderatör yetkisi olan roller (@everyone ve bot rolleri hariç)."""
    for r in g.roles:
        p = r.permissions
        if r.is_default() or r.managed:
            continue
        if (p.administrator or p.manage_guild or p.moderate_members or p.manage_messages
                or p.kick_members or p.ban_members):
            yield r


async def yonetici_kanali(g, ad, anahtar, konu):
    """Sadece yöneticiler/moderatörler (ve yapımcı) görebilen kanal. Yoksa botun kendisi açar."""
    kid = AYAR["kanal"].get(anahtar)
    ch = g.get_channel(kid) if kid else None
    if ch:
        return ch
    ow = {g.default_role: discord.PermissionOverwrite(view_channel=False),
          g.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)}
    for r in yonetici_rolleri(g):
        ow[r] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
    sahip = g.get_member(OWNER_ID) if OWNER_ID else None
    if sahip:
        ow[sahip] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
    ch = await g.create_text_channel(ad, overwrites=ow, topic=konu, reason=konu)
    AYAR["kanal"][anahtar] = ch.id
    await ayar_kaydet()
    return ch


async def kayit_kanali(g):
    return await yonetici_kanali(g, "mute-kayitlari", str(g.id),
                                 "Küfürden susturulanlar burada görünür. Sadece yöneticiler görebilir.")


async def test_kanali(g):
    return await yonetici_kanali(g, "ceyobot-test", f"test:{g.id}",
                                 "ceyobot test yeri: sadece yöneticiler ve moderatörler görür. Burada link uyarıları herkese çalışır ama mute atılmaz.")


def test_yeri(m):
    return AYAR["kanal"].get(f"test:{m.guild.id}") == m.channel.id


LINK = re.compile(r"https?://[^\s<>]+|(?<![\w@.])(?:www\.[^\s<>]+|(?:[a-z0-9-]+\.)+(?:com|net|org|gg|xyz)(?:\.tr)?(?![\w.-]*\w)(?:/[^\s<>]*)?)", re.IGNORECASE)
# Discord'un GIF menüsü tenor/giphy linki olarak gönderir; mesaj/kanal linkleri de zararsız
LINK_SERBEST = re.compile(r"https?://(?:(?:[a-z0-9-]+\.)*(?:tenor|giphy)\.com|(?:(?:ptb|canary)\.)?discord(?:app)?\.com/channels)(?:[/?#]|$)", re.IGNORECASE)
LINK_MUTE_DK = 1  # 3. linkte bu kadar dakika susturulur
LINK_UNUTMA = 10 * 60  # son linkten 10 dakika sonra sayaç sıfırlanır, 1. uyarıdan başlar
LINK_SOZ = [  # 1. nazik, 2. orta, 3. sert
    ["buraya link atmazsan sevinirim, mesajını sildim 🙏", "rica etsem link atmaz mısın? Mesajını kaldırdım 🙏",
     "link paylaşmayalım lütfen, mesajını sildim 🙂"],
    ["bu ikinci oldu, link atma dedim. Bir daha atarsan susturulacaksın ⚠️",
     "yine link attın, sildim. Son uyarın, bir sonrakinde mute yersin ⚠️"],
    ["yeter artık! Kaç kere söyledim, link atmak YASAK! 🚫", "ısrarla link atıyorsun, burada link atamazsın! 🚫"],
]
LINK_AYNI = ["", " Üstelik aynı linki tekrar attın.", " Hem de aynı linki atıp duruyorsun!"]


def link_var(metin):
    return any(not LINK_SERBEST.match(x.group()) for x in LINK.finditer(metin))


def link_serbest(u):
    """Yapımcı, kurucu, yönetici ve moderatörler link atabilir."""
    if yetkili(u):
        return True
    p = getattr(u, "guild_permissions", None)
    if p and (p.administrator or p.manage_guild or p.manage_messages or p.moderate_members or p.kick_members or p.ban_members):
        return True
    return any(sade_ad(r.name) in adlar for r in getattr(u, "roles", []) for *_, adlar in ROL_PLANI)


def link_yasak(m):
    """Bu kişi burada link atamaz mı? Kişi ayarı rolden önce gelir: yönetici bile kapatılabilir."""
    if test_yeri(m):  # test kanalında herkeste dener
        return True
    izin = AYAR["link_izin"].get(f"{m.guild.id}:{m.author.id}")
    if izin is not None:  # yapımcı kendine de yasak koyabilir
        return not izin
    return m.guild.id not in AYAR["link_kapali"] and not link_serbest(m.author)


def link_ozeti(link):
    """Aynı linkin farklı yazılışları (http/www, sondaki /, takip ekleri, youtu.be) aynı özeti verir."""
    from urllib.parse import parse_qsl, urlsplit
    try:
        u = urlsplit(link if "://" in link else "https://" + link)
        ev = re.sub(r"^(?:www|m|mobile)\.", "", (u.hostname or "").lower())
        q = {k: v for k, v in parse_qsl(u.query) if not re.match(r"utm_|fbclid|gclid|igsh|si$|feature$|ref$|t$", k, re.IGNORECASE)}
    except ValueError:
        return hashlib.sha256(link.lower().encode()).hexdigest()[:10]
    yol = u.path.rstrip(").,!?;:'\"*_").rstrip("/")
    if ev == "youtu.be":
        ev, yol, q = "youtube.com", yol[1:], {}
    elif ev == "youtube.com" and yol == "/watch" and q.get("v"):
        yol, q = q["v"], {}
    elif ev == "youtube.com" and yol.startswith(("/shorts/", "/live/")):
        yol, q = yol.split("/")[2], {}
    return hashlib.sha256(f"{ev}|{yol}|{sorted(q.items())}".encode()).hexdigest()[:10]


def link_say(m):
    """Sayacı artırır. Dönüş: (kaçıncı: 1-3, aynı link mi)"""
    simdi = int(time.time())
    say = AYAR["link_sayac"]
    for k in [k for k, v in say.items() if simdi - v[1] > LINK_UNUTMA]:
        del say[k]
    anahtar = ("test:" if test_yeri(m) else "") + f"{m.guild.id}:{m.author.id}"
    n, _, eski = say.get(anahtar, [0, 0, []])
    yeni = [link_ozeti(x.group()) for x in LINK.finditer(m.content) if not LINK_SERBEST.match(x.group())]
    ayni = any(x in eski for x in yeni)
    n = n % 3 + 1  # mute'tan sonra baştan
    say[anahtar] = [n, simdi, list(dict.fromkeys(eski + yeni))[-10:]]
    ayar_kaydet_gec()
    return n, ayni


LINK_OZEL_SOZ = ["Adamım link atma uyarıyorum", "Link atma bak UYARIYORUM", "SANA LİNK ATMA DEDİM"]  # gif/link1-3.gif ile gider


async def link_ozelden(m, n, susturuldu, test=False):
    """Link atana özelden kaçıncı link olduğuna göre GIF ve yazı atar. Özel mesajı kapalıysa False."""
    yazi = f"**{LINK_OZEL_SOZ[n - 1]}**"
    if n == 3 and (susturuldu or test):
        yazi = f"**{LINK_OZEL_SOZ[2]} {LINK_MUTE_DK} DAKKA SUSTURULDUN**"
    if n == 1:
        yazi += "\nBu bir mobil Baldi portuysa lütfen önce **ceyo0134**'e sor."
    yazi += f"\n-# {m.guild.name} sunucusu" + (" • 🧪 test, gerçek mute yok" if test else "")
    try:
        yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gif", f"link{n}.gif")
        await m.author.send(yazi, file=discord.File(yol), allowed_mentions=YOK)
        return True
    except Exception as e:
        print("link ozel mesaj hatasi:", type(e).__name__, e)
        return False


async def link_tepki(m):
    """Linki siler; 1. nazik, 2. orta, 3. sert uyarı + mute. Özelden de yazar."""
    if devre_disi(m.guild):
        return
    test = test_yeri(m)
    try:
        await m.delete()
    except discord.NotFound:
        return
    except Exception as e:
        print("link silme hatasi:", type(e).__name__)
        return  # silemediyse "sildim" deme
    n, ayni = link_say(m)
    yazi = f"{m.author.mention} {random.choice(LINK_SOZ[n - 1])}{LINK_AYNI[n - 1] if ayni else ''}"
    if ayni and n == 1:
        yazi += " Bu linki daha önce de atmıştın."
    susturuldu = False
    if n == 3 and not test:
        try:
            await m.author.timeout(datetime.timedelta(minutes=LINK_MUTE_DK), reason="Israrla link atma (3. link)")
            susturuldu = True
        except Exception as e:
            print("link mute hatasi:", type(e).__name__)
    if susturuldu:
        yazi += f" {LINK_MUTE_DK} dakika susturuldun 🔇 Sebep: ısrarla link atma."
    if test:
        yazi += f"\n🧪 Test {n}/3" + (f": gerçekte burada {LINK_MUTE_DK} dakika mute yerdi." if n == 3 else "")

    async def kanala():
        try:
            return await m.channel.send(yazi, allowed_mentions=discord.AllowedMentions(users=[m.author]),
                                        delete_after=None if test else 15)
        except Exception as e:
            print("link uyari hatasi:", type(e).__name__)

    ozel, uyari = await asyncio.gather(link_ozelden(m, n, susturuldu, test), kanala())  # ikisi aynı anda, beklemeden
    if not ozel and uyari:
        try:
            await uyari.edit(content=yazi + ("\nÖzelden yazamadım, özel mesajların kapalı olabilir." if test
                                             else "\nMobil Baldi portuysa lütfen önce **ceyo0134**'e sor."),
                             allowed_mentions=discord.AllowedMentions(users=[m.author]))
        except Exception as e:
            print("link uyari hatasi:", type(e).__name__)
    if n == 3 and not test:
        try:
            durum = (f"🔇 {m.author.mention} ({m.author}) **{LINK_MUTE_DK} dakika susturuldu**." if susturuldu
                     else f"⚠️ {m.author.mention} ({m.author}) 3. kez link attı ama **susturamadım** (yönetici ya da rolü benden yüksek olabilir).")
            await (await kayit_kanali(m.guild)).send(f"{durum}\nSebep: ısrarla link atma\nKanal: {m.channel.mention}\n"
                                                     f"Silinen mesaj: `{m.content[:300].replace('`', '')}`", allowed_mentions=YOK)
        except Exception as e:
            print("kayit kanali hatasi:", type(e).__name__)


async def kufur_tepki(m):
    if devre_disi(m.guild):  # kontrol sürerken devre dışı bırakıldı
        return
    icerik = m.content
    try:
        await m.delete()
    except Exception as e:
        print("silme hatasi:", type(e).__name__)
    anahtar = f"{m.guild.id}:{m.author.id}"
    n = AYAR["kufur_uyari"].get(anahtar, 0) + 1
    AYAR["kufur_uyari"][anahtar] = n
    ayar_kaydet_gec()
    sira = (n - 1) % UYARI_SAYISI + 1
    mute_vakti = n % UYARI_SAYISI == 0
    susturuldu = False
    if mute_vakti:
        try:
            await m.author.timeout(datetime.timedelta(minutes=MUTE_DK), reason=f"Küfür ({n}. uyarı)")
            susturuldu = True
        except Exception as e:
            print("mute hatasi:", type(e).__name__)
    yazi = f"{m.author.mention} küfür etme, mesajın silindi. ⚠️ Uyarı {sira}/{UYARI_SAYISI}"
    if susturuldu:
        yazi += f" • {MUTE_DK} dakika susturuldun 🔇"
    try:
        await m.channel.send(yazi, allowed_mentions=discord.AllowedMentions(users=[m.author]), delete_after=10)
    except Exception as e:
        print("uyari hatasi:", type(e).__name__)
    if mute_vakti:  # kayıt kanalına sadece mute olunca yazılır
        try:
            ch = await kayit_kanali(m.guild)
            durum = (f"🔇 {m.author.mention} ({m.author}) **{MUTE_DK} dakika susturuldu**." if susturuldu
                     else f"⚠️ {m.author.mention} ({m.author}) için mute vakti geldi ama **susturamadım** "
                          f"(yetkim ya da rol sıram yetmiyor olabilir).")
            await ch.send(f"{durum}\nToplam küfür uyarısı: {n}\nKanal: {m.channel.mention}\n"
                          f"Silinen mesaj: ||{icerik[:300].replace('|', '')}||", allowed_mentions=YOK)
        except Exception as e:
            print("kayit kanali hatasi:", type(e).__name__)


async def resim_tepki(m, skor):
    """Müstehcen resim: mesajı sil. 1. ve 2. seferde uyarı, 3.'de (ve her 3.'de) RESIM_MUTE_DK dk mute. Yönetici kanalına sadece mute'ta yazar."""
    if devre_disi(m.guild):  # kontrol sürerken devre dışı bırakıldı
        return
    adlar = ", ".join(a.filename for a in m.attachments)[:200]
    try:
        await m.delete()
    except Exception as e:
        print("silme hatasi:", type(e).__name__)
    anahtar = f"resim:{m.guild.id}:{m.author.id}"
    n = AYAR["kufur_uyari"].get(anahtar, 0) + 1
    AYAR["kufur_uyari"][anahtar] = n
    ayar_kaydet_gec()
    mute_sirasi = n % UYARI_SAYISI == 0
    susturuldu = False
    if mute_sirasi:
        try:
            await m.author.timeout(datetime.timedelta(minutes=RESIM_MUTE_DK), reason="Müstehcen resim")
            susturuldu = True
        except Exception as e:
            print("mute hatasi:", type(e).__name__)
    yazi = f"{m.author.mention} uygunsuz resim gönderdin, mesajın silindi. ⚠️ Uyarı {n % UYARI_SAYISI or UYARI_SAYISI}/{UYARI_SAYISI}"
    if susturuldu:
        yazi += f" - {RESIM_MUTE_DK} dakika susturuldun 🔇"
    try:
        await m.channel.send(yazi, allowed_mentions=discord.AllowedMentions(users=[m.author]), delete_after=15)
    except Exception as e:
        print("uyari hatasi:", type(e).__name__)
    if True:  # her silme yonetici kanalina yazilir (yanlis alarmlari yakalamak icin skor ayrintisiyle)
        try:
            ch = await kayit_kanali(m.guild)
            durum = (f"🔇 {m.author.mention} ({m.author}) müstehcen resimden **{RESIM_MUTE_DK} dakika susturuldu**."
                     if susturuldu else f"🖼️ {m.author.mention} ({m.author}) resmi silindi (uyarı {n % UYARI_SAYISI or UYARI_SAYISI}/{UYARI_SAYISI})"
                     + (" - **susturamadım** (yetkisi benden yüksek olabilir)." if mute_sirasi else "."))
            await ch.send(f"{durum}\nKanal: {m.channel.mention}\nDosya: {adlar}\nSkor: {skor:.2f} ({_DETAY.get(m.id, "")})", allowed_mentions=YOK)
        except Exception as e:
            print("kayit kanali hatasi:", type(e).__name__)


# ================= MODERASYON KOMUTLARI (sadece ceyo0134_yt) =================
GOREVLER = set()
PLAN = set()
UYARILAR = {}
BITIS = re.compile(r"\[bitis:(\d+)\]")


def yetkili(u):
    return u.name == ONCELIKLI or bool(OWNER_ID and u.id == OWNER_ID)


def mod(ad, aciklama, **opis):
    def sar(f):
        f = app_commands.check(lambda i: yetkili(i.user))(f)
        if opis:
            f = app_commands.describe(**opis)(f)
        f = app_commands.allowed_contexts(guilds=True, dms=False, private_channels=False)(f)
        f = app_commands.allowed_installs(guilds=True, users=False)(f)
        return tree.command(name=ad, description=aciklama)(f)
    return sar


@mod("kufur", "Küfür filtresi ayarları", islem="Ne yapılsın", kisi="Kişi", rol="Rol")
@app_commands.choices(islem=[
    app_commands.Choice(name="Kişiye küfür izni ver", value="kisi_ver"),
    app_commands.Choice(name="Kişinin küfür iznini kaldır", value="kisi_al"),
    app_commands.Choice(name="Role küfür izni ver", value="rol_ver"),
    app_commands.Choice(name="Rolün küfür iznini kaldır", value="rol_al"),
    app_commands.Choice(name="Yapay zeka filtresini aç", value="model_ac"),
    app_commands.Choice(name="Yapay zeka filtresini kapat", value="model_kapat"),
    app_commands.Choice(name="Resim filtresini aç", value="resim_ac"),
    app_commands.Choice(name="Resim filtresini kapat", value="resim_kapat"),
    app_commands.Choice(name="Kendi küfür iznimi kapat (bana da uygulansın)", value="ben_kapat"),
    app_commands.Choice(name="Kendi küfür iznimi aç", value="ben_ac"),
    app_commands.Choice(name="Kişinin küfür uyarılarını sıfırla", value="uyari_sifirla"),
    app_commands.Choice(name="Mute kayıt kanalını aç", value="kayit_ac"),
    app_commands.Choice(name="Ayarları göster", value="liste")])
async def kufur_ayar(i: discord.Interaction, islem: app_commands.Choice[str],
                     kisi: Optional[discord.Member] = None, rol: Optional[discord.Role] = None):
    await i.response.defer(ephemeral=True)
    v = islem.value
    if (v.startswith("kisi") or v == "uyari_sifirla") and not kisi:
        return await i.followup.send("Bunun için **kisi** seçmelisin.", ephemeral=True)
    if v.startswith("rol") and not rol:
        return await i.followup.send("Bunun için **rol** seçmelisin.", ephemeral=True)
    ozet = ""
    if v in ("kisi_ver", "kisi_al", "rol_ver", "rol_al"):
        liste = AYAR["kisi" if v.startswith("kisi") else "rol"]
        hedef = kisi if v.startswith("kisi") else rol
        if v.startswith("kisi") and yetkili(kisi):  # yapımcıyı seçince doğrudan yapımcı ayarı değişir
            AYAR["yapimci_serbest"] = v.endswith("ver")
        if v.endswith("ver") and hedef.id not in liste:
            liste.append(hedef.id)
        if v.endswith("al") and hedef.id in liste:
            liste.remove(hedef.id)
        ozet = (f"✅ {hedef.mention} artık küfür " + ("edebilir." if v.endswith("ver") else "edemez.") + "\n")
    elif v in ("ben_ac", "ben_kapat"):
        AYAR["yapimci_serbest"] = v == "ben_ac"
        ozet = ("✅ Artık sen de küfür edebilirsin (filtre sana uygulanmaz).\n" if AYAR["yapimci_serbest"]
                else "✅ Artık filtre sana da uygulanıyor: silinir, uyarı alırsın, 3. küfürde mute yersin.\n")
    elif v in ("resim_ac", "resim_kapat"):
        AYAR["resim_filtre"] = v == "resim_ac"
        ozet = "✅ Resim filtresi " + ("açıldı." if AYAR["resim_filtre"] else "kapatıldı.") + "\n"
    elif v == "uyari_sifirla":
        AYAR["kufur_uyari"].pop(f"{i.guild_id}:{kisi.id}", None)
        AYAR["kufur_uyari"].pop(f"resim:{i.guild_id}:{kisi.id}", None)
        AYAR["link_sayac"].pop(f"{i.guild_id}:{kisi.id}", None)
        ozet = f"✅ {kisi.mention} küfür ve resim uyarıları sıfırlandı.\n"
    elif v == "kayit_ac":
        try:
            ch = await kayit_kanali(i.guild)
            ozet = f"✅ Mute kayıt kanalı: {ch.mention} (sadece yöneticiler görür)\n"
        except discord.Forbidden:
            return await i.followup.send("Kanal açamadım. Rolüme **Kanalları Yönet** izni ver.", ephemeral=True)
    elif v in ("model_ac", "model_kapat"):
        AYAR["model"] = v == "model_ac"
        ozet = "✅ Yapay zeka filtresi " + ("açıldı." if AYAR["model"] else "kapatıldı.") + "\n"
    if v not in ("liste", "kayit_ac"):
        kaydedildi = await ayar_kaydet()
        if not kaydedildi:
            ozet += "⚠️ Kalıcı kaydedilemedi, bot yeniden başlayınca eski ayara dönebilir.\n"
    kisiler = " ".join(f"<@{x}>" for x in AYAR["kisi"]) or "yok"
    roller = " ".join(f"<@&{x}>" for x in AYAR["rol"]) or "yok"
    durum = "hazır" if _filtre else ("yüklenemedi" if _filtre is False else "yükleniyor")
    await i.followup.send(
        f"{ozet}**Küfür ayarları**\nSerbest kişiler: {kisiler}\nSerbest roller: {roller}\n"
        f"Yapay zeka filtresi: {'açık' if AYAR['model'] else 'kapalı'} ({durum})\n"
        f"Resim filtresi: {'açık' if AYAR['resim_filtre'] else 'kapalı'} "
        f"({'hazır' if _resim_filtre else ('yüklenemedi' if _resim_filtre is False else 'yükleniyor')}) "
        f"- müstehcen resim: silinir + {RESIM_MUTE_DK} dk mute, resimdeki yazı serbest\n"
        f"Uyarı: her küfürde uyarı; {UYARI_SAYISI}. küfürde (ve her {UYARI_SAYISI}'te bir) {MUTE_DK} dk mute.\n"
        f"Mute kayıt kanalı: {('<#%s>' % AYAR['kanal'].get(str(i.guild_id))) if AYAR['kanal'].get(str(i.guild_id)) else 'henüz açılmadı'}\n"
        f"Kural: {SERBEST_UZUNLUK} harf ve altı kısaltmalar serbest, daha uzun küfürler silinir. "
        f"Yapımcı (sen): {'serbest' if AYAR['yapimci_serbest'] else 'filtreye tabi'}.", ephemeral=True, allowed_mentions=YOK)


@tree.error
async def komut_hatasi(i, hata):
    if isinstance(hata, app_commands.CheckFailure):
        yaz = "Yetkin yok."
    else:
        print("komut hatasi:", type(hata).__name__, hata)
        yaz = "Komut çalışmadı. Yetkilerimi ve rol sırasını kontrol et."
    try:
        if i.response.is_done():
            await i.followup.send(yaz, ephemeral=True)
        else:
            await i.response.send_message(yaz, ephemeral=True)
    except Exception:
        pass


def sure_yaz(dk):
    g, dk = divmod(dk, 1440)
    s, d = divmod(dk, 60)
    p = [f"{g} gün" if g else "", f"{s} saat" if s else "", f"{d} dk" if d else ""]
    return " ".join(x for x in p if x) or "0 dk"


async def korumali(i, hedef):
    if hedef.id in (i.user.id, client.user.id) or (OWNER_ID and hedef.id == OWNER_ID):
        await i.response.send_message("Bunu yapamam.", ephemeral=True)
        return True
    return False


async def _ban_ac(guild, uid, bitis):
    try:
        bekle = bitis - time.time()
        if bekle > 0:
            await asyncio.sleep(bekle)
        try:
            e = await guild.fetch_ban(discord.Object(id=uid))
        except discord.NotFound:
            return  # zaten acilmis
        m = BITIS.search(e.reason or "")
        if not m or int(m.group(1)) != bitis:
            return  # ban sonradan degistirilmis (kalici ban vb.), dokunma
        await guild.unban(discord.Object(id=uid), reason="Süreli ban bitti")
    except Exception as e:
        print("ban acma hatasi:", type(e).__name__)
    finally:
        PLAN.discard((guild.id, uid, bitis))


def ban_planla(guild, uid, bitis):
    anahtar = (guild.id, uid, bitis)
    if anahtar in PLAN:
        return
    PLAN.add(anahtar)
    g = asyncio.create_task(_ban_ac(guild, uid, bitis))
    GOREVLER.add(g)
    g.add_done_callback(GOREVLER.discard)


@mod("mute", "Susturur (timeout)", uye="Kim", dakika="Kaç dakika (en fazla 40320 = 28 gün)", sebep="Sebep")
async def mute(i: discord.Interaction, uye: discord.Member, dakika: app_commands.Range[int, 1, 40320],
               sebep: str = "Sebep yok"):
    if await korumali(i, uye):
        return
    await uye.timeout(datetime.timedelta(minutes=dakika), reason=f"{i.user}: {sebep}"[:500])
    await i.response.send_message(f"🔇 {uye.mention} {sure_yaz(dakika)} susturuldu. Sebep: {sebep}")


@mod("unmute", "Susturmayı kaldırır", uye="Kim")
async def unmute(i: discord.Interaction, uye: discord.Member):
    await uye.timeout(None, reason=f"{i.user}")
    await i.response.send_message(f"🔊 {uye.mention} susturması kaldırıldı.")


@mod("kick", "Sunucudan atar", uye="Kim", sebep="Sebep")
async def kick(i: discord.Interaction, uye: discord.Member, sebep: str = "Sebep yok"):
    if await korumali(i, uye):
        return
    ATILAN[(i.guild_id, uye.id)] = (time.time(), "atıldı")
    await uye.kick(reason=f"{i.user}: {sebep}"[:500])
    await i.response.send_message(f"👢 **{uye.display_name}** atıldı. Sebep: {sebep}")


@mod("ban", "Banlar (dakika verirsen süreli)", kisi="Kim", sebep="Sebep",
     dakika="0 = kalıcı, doluysa o kadar dakika sonra açılır", mesaj_sil="Son kaç günün mesajları silinsin (0-7)")
async def ban(i: discord.Interaction, kisi: discord.User, sebep: str = "Sebep yok",
              dakika: app_commands.Range[int, 0, 525600] = 0, mesaj_sil: app_commands.Range[int, 0, 7] = 0):
    if await korumali(i, kisi):
        return
    bitis = int(time.time() + dakika * 60) if dakika else 0
    neden = f"{i.user}: {sebep[:300]}" + (f" [bitis:{bitis}]" if bitis else "")
    ATILAN[(i.guild_id, kisi.id)] = (time.time(), "banlandı")
    await i.guild.ban(kisi, reason=neden, delete_message_seconds=mesaj_sil * 86400)
    ek = ""
    if bitis:
        ban_planla(i.guild, kisi.id, bitis)
        ek = f" {sure_yaz(dakika)} sonra açılacak."
    await i.response.send_message(f"🔨 **{kisi.display_name}** banlandı.{ek} Sebep: {sebep}")


@mod("unban", "Banı kaldırır", kisi_id="Kullanıcı ID'si")
async def unban(i: discord.Interaction, kisi_id: str):
    try:
        uid = int(kisi_id.strip())
    except ValueError:
        return await i.response.send_message("Geçerli bir ID yaz.", ephemeral=True)
    try:
        await i.guild.unban(discord.Object(id=uid), reason=f"{i.user}")
    except discord.NotFound:
        return await i.response.send_message("Bu kişi banlı değil.", ephemeral=True)
    await i.response.send_message(f"✅ {uid} banı kaldırıldı.")


@mod("temizle", "Mesaj siler", sayi="Kaç mesaj (1-100)", uye="Sadece bu kişinin mesajları")
async def temizle_komut(i: discord.Interaction, sayi: app_commands.Range[int, 1, 100], uye: Optional[discord.Member] = None):
    await i.response.defer(ephemeral=True)
    kontrol = (lambda x: x.author.id == uye.id) if uye else None
    silinen = await i.channel.purge(limit=sayi, check=kontrol)
    await i.followup.send(f"🧹 {len(silinen)} mesaj silindi.", ephemeral=True)


@mod("uyari", "Uyarı verir", uye="Kim", sebep="Sebep")
async def uyari(i: discord.Interaction, uye: discord.Member, sebep: str = "Sebep yok"):
    liste = UYARILAR.setdefault((i.guild_id, uye.id), [])
    liste.append(sebep)
    await i.response.send_message(f"⚠️ {uye.mention} uyarıldı ({len(liste)}). Sebep: {sebep}")


@mod("uyarilar", "Kişinin uyarılarını gösterir", uye="Kim")
async def uyarilar(i: discord.Interaction, uye: discord.Member):
    liste = UYARILAR.get((i.guild_id, uye.id), [])
    yaz = "\n".join(f"{n}. {s}" for n, s in enumerate(liste, 1)) or "Uyarısı yok."
    await i.response.send_message(f"**{uye.display_name}**:\n{yaz}"[:1900], ephemeral=True)


@mod("uyari-sifirla", "Uyarıları siler", uye="Kim")
async def uyari_sifirla(i: discord.Interaction, uye: discord.Member):
    UYARILAR.pop((i.guild_id, uye.id), None)
    await i.response.send_message(f"✅ {uye.display_name} uyarıları silindi.", ephemeral=True)


@mod("yavaslat", "Kanalda yavaş mod", saniye="0 = kapat, en fazla 21600")
async def yavaslat(i: discord.Interaction, saniye: app_commands.Range[int, 0, 21600]):
    await i.channel.edit(slowmode_delay=saniye, reason=f"{i.user}")
    await i.response.send_message("🐢 Yavaş mod kapatıldı." if not saniye else f"🐢 Yavaş mod: {saniye} sn.")


KILIT_IZIN = ("send_messages", "send_messages_in_threads")
KANAL_KILIT = asyncio.Lock()


async def izin_hedefleri(ch):
    """Kanalda özel izni olan rol/kişiler: id -> (hedef, izin). Önbellekte olmayan üyeleri Discord'dan çeker."""
    sonuc = {}
    for t, ow in ch.overwrites.items():
        if isinstance(t, discord.Object):
            try:
                t = await ch.guild.fetch_member(t.id)
            except discord.NotFound:  # silinmiş rol ya da sunucudan çıkmış kişi
                continue
        sonuc[t.id] = (t, ow)
    return sonuc


async def kanali_kilitle(ch, neden):
    """Kimse yazamaz. Eski izinler saklanır, açılınca aynen geri gelir. Zaten kilitliyse False."""
    if str(ch.id) in AYAR["kilit"]:
        return False
    g = ch.guild
    izinli = [k for k in KILIT_IZIN if getattr(ch.permissions_for(g.me), k)]  # bot kendinde olmayanı değiştiremez
    hedefler = [t for t, ow in (await izin_hedefleri(ch)).values()
                if t.id not in (g.id, g.me.id) and any(getattr(ow, k) for k in KILIT_IZIN)]  # özel yazma izni olanlar
    hedefler = [g.me, g.default_role] + hedefler  # önce bot: kendi iznini kaybederse kilidi açamaz
    eski = {str(t.id): [getattr(ch.overwrites_for(t), k) for k in KILIT_IZIN] for t in hedefler}
    AYAR["kilit"][str(ch.id)] = eski
    try:
        for t in hedefler:
            ow = ch.overwrites_for(t)
            ow.update(**{k: t.id == g.me.id for k in izinli})
            await ch.set_permissions(t, overwrite=ow, reason=neden)
    except Exception:
        try:
            await kilidi_ac(ch, neden)  # yarım kalmasın
        except discord.HTTPException as e:
            print("kilit geri alma hatasi:", type(e).__name__)
        raise
    await ayar_kaydet()
    return True


async def kilidi_ac(ch, neden):
    g = ch.guild
    eski = AYAR["kilit"].get(str(ch.id)) or {str(g.id): [None, None]}
    mevcut = {k: t for k, (t, _) in (await izin_hedefleri(ch)).items()}
    mevcut[g.id] = g.default_role
    izinli = [k for k in KILIT_IZIN if getattr(ch.permissions_for(g.me), k)]
    for tid in sorted(eski, key=lambda x: int(x) == g.me.id):  # botun kendi izni en son
        t = mevcut.get(int(tid))
        if t is None:  # rol/kişi silinmiş
            continue
        ow = ch.overwrites_for(t)
        ow.update(**{k: v for k, v in zip(KILIT_IZIN, eski[tid]) if k in izinli})
        try:
            await ch.set_permissions(t, overwrite=None if ow.is_empty() else ow, reason=neden)
        except discord.NotFound:  # silinecek izin zaten yok
            pass
    AYAR["kilit"].pop(str(ch.id), None)
    await ayar_kaydet()


async def _kilit(i, kilitli):
    if not isinstance(i.channel, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel)):
        return await i.response.send_message("Bunu alt başlıkta değil, kanalın kendisinde yaz.", ephemeral=True)
    await i.response.defer()
    async with KANAL_KILIT:
        try:
            if not kilitli:
                await kilidi_ac(i.channel, f"{i.user}")
                yaz = "🔓 Kanal açıldı."
            elif await kanali_kilitle(i.channel, f"{i.user}"):
                yaz = "🔒 Kanal kilitlendi, kimse yazamaz. Açmak için `/c_unlock`."
            else:
                yaz = "🔒 Kanal zaten kilitli. Açmak için `/c_unlock`."
        except discord.HTTPException as e:
            print("kilit hatasi:", type(e).__name__, e.code)
            yaz = "❌ Yapamadım. Botta **Rolleri Yönet** ve **Kanalları Yönet** izni var mı?"
    await i.followup.send(yaz)


@mod("c_lock", "Bu kanalı kilitler, kimse yazamaz")
async def c_lock(i: discord.Interaction):
    await _kilit(i, True)


@mod("c_unlock", "Bu kanalın kilidini açar, eski izinler geri gelir")
async def c_unlock(i: discord.Interaction):
    await _kilit(i, False)


@mod("kilitle", "Kanalı herkese yazmaya kapatır")
async def kilitle(i: discord.Interaction):
    await _kilit(i, True)


@mod("kilit-ac", "Kanalın kilidini açar")
async def kilit_ac(i: discord.Interaction):
    await _kilit(i, False)


@mod("rol-ver", "Rol verir", uye="Kim", rol="Hangi rol")
async def rol_ver(i: discord.Interaction, uye: discord.Member, rol: discord.Role):
    await uye.add_roles(rol, reason=f"{i.user}")
    await i.response.send_message(f"✅ {uye.display_name} kişisine **{rol.name}** verildi.", allowed_mentions=YOK)


@mod("rol-al", "Rolü geri alır", uye="Kim", rol="Hangi rol")
async def rol_al(i: discord.Interaction, uye: discord.Member, rol: discord.Role):
    await uye.remove_roles(rol, reason=f"{i.user}")
    await i.response.send_message(f"✅ {uye.display_name} kişisinden **{rol.name}** alındı.", allowed_mentions=YOK)


@mod("nick", "Takma ad değiştirir", uye="Kim", isim="Yeni isim (boş bırakırsan sıfırlar)")
async def nick(i: discord.Interaction, uye: discord.Member, isim: str = ""):
    await uye.edit(nick=isim or None, reason=f"{i.user}")
    await i.response.send_message("✅ Takma ad güncellendi.", ephemeral=True)


@mod("bilgi", "Kişi hakkında bilgi", uye="Kim")
async def bilgi(i: discord.Interaction, uye: discord.Member):
    roller = (", ".join(r.name for r in uye.roles[1:]) or "yok")[:500]
    katildi = discord.utils.format_dt(uye.joined_at, "D") if uye.joined_at else "?"
    await i.response.send_message(
        f"**{uye}** ({uye.id})\nHesap: {discord.utils.format_dt(uye.created_at, 'D')}\n"
        f"Katıldı: {katildi}\nRoller: {roller}\nUyarı: {len(UYARILAR.get((i.guild_id, uye.id), []))}",
        ephemeral=True, allowed_mentions=YOK)


@mod("link", "Link filtresini aç/kapat: tüm sunucu ya da tek kişi (yönetici bile)", islem="Ne yapılsın", kisi="Kişi ayarları için")
@app_commands.choices(islem=[
    app_commands.Choice(name="Sunucuda link filtresini aç", value="ac"),
    app_commands.Choice(name="Sunucuda link filtresini kapat (herkes atabilir)", value="kapat"),
    app_commands.Choice(name="Kişi link atabilsin", value="izin"),
    app_commands.Choice(name="Kişi link atamasın (yönetici bile)", value="yasak"),
    app_commands.Choice(name="Kişinin özel ayarını kaldır", value="normal"),
    app_commands.Choice(name="Durumu göster", value="durum")])
async def link_komutu(i: discord.Interaction, islem: app_commands.Choice[str], kisi: Optional[discord.Member] = None):
    await i.response.defer(ephemeral=True)
    v, g = islem.value, i.guild_id
    if v in ("izin", "yasak", "normal"):
        if kisi is None:
            return await i.followup.send("Kişiyi de seç: komutta **kisi** kutusunu doldur.", ephemeral=True)
        if v == "normal":
            AYAR["link_izin"].pop(f"{g}:{kisi.id}", None)
        else:
            AYAR["link_izin"][f"{g}:{kisi.id}"] = v == "izin"
        AYAR["link_sayac"].pop(f"{g}:{kisi.id}", None)
        yaz = {"izin": f"✅ {kisi.mention} artık link atabilir.", "yasak": f"🚫 {kisi.mention} artık link atamaz.",
               "normal": f"↩️ {kisi.mention} için özel ayar kalktı, rolüne göre davranırım."}[v]
    elif v == "durum":
        ozel = [f"{'✅' if x else '🚫'} <@{k.split(':')[1]}>" for k, x in AYAR["link_izin"].items() if k.startswith(f"{g}:")]
        yaz = f"Link filtresi: **{'kapalı' if g in AYAR['link_kapali'] else 'açık'}**\nKişi ayarları: " + (" ".join(ozel) or "yok")
        return await i.followup.send(yaz[:1900], ephemeral=True, allowed_mentions=YOK)
    else:
        AYAR["link_kapali"] = [x for x in AYAR["link_kapali"] if x != g] + ([g] if v == "kapat" else [])
        yaz = "✅ Link filtresi açık." if v == "ac" else "🔓 Link filtresi kapalı, herkes link atabilir. Özel yasak koyduğun kişiler yine atamaz."
    if not await ayar_kaydet():
        yaz += "\n⚠️ Kalıcı kaydedilemedi, bot yeniden başlarsa eski haline dönebilir."
    await i.followup.send(yaz, ephemeral=True, allowed_mentions=YOK)


@mod("bot-test", "Sadece yöneticilerin görebildiği bot test kanalını açar / gösterir")
async def bot_test(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    try:
        ch = await test_kanali(i.guild)
    except Exception as e:
        return await i.followup.send(f"❌ Kanal açılamadı ({type(e).__name__}). Botta Kanalları Yönet izni var mı?", ephemeral=True)
    await i.followup.send(f"✅ Test kanalı: {ch.mention} (sadece yöneticiler görebilir)", ephemeral=True)


# ---------------- gelenler-gidenler ----------------
GG_KILIT = asyncio.Lock()
KART_SIRA = asyncio.Semaphore(1)
ATILAN = {}  # (sunucu, kişi) -> (zaman, "banlandı"/"atıldı"): botun kendi /ban ve /kick'i


async def gg_kanali(g, zorla=False):
    """Herkesin gördüğü, sadece botun yazdığı kanal. Yoksa açar. Elle silindiyse /sunucu_kur yazılana kadar açılmaz."""
    async with GG_KILIT:
        kid = AYAR["gelen_giden"].get(str(g.id))
        ch = g.get_channel(kid) if kid else None
        if ch or (kid and not zorla):
            return ch
        ch = next((c for c in g.text_channels if sade_ad(c.name) in ("gelenlergidenler", "gelengiden")), None)
        if ch is None:
            bende = g.me.guild_permissions
            sec = lambda d: discord.PermissionOverwrite(**{k: v for k, v in d.items() if getattr(bende, k)})
            ow = {g.default_role: sec({"view_channel": True, "read_message_history": True, "send_messages": False,
                                       "send_messages_in_threads": False, "create_public_threads": False,
                                       "create_private_threads": False}),
                  g.me: sec({"view_channel": True, "send_messages": True, "attach_files": True, "read_message_history": True})}
            kat = next((c for c in g.categories if sade_ad(c.name) == "bilgi"), None)
            ch = await g.create_text_channel("gelenler-gidenler", overwrites=ow, category=kat,
                                             topic="Sunucuya girenler ve çıkanlar", reason="Gelen/giden kartları")
        AYAR["gelen_giden"][str(g.id)] = ch.id
        await ayar_kaydet()
        return ch


async def kart_dosyasi(tur, u, g, ek):
    import io
    import kart
    try:
        profil = await asyncio.wait_for(u.display_avatar.replace(size=256, format="png").read(), 15)
    except Exception as e:
        print("profil hatasi:", type(e).__name__)
        profil = None
    isim = kart.okunur(u.display_name) or kart.okunur(u.name, "Yeni üye")
    sunucu = kart.okunur(g.name)
    async with KART_SIRA:
        veri = await asyncio.to_thread(kart.kart_ciz, tur, isim, f"{sunucu}  •  {ek}" if sunucu else ek, profil, u.id)
    return discord.File(io.BytesIO(veri), filename=f"{tur}.png")


async def atilma_bul(g, uid):
    """Kişi banlandı/atıldıysa "banlandı"/"atıldı", kendi çıktıysa None."""
    simdi = discord.utils.utcnow()
    for _ in range(3):  # denetim kaydı birkaç saniye geç düşebiliyor
        await asyncio.sleep(2)
        z, durum = ATILAN.pop((g.id, uid), (0, None))
        if durum and time.time() - z < 60:
            return durum
        try:
            await g.fetch_ban(discord.Object(id=uid))
            return "banlandı"
        except discord.HTTPException:
            pass
        try:
            async for k in g.audit_logs(limit=10, action=discord.AuditLogAction.kick):
                if k.target and k.target.id == uid and k.created_at > simdi - datetime.timedelta(seconds=15):
                    return "atıldı"
        except discord.HTTPException as e:
            print("denetim kaydi okunamadi:", type(e).__name__)
            break
    return None


async def kart_at(g, u, tur, ek, yazi=None):
    """Kartı gelenler-gidenler kanalına atar, kanalı döndürür. Kanal yoksa ya da atılamadıysa None."""
    try:
        ch = await gg_kanali(g)
        if ch:
            await ch.send(yazi, file=await kart_dosyasi(tur, u, g, ek), allowed_mentions=discord.AllowedMentions(users=[u]))
        return ch
    except Exception as e:
        print("kart hatasi:", type(e).__name__, e)
        return None


@client.event
async def on_member_join(u):
    if u.bot or devre_disi(u.guild):
        return
    await kart_at(u.guild, u, "gelen", f"{u.guild.member_count}. üye", u.mention)


@client.event
async def on_raw_member_remove(p):
    g, u = client.get_guild(p.guild_id), p.user
    if g is None or u.bot or u.id == client.user.id or devre_disi(g):
        return
    durum = await atilma_bul(g, u.id)
    if durum:
        await kart_at(g, u, "atilan", durum)
    else:
        await kart_at(g, u, "giden", f"{g.member_count} kişi kaldık")


async def uye_izni_bekle():
    """Server Members Intent kapalıyken açıldıysak, ayar açılınca kendini yeniden başlatır."""
    while True:
        await asyncio.sleep(120)
        try:
            f = (await client.application_info()).flags
            if f.gateway_guild_members or f.gateway_guild_members_limited:
                print("Server Members Intent acilmis, yeniden baslatiliyor")
                os.execve(sys.executable, [sys.executable] + sys.argv, {k: v for k, v in os.environ.items() if k != "UYE_KAPALI"})
        except discord.HTTPException as e:
            print("intent kontrol hatasi:", type(e).__name__)


KART_YAZISI = re.compile(r"/?(?:kart(?: ?/? ?(?:test|dene))?|test ?/? ?kart)(?: (gelen|giden|ban|kick|atilan))?")


def kart_turu(metin):
    """'kart test', 'kart', 'test/kart', 'kart ban'... -> kart türü; başka mesajda None."""
    d = re.sub(r"<@[!&]?\d+>", " ", metin).translate(_TR).lower()
    x = KART_YAZISI.fullmatch(" ".join(d.split()))
    return {None: "gelen", "gelen": "gelen", "giden": "giden"}.get(x.group(1), "atilan") if x else None


def kart_eki(g, tur):
    return {"gelen": f"{g.member_count}. üye", "giden": f"{g.member_count} kişi kaldık", "atilan": "banlandı"}[tur]


@mod("kart", "Kendi profilinle deneme kartını gelenler-gidenler kanalına atar", tur="Hangi kart (boş = gelen)")
@app_commands.choices(tur=[app_commands.Choice(name="Gelen", value="gelen"), app_commands.Choice(name="Giden", value="giden"),
                           app_commands.Choice(name="Banlanan / atılan", value="atilan")])
async def kart_komutu(i: discord.Interaction, tur: Optional[app_commands.Choice[str]] = None):
    await i.response.defer(ephemeral=True)
    t = tur.value if tur else "gelen"
    ch = await kart_at(i.guild, i.user, t, kart_eki(i.guild, t), i.user.mention if t == "gelen" else None)
    yaz = f"✅ Kart atıldı: {ch.mention}" if ch else "❌ Atamadım. gelenler-gidenler kanalı silindiyse `/sunucu_kur` yaz, duruyorsa izinlerime bak."
    if not intents.members:
        yaz += "\n⚠️ Server Members Intent kapalı: giren/çıkanı göremiyorum."
    await i.followup.send(yaz, ephemeral=True)


# ---------------- /sunucu_kur ----------------
# (kategori, [(ad, tür, izin, konu, aynı sayılan adlar)])
# tür: yazi/ses - izin: acik = herkes yazar, oku = herkes okur sadece yöneticiler yazar, gizli = sadece yöneticiler görür
SUNUCU_PLANI = [
    ("📌 BİLGİ", [
        ("📜│kurallar", "yazi", "oku", "Sunucu kuralları", ("kurallar", "kural", "rules")),
        ("📢│duyurular", "yazi", "oku", "Duyurular", ("duyurular", "duyuru", "announcements")),
        ("youtube", "yazi", "oku", "Yeni videolar buraya düşer", ("youtube",)),
    ]),
    ("💬 SOHBET", [
        ("💬│sohbet", "yazi", "acik", "Genel sohbet", ("sohbet", "genelsohbet", "genel", "general", "chat")),
        ("📷│resim-video", "yazi", "acik", "Resim ve video paylaşımı", ("resimvideo", "resim", "resimler", "medya", "foto")),
        ("🤖│bot-komut", "yazi", "acik", "Bot komutları", ("botkomut", "botkomutlari", "botkomutlar", "komut", "komutlar")),
    ]),
    ("🎮 OYUN", [
        ("🎮│oyun-sohbet", "yazi", "acik", "Oyun muhabbeti", ("oyunsohbet", "oyun", "oyunlar")),
    ]),
    ("🔊 SES", [
        ("🔊 Sohbet 1", "ses", "acik", None, ("sohbet1", "sohbet", "genel", "general")),
        ("🔊 Sohbet 2", "ses", "acik", None, ("sohbet2",)),
        ("🎮 Oyun", "ses", "acik", None, ("oyun", "oyunodasi")),
    ]),
    ("🔒 YÖNETİM", [
        ("🔒│yönetici-sohbet", "yazi", "gizli", "Sadece yöneticiler görebilir", ("yoneticisohbet", "yonetici", "yetkilisohbet")),
    ]),
]
KURULUM_KILIT = asyncio.Lock()

_MOD_IZIN = ("view_audit_log", "manage_messages", "moderate_members", "kick_members", "manage_nicknames",
             "mute_members", "deafen_members", "move_members", "manage_threads")
# yüksekten düşüğe: (ad, renk, izinler, aynı sayılan adlar)
ROL_PLANI = [
    ("👑 Kurucu", 0xF1C40F, ("administrator",), ("kurucu", "owner", "sahip", "founder")),
    ("🛡️ Yönetici", 0xE74C3C, _MOD_IZIN + ("ban_members", "manage_guild", "manage_channels", "mention_everyone"),
     ("yonetici", "admin", "yoneticiler")),
    ("🔨 Moderatör", 0x3498DB, _MOD_IZIN, ("moderator", "mod", "moderatorler")),
]


async def rolleri_kur(g, neden):
    """Eksik yönetim rollerini açar ve sıraya koyar. Var olan rollerin izinlerini değiştirmez."""
    yeni, vardi, hata, ekip = [], [], [], []
    mevcut = await g.fetch_roles()
    bende = g.me.guild_permissions
    for ad, renk, izinler, adlar in ROL_PLANI:
        rol = next((r for a in adlar for r in mevcut if not r.managed and sade_ad(r.name) == a), None)
        if rol:
            vardi.append(rol)
        else:
            izin = discord.Permissions(**{k: True for k in izinler if getattr(bende, k)})  # bot sadece kendinde olanı verebilir
            try:
                rol = await g.create_role(name=ad, colour=discord.Colour(renk), permissions=izin, hoist=True, reason=neden)
                yeni.append(rol)
            except discord.HTTPException as e:
                print("rol hatasi:", ad, type(e).__name__, e.code)
                hata.append(ad)
        ekip.append(rol)
    if yeni:
        try:
            tepe = g.me.top_role.id
            sirali = sorted(await g.fetch_roles())
            sinir = next(n for n, r in enumerate(sirali) if r.id == tepe)
            alt = [r for r in sirali[:sinir] if not r.is_default() and r not in yeni]
            eski_yetkili = [r for r in yonetici_rolleri(g) if r in alt]
            ust = None
            for rol in ekip:
                if rol in yeni:
                    yer = alt.index(ust) if ust in alt else len(alt)
                    if rol is not ekip[0]:  # eski yetkili rollerin üstüne çıkma
                        yer = min([yer] + [alt.index(r) for r in eski_yetkili])
                    alt.insert(yer, rol)
                ust = rol or ust
            await g.edit_role_positions({r: n for n, r in enumerate(alt, 1)}, reason=neden)
        except (discord.HTTPException, StopIteration) as e:
            print("rol sirasi hatasi:", type(e).__name__)
            hata.append("rol sırası")
        for anahtar in (str(g.id), f"test:{g.id}"):  # botun kendi yönetici kanallarını yeni roller de görsün
            ch = g.get_channel(AYAR["kanal"].get(anahtar) or 0)
            for rol in yeni if ch else ():
                try:
                    await ch.set_permissions(rol, view_channel=True, send_messages=True, read_message_history=True, reason=neden)
                except discord.HTTPException as e:
                    print("kanal izni hatasi:", type(e).__name__, e.code)
                    hata.append(f"{rol.name} için {ch.name} izni")
    return yeni, vardi, hata


def kurallar_yazisi():
    return ("# 📜 Sunucu Kuralları\n"
            "**1.** Herkese saygılı ol; hakaret, ırkçılık ve kavga yasak.\n"
            f"**2.** Ağır küfür yasak: mesaj silinir, her {UYARI_SAYISI}. uyarıda {MUTE_DK} dakika susturulursun.\n"
            f"**3.** +18 / müstehcen içerik yasak: silinir, her {UYARI_SAYISI}. seferde {RESIM_MUTE_DK} dakika susturulursun.\n"
            "**4.** Spam ve flood yapma, boş yere kimseyi etiketleme.\n"
            f"**5.** Link ve reklam paylaşma; linkleri sadece yöneticiler ve moderatörler atabilir. 3. linkte {LINK_MUTE_DK} dakika susturulursun.\n"
            "**6.** Kimsenin kişisel bilgisini (isim, adres, numara, fotoğraf) paylaşma.\n"
            "**7.** Kanalları konusuna uygun kullan.\n"
            "**8.** Yöneticilerin uyarılarına uy; bir sorun olursa onlara yaz.\n\n"
            "Sunucuda kalan herkes bu kuralları kabul etmiş sayılır. İyi eğlenceler! 🎉")


def sade_ad(ad):
    """Emoji, tire ve Türkçe harf farkını yok sayar: '📜│Kurallar' -> 'kurallar'"""
    ad = ad.replace("İ", "i").replace("I", "i").lower().translate(str.maketrans("ıçğöşü", "icgosu"))
    return re.sub(r"[^a-z0-9]", "", ad)


def kurulum_izinleri(g, izin, ek_roller=()):
    if izin == "acik":
        return {}
    if izin == "gizli":
        herkes, yonetici = {"view_channel": False}, {"view_channel": True, "send_messages": True, "read_message_history": True}
    else:
        herkes = {"send_messages": False, "send_messages_in_threads": False,
                  "create_public_threads": False, "create_private_threads": False}
        yonetici = {"view_channel": True, **{k: True for k in herkes}}
    # Discord, botta olmayan bir izni kanala yazdırmaz; onları atla
    bende = g.me.guild_permissions
    sec = lambda d: discord.PermissionOverwrite(**{k: v for k, v in d.items() if getattr(bende, k)})
    ow = {g.default_role: sec(herkes), g.me: sec(yonetici)}
    for r in {*yonetici_rolleri(g), *ek_roller}:  # yeni roller henüz önbellekte olmayabilir
        p = r.permissions
        if izin == "gizli" or p.administrator or p.manage_guild or r.name in (ROL_PLANI[0][0], ROL_PLANI[1][0]):  # moderatör kurallara/duyurulara yazamaz
            ow[r] = sec(yonetici)
    sahip = g.get_member(OWNER_ID) if OWNER_ID else None
    if sahip:
        ow[sahip] = sec(yonetici)
    return ow


async def sunucuyu_kur(g, neden, ek_roller=()):
    """Eksik kanalları açar. Var olan hiçbir kanalı silmez, izinlerini değiştirmez."""
    yeni, vardi, hata = [], [], []
    kullanilan = set()  # aynı eski kanal iki farklı kanalın yerine sayılmasın
    for kat_ad, kanallar in SUNUCU_PLANI:
        kat = next((c for c in g.categories if sade_ad(c.name) == sade_ad(kat_ad)), None)
        for ad, tur, izin, konu, adlar in kanallar:
            havuz = g.voice_channels if tur == "ses" else g.text_channels
            ch = next((c for a in adlar for c in havuz if sade_ad(c.name) == a and c.id not in kullanilan), None)
            if ch:
                vardi.append(ch)
            else:
                try:
                    if kat is None:
                        kat = await g.create_category(kat_ad, reason=neden)
                    ow = kurulum_izinleri(g, izin, ek_roller)
                    if tur == "ses":
                        ch = await g.create_voice_channel(ad, category=kat, overwrites=ow, reason=neden)
                    else:
                        ch = await g.create_text_channel(ad, category=kat, overwrites=ow, topic=konu, reason=neden)
                    yeni.append(ch)
                except discord.HTTPException as e:
                    print("kurulum hatasi:", ad, type(e).__name__, e.code)
                    hata.append(ad)
                    continue
            kullanilan.add(ch.id)
            if adlar[0] == "kurallar":
                try:  # kanal boşsa kuralları yaz; doluysa dokunma
                    if not [m async for m in ch.history(limit=1)]:
                        await ch.send(kurallar_yazisi(), allowed_mentions=YOK)
                except discord.HTTPException as e:
                    print("kural yazma hatasi:", type(e).__name__, e.code)
                    hata.append("kurallar yazısı")
    return yeni, vardi, hata


@mod("sunucu_kur", "Sunucuyu kurar: roller, kurallar, sohbet, ses kanalları (var olanlara dokunmaz)")
async def sunucu_kur(i: discord.Interaction):
    await i.response.defer(ephemeral=True, thinking=True)
    if not i.guild.me.guild_permissions.manage_channels:
        return await i.followup.send("❌ Bende **Kanalları Yönet** izni yok. Bot rolüne bu izni verip tekrar dene.", ephemeral=True)
    if KURULUM_KILIT.locked():
        return await i.followup.send("⏳ Kurulum zaten sürüyor, biraz bekle.", ephemeral=True)
    async with KURULUM_KILIT:
        neden = f"{i.user}: /sunucu_kur"
        if i.guild.me.guild_permissions.manage_roles:
            r_yeni, r_vardi, r_hata = await rolleri_kur(i.guild, neden)
        else:
            r_yeni, r_vardi, r_hata = [], [], ["roller (bende Rolleri Yönet izni yok)"]
        kurucu = next((r for r in r_yeni if r.name == ROL_PLANI[0][0]), None)
        if kurucu and i.user.id == i.guild.owner_id:  # sadece gerçek sunucu sahibine verilir
            try:
                await i.user.add_roles(kurucu, reason=neden)
            except discord.HTTPException as e:
                print("kurucu verme hatasi:", type(e).__name__, e.code)
                r_hata.append("sana Kurucu rolü verme")
        yeni, vardi, hata = await sunucuyu_kur(i.guild, neden, r_yeni)
        hata = r_hata + hata
        try:
            onceki = AYAR["gelen_giden"].get(str(i.guild_id))
            gg = await gg_kanali(i.guild, zorla=True)
            (vardi if onceki == gg.id else yeni).append(gg)
        except discord.HTTPException as e:
            print("gelen-giden kanali hatasi:", type(e).__name__, e.code)
            hata.append("gelenler-gidenler")
    yaz = "✅ **Sunucu kuruldu!**\n" if not hata else "⚠️ **Kurulum eksik kaldı.**\n"
    if r_yeni:
        yaz += "Yeni roller: " + " ".join(r.mention for r in r_yeni) + "\n"
    if r_vardi:
        yaz += "Zaten olan roller: " + " ".join(r.mention for r in r_vardi) + "\n"
    if yeni:
        yaz += "Yeni açılanlar: " + " ".join(c.mention for c in yeni) + "\n"
    if vardi:
        yaz += "Zaten vardı, dokunmadım: " + " ".join(c.mention for c in vardi) + "\n"
    if hata:
        yaz += "Yapılamadı: " + ", ".join(hata) + " (izinlerimi kontrol edip tekrar `/sunucu_kur` yaz)\n"
    yaz += "Yeni açılan kurallar, duyurular ve youtube kanallarını herkes okur, sadece kurucu ve yöneticiler yazar."
    await i.followup.send(yaz[:1900], ephemeral=True, allowed_mentions=YOK)


@mod("sustur", "Botun sunucuda sohbetini kapatır/açar (filtreler çalışmaya devam eder)")
async def sustur_komut(i: discord.Interaction):
    AYAR["sustur"] = not (AYAR["sustur"] or AYAR["sus"])
    AYAR["sus"] = False
    await ayar_kaydet()
    if AYAR["sustur"]:
        await i.response.send_message("🔇 Susturuldum: sunucuda kimse benimle sohbet edemez. Filtreler çalışıyor, sana özelden yazabilirsin. Tekrar `/sustur` yazınca açılırım.", ephemeral=True)
    else:
        await i.response.send_message("🔊 Tekrar açıldım, sunucuda herkes benimle sohbet edebilir.", ephemeral=True)


@mod("devre_disi_kal", "Botu bu sunucuda kapatır: filtreler ve sohbet çalışmaz")
async def devre_disi_kal(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    tamam = await devre_uygula(i.guild, True)
    await i.followup.send("💤 Bu sunucuda devre dışıyım: küfür filtresi, resim filtresi ve sohbet kapalı. Açmak için `/devreye_gir`."
                          + ("" if tamam else "\n⚠️ Kalıcı kaydedilemedi, bot yeniden başlarsa geri açılabilir."), ephemeral=True)


@mod("devreye_gir", "Botu bu sunucuda tekrar açar")
async def devreye_gir(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    tamam = await devre_uygula(i.guild, False)
    await i.followup.send("✅ Tekrar devredeyim, filtreler çalışıyor."
                          + (" Sohbet hâlâ kapalı, açmak için beni etiketleyip 'konuş' yaz." if AYAR["sus"] or AYAR["sustur"] else "")
                          + ("" if tamam else "\n⚠️ Kalıcı kaydedilemedi, bot yeniden başlarsa tekrar kapanabilir."), ephemeral=True)


@mod("yardim", "Komut listesi")
async def yardim(i: discord.Interaction):
    await i.response.send_message(KOMUT_CEVABI, ephemeral=True)


_taradi = False


@client.event
async def on_ready():
    """Acilista sureli banlari Discord'daki ban sebeplerinden okuyup yeniden planlar."""
    global _taradi
    if _taradi:
        return
    _taradi = True
    print("uye izni:", "acik" if intents.members else "KAPALI")
    if not intents.members:
        t = asyncio.create_task(uye_izni_bekle())
        GOREVLER.add(t)
    for g in client.guilds:
        try:
            ch = await gg_kanali(g)
            print("gelen-giden kanali:", "hazir" if ch else "silinmis")
        except Exception as e:
            print("gelen-giden kanali acilamadi:", type(e).__name__)
        try:  # test kanalı hiç açılmadıysa aç; elle silindiyse /bot-test yazılana kadar açma
            if f"test:{g.id}" not in AYAR["kanal"]:
                await test_kanali(g)
        except Exception as e:
            print("test kanali acilamadi:", type(e).__name__)
    for g in client.guilds:
        try:
            async for b in g.bans(limit=None):
                m = BITIS.search(b.reason or "")
                if m:
                    ban_planla(g, b.user.id, int(m.group(1)))
        except Exception as e:
            print("ban tarama hatasi:", type(e).__name__)


async def filtreleri_bekle():
    """Filtre modelleri inince yükler; o zamana kadar kelime listesi filtresi ve komutlar çalışır."""
    while not hazir("filtre"):
        await asyncio.sleep(3)
    await asyncio.to_thread(lambda: (filtre_yukle(), resim_filtre_yukle()))  # sırayla: aynı anda import yarışı olmasın


@client.event
async def setup_hook():
    global OWNER_ID
    if not OWNER_ID:
        OWNER_ID = (await client.application_info()).owner.id
    await tree.sync()
    t = asyncio.create_task(filtreleri_bekle())
    GOREVLER.add(t)


try:
    client.run(os.environ["DISCORD_TOKEN"])
except discord.PrivilegedIntentsRequired:
    if os.environ.get("UYE_KAPALI") != "1":  # önce sadece üye iznini bırak, sohbet çalışmaya devam etsin
        print("Server Members Intent kapali, onsuz aciliyor")
        os.execve(sys.executable, [sys.executable] + sys.argv, {**os.environ, "UYE_KAPALI": "1"})
    print("Message Content Intent kapali, onsuz aciliyor")
    os.execve(sys.executable, [sys.executable] + sys.argv, {**os.environ, "MC_KAPALI": "1"})
