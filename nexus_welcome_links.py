"""Optional native Discord URL buttons for standard join/leave messages."""
CHANNEL_KEYS=('welcome_button_channel','goodbye_button_channel')


def channel_link(guild, cfg, kind):
    if kind not in ('welcome','goodbye'):
        return None
    raw=cfg.get(f'{kind}_button_channel')
    if not isinstance(raw,(int,str)) or type(raw) is bool or not str(raw).isascii() or not str(raw).isdigit() or not 15<=len(str(raw))<=22:
        return None
    channel=guild.get_channel(int(raw))
    # Keep links local to this guild and skip deleted/inaccessible channels.
    if channel is None or channel not in guild.text_channels or guild.me is None:
        return None
    if not channel.permissions_for(guild.me).view_channel:
        return None
    label=cfg.get(f'{kind}_button_label')
    label=label.strip() if isinstance(label,str) else ''
    if not label or any(ord(ch)<32 or ord(ch)==127 for ch in label):
        label='Ir al canal'
    return label[:80], f'https://discord.com/channels/{guild.id}/{channel.id}'


def button_options(guild,cfg,kind):
    link=channel_link(guild,cfg,kind)
    if link is None:
        return {}
    import discord
    label,url=link
    view=discord.ui.View(timeout=None)
    raw=cfg.get(f'{kind}_button_emoji','')
    emoji=None
    if raw:
        import re
        match=re.fullmatch(r'<a?:[A-Za-z0-9_]{2,32}:(\d{15,22})>',raw)
        if match:
            emoji=next((e for e in guild.emojis if e.id==int(match.group(1)) and e.is_usable()),None)
        elif len(raw)<=12 and not raw.isascii():emoji=raw
    opts={'emoji':emoji} if emoji else {}
    view.add_item(discord.ui.Button(style=discord.ButtonStyle.link,label=label,url=url,**opts))
    return {'view':view}


def default_welcome_channel(guild):
    import discord
    def ok(c):
        if not c or not guild.me:return False
        p=c.permissions_for(guild.me)
        return c.permissions_for(guild.default_role).view_channel and p.view_channel and p.send_messages and p.embed_links and not any(x in c.name.lower() for x in ('log','staff','ticket','avisos-nexus','anuncio','verific','regla'))
    if ok(guild.system_channel):return guild.system_channel
    return next((c for c in guild.text_channels if ok(c) and any(x in c.name.lower() for x in ('bienven','welcome','general','chat'))),None)
