"""Discord-бот: модерация и приветствие."""
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.environ["DISCORD_TOKEN"]

DATA_FILE = Path(__file__).with_name("data.json")
data = {"money": {}, "daily": {}, "pools": {}}
if DATA_FILE.exists():
    data.update(json.loads(DATA_FILE.read_text("utf-8")))


def save():
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False), "utf-8")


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
    await interaction.response.defer()
    await member.ban(reason=reason)
    text = f"⛔ {member} забанен: {reason}"
    _, pool = find_pool(interaction.guild_id)
    if pool:  # тот же бан на остальных серверах пула
        done = 0
        for guild_id in pool["guilds"]:
            guild = bot.get_guild(guild_id)
            if not guild or guild_id == interaction.guild_id:
                continue
            try:
                await guild.ban(member, reason=f"Пул банов, {interaction.guild.name}: {reason}"[:500])
                done += 1
            except discord.HTTPException as e:
                print("Пул банов:", guild.name, e)
        text += f"\nЗабанен ещё на серверах пула: {done}"
    await interaction.followup.send(text)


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


@bot.tree.command(description="Информация о боте")
async def about(interaction: discord.Interaction):
    await interaction.response.send_message(
        f"🤖 **{bot.user.name}**: бот модерации. Серверов: {len(bot.guilds)}. "
        f"Задержка: {round(bot.latency * 1000)} мс.")


@bot.tree.command(description="Посмотреть аватар участника")
async def avatar(interaction: discord.Interaction, member: discord.User | None = None):
    member = member or interaction.user
    embed = discord.Embed(title=f"Аватар {member.display_name}")
    embed.set_image(url=member.display_avatar.url)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(description="Предложить идею")
@app_commands.guild_only()
async def idea(interaction: discord.Interaction, text: app_commands.Range[str, 1, 1000]):
    embed = discord.Embed(title="💡 Идея", description=text, color=discord.Color.yellow())
    embed.set_footer(text=f"Автор: {interaction.user.display_name}")
    await interaction.response.send_message(embed=embed)
    message = await interaction.original_response()
    await interaction.followup.send(f"ID идеи: `{message.id}`", ephemeral=True)
    await message.add_reaction("👍")
    await message.add_reaction("👎")


@bot.tree.command(description="Принять идею (ID сообщения из этого канала)")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
async def accept(interaction: discord.Interaction, message_id: str):
    message = None
    if message_id.isdecimal():
        try:
            message = await interaction.channel.fetch_message(int(message_id))
        except discord.NotFound:
            pass
    if (not message or message.author.id != bot.user.id or not message.embeds
            or message.embeds[0].title != "💡 Идея"):
        await interaction.response.send_message("Идея с таким ID не найдена.", ephemeral=True)
        return
    embed = message.embeds[0]
    embed.title = "✅ Идея принята"
    embed.color = discord.Color.green()
    await message.edit(embed=embed)
    await interaction.response.send_message("Принято!", ephemeral=True)


def find_pool(guild_id):
    for name, pool in data["pools"].items():
        if guild_id in pool["guilds"]:
            return name, pool
    return None, None


@bot.tree.command(description="Посмотреть свой баланс")
@app_commands.guild_only()
async def balance(interaction: discord.Interaction):
    amount = data["money"].get(f"{interaction.guild_id}:{interaction.user.id}", 0)
    await interaction.response.send_message(f"💰 Ваш баланс: {amount} монет")


@bot.tree.command(description="Ежедневные 100 монет")
@app_commands.guild_only()
async def daily(interaction: discord.Interaction):
    key = f"{interaction.guild_id}:{interaction.user.id}"
    today = datetime.now(timezone.utc).date().isoformat()
    if data["daily"].get(key) == today:
        await interaction.response.send_message("Сегодня уже получено.", ephemeral=True)
        return
    data["daily"][key] = today
    data["money"][key] = data["money"].get(key, 0) + 100
    save()
    await interaction.response.send_message(f"💰 +100. Баланс: {data['money'][key]}")


class BanPool(app_commands.Group):
    async def interaction_check(self, interaction):
        if interaction.permissions.administrator:
            return True
        await interaction.response.send_message("Только для администраторов.", ephemeral=True)
        return False


banpool = BanPool(name="banpool", description="Межсерверные баны", guild_only=True,
                  default_permissions=discord.Permissions(administrator=True))


async def say(interaction, text):
    await interaction.response.send_message(text, ephemeral=True)


@banpool.command(description="Создать пул")
async def create(interaction: discord.Interaction, name: app_commands.Range[str, 1, 30]):
    if find_pool(interaction.guild_id)[1] or name in data["pools"]:
        return await say(interaction, "Сервер уже в пуле, или название занято.")
    data["pools"][name] = {"owner": interaction.guild_id, "guilds": [interaction.guild_id],
                           "invites": []}
    save()
    await say(interaction, f"Пул «{name}» создан.")


@banpool.command(description="Приглашение для другого сервера")
async def invite(interaction: discord.Interaction):
    name, pool = find_pool(interaction.guild_id)
    if not pool or pool["owner"] != interaction.guild_id:
        return await say(interaction, "Приглашать может только сервер-владелец пула.")
    code = secrets.token_hex(8)
    pool["invites"].append(code)
    save()
    await say(interaction, f"Одноразовый код: `{code}`. Давайте его только тем, кому доверяете.")


@banpool.command(description="Вступить в пул по коду")
async def join(interaction: discord.Interaction, code: str):
    if find_pool(interaction.guild_id)[1]:
        return await say(interaction, "Сервер уже в пуле.")
    for name, pool in data["pools"].items():
        if code in pool["invites"]:
            pool["invites"].remove(code)
            pool["guilds"].append(interaction.guild_id)
            save()
            return await say(interaction, f"Вы в пуле «{name}».")
    await say(interaction, "Код не найден.")


@banpool.command(description="Информация о пуле")
async def info(interaction: discord.Interaction):
    name, pool = find_pool(interaction.guild_id)
    if not pool:
        return await say(interaction, "Сервер не в пуле.")
    servers = [bot.get_guild(g).name for g in pool["guilds"] if bot.get_guild(g)]
    await say(interaction, f"Пул «{name}»: " + ", ".join(servers))


@banpool.command(description="Выйти из пула")
async def leave(interaction: discord.Interaction):
    name, pool = find_pool(interaction.guild_id)
    if not pool or pool["owner"] == interaction.guild_id:
        return await say(interaction, "Вы не в пуле, а владелец может только удалить пул.")
    pool["guilds"].remove(interaction.guild_id)
    save()
    await say(interaction, f"Вы вышли из пула «{name}».")


@banpool.command(description="Удалить пул")
async def delete(interaction: discord.Interaction):
    name, pool = find_pool(interaction.guild_id)
    if not pool or pool["owner"] != interaction.guild_id:
        return await say(interaction, "Удалить пул может только сервер-владелец.")
    del data["pools"][name]
    save()
    await say(interaction, f"Пул «{name}» удалён.")


bot.tree.add_command(banpool)


@bot.tree.command(name="say", description="Написать от имени бота")
@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
async def say_as_bot(interaction: discord.Interaction, text: app_commands.Range[str, 1, 2000],
                     channel: discord.TextChannel | None = None):
    if not interaction.permissions.administrator:
        await interaction.response.send_message("Только для администраторов.", ephemeral=True)
        return
    channel = channel or interaction.channel
    await interaction.response.defer(ephemeral=True)
    # без @everyone и пингов ролей
    await channel.send(text, allowed_mentions=discord.AllowedMentions(everyone=False, roles=False))
    await interaction.followup.send("Отправлено.", ephemeral=True)


@bot.tree.error
async def on_error(interaction: discord.Interaction, error):
    print("Ошибка:", error)
    text = "Не получилось. Проверьте права и место роли бота."
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True)
    else:
        await interaction.response.send_message(text, ephemeral=True)


bot.run(TOKEN)
