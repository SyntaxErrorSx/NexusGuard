"""Global NexusGuard presence: streaming rotation and a custom status."""
from urllib.parse import urlsplit

import discord

DEFAULT_STREAM_URL = "https://www.youtube.com/@Nexus-Studios-s"
ROTATION_MINUTES = 5
TITLES = (
    "NexusGuard ©",
    "Activo · Security Operations",
    "AntiRaid · Protección comunitaria",
    "AntiNuke · Defensa preventiva",
    "AutoMod · Moderación inteligente",
    "NexusGuard · Seguridad y control",
    "🛡 www.nexusforms.lat",
)


def stream_url(value: str = "") -> str:
    """Only accept HTTPS URLs from the platforms supported by Discord."""
    value = (value or "").strip()
    if not value or any(ch.isspace() for ch in value):
        return DEFAULT_STREAM_URL
    try:
        parsed = urlsplit(value)
        if (parsed.scheme == "https" and parsed.netloc.lower() in {
            "youtube.com", "www.youtube.com", "twitch.tv", "www.twitch.tv"
        } and parsed.path.strip("/") and not parsed.fragment):
            return value
    except ValueError:
        pass
    return DEFAULT_STREAM_URL


def streaming_activity(index: int, url: str = "") -> discord.Streaming:
    return discord.Streaming(name=TITLES[index % len(TITLES)], url=stream_url(url))


def custom_status(bot) -> str:
    """Live network summary; member_count is a Discord-provided cached estimate."""
    guilds = list(getattr(bot, 'guilds', ()) or ())
    users = sum(max(0, int(getattr(g, 'member_count', 0) or 0)) for g in guilds)
    # Keep well below Discord's 128-character custom-status limit.
    return f"🛡️ Protegiendo {users:,} usuarios · Vigilando {len(guilds)} servidores"[:128]


async def rotate_presence(bot, index: int, url: str = "") -> None:
    streaming = streaming_activity(index, url)
    custom = discord.CustomActivity(name=custom_status(bot))
    # discord.py exposes only a single activity in change_presence. The bot
    # gateway Presence Update supports an activities array; send both at once.
    ws = getattr(bot, "ws", None)
    send = getattr(ws, "send_as_json", None)
    if not callable(send):
        # If the gateway interface changes, keep the original streaming status.
        await bot.change_presence(activity=streaming, status=discord.Status.online)
        return
    await send({"op": 3, "d": {"activities": [streaming.to_dict(), custom.to_dict()],
                              "status": "online", "since": 0, "afk": False}})
