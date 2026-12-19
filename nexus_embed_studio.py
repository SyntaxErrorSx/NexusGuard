"""Per-guild decorations. No executable templates or changes to command data/permissions."""
import re
import discord

DIRECT_PATHS=frozenset(['ban', 'unban', 'kick', 'timeout', 'untimeout', 'warn', 'warns', 'clearwarns', 'nick', 'userinfo', 'channelinfo', 'alianzas', 'profile', 'nivel', 'setalianza', 'removealianza', 'avatar', 'servericon', 'membercount', 'time'])

BANNERS=('staff','security','help','welcome','support','maintenance','community','music','ai','web','ban','kick','mute','restore','antibots','dashboard','coins','premium','trap','detected','onboarding','logs_configured','logs_general','logs_edit','logs_delete','logs_voice','logs_staff','antiraid','antinuke','premium_antiraid','premium_antinuke','social_dashboard','live_dashboard','social_video','twitch_live','kick_live','filters_v12','enabled_v12','disabled_v12','dashboard_only','premium_required','tickets_v12','backup_v12','alliance_v12','legal_v12','privacy_v12','docs_v12','antilinks_v12','antiinvite_v12','antiraid_off','antinuke_off','premium_antiraid_off','premium_antinuke_off','premium_club_v12','v14_messages','v14_forms','v14_commands','v14_levels','v14_voice','v14_personal','v14_gifts','scam_v142','alts_v142','dm_v142','zalgo_v142','credential_v142','globalban_v142','command_off_v142')

def usable_emoji(e):
    if not getattr(e,'available',True): return False
    if getattr(e,'is_application_owned',lambda:False)(): return True
    try: return not hasattr(e,'is_usable') or e.is_usable()
    except (AttributeError,TypeError): return False

def assets_for(bot,guild):
    emojis={}
    for e in [*getattr(guild,'emojis',()),*getattr(bot,'brand_emojis',())]:
        if not usable_emoji(e): continue
        emojis[str(e.id)]={'id':str(e.id),'name':e.name,'animated':bool(e.animated),'markup':str(e),'url':str(e.url)}
    # Show animated emojis first in the dashboard picker, matching bot defaults.
    emoji_rows=sorted(emojis.values(),key=lambda row:(not row['animated'],row['name'].casefold()))
    stickers={str(s.id):{'id':str(s.id),'name':s.name,'url':str(s.url),'format':s.format.name} for s in getattr(guild,'stickers',()) if getattr(s,'available',True)}
    return emoji_rows,list(stickers.values())

def validate_style(data,emojis,stickers):
    if not isinstance(data,dict) or set(data)-{'title','note','footer','color','emoji','sticker','banner','banner_url','banner_upload'}: raise ValueError('Estilo inválido.')
    out={}
    for key,limit in [('title',72),('note',300),('footer',100)]:
        v=data.get(key,'')
        if not isinstance(v,str) or len(v)>limit: raise ValueError('Texto demasiado largo o inválido.')
        if v.strip(): out[key]=v.strip()
    c=data.get('color','')
    if c:
        if not isinstance(c,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',c): raise ValueError('Color inválido.')
        out['color']=c
    for key,items in [('emoji',emojis),('sticker',stickers)]:
        v=data.get(key,'')
        if v:
            if not isinstance(v,str) or v not in {x['id'] for x in items}: raise ValueError('Expresión no disponible en este servidor.')
            out[key]=v
    b=data.get('banner','')
    if b:
        if b not in BANNERS: raise ValueError('Banner inválido.')
        out['banner']=b
    from nexus_v14 import https
    if data.get('banner_url'):out['banner_url']=https(data['banner_url'])
    if data.get('banner_upload'):
        validate_upload(data['banner_upload']);out['banner_upload']=data['banner_upload']
    return out

def validate_upload(raw):
    from nexus_premium_features import image_bytes
    from PIL import Image
    import io
    b=image_bytes(raw)
    if len(b)>262144:raise ValueError('Banner máximo 256 KB.')
    try:
        with Image.open(io.BytesIO(b)) as im:
            if im.width*im.height>4_000_000:raise ValueError('Imagen demasiado grande.')
            im.verify()
    except Exception:raise ValueError('Banner inválido.') from None
    return b

def uploaded_banner(embed,raw):
    import io
    b=validate_upload(raw);extension='gif' if b.startswith(b'GIF') else 'png' if b.startswith(b'\x89PNG') else 'jpg'
    filename='nexus-custom-banner.'+extension
    embed.set_image(url='attachment://'+filename)
    return {'file':discord.File(io.BytesIO(b),filename=filename)}

def apply_style(embed,bot,guild,path,style):
    """Decorate without overwriting dynamic text, fields or existing media."""
    if not isinstance(style,dict) or not style or getattr(embed,'_studio_applied',False): return
    try:embed._studio_applied=True
    except AttributeError:pass
    emojis,stickers=assets_for(bot,guild)
    marker=next((x['markup'] for x in emojis if x['id']==style.get('emoji')), '')
    old=embed.title or ''
    # A selected dashboard emoji replaces the automatic category emoji instead
    # of stacking two icons at the start of every customized embed.
    if marker:
        if getattr(embed,'_nexus_auto_emoji_prefix',False):
            old=re.sub(r'^\s*<a?:[A-Za-z0-9_]{2,32}:\d{17,22}>\s*', '', old)
        else:
            old=re.sub(r'^\s*(?:✅|❌|🛡️|🎵|⏳|⚠️|🎫|🎉|⚙️|✦|★|☆|⭐)\s*(?:·\s*)?', '', old)
    prefix=' · '.join(x for x in (marker,style.get('title','')) if x)
    if prefix:
        new=(prefix+' · '+old if old else prefix)
        if len(new)<=256 and len(embed)+len(new)-len(old)<=6000: embed.title=new
    if isinstance(style.get('color'),str) and re.fullmatch(r'#[0-9a-fA-F]{6}',style['color']): embed.color=int(style['color'][1:],16)
    if style.get('note'):
        old=embed.description or ''; new=(old+'\n\n'+style['note']).strip()
        if len(new)<=4096 and len(embed)+len(new)-len(old)<=6000: embed.description=new
    if style.get('footer'):
        old=embed.footer.text or ''; new=' · '.join(x for x in (old,style['footer']) if x)
        if len(new)<=2048 and len(embed)+len(new)-len(old)<=6000: embed.set_footer(text=new,icon_url=embed.footer.icon_url)
    st=next((s for s in stickers if s['id']==style.get('sticker') and s['format']!='lottie'),None)
    if st and (not embed.thumbnail.url or path in {'estado','vercomandosusers'}): embed.set_thumbnail(url=st['url'])

def editable_path(command):
    """Context-based hybrid responses and direct paths wired to the themed sender."""
    from discord.ext import commands
    p=command.qualified_name
    return isinstance(getattr(command,'wrapped',None),commands.HybridCommand) or p in DIRECT_PATHS or p in {'dashboard','vercomandosusers','staffpanel','diagnostico','centro','ia estado','ia preguntar','ia limpiar','ia configurar','ia proveedor','webs ver','webs agregar','webs eliminar','informacion integraciones buscar'} or p.startswith('integraciones ') or p.startswith('ajustes premium ')

# Global owner policy is stored in the existing Supabase-backed ng_config bucket.
POLICY_FILE='ng_embed_policy.json'
def policy():
    from nexus_storage import read_json
    return read_json(POLICY_FILE,{})

def global_update(path,style=None,locked=None,source_gid=None):
    from nexus_storage import atomic_json
    rows=policy(); row=rows.setdefault(path,{})
    if style is not None:row.update(style=style,source_gid=str(source_gid))
    if locked is not None:row['locked']=bool(locked)
    atomic_json(POLICY_FILE,rows)
    return rows

def effective_style(bot,guild,path,local):
    row=policy().get(path,{})
    if not row.get('locked') and local:return local,guild
    source=getattr(bot,'get_guild',lambda _:None)(int(row.get('source_gid') or 0)) if row.get('source_gid') else None
    return row.get('style',{}),source or guild


EVENT_PATHS=frozenset({'evento bienvenida','evento bitácora','evento defensa global','evento defensa','evento llegada bot','evento llegada nexus','evento avisos','evento automod','evento despedida','evento niveles','evento votos','evento social','evento verificación'})
def event_style(embed,bot,guild,path,studio_path=None):
    if not guild:return
    local=getattr(bot,'embed_config',lambda _:{})(guild.id).get('embed_styles',{}).get(path,{})
    style,source=effective_style(bot,guild,path,local)
    apply_style(embed,bot,source,path,style)
    if embed.title:
        # Gateway/event embeds use discord.Embed directly, so give them the same
        # animated defaults as command embeds and retain manual studio overrides.
        try:
            from nexus_ui import set_style_context,format_embed_title,apply_default_branding
            set_style_context(bot,source or guild)
            if not style.get('emoji'):
                key={'evento bienvenida':'community','evento bitácora':'staff','evento defensa global':'shield','evento defensa':'shield','evento llegada bot':'community','evento llegada nexus':'community','evento avisos':'alert','evento automod':'shield','evento despedida':'community','evento niveles':'star','evento votos':'star','evento social':'community','evento verificación':'success'}.get(path,'star')
                embed.title=format_embed_title(embed.title,key)
            apply_default_branding(embed)
        except Exception:
            pass
    if style.get('banner_url') and not embed.image.url:embed.set_image(url=style['banner_url'])
    elif style.get('banner') in BANNERS and not embed.image.url:embed.set_image(url='https://www.nexusforms.lat/studio/banner/'+style['banner'])
    if path not in {'evento votos','evento niveles'}:
        from nexus_event_studio import decorate
        decorate(embed,bot,guild,studio_path or path)
