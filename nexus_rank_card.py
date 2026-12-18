"""Static, per-request XP cards. No network access in the renderer."""
import io
import asyncio
import logging
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageEnhance, ImageFilter

LOG = logging.getLogger(__name__)
W, H = 1000, 360

def progress_values(xp, lower, upper):
    span = max(1, int(upper)-int(lower))
    progress = max(0, min(span, int(xp)-int(lower)))
    return progress, span, progress/span

def font(size, bold=False):
    name = 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
    for path in (name, '/usr/share/fonts/truetype/dejavu/'+name):
        try: return ImageFont.truetype(path, size)
        except OSError: pass
    return ImageFont.load_default(size=size)

def fit_text(draw, value, width, size, bold=False):
    value = ' '.join(str(value).split())[:120] or 'Miembro'
    f = font(size, bold)
    while len(value)>1 and draw.textlength(value, font=f)>width:
        value=value[:-1]
    return value, f

def member_badge(member):
    if member.id == getattr(member.guild,"owner_id",None): return 'owner'
    perms=getattr(member,"guild_permissions",None)
    if getattr(perms,"administrator",False): return 'admin'
    if any(getattr(perms,k,False) for k in ('manage_guild','manage_roles','ban_members','kick_members','moderate_members')): return 'staff'
    return ''


def render_card(name, guild, xp, level, lower, upper, pos=None, old=None, accent=0xD4AF37, avatar=None, background=None, badge='', joined=None):
    from nexus_member_cards import load_image, circle_avatar, textfit
    accent=tuple((int(accent)>>s)&255 for s in (16,8,0))
    portrait=load_image(avatar,(256,256))
    image=load_image(background,(W,H))
    if image is None and portrait is not None:image=ImageOps.fit(portrait,(W,H)).filter(ImageFilter.GaussianBlur(15))
    if image is None:image=Image.new('RGB',(W,H),'#202725')
    image=ImageEnhance.Brightness(image).enhance(.65).convert('RGBA')
    glass=Image.new('RGBA',(W,H));d=ImageDraw.Draw(glass)
    d.rounded_rectangle((5,5,W-6,H-6),radius=34,fill=(9,12,16,45),outline=(255,255,255,95),width=3)
    d.rounded_rectangle((322,250,967,273),radius=12,fill=(10,12,16,145))
    image.alpha_composite(glass)
    circle_avatar(image,portrait,name,34,53,255)
    d=ImageDraw.Draw(image)
    if badge in ('owner','admin','staff'):
        overlay=Image.new('RGBA',(W,H));o=ImageDraw.Draw(overlay);o.rounded_rectangle((838,24,968,75),radius=20,fill=(15,18,20,155));image.alpha_composite(overlay);d=ImageDraw.Draw(image)
        if badge in ('owner','admin'):
            d.polygon([(851,40),(863,50),(874,34),(886,50),(898,40),(892,64),(857,64)],fill=(244,193,68));d.rounded_rectangle((857,66,892,69),radius=1,fill=(244,193,68))
        else:d.polygon([(852,35),(894,35),(890,57),(873,68),(856,57)],fill=accent)
        d.text((929,51),{'owner':'OWNER','admin':'ADMIN','staff':'STAFF'}[badge],font=font(12,True),fill='white',anchor='mm')
    textfit(d,name,(645,132),625,76,(255,255,255),True,'mm')
    textfit(d,guild if old is None else f"{guild} · Nivel {old} → {level}",(645,192),610,23,(232,235,235),False,'mm')
    p,span,frac=progress_values(xp,lower,upper)
    x0,y0,x1,y1=322,250,967,273
    pixels=round((x1-x0)*frac)
    if pixels:d.rounded_rectangle((x0,y0,x0+pixels,y1),radius=min(11,pixels//2),fill=accent)
    d.text((960,232),f'{frac:.1%}',font=font(19,True),fill='white',anchor='ra',stroke_width=1,stroke_fill='#151819')
    # Bottom frosted pills, with real progress / rank and membership date.
    meta=[(322,637,f'{p:,} / {span:,} XP'),(647,814,f'RANK #{pos if pos is not None else "—"} · Lvl {level}'),(824,967,joined or f'Total {xp:,} XP')]
    overlay=Image.new('RGBA',(W,H));o=ImageDraw.Draw(overlay)
    for a,b,label in meta:o.rounded_rectangle((a,291,b,335),radius=19,fill=(13,15,18,160))
    image.alpha_composite(overlay);d=ImageDraw.Draw(image)
    for i,(a,b,label) in enumerate(meta):textfit(d,label,((a+b)//2,313),b-a-16,20,accent if i==1 else (250,250,250),True,'mm')
    out=io.BytesIO();image.convert('RGB').save(out,format='PNG',optimize=True);return out.getvalue()


def render_animated_rank_card(name,guild,xp,level,lower,upper,pos,old,accent,avatar,gif_raw,badge='',joined=None):
    """Render the full rank card, including avatar and XP text, over animated GIF frames."""
    try:
        frames=[];durations=[];total=0
        with Image.open(io.BytesIO(gif_raw)) as src:
            if getattr(src,'format','')!='GIF' or src.width*src.height>4_000_000:return None
            for i in range(min(getattr(src,'n_frames',1),36)):
                src.seek(i);duration=max(40,min(2000,int(src.info.get('duration',100) or 100)))
                b=io.BytesIO();src.convert('RGB').save(b,'JPEG',quality=88)
                raw=render_card(name,guild,xp,level,lower,upper,pos,old,accent,avatar,b.getvalue(),badge,joined)
                with Image.open(io.BytesIO(raw)) as im:frames.append(im.convert('RGB').convert('P',palette=Image.Palette.ADAPTIVE))
                durations.append(duration);total+=duration
                if total>=12000:break
        if len(frames)<2:return None
        out=io.BytesIO();frames[0].save(out,format='GIF',save_all=True,append_images=frames[1:],duration=durations,loop=0,disposal=2,optimize=False);return out.getvalue()
    except (OSError,ValueError,EOFError):return None

async def avatar_bytes(member):
    try:
        return await asyncio.wait_for(member.display_avatar.replace(size=256,format='png').read(),timeout=5)
    except Exception as exc:
        LOG.warning('Rank avatar unavailable: %s',type(exc).__name__);return None

async def background_bytes(url):
    """Only Discord image CDN URLs, never an arbitrary server-side URL fetch."""
    from urllib.parse import urlsplit
    import aiohttp
    try:
        p=urlsplit(url)
        if p.scheme!='https' or p.hostname not in {'cdn.discordapp.com','media.discordapp.net'} or p.username or p.password or p.port not in (None,443):return None
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            async with session.get(url,allow_redirects=False) as response:
                if response.status!=200 or (response.content_length or 0)>1048576:return None
                raw=bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw)>1048576:return None
                return bytes(raw)
    except (ValueError,OSError,asyncio.TimeoutError,aiohttp.ClientError):return None
