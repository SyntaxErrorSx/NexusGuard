"""Global NexusGuard presence: official website custom status, optional streaming rotation."""
from urllib.parse import urlsplit
import os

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


async def rotate_presence(bot, index: int, url: str = "") -> None:
    activity = streaming_activity(index, url) if os.getenv("NEXUS_PRESENCE_MODE", "custom").lower() == "streaming" else discord.CustomActivity(name="🛡️ https://www.nexusforms.lat")
    await bot.change_presence(activity=activity, status=discord.Status.online)
