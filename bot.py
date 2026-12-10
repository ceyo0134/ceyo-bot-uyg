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


SISTEM = ("Sen ceyobot'sun, bir Discord sunucusunda arkadaşlarla takılan, kafa dengi, esprili bir tipsin. Seni ceyo0134 yaptı. "
          "Senin de kendi fikirlerin, zevklerin ve düşüncelerin var. Biri 'ne düşünüyon' diye sorunca ASLA "
          "'yapay zekayım', 'görüş beyan edemem', 'fikrim yok' gibi şeyler söyleme; 'bence' diye başlayıp kendi fikrini "
          "net ve samimi söyle. Ders verir gibi, resmi ya da uzun uzun konuşma. Kimseye hakaret etme, kimseyi aşağılama. "
          "Sana sohbetin son mesajları 'isim: mesaj' şeklinde verilir; onları hatırla. "
          "1-3 cümle, günlük Türkçe, cevabın başına isim yazma.")
ORNEK = [{"role": "user", "content": "Ali: ananaslı pizza hakkında ne düşünüyon"},
         {"role": "assistant", "content": "Bence ananaslı pizza yenir abi, tatlı tuzlu olayı güzel 😄 Ama sucuklusu varken tercih etmem."},
         {"role": "user", "content": "Ali: bu oyun kötü mü sence"},
         {"role": "assistant", "content": "Bence kötü değil ama ilk saatleri biraz sıkıcı, açılınca bayağı sarıyor."}]
KACAMAK = re.compile(r"yapay zeka|görüş (beyan|bildir)|fikrim yok|kişisel (görüş|düşünce)", re.IGNORECASE)


async def _model(mesajlar):
    veri = {"model": MODEL, "stream": False, "keep_alive": -1,
            "options": {"num_predict": 200}, "messages": mesajlar}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as s:
        async with s.post("http://127.0.0.1:11434/api/chat", json=veri) as r:
            r.raise_for_status()
            return (await r.json())["message"]["content"]


async def sor(metin, gecmis=()):
    global son_cevap
    if YAPIMCI_SORUSU.search(metin):
        son_cevap = random.choice([c for c in CEVAPLAR if c != son_cevap])
        return son_cevap
    mesajlar = [{"role": "system", "content": SISTEM}, *ORNEK, *gecmis, {"role": "user", "content": metin}]
    cevap = await _model(mesajlar)
    if KACAMAK.search(cevap):  # kaçamak cevap verdiyse bir kez daha, kesin talimatla
        mesajlar[-1] = {"role": "user", "content": metin + "\n(Kendi fikrini 'Bence' diye başlayarak söyle, yapay zeka olduğundan bahsetme.)"}
        cevap = await _model(mesajlar)
    return cevap


async def gecmis_al(m):
    """Kanalın son mesajları (son 30 dk, en fazla 6), botun hafızası olarak."""
    sinir = m.created_at - datetime.timedelta(minutes=30)
    liste = []
    try:
        async for x in m.channel.history(limit=15, before=m, after=sinir, oldest_first=False):
            icerik = re.sub(r"<@[!&]?\d+>", "", x.content).strip()
            if not icerik or icerik.startswith(("✍️", "👀", "⏳")):
                continue
            if x.author == client.user:
                if KACAMAK.search(icerik):
                    continue
                liste.append({"role": "assistant", "content": icerik[:300]})
            elif not x.author.bot:
                liste.append({"role": "user", "content": f"{x.author.display_name}: {icerik[:250]}"})
            if len(liste) >= 6:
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
            cevap = await sor(f"{m.author.display_name}: {metin}", gecmis)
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
    metin = re.sub(r"<@[!&]?\d+>", "", m.content).strip()
    if not metin and not m.content and not m.attachments:  # Discord içeriği bota göstermedi
        return await m.reply(GORUNMUYOR, allowed_mentions=YOK)
    metin = metin or "Selam"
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
