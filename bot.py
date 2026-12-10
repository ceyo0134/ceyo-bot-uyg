import asyncio
import os
import random
import re
import aiohttp
import discord
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()
OWNER_ID = int(os.environ.get("OWNER_ID") or 0)

client = discord.Client(intents=discord.Intents.default())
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


async def sor(metin):
    global son_cevap
    if YAPIMCI_SORUSU.search(metin):
        son_cevap = random.choice([c for c in CEVAPLAR if c != son_cevap])
        return son_cevap
    veri = {"model": MODEL, "stream": False, "keep_alive": -1,
            "options": {"num_predict": 300},
            "messages": [{"role": "system", "content": "Sen ceyobot'sun. Seni ceyo0134 yaptı. Kısa, samimi ve Türkçe cevap ver."},
                         {"role": "user", "content": metin}]}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as s:
        async with s.post("http://127.0.0.1:11434/api/chat", json=veri) as r:
            r.raise_for_status()
            return (await r.json())["message"]["content"]


BEKLE = "✍️ **Şu an yazıyor...**\nMesajınız yazdığınız uzunluğa göre cevap süresi uzayacak."
MESGUL = "✍️ **Şu an yazıyor, bekle...** Cevabı bitince tekrar etiketle."
YOK = discord.AllowedMentions.none()


async def cevapla(m, metin):
    durum = await m.reply(BEKLE, allowed_mentions=YOK)
    async with m.channel.typing():
        try:
            cevap = await sor(metin)
        except Exception as e:
            print("model hatasi:", type(e).__name__)
            cevap = "Model şu an cevap veremedi."
    await durum.edit(content=cevap[:2000] or "...", allowed_mentions=YOK)


@client.event
async def on_message(m):
    if m.author.bot:
        return
    dm = m.guild is None
    if not dm and client.user not in m.mentions:
        return
    if dm and m.author.id != OWNER_ID:  # gelen DM'ler yine sana iletilir (panel listesi için)
        try:
            owner = await client.fetch_user(OWNER_ID)
            await owner.send(f"📩 {m.author.id} {m.author.name}\n{m.content[:1800]}", allowed_mentions=YOK)
        except Exception as e:
            print("iletme hatasi:", type(e).__name__)
    metin = m.content.replace(f"<@{client.user.id}>", "").strip() or "Selam"
    if m.author.name == ONCELIKLI:
        async with kilit:  # reddedilmez, sıradaki ilk o; 2 sn bekleme yok
            await cevapla(m, metin)
        return
    if kilit.locked():
        await m.reply(MESGUL, allowed_mentions=YOK, delete_after=8)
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


client.run(os.environ["DISCORD_TOKEN"])
