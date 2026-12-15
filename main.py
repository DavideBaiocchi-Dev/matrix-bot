"""Matrix Bot — Multi-purpose Discord community bot.

Core features:
- Interactive Ticket System with live web order tracking (`orders.py`)
- Discord OAuth2 member verification & server restore (`verify_oauth.py`)
- Modular voice music player (`music.py` / `music_bot.py`)
- Community rules, welcome messages, and staff moderation utilities
"""
import asyncio
import logging
import os
import re

import discord
from discord.ext import commands
from dotenv import load_dotenv

import music
import orders
import verify_oauth

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("matrix-bot")

TOKEN = os.getenv("TOKEN", "").strip()
PREFIX = os.getenv("BOT_PREFIX", "!").strip() or "!"
BRAND_COLOR = 0x5865F2

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(command_prefix=PREFIX, intents=intents, help_command=None)


# --- HELPERS ------------------------------------------------------------------

def _is_staff(member: discord.Member) -> bool:
    if member.guild_permissions.administrator or member.guild_permissions.manage_channels:
        return True
    return any(r.name.lower() in {"staff", "moderator", "mod", "admin", "support"} for r in member.roles)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "user").lower()).strip("-")[:20] or "user"


# --- TICKET & ORDER TRACKING UI -----------------------------------------------

class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, custom_id="matrix:ticket_close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not isinstance(interaction.channel, discord.TextChannel):
            return
        if not _is_staff(interaction.user) and interaction.user.name.lower() not in interaction.channel.name:
            await interaction.response.send_message("Only staff or the ticket owner can close this ticket.", ephemeral=True)
            return
        await interaction.response.send_message("Closing ticket in 3 seconds...")
        await asyncio.sleep(3)
        await interaction.channel.delete(reason=f"Ticket closed by {interaction.user}")


class OrderControlView(TicketControlView):
    def __init__(self):
        super().__init__()

    async def _advance(self, interaction: discord.Interaction, state: str):
        if not _is_staff(interaction.user):
            await interaction.response.send_message("Staff only.", ephemeral=True)
            return
        order = orders.trova_per_canale(interaction.channel.id)
        if not order:
            await interaction.response.send_message("No order linked to this channel.", ephemeral=True)
            return
        updated = orders.aggiorna(order["id"], stato=state)
        title, desc = orders.STATI.get(state, (state.upper(), ""))
        embed = discord.Embed(title=f"Order #{order['id']} — {title}", description=desc, color=BRAND_COLOR)
        url = orders.url_ordine(order["id"])
        if url:
            embed.add_field(name="Live Tracking", value=url, inline=False)
        await interaction.response.send_message(embed=embed)

    @discord.ui.button(label="Mark Paid", style=discord.ButtonStyle.success, custom_id="matrix:order_paid")
    async def mark_paid(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._advance(interaction, "paid")

    @discord.ui.button(label="In Progress", style=discord.ButtonStyle.primary, custom_id="matrix:order_delivering")
    async def mark_delivering(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._advance(interaction, "delivering")

    @discord.ui.button(label="Completed", style=discord.ButtonStyle.secondary, custom_id="matrix:order_delivered")
    async def mark_delivered(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._advance(interaction, "delivered")


class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="General Support", value="support", description="Questions or technical help"),
            discord.SelectOption(label="Project / Order Inquiry", value="order", description="Open a tracked request ticket"),
            discord.SelectOption(label="Partnership", value="partner", description="Collaborations and community partnerships"),
        ]
        super().__init__(placeholder="Choose a ticket category...", min_values=1, max_values=1, options=options, custom_id="matrix:ticket_select")

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        user = interaction.user
        kind = self.values[0]
        ch_name = f"{kind}-{_slug(user.name)}"

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        for role in guild.roles:
            if role.name.lower() in {"staff", "moderator", "mod", "admin", "support"}:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        channel = await guild.create_text_channel(name=ch_name, overwrites=overwrites, reason=f"Ticket opened by {user}")
        embed = discord.Embed(
            title=f"{kind.title()} Ticket",
            description=f"Welcome {user.mention}! Please describe your request and a team member will reply shortly.",
            color=BRAND_COLOR,
        )

        if kind == "order":
            order = orders.crea(
                canale_id=channel.id,
                utente_id=user.id,
                utente_nome=str(user),
                prodotto="Custom Request",
                totale=0.0,
            )
            url = orders.url_ordine(order["id"])
            if url:
                embed.add_field(name="Order Tracking Page", value=url, inline=False)
            view = OrderControlView()
        else:
            view = TicketControlView()

        await channel.send(content=user.mention, embed=embed, view=view)
        await interaction.response.send_message(f"Ticket created: {channel.mention}", ephemeral=True)


class TicketLaunchView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())


# --- EVENTS -------------------------------------------------------------------

@bot.event
async def on_ready():
    bot.add_view(TicketLaunchView())
    bot.add_view(TicketControlView())
    bot.add_view(OrderControlView())
    log.info("Logged in as %s (ID: %s) across %d guild(s)", bot.user, bot.user.id, len(bot.guilds))


@bot.event
async def on_member_join(member: discord.Member):
    channel = member.guild.system_channel
    if channel and channel.permissions_for(member.guild.me).send_messages:
        embed = discord.Embed(
            title=f"Welcome to {member.guild.name}!",
            description=f"Hey {member.mention}, glad to have you here. Check out the rules and enjoy your stay.",
            color=BRAND_COLOR,
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await channel.send(embed=embed)


# --- COMMANDS -----------------------------------------------------------------

@bot.command(name="ping")
async def cmd_ping(ctx: commands.Context):
    await ctx.send(f"Pong! `{round(bot.latency * 1000)} ms`")


@bot.command(name="setup-tickets")
@commands.has_permissions(manage_channels=True)
async def cmd_setup_tickets(ctx: commands.Context):
    embed = discord.Embed(
        title="Support & Requests",
        description="Select a category below to open a private ticket with the team.",
        color=BRAND_COLOR,
    )
    await ctx.send(embed=embed, view=TicketLaunchView())


@bot.command(name="rules")
@commands.has_permissions(manage_guild=True)
async def cmd_rules(ctx: commands.Context):
    embed = discord.Embed(
        title="Community Rules",
        description=(
            "1. Be respectful to all members and staff.\n"
            "2. No spam, self-promotion, or malicious links.\n"
            "3. Keep discussions in the appropriate channels.\n"
            "4. Follow Discord's Terms of Service and Community Guidelines."
        ),
        color=BRAND_COLOR,
    )
    await ctx.send(embed=embed)


@bot.command(name="clear")
@commands.has_permissions(manage_messages=True)
async def cmd_clear(ctx: commands.Context, amount: int = 10):
    amount = max(1, min(amount, 100))
    deleted = await ctx.channel.purge(limit=amount + 1)
    await ctx.send(f"Deleted `{len(deleted) - 1}` messages.", delete_after=4)


@bot.command(name="backup-info")
@commands.has_permissions(administrator=True)
async def cmd_backup_info(ctx: commands.Context):
    count = verify_oauth.conta_verificati()
    await ctx.send(f"Verified members backed up via OAuth2: **{count}**")


@bot.command(name="help")
async def cmd_help(ctx: commands.Context):
    embed = discord.Embed(
        title="Matrix Bot — Commands",
        description=(
            f"`{PREFIX}ping` — Check bot latency\n"
            f"`{PREFIX}setup-tickets` — Post interactive ticket panel (Staff)\n"
            f"`{PREFIX}rules` — Post community rules embed (Staff)\n"
            f"`{PREFIX}clear <n>` — Bulk-delete messages (Staff)\n"
            f"`{PREFIX}backup-info` — Show OAuth2 verified members count (Admin)\n"
            "Music module runs via `music.py` / `music_bot.py`."
        ),
        color=BRAND_COLOR,
    )
    await ctx.send(embed=embed)


# --- ENTRYPOINT ---------------------------------------------------------------

async def _run():
    if not TOKEN:
        raise SystemExit("Missing TOKEN environment variable. Set it in .env before starting.")
    async with bot:
        await bot.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(_run())
