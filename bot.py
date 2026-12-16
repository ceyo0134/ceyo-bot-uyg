import asyncio
import datetime
import json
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

intents = discord.Intents.default()
intents.message_content = os.environ.get("MC_KAPALI") != "1"  # Developer Portal'da açık değilse otomatik kapanır
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)


class Panel(discord.ui.View):
    async def interaction_check(self, i):
        return i.user.id == OWNER_ID

    @discord.ui.button(label="Ping")
    async def ping(self, i, button):
        await i.response.send_message(f"{round(client.latency * 1000)} ms", ephemeral=True)

    @discord.ui.button(label="Sesteki süreler")
    async def sesteki(self, i, button):
        simdi = time.time()
        satirlar = [f"{g.name}: <@{uid}> — {sure_metni(simdi - e['join'])}"
                    for g in client.guilds for uid, e in SES.get(str(g.id), {}).items() if e["join"]]
        await i.response.send_message("\n".join(satirlar[:40]) or "Şu an seste kimse yok.",
                                      ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@tree.command(name="panel", description="Panel")
@app_commands.allowed_installs(guilds=False, users=True)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
async def panel(i: discord.Interaction):
    if i.user.id != OWNER_ID:
        return await i.response.send_message("Yetkin yok.", ephemeral=True)
    await i.response.send_message("ceyobot paneli", view=Panel(), ephemeral=True)


kilit = asyncio.Lock()
MODEL = "aya-expanse:8b"
ONCELIKLI = "ceyo0134_yt"  # bu kullanici sira beklemez

YAPIMCI_SORUSU = re.compile(
    r"(kim(in)?\b.*\b(yapt|yapm|üret|geliştir|kodla|yarat|tasarla))|((yapt|üret|geliştir|kodla|yarat)\w*\s+kim)"
    r"|(sahibin|yapımcın|yaratıcın|geliştiricin|kurucun)", re.IGNORECASE)
CEVAPLAR = ["Beni ceyo0134 yaptı.", "Yapımcım ceyo0134 😎", "ceyo0134'ün elinden çıktım.",
            "Tabii ki ceyo0134!", "Arkamdaki isim: ceyo0134.", "ceyo0134 kurdu beni, buradayım.",
            "Patron belli: ceyo0134.", "Beni hayata geçiren ceyo0134."]
son_cevap = ""
KOMUT_SORUSU = re.compile(r"komut|ne yapabil|neler yapabil", re.IGNORECASE)
KOMUT_CEVABI = (f"Komutlarım: /mute, /unmute, /kick, /ban (süreli de olur), /unban, /temizle, /uyari, /uyarilar, "
                f"/uyari-sifirla, /yavaslat, /kilitle, /kilit-ac, /rol-ver, /rol-al, /nick, /bilgi. "
                f"Bunları sadece {ONCELIKLI} kullanabilir. Ağır küfürleri de silip uyarıyorum.")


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
    veri = {"model": MODEL, "stream": False, "keep_alive": -1,
            "options": {"num_predict": 120, "temperature": sicaklik, "top_p": 0.9,
                        "repeat_penalty": 1.15, "num_ctx": 4096},
            "messages": mesajlar}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as s:
        async with s.post("http://127.0.0.1:11434/api/chat", json=veri) as r:
            r.raise_for_status()
            d = await r.json()
            return d["message"]["content"], d.get("done_reason") == "length"


def mesaj_kur(isim, metin, gecmis):
    """Geçmişi sadece bilgi olarak verir; cevap yalnızca son mesaja verilir."""
    mesajlar = [{"role": "system", "content": SISTEM}]
    for u, b in ORNEKLER:
        mesajlar += [{"role": "user", "content": u}, {"role": "assistant", "content": b}]
    son = f"Şimdi sana yazan {isim}: {metin}"
    if gecmis:
        dokum = "\n".join(gecmis)
        icerik = (f"[Önceki sohbet, sadece bilgi için. Bunlara cevap verme:]\n{dokum}\n\n"
                  f"[Cevap vereceğin SON mesaj:]\n{son}")
    else:
        icerik = son
    mesajlar.append({"role": "user", "content": icerik})
    return mesajlar


async def sor(isim, metin, gecmis=()):
    global son_cevap
    if YAPIMCI_SORUSU.search(metin):
        son_cevap = random.choice([c for c in CEVAPLAR if c != son_cevap])
        return son_cevap
    if KOMUT_SORUSU.search(metin):
        return KOMUT_CEVABI
    mesajlar = mesaj_kur(isim, metin, gecmis)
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
        if IPUCLARI[sebep] not in ipuclari:
            ipuclari.append(IPUCLARI[sebep])
        mesajlar[-1]["content"] = temel + "\n(" + " ".join(ipuclari) + ")"
    if sebep in YUMUSAK:
        return kirp(emoji_sinirla(cevap).replace("!", "."), False, 1)
    return random.choice(YEDEK)


async def gecmis_al(m):
    """Kanalın son 10 mesajı (son 6 saat), konuşma dökümü olarak."""
    sinir = max(m.created_at - datetime.timedelta(hours=6), BASLANGIC)
    liste = []
    try:
        async for x in m.channel.history(limit=25, before=m, after=sinir, oldest_first=False):
            icerik = temizle(x.content)
            if not icerik or icerik.startswith(("✍️", "👀", "⏳")):
                continue
            if x.author == client.user:
                if kotu_mu(icerik):
                    continue
                liste.append(f"ceyobot: {icerik[:300]}")
            elif not x.author.bot:
                liste.append(f"{x.author.display_name}: {icerik[:250]}")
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


async def cevapla(m, metin):
    gecmis = await gecmis_al(m)
    durum = await m.reply(BEKLE, allowed_mentions=YOK)
    async with m.channel.typing():
        try:
            cevap = await sor(m.author.display_name, metin, gecmis)
        except Exception as e:
            print("model hatasi:", type(e).__name__)
            cevap = "Model şu an cevap veremedi."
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
    if m.guild is None:  # özelden cevap yok, sadece sana iletilir
        if m.author.id != OWNER_ID:
            owner = await client.fetch_user(OWNER_ID)
            await owner.send(f"📩 {m.author.id} {m.author.name}\n{m.content[:1800]}", allowed_mentions=YOK)
        return
    if kufur_mu(m.content):
        return await kufur_tepki(m)
    if not etiketlendi(m):
        return
    if os.path.exists("sustur"):  # manuel mod: sadece "yazıyor" gösterir, cevap elle gönderilir
        if m.channel.id not in BEKLEYEN:
            BEKLEYEN[m.channel.id] = None
            BEKLEYEN[m.channel.id] = await m.reply(BEKLE, allowed_mentions=YOK)
        return
    metin = temizle(m.content)
    if not metin:
        if m.attachments or m.stickers or MEDYA.search(m.content):
            return  # sadece video/ses/resim varsa bota gitmez, cevap da yok
        if not m.content:  # Discord içeriği bota göstermedi
            return await m.reply(GORUNMUYOR, allowed_mentions=YOK)
        metin = "Selam"
    if m.author.name == ONCELIKLI:
        if kilit.locked():
            await m.reply(SIRADA, allowed_mentions=YOK, delete_after=15)
        async with kilit:  # reddedilmez, sıradaki ilk o
            await cevapla(m, metin)
        return
    if kilit.locked():
        await m.reply(MESGUL, allowed_mentions=YOK, delete_after=15)
        return  # yazarken gelenler alınmaz
    async with kilit:
        try:
            await cevapla(m, metin)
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


def kufur_mu(metin):
    if not metin:
        return False
    dotlu = metin.replace("İ", "i").lower().translate(_LEET)
    return bool(KUFUR.search(metin.translate(_TR).lower().translate(_LEET)) or DOTLU.search(dotlu))


async def kufur_tepki(m):
    try:
        await m.delete()
    except Exception as e:
        print("silme hatasi:", type(e).__name__)
    try:
        await m.channel.send(f"{m.author.mention} küfür etme, mesajın silindi.",
                             allowed_mentions=discord.AllowedMentions(users=[m.author]), delete_after=10)
    except Exception as e:
        print("uyari hatasi:", type(e).__name__)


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


async def _kilit(i, kilitli):
    rol = i.guild.default_role
    ow = i.channel.overwrites_for(rol)
    ow.send_messages = False if kilitli else None
    await i.channel.set_permissions(rol, overwrite=ow, reason=f"{i.user}")
    await i.response.send_message("🔒 Kanal kilitlendi." if kilitli else "🔓 Kanal açıldı.")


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


@mod("yardim", "Komut listesi")
async def yardim(i: discord.Interaction):
    await i.response.send_message(KOMUT_CEVABI, ephemeral=True)


# ---------------- Ses suresi takibi ----------------
# Seste kalan herkes icin:
#  - her dakika "X dakika kaldı" rolu (eskisi silinir) + ses kanalina etiketsiz "isim seste X kaldı" mesaji
#  - her tam saat "X saat kaldı" rolu (eskisi silinir) + kanalda etiketleyerek duyuru + DM
#  - sesten cikinca toplam sure DM ile, dakika rolu silinir
# Roller ve kanal yoksa olusturulur. Durum dosyaya yazilir, yeniden baslatmada kaybolmaz.
SES_DOSYA = os.environ.get("SES_DOSYA", "ses_durumu.json")
SES_KANAL = "ses-süreleri"
SAAT_ROL = " saat kaldı"
DAKIKA_ROL = " dakika kaldı"
SES = {}  # {"guild_id": {"user_id": {"join": unix_ts|None, "awarded": saat, "dk": dakika}}}


def ses_yukle():
    global SES
    try:
        with open(SES_DOSYA) as f:
            SES = json.load(f)
    except (FileNotFoundError, ValueError):
        SES = {}


def ses_kaydet():
    try:
        with open(SES_DOSYA + ".tmp", "w") as f:
            json.dump(SES, f)
        os.replace(SES_DOSYA + ".tmp", SES_DOSYA)
    except OSError as e:
        print("ses kayit hatasi:", e)


def ses_kayit(gid, uid):
    return SES.setdefault(str(gid), {}).setdefault(str(uid), {"join": None, "awarded": 0, "dk": 0})


def oturum_bitir(e, simdi=None):
    e["join"], e["awarded"], e["dk"] = simdi, 0, 0


def sure_metni(saniye):
    h, kalan = divmod(int(saniye), 3600)
    d, s = divmod(kalan, 60)
    if h:
        return f"{h} saat {d} dakika" if d else f"{h} saat"
    if d:
        return f"{d} dakika {s} saniye"
    return f"{s} saniye"


async def dm_at(uye, metin):
    try:
        await uye.send(metin)
    except discord.HTTPException:
        pass  # DM kapali


def _rol_turu(rol, ek):
    return rol.name.endswith(ek) and rol.name[: -len(ek)].isdigit()


async def rol_ayarla(uye, ek, sayi):
    """'<sayi><ek>' rolunu verir (yoksa olusturur), ayni turdeki eski rolleri siler. sayi=None: sadece siler."""
    rol = None
    if sayi is not None:
        ad = f"{sayi}{ek}"
        rol = discord.utils.get(uye.guild.roles, name=ad)
        if rol is None:
            rol = await uye.guild.create_role(name=ad, reason="Seste kalma suresi")
    eski = [r for r in uye.roles if _rol_turu(r, ek) and r != rol]
    if eski:
        await uye.remove_roles(*eski, reason="Ses suresi rolu yenilendi")
    if rol is not None and rol not in uye.roles:
        await uye.add_roles(rol, reason="Seste kalma suresi")


_KANALLAR = {}


async def ses_kanali(g):
    """Bot'un ses sureleri kanalini bulur, yoksa (sadece bot yazabilir sekilde) olusturur."""
    k = g.get_channel(_KANALLAR.get(g.id, 0)) or discord.utils.get(g.text_channels, name=SES_KANAL)
    if k is None:
        try:
            k = await g.create_text_channel(SES_KANAL, reason="Ses sureleri", overwrites={
                g.default_role: discord.PermissionOverwrite(send_messages=False),
                g.me: discord.PermissionOverwrite(send_messages=True, view_channel=True),
            })
        except discord.HTTPException as h:
            print(f"[{g.name}] kanal acilamadi: {h}")
            return None
    _KANALLAR[g.id] = k.id
    return k


async def kanala_yaz(g, metin, etiket=None):
    k = await ses_kanali(g)
    if k is None:
        return
    izin = discord.AllowedMentions(users=[etiket]) if etiket else discord.AllowedMentions.none()
    try:
        await k.send(metin, allowed_mentions=izin)
    except discord.HTTPException as h:
        print(f"[{g.name}] kanala yazilamadi: {h}")


async def _guvenli(is_, g):
    try:
        await is_
    except discord.Forbidden:
        print(f"[{g.name}] yetki yok (Rolleri Yonet / Kanallari Yonet gerekli)")
    except discord.HTTPException as h:
        print(f"[{g.name}] rol hatasi: {h}")


def ses_esitle():
    """Acilista: seste olanlari takibe al, seste olmayanlarin oturumunu bitir."""
    simdi = time.time()
    seste = set()
    for g in client.guilds:
        for k in g.voice_channels + g.stage_channels:
            for u in k.members:
                if u.bot:
                    continue
                seste.add((str(g.id), str(u.id)))
                e = ses_kayit(g.id, u.id)
                if e.get("join") is None:
                    oturum_bitir(e, simdi)
    for gid, kisiler in SES.items():
        for uid, e in kisiler.items():
            if (gid, uid) not in seste:
                oturum_bitir(e)
    ses_kaydet()


@client.event
async def on_voice_state_update(uye, once, sonra):
    if uye.bot:
        return
    e = ses_kayit(uye.guild.id, uye.id)
    if once.channel is None and sonra.channel is not None:
        oturum_bitir(e, time.time())
        ses_kaydet()
    elif sonra.channel is None:
        giris = e.get("join")
        oturum_bitir(e)
        ses_kaydet()
        await _guvenli(rol_ayarla(uye, DAKIKA_ROL, None), uye.guild)
        if giris is not None:
            await dm_at(uye, f"**{uye.guild.name}** sunucusunda sesten çıktın. "
                             f"Toplam **{sure_metni(time.time() - giris)}** seste kaldın. 👋")


async def ses_kontrol_uye(g, uid, e, simdi):
    toplam_dk = int((simdi - e["join"]) // 60)
    if toplam_dk < 1 or toplam_dk <= e.get("dk", 0):
        return
    e["dk"] = toplam_dk
    uye = g.get_member(int(uid))
    if uye is None:
        try:
            uye = await g.fetch_member(int(uid))
        except discord.HTTPException:
            return
    saat, dk = divmod(toplam_dk, 60)
    if saat > e.get("awarded", 0):  # yeni bir tam saat
        e["awarded"] = saat
        await _guvenli(rol_ayarla(uye, SAAT_ROL, saat), g)
        await kanala_yaz(g, f"🎉 {uye.mention} seste **{saat} saat** kaldı, **{saat}{SAAT_ROL}** rolünü aldın!",
                         etiket=uye)
        await dm_at(uye, f"**{g.name}** sunucusunda seste **{saat} saat** kaldın! 🎧")
    if dk:
        await _guvenli(rol_ayarla(uye, DAKIKA_ROL, dk), g)
        sure = f"{saat} saat {dk} dakika" if saat else f"{dk} dakika"
        await kanala_yaz(g, f"{uye.display_name} seste {sure} kaldı")
    else:
        await _guvenli(rol_ayarla(uye, DAKIKA_ROL, None), g)


async def ses_dongusu():
    while True:
        try:
            simdi = time.time()
            for g in client.guilds:
                for uid, e in list(SES.get(str(g.id), {}).items()):
                    if e.get("join") is not None:
                        await ses_kontrol_uye(g, uid, e, simdi)
            ses_kaydet()
        except Exception as h:
            print("ses dongusu hatasi:", type(h).__name__, h)
        await asyncio.sleep(15)


_ses_basladi = False
_taradi = False


@client.event
async def on_ready():
    """Acilista sureli banlari Discord'daki ban sebeplerinden okuyup yeniden planlar."""
    global _taradi, _ses_basladi
    ses_esitle()
    if not _ses_basladi:
        _ses_basladi = True
        asyncio.create_task(ses_dongusu())
    if _taradi:
        return
    _taradi = True
    for g in client.guilds:
        try:
            async for b in g.bans(limit=None):
                m = BITIS.search(b.reason or "")
                if m:
                    ban_planla(g, b.user.id, int(m.group(1)))
        except Exception as e:
            print("ban tarama hatasi:", type(e).__name__)


@client.event
async def setup_hook():
    global OWNER_ID
    if not OWNER_ID:
        OWNER_ID = (await client.application_info()).owner.id
    ses_yukle()
    await tree.sync()


try:
    client.run(os.environ["DISCORD_TOKEN"])
except discord.PrivilegedIntentsRequired:
    print("Message Content Intent kapali, onsuz aciliyor")
    os.execve(sys.executable, [sys.executable] + sys.argv, {**os.environ, "MC_KAPALI": "1"})
