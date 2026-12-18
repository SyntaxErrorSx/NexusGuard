"""Static welcome/farewell artwork, opt-in per guild. Network is outside rendering."""
import asyncio
import io
import logging
import re
import threading
import time
import string
from collections import OrderedDict
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageEnhance, ImageFilter
from nexus_rank_card import font, avatar_bytes, background_bytes
from nexus_storage import atomic_json, read_json

LOG = logging.getLogger(__name__)
TEMPLATES = ('original', 'glass', 'center', 'minimal')
HISTORY = 'ng_member_card_history.json'
HISTORY_TTL = 365 * 86400
_HISTORY_LOCK = threading.Lock()
DEFAULTS = {}
for kind in ('welcome', 'goodbye', 'dmwelcome'):
    DEFAULTS.update({kind+'_card_template':'glass' if kind=='dmwelcome' else 'original',kind+'_card_title':'',kind+'_card_name':'{user}',kind+'_card_subtitle':'',kind+'_card_accent':'#A5E5BD' if kind!='goodbye' else '#E8B5B5',kind+'_card_name_color':'#FFFFFF',kind+'_card_text_color':'#E6E9E8',kind+'_card_badge':True})
CARD_KEYS = frozenset(DEFAULTS)

def validate_card_text(key, value):
    limit = 180 if key.endswith('_subtitle') else 80
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError('Texto de tarjeta inválido (una sola línea).')
    for _,field,spec,conv in string.Formatter().parse(value):
        if field is not None and (field not in {'user','server','miembros'} or spec or conv):
            raise ValueError('Variables permitidas: {user}, {server}, {miembros}.')
    return value.strip()

def _history_entry(value, now):
    """Read legacy timestamp entries without losing an already observed departure."""
    if type(value) in (int, float):
        last, count = value, 1
    elif isinstance(value, dict):
        last, count = value.get('last'), value.get('count')
    else:
        return None
    if type(last) not in (int, float) or not now-HISTORY_TTL <= last <= now:
        return None
    if type(count) is not int or count < 1:
        return None
    return {'last': last, 'count': count}


def record_departure(gid, uid, now=None):
    """Record a departure once per event and return the observed departure count."""
    now=time.time() if now is None else now
    with _HISTORY_LOCK:
        data=read_json(HISTORY,{})
        if not isinstance(data,dict): data={}
        data={k:entry for k,v in data.items() if (entry:=_history_entry(v,now)) is not None}
        key=f'{gid}:{uid}'
        count=data.get(key,{}).get('count',0)+1
        data[key]={'last':now,'count':count}
        if len(data)>50000: data=dict(sorted(data.items(),key=lambda pair:pair[1]['last'],reverse=True)[:50000])
        atomic_json(HISTORY,data)
        return count


def is_returning(gid,uid,now=None):
    now=time.time() if now is None else now
    with _HISTORY_LOCK:
        data=read_json(HISTORY,{})
        seen=data.get(f'{gid}:{uid}') if isinstance(data,dict) else None
        return _history_entry(seen,now) is not None

def rgb(value, fallback):
    if not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value):value=fallback
    return tuple(int(value[i:i+2],16) for i in (1,3,5))

def load_image(raw, size):
    if not raw:return None
    try:
        with Image.open(io.BytesIO(raw)) as src:
            if src.width*src.height>4_000_000:return None
            src.seek(0)
            return ImageOps.fit(src.convert('RGB'),size,method=Image.Resampling.LANCZOS)
    except (OSError,ValueError,Image.DecompressionBombError):return None

from nexus_unicode_cards import textfit

def circle_avatar(image, portrait, name, x,y,size):
    mask=Image.new('L',(size,size)); ImageDraw.Draw(mask).ellipse((0,0,size-1,size-1),fill=255)
    if portrait: image.paste(portrait.resize((size,size),Image.Resampling.LANCZOS),(x,y),mask)
    else:
        fallback=Image.new('RGB',(size,size),'#33413e');textfit(ImageDraw.Draw(fallback),(name.strip() or '?')[0].upper(),(size//2,size//2),size-12,size//3,'white',True,'mm');image.paste(fallback,(x,y),mask)

def pill(image, x,y,label,color,align='right'):
    d=ImageDraw.Draw(image);f=font(19,True);width=int(d.textlength(label,font=f))+60
    x0=x-width if align=='right' else x
    overlay=Image.new('RGBA',image.size);od=ImageDraw.Draw(overlay)
    od.rounded_rectangle((x0,y,x0+width,y+38),radius=19,fill=(12,16,18,185));image.alpha_composite(overlay)
    d=ImageDraw.Draw(image);cx=x0+21;cy=y+19
    if label=='NUEVO':
        for dx,dy in ((-5,-5),(5,-5),(0,4)):d.ellipse((cx+dx-5,cy+dy-5,cx+dx+5,cy+dy+5),fill=color)
        d.line((cx,cy+5,cx-3,cy+12),fill=color,width=3)
    elif label=='BYE':
        # A departure arrow, drawn directly rather than relying on emoji fonts.
        d.rounded_rectangle((cx-9,cy-10,cx+2,cy+10),radius=2,outline=color,width=2)
        d.line((cx-3,cy,cx+10,cy),fill=color,width=3)
        d.line((cx+5,cy-5,cx+10,cy,cx+5,cy+5),fill=color,width=3)
    else:
        d.arc((cx-9,cy-9,cx+9,cy+9),30,320,fill=color,width=3);d.polygon([(cx+9,cy-9),(cx+10,cy+2),(cx,cy-3)],fill=color)
    d.text((x0+39,cy),label,font=f,fill=color,anchor='lm')

def render_member_card(name, guild, count, kind='welcome', returning=False, cfg=None, avatar=None, background=None):
    cfg={**DEFAULTS,**(cfg or {})}; kind=kind if kind in ('welcome','goodbye','dmwelcome') else 'welcome'
    mode=cfg[kind+'_card_template'];mode=mode if mode in TEMPLATES[1:] else 'glass'
    accent=rgb(cfg[kind+'_card_accent'],DEFAULTS[kind+'_card_accent']);name_color=rgb(cfg[kind+'_card_name_color'],'#FFFFFF');text_color=rgb(cfg[kind+'_card_text_color'],'#E6E9E8')
    variables={'user':str(name),'server':str(guild),'miembros':str(count or 0)}
    def phrase(suffix,default):
        try:return validate_card_text(kind+'_card_'+suffix,cfg[kind+'_card_'+suffix] or default).format(**variables)
        except (ValueError,KeyError,TypeError):return default.format(**variables)
    title=phrase('title','¡Hasta pronto!' if kind=='goodbye' else '¡Bienvenido de nuevo!' if returning else '¡Bienvenido!')
    username=phrase('name','{user}')
    subtitle=phrase('subtitle','Gracias por ser parte de {server}.' if kind=='goodbye' else 'Bienvenido a {server}. Disfruta tu estancia.')
    W,H=1000,420
    portrait=load_image(avatar,(256,256));bg=load_image(background,(W,H))
    if bg is None and portrait is not None:bg=ImageOps.fit(portrait,(W,H)).filter(ImageFilter.GaussianBlur(32))
    if bg is None:bg=Image.new('RGB',(W,H),'#14231f')
    bg=ImageEnhance.Brightness(bg).enhance(.60 if background else .52).convert('RGBA')
    aura=Image.new('RGBA',(W,H));ad=ImageDraw.Draw(aura);ad.ellipse((-190,-220,620,470),fill=(*accent,76));ad.ellipse((590,40,1200,620),fill=(28,45,54,86));bg=Image.alpha_composite(bg,aura.filter(ImageFilter.GaussianBlur(110)))
    glass=Image.new('RGBA',(W,H));d=ImageDraw.Draw(glass)
    d.rounded_rectangle((12,12,987,407),radius=36,fill=(5,10,15,65 if mode!='minimal' else 115),outline=(255,255,255,75),width=2)
    bg.alpha_composite(glass)
    if mode=='center':
        circle_avatar(bg,portrait,name,425,36,150);d=ImageDraw.Draw(bg)
        textfit(d,title,(500,211),900,34,accent,True,'mm');textfit(d,username,(500,267),900,55,name_color,True,'mm');textfit(d,subtitle,(500,342),900,25,text_color,False,'mm')
    elif mode=='minimal':
        circle_avatar(bg,portrait,name,748,115,195);d=ImageDraw.Draw(bg)
        textfit(d,title,(65,112),640,32,accent,True);textfit(d,username,(65,192),640,60,name_color,True);textfit(d,subtitle,(65,282),640,26,text_color)
    else:
        circle_avatar(bg,portrait,name,50,95,230);d=ImageDraw.Draw(bg)
        textfit(d,title,(320,118),625,35,accent,True);textfit(d,username,(320,195),625,60,name_color,True);textfit(d,subtitle,(320,285),625,27,text_color)
    if cfg[kind+'_card_badge']:
        if kind!='goodbye':
            pill(bg,958,30,'DE REGRESO' if returning else 'NUEVO',(182,230,244) if returning else (160,238,175))
        else:
            pill(bg,958,30,'¿DE NUEVO?' if returning else 'BYE',(244,192,120) if returning else (232,181,181))
    out=io.BytesIO();bg.convert('RGB').save(out,'PNG',compress_level=3);return out.getvalue()


def render_animated_member_card(name,guild,count,kind,returning,cfg,avatar,gif_raw):
    """Composite the same member card over each GIF frame and preserve animation."""
    try:
        with Image.open(io.BytesIO(gif_raw)) as src:
            if getattr(src,'format','')!='GIF' or src.width*src.height>4_000_000:return None
            frames=[];durations=[];total=0
            for index in range(min(getattr(src,'n_frames',1),36)):
                src.seek(index);duration=max(40,min(2000,int(src.info.get('duration',100) or 100)))
                frame=src.convert('RGB');buf=io.BytesIO();frame.save(buf,'JPEG',quality=88)
                rendered=render_member_card(name,guild,count,kind,returning,cfg,avatar,buf.getvalue())
                with Image.open(io.BytesIO(rendered)) as card:frames.append(card.convert('RGB').convert('P',palette=Image.Palette.ADAPTIVE))
                durations.append(duration);total+=duration
                if total>=12000:break
            if len(frames)<2:return None
            out=io.BytesIO();frames[0].save(out,format='GIF',save_all=True,append_images=frames[1:],duration=durations,loop=0,disposal=2,optimize=False)
            return out.getvalue()
    except (OSError,ValueError,EOFError):return None

_PREVIEW_MEDIA = OrderedDict()

async def _preview_media(key, loader):
    """Short bounded cache for editor previews; actual Discord sends always fetch fresh media."""
    now=time.monotonic()
    entry=_PREVIEW_MEDIA.get(key)
    if entry and entry[0]>now:
        _PREVIEW_MEDIA.move_to_end(key)
        return entry[1]
    raw=await loader()
    if raw:
        _PREVIEW_MEDIA[key]=(now+120,raw)
        _PREVIEW_MEDIA.move_to_end(key)
        while len(_PREVIEW_MEDIA)>24:_PREVIEW_MEDIA.popitem(last=False)
    return raw

async def preview_member_card(member, cfg, kind, returning):
    """Use the actual renderer and simulated badge only; never mutate history or settings."""
    return await make_member_card(member,cfg,kind,preview=True,returning=returning)


def preview_patch(payload):
    from dashboard_fields import validate_patch
    if not isinstance(payload,dict) or set(payload)!={'kind','returning','patch'}:
        raise ValueError('Solicitud de vista previa inválida.')
    kind=payload['kind']
    if kind not in ('welcome','goodbye','dmwelcome') or type(payload['returning']) is not bool:
        raise ValueError('Tipo de tarjeta inválido.')
    patch=payload['patch']
    allowed={k for k in CARD_KEYS if k.startswith(kind+'_')} | {kind+'_upload',kind+'_image_url',kind+'_gif_enabled'}
    if not isinstance(patch,dict) or not set(patch)<=allowed or (patch.get(kind+'_card_template') not in TEMPLATES[1:] and patch.get(kind+'_gif_enabled') is not True):
        raise ValueError('Selecciona una plantilla PNG válida.')
    return kind,payload['returning'],validate_patch(patch)

async def make_member_card(member,cfg,kind,preview=False,returning=None):
    if cfg.get(kind+'_card_template',DEFAULTS[kind+'_card_template']) not in TEMPLATES[1:] and not (cfg.get(kind+'_gif_enabled') is True):return None
    try:
        if cfg.get(kind+'_gif_enabled') is True and cfg.get(kind+'_card_template','original')=='original':cfg=dict(cfg,**{kind+'_card_template':'glass'})
        raw=cfg.get(kind+'_upload');background=None;gif_source=None
        if raw:
            from nexus_embed_studio import validate_upload
            try:background=await asyncio.to_thread(validate_upload,raw)
            except (ValueError,TypeError):LOG.warning('Invalid member card upload guild=%s',member.guild.id)
        gif_enabled=cfg.get(kind+'_gif_enabled') is True
        if gif_enabled and background and background.startswith(b'GIF'):
            gif_source=background
        async def get_avatar():
            if preview:
                return await _preview_media(('avatar',str(member.display_avatar.url)),lambda:avatar_bytes(member))
            return await avatar_bytes(member)
        async def get_background(url):
            if preview:return await _preview_media(('background',url),lambda:background_bytes(url))
            return await background_bytes(url)
        image_url=cfg.get(kind+'_image_url')
        if gif_enabled and not gif_source and image_url and str(image_url).lower().split('?',1)[0].endswith('.gif'):
            fetched=await get_background(image_url)
            if fetched and fetched.startswith(b'GIF'):gif_source=fetched
        if background is None and image_url:
            avatar,background=await asyncio.gather(get_avatar(),get_background(image_url))
        else:avatar=await get_avatar()
        if returning is None:
            returning=False
            if kind!='goodbye' and not preview:
                try:returning=await asyncio.to_thread(is_returning,member.guild.id,member.id)
                except (OSError,ValueError):LOG.warning('Member history unavailable guild=%s',member.guild.id)
        if gif_source:
            animated=await asyncio.wait_for(asyncio.to_thread(render_animated_member_card,member.display_name,member.guild.name,member.guild.member_count,kind,returning,cfg,avatar,gif_source),timeout=15)
            if animated:return animated
        return await asyncio.wait_for(asyncio.to_thread(render_member_card,member.display_name,member.guild.name,member.guild.member_count,kind,returning,cfg,avatar,background),timeout=10)
    except Exception:LOG.exception('Member card failed guild=%s',member.guild.id);return None

async def send_member_card(channel,member,cfg,kind,embed,message,link_opts,preview=False,returning=None):
    """Return False to preserve the legacy send path when rendering/attachments fail."""
    if cfg.get(kind+'_card_template',DEFAULTS[kind+'_card_template']) not in TEMPLATES[1:] and not cfg.get(kind+'_gif_enabled'):return False
    import discord
    perms=channel.permissions_for(member.guild.me)
    if not perms.attach_files:return False
    raw=await make_member_card(member,cfg,kind,preview,returning=returning)
    if not raw:return False
    filename='nexus-'+kind+('.gif' if raw.startswith(b'GIF') else '.png')
    opts=dict(link_opts,allowed_mentions=discord.AllowedMentions.none())
    for use_embed in ([True,False] if cfg.get(kind+'_mode')!='text' and perms.embed_links else [False]):
        attachment=discord.File(io.BytesIO(raw),filename=filename)
        try:
            if use_embed:
                card_embed=embed.copy()
                card_embed.set_image(url='attachment://'+filename)
                await channel.send(embed=card_embed,file=attachment,**opts)
            else:await channel.send(message,file=attachment,**opts)
            return True
        except discord.Forbidden:continue
        except discord.HTTPException as exc:
            LOG.warning('Member card send failed guild=%s status=%s',member.guild.id,exc.status)
            if exc.status in (400,413):continue # rejected payload; safe fallback
            return True # ambiguous outcome: don't duplicate
    return False
