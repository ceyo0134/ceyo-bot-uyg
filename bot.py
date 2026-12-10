import os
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


@client.event
async def on_message(m):
    if m.guild or m.author.bot or m.author.id == OWNER_ID:
        return
    owner = await client.fetch_user(OWNER_ID)
    await owner.send(f"📩 {m.author.id} {m.author.name}\n{m.content[:1800]}",
                     allowed_mentions=discord.AllowedMentions.none())


@client.event
async def setup_hook():
    global OWNER_ID
    if not OWNER_ID:
        OWNER_ID = (await client.application_info()).owner.id
    await tree.sync()


client.run(os.environ["DISCORD_TOKEN"])
