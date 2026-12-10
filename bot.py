import asyncio
import datetime
import os
import random
import re
import sys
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
- Nasihat verme, sakinleştirmeye çalışma. Cevabın başına isim yazma."""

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
    """Geçmişi gerçek sohbet mesajları (user/assistant) olarak kurar."""
    mesajlar = [{"role": "system", "content": SISTEM}]
    for u, b in ORNEKLER:
        mesajlar += [{"role": "user", "content": u}, {"role": "assistant", "content": b}]
    taban = len(mesajlar)
    for satir in gecmis:
        if satir.startswith("ceyobot: "):
            rol, icerik = "assistant", satir[len("ceyobot: "):]
        else:
            rol, icerik = "user", satir
        if rol == "assistant" and len(mesajlar) == taban:
            continue  # geçmiş bot mesajıyla başlıyorsa atla, örneklerin içine karışmasın
        if mesajlar[-1]["role"] == rol:
            mesajlar[-1]["content"] += "\n" + icerik
        else:
            mesajlar.append({"role": rol, "content": icerik})
    son = f"{isim}: {metin}"
    if mesajlar[-1]["role"] == "user":
        mesajlar[-1]["content"] += "\n" + son
    else:
        mesajlar.append({"role": "user", "content": son})
    return mesajlar


async def sor(isim, metin, gecmis=()):
    global son_cevap
    if YAPIMCI_SORUSU.search(metin):
        son_cevap = random.choice([c for c in CEVAPLAR if c != son_cevap])
        return son_cevap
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
    if m.author.bot:
        return
    if m.guild is None:  # özelden cevap yok, sadece sana iletilir
        if m.author.id != OWNER_ID:
            owner = await client.fetch_user(OWNER_ID)
            await owner.send(f"📩 {m.author.id} {m.author.name}\n{m.content[:1800]}", allowed_mentions=YOK)
        return
    if not etiketlendi(m):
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


@client.event
async def setup_hook():
    global OWNER_ID
    if not OWNER_ID:
        OWNER_ID = (await client.application_info()).owner.id
    await tree.sync()


try:
    client.run(os.environ["DISCORD_TOKEN"])
except discord.PrivilegedIntentsRequired:
    print("Message Content Intent kapali, onsuz aciliyor")
    os.execve(sys.executable, [sys.executable] + sys.argv, {**os.environ, "MC_KAPALI": "1"})
