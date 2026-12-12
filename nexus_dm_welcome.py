"""Independent, opt-in welcome DMs; failures never interrupt join protection."""
import io
import logging
import string
from pathlib import Path

LOG = logging.getLogger(__name__)
DM_DEFAULTS = {
    'dmwelcome_enabled': False, 'dmwelcome_mode': 'embed',
    'dmwelcome_title': '¡Bienvenido a {server}!',
    'dmwelcome_message': 'Hola {user}, nos alegra tenerte en **{server}**. Lee las reglas, conoce a la comunidad y disfruta tu estancia. ¡Gracias por unirte!',
    'dmwelcome_color': '#A5E5BD', 'dmwelcome_image_url': '', 'dmwelcome_upload': '',
}
VARIABLES = {'user','server','mencion','miembros'}
DEFAULT_BANNER = Path(__file__).resolve().parent/'assets'/'welcome.gif'


def validate_message(key, value):
    limit = 100 if key == 'dmwelcome_title' else 1500
    if not isinstance(value, str) or len(value)>limit or (key=='dmwelcome_title' and any(ord(c)<32 for c in value)):
        raise ValueError('Título o mensaje privado inválido.')
    for _, field, spec, conv in string.Formatter().parse(value):
        if field is not None and (field not in VARIABLES or spec or conv):
            raise ValueError('Variables permitidas: {user}, {server}, {mencion}, {miembros}.')
    return value.strip()


def message_parts(member, cfg):
    vals = {'user':member.display_name,'server':member.guild.name,'mencion':member.mention,'miembros':str(member.guild.member_count or 0)}
    def part(key):
        try:return (validate_message(key,cfg.get(key) or DM_DEFAULTS[key]) or DM_DEFAULTS[key]).format(**vals)
        except (ValueError,TypeError,KeyError):return DM_DEFAULTS[key].format(**vals)
    return part('dmwelcome_title')[:256], part('dmwelcome_message')[:1700]


async def send_dm_welcome(member,cfg):
    if getattr(member,'bot',False) or cfg.get('dmwelcome_enabled') is not True:return False
    import discord
    from nexus_member_cards import make_member_card, rgb, TEMPLATES
    from nexus_embed_studio import validate_upload
    try:
        title,body=message_parts(member,cfg)
        color=rgb(cfg.get('dmwelcome_color'),DM_DEFAULTS['dmwelcome_color'])
        embed=discord.Embed(title=title,description=body,color=int.from_bytes(bytes(color),'big'))
        raw=None; filename='nexus-dm-welcome.png'; image_url=None
        mode=cfg.get('dmwelcome_card_template','glass')
        if mode in TEMPLATES[1:]:
            raw=await make_member_card(member,cfg,'dmwelcome')
        if not raw:
            upload=cfg.get('dmwelcome_upload')
            if upload:
                try:
                    import asyncio
                    raw=await asyncio.to_thread(validate_upload,upload)
                    filename='nexus-dm-welcome.'+('gif' if raw.startswith(b'GIF') else 'png' if raw.startswith(b'\x89PNG') else 'jpg')
                except (ValueError,TypeError):pass
            if not raw:
                image_url=cfg.get('dmwelcome_image_url')
                if not image_url and DEFAULT_BANNER.is_file():
                    import asyncio
                    raw=await asyncio.to_thread(DEFAULT_BANNER.read_bytes);filename='nexus-dm-welcome.gif'
        opts={'allowed_mentions':discord.AllowedMentions.none()}
        text=cfg.get('dmwelcome_mode')=='text'
        if raw:
            opts['file']=discord.File(io.BytesIO(raw),filename=filename)
            if not text:embed.set_image(url='attachment://'+filename)
        elif image_url and not text:embed.set_image(url=image_url)
        if text:
            content=(title+'\n\n'+body)[:1850]
            if image_url:content=content[:max(0,1999-len(image_url))]+'\n'+image_url
            await member.send(content,**opts)
        else:
            from nexus_event_studio import apply
            apply(embed,member.guild,'evento bienvenida dm')
            await member.send(embed=embed,**opts)
        return True
    except discord.Forbidden:
        # A member can disable server DMs. No repeat or channel fallback.
        return False
    except discord.HTTPException as exc:
        LOG.warning('Welcome DM unavailable guild=%s status=%s',member.guild.id,exc.status)
        return False
    except Exception:
        LOG.exception('Welcome DM failed guild=%s',member.guild.id)
        return False
