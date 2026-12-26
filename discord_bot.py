"""Discord-бот: модерация и приветствие."""
import os
from datetime import timedelta

import discord
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.environ["DISCORD_TOKEN"]

intents = discord.Intents.default()
intents.members = True  # включите Server Members Intent на портале разработчика


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        await self.tree.sync()


bot = Bot()


@bot.event
async def on_member_join(member):
    channel = member.guild.system_channel
    if channel:
        await channel.send(f"👋 Добро пожаловать, {member.mention}!")


def can_punish(interaction, member):
    """Нельзя наказывать владельца и тех, чья роль не ниже вашей."""
    owner = interaction.guild.owner_id
    if member.id == owner:
        return False
    return interaction.user.id == owner or member.top_role < interaction.user.top_role


@bot.tree.command(description="Проверить бота")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(f"Понг! {round(bot.latency * 1000)} мс")


@bot.tree.command(description="Забанить участника")
@app_commands.guild_only()
@app_commands.default_permissions(ban_members=True)
async def ban(interaction: discord.Interaction, member: discord.Member, reason: str = "без причины"):
    if not can_punish(interaction, member):
        await interaction.response.send_message("Недостаточно прав.", ephemeral=True)
        return
    await member.ban(reason=reason)
    await interaction.response.send_message(f"⛔ {member} забанен: {reason}")


@bot.tree.command(description="Исключить участника")
@app_commands.guild_only()
@app_commands.default_permissions(kick_members=True)
async def kick(interaction: discord.Interaction, member: discord.Member, reason: str = "без причины"):
    if not can_punish(interaction, member):
        await interaction.response.send_message("Недостаточно прав.", ephemeral=True)
        return
    await member.kick(reason=reason)
    await interaction.response.send_message(f"👢 {member} исключён: {reason}")


@bot.tree.command(description="Мут на несколько минут")
@app_commands.guild_only()
@app_commands.default_permissions(moderate_members=True)
async def mute(interaction: discord.Interaction, member: discord.Member,
               minutes: app_commands.Range[int, 1, 40320]):
    if not can_punish(interaction, member):
        await interaction.response.send_message("Недостаточно прав.", ephemeral=True)
        return
    await member.timeout(timedelta(minutes=minutes))
    await interaction.response.send_message(f"🔇 {member}: мут на {minutes} мин.")


@bot.tree.command(description="Снять мут")
@app_commands.guild_only()
@app_commands.default_permissions(moderate_members=True)
async def unmute(interaction: discord.Interaction, member: discord.Member):
    if not can_punish(interaction, member):
        await interaction.response.send_message("Недостаточно прав.", ephemeral=True)
        return
    await member.timeout(None)
    await interaction.response.send_message(f"🔊 {member} снова может писать.")


@bot.tree.command(description="Удалить последние сообщения")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
async def clear(interaction: discord.Interaction, count: app_commands.Range[int, 1, 100]):
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=count)
    await interaction.followup.send(f"Удалено: {len(deleted)}", ephemeral=True)


@bot.tree.error
async def on_error(interaction: discord.Interaction, error):
    print("Ошибка:", error)
    text = "Не получилось. Проверьте права и место роли бота."
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True)
    else:
        await interaction.response.send_message(text, ephemeral=True)


bot.run(TOKEN)
