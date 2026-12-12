"""
utils.py — Funciones auxiliares para Nexus Guard v3
"""

import discord
from nexus_ui import NexusEmbed, studio_embed
from datetime import datetime, timezone


# ── Embeds estilizados ────────────────────────────────────

def embed_ok(titulo: str, desc: str = "") -> discord.Embed:
    return studio_embed(titulo, desc, kind="success", color=0x20C997)


def embed_err(titulo: str, desc: str = "") -> discord.Embed:
    return studio_embed(titulo, desc, kind="error", color=0xEF5675)


def embed_info(titulo: str, desc: str = "") -> discord.Embed:
    return studio_embed(titulo, desc, kind="shield", color=0xD4AF60)


def embed_warn(titulo: str, desc: str = "") -> discord.Embed:
    return studio_embed(titulo, desc, kind="alert", color=0xF4B860)


def embed_log(titulo: str, desc: str = "", color: int = 0x95a5a6) -> discord.Embed:
    e = NexusEmbed(title=f"📋 {titulo}", description=desc, color=color)
    e.timestamp = datetime.now(timezone.utc)
    return e


# ── Logger al canal de logs ───────────────────────────────

async def log_event(bot: discord.Client, guild: discord.Guild, titulo: str, desc: str, color: int = 0x95a5a6, miembro: discord.Member = None):
    """Envía un embed al canal de logs configurado."""
    from config import LOG_CHANNEL_ID
    canal = None
    if LOG_CHANNEL_ID:
        canal = guild.get_channel(LOG_CHANNEL_ID)
    if canal is None:
        return
    e = NexusEmbed(title=titulo, description=desc, color=color)
    e.timestamp = datetime.now(timezone.utc)
    if miembro:
        e.set_thumbnail(url=miembro.display_avatar.url)
        e.set_footer(text=f"ID: {miembro.id}")
    from nexus_event_studio import decorate,log_path
    decorate(e,bot,guild,log_path(titulo))
    try:
        await canal.send(embed=e)
    except Exception:
        pass


# ── Checks ────────────────────────────────────────────────

def es_owner(uid: int, guild=None) -> bool:
    """
    True si el usuario es owner global (OWNER_IDS en .env)
    O si es el dueño del servidor donde se usa el comando.
    """
    from config import OWNER_IDS
    if uid in OWNER_IDS:
        return True
    if guild and guild.owner_id == uid:
        return True
    return False

def solo_owners():
    from discord.ext import commands
    async def predicate(ctx):
        from nexus_privacy import guild_info, staff_allowed
        if ctx.command and guild_info(ctx.command.name) and staff_allowed(ctx.author,ctx.guild): return True
        if not es_owner(ctx.author.id, ctx.guild):
            raise commands.CheckFailure('Solo los propietarios pueden usar este comando.')
        return True
    return commands.check(predicate)


# ── Muted role ────────────────────────────────────────────

async def obtener_o_crear_muted_role(guild: discord.Guild) -> discord.Role:
    role = discord.utils.get(guild.roles, name="Muted")
    if role:
        return role
    role = await guild.create_role(
        name="Muted",
        color=discord.Color.dark_gray(),
        reason="Nexus Guard — Rol de silencio"
    )
    for channel in guild.channels:
        try:
            await channel.set_permissions(
                role,
                send_messages=False,
                speak=False,
                add_reactions=False,
                send_messages_in_threads=False
            )
        except Exception:
            pass
    return role


# ── Formato de tiempo legible ─────────────────────────────

def format_tiempo(segundos: int) -> str:
    if segundos < 60:
        return f"{segundos}s"
    elif segundos < 3600:
        return f"{segundos // 60}m {segundos % 60}s"
    else:
        h = segundos // 3600
        m = (segundos % 3600) // 60
        return f"{h}h {m}m"

def edad_cuenta(member: discord.Member) -> int:
    """Retorna días desde que fue creada la cuenta."""
    return (datetime.now(timezone.utc) - member.created_at).days