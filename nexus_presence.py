"""Global NexusGuard presence, using Discord's supported Streaming activity."""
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
    await bot.change_presence(activity=streaming_activity(index, url), status=discord.Status.online)
