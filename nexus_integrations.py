"""Public metadata integrations, never downloads media or requests arbitrary hosts."""
import os,re,asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple
from urllib.parse import quote,urlsplit
import requests
INTEGRATIONS=[('Spotify','Busca canciones y artistas.','spotify','SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET'),('Instagram','Consulta publicaciones públicas mediante oEmbed.','instagram','META_OEMBED_TOKEN'),('TikTok','Consulta vídeos públicos mediante oEmbed.','tiktok',''),('Roblox','Perfiles, avatar, amigos y seguidores públicos.','roblox',''),('GitHub','Perfiles, repositorios, seguidores y estrellas.','github',''),('Minecraft','Perfiles Java, UUID y avatar de skin.','minecraft',''),('YouTube','Consulta título y autor de vídeos públicos.','youtube',''),('Discord','Consulta información pública de invitaciones.','discord','')]
class IntegrationError(Exception): pass

class Result(NamedTuple):
    title: str
    description: str
    url: str
    thumbnail: str = ''

REQUIRED_KEYS = {'spotify': ('SPOTIFY_CLIENT_ID','SPOTIFY_CLIENT_SECRET'),
                 'instagram': ('META_OEMBED_TOKEN',)}

def integration_enabled(platform):
    return all(os.getenv(k,'').strip() for k in REQUIRED_KEYS.get(platform,()))

def optional_fetch(url, **kw):
    try:
        d=fetch(url, **kw)
        return d if isinstance(d,dict) else {}
    except (IntegrationError, ValueError, TypeError):
        return {}

def image_url(value):
    if not isinstance(value,str) or len(value)>2048: return ''
    try:
        p=urlsplit(value)
        return value if p.scheme=='https' and p.hostname and not p.username and not p.password else ''
    except ValueError: return ''

def shown(value):
    return str(value) if value is not None and value!='' else 'No disponible'

def count(data, key='count'):
    v=data.get(key)
    return f'{v:,}'.replace(',','.') if type(v) is int and v>=0 else 'No disponible'


def fetch(url,**kw):
    try:
        r=requests.request(kw.pop('method','GET'),url,timeout=9,allow_redirects=False,**kw)
        if r.status_code!=200: raise IntegrationError(f'La plataforma respondió HTTP {r.status_code}. Comprueba acceso o datos.')
        return r.json()
    except requests.RequestException: raise IntegrationError('No se pudo consultar la plataforma.') from None

def lookup(platform,q):
    q=q.strip()
    if not q or len(q)>250: raise IntegrationError('Consulta inválida.')
    if platform=='youtube':
        p=urlsplit(q)
        if p.scheme!='https' or p.netloc not in ('youtube.com','www.youtube.com','youtu.be'): raise IntegrationError('Usa una URL HTTPS oficial de YouTube.')
        from urllib.parse import parse_qs
        video=(p.path.strip('/') if p.netloc=='youtu.be' else (p.path.split('/')[-1] if p.path.startswith('/shorts/') else parse_qs(p.query).get('v',[''])[0] if p.path=='/watch' else ''))
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}',video): raise IntegrationError('Usa el enlace de un vídeo público.')
        url='https://www.youtube.com/watch?v='+video
        d=fetch('https://www.youtube.com/oembed',params={'url':url,'format':'json'})
        return Result(d.get('title') or 'Vídeo de YouTube', '### Información del vídeo\n**Canal:** '+shown(d.get('author_name'))+'\n**Plataforma:** YouTube\n> Las vistas y los suscriptores requieren una API adicional.',url,image_url(d.get('thumbnail_url')) or 'https://i.ytimg.com/vi/'+video+'/hqdefault.jpg')
    if platform=='discord':
        code=q
        if q.startswith('https://'):
            p=urlsplit(q)
            if p.netloc=='discord.gg': code=p.path.strip('/')
            elif p.netloc in ('discord.com','www.discord.com') and p.path.startswith('/invite/'): code=p.path.removeprefix('/invite/').strip('/')
            else: raise IntegrationError('Usa una invitación oficial de Discord.')
        if not re.fullmatch(r'[A-Za-z0-9_-]{2,100}',code): raise IntegrationError('Invitación inválida.')
        d=fetch('https://discord.com/api/v10/invites/'+code,params={'with_counts':'true'})
        guild=d.get('guild') or {}
        gid=str(guild.get('id','')); icon=str(guild.get('icon') or '')
        thumb=f'https://cdn.discordapp.com/icons/{gid}/{icon}.png?size=256' if gid.isdigit() and re.fullmatch(r'(?:a_)?[a-f0-9]+',icon) else ''
        return Result(guild.get('name') or 'Invitación Discord',f"### Comunidad Discord\n**Miembros aproximados:** {count(d,'approximate_member_count')}\n**En línea:** {count(d,'approximate_presence_count')}\n**Canal:** {shown((d.get('channel') or {}).get('name'))}\n**Descripción:** {shown(guild.get('description'))}",'https://discord.gg/'+code,thumb)
    if platform=='github':
        headers={'Accept':'application/vnd.github+json','User-Agent':'NexusGuard'}
        if os.getenv('GITHUB_TOKEN'): headers['Authorization']='Bearer '+os.environ['GITHUB_TOKEN']
        if re.fullmatch(r'[A-Za-z0-9-]{1,39}',q):
            d=fetch('https://api.github.com/users/'+q,headers=headers)
            return Result(d.get('name') or d['login'],f"### Perfil de GitHub\n**Usuario:** @{d['login']}\n**Seguidores:** {count(d,'followers')} · **Siguiendo:** {count(d,'following')}\n**Repositorios públicos:** {count(d,'public_repos')}\n**Biografía:** {shown(d.get('bio'))}",d['html_url'],image_url(d.get('avatar_url')))
        if not re.fullmatch(r'[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}',q) or q.split('/')[1] in ('.','..'): raise IntegrationError('Usa propietario/repositorio o un usuario de GitHub.')
        d=fetch('https://api.github.com/repos/'+q,headers=headers)
        return Result(d['full_name'],f"### Repositorio público\n{d.get('description') or 'Sin descripción'}\n\n**Estrellas:** {count(d,'stargazers_count')} · **Forks:** {count(d,'forks_count')}\n**Issues abiertas:** {count(d,'open_issues_count')}\n**Lenguaje:** {shown(d.get('language'))}\n**Licencia:** {shown((d.get('license') or {}).get('name'))}",d['html_url'],image_url((d.get('owner') or {}).get('avatar_url')))
    if platform=='roblox':
        if not re.fullmatch(r'[A-Za-z0-9_]{3,20}',q): raise IntegrationError('Usa un nombre de usuario de Roblox.')
        rows=fetch('https://users.roblox.com/v1/usernames/users',method='POST',json={'usernames':[q],'excludeBannedUsers':True}).get('data',[])
        if not rows: raise IntegrationError('Usuario no encontrado.')
        d=rows[0]; uid=str(d['id'])
        if not uid.isdigit(): raise IntegrationError('ID de Roblox inválido.')
        user=f'https://users.roblox.com/v1/users/{uid}'
        friends=f'https://friends.roblox.com/v1/users/{uid}'
        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs=[pool.submit(optional_fetch,u,**kw) for u,kw in [
                (user,{}), (friends+'/friends/count',{}), (friends+'/followers/count',{}),
                (friends+'/followings/count',{}),
                ('https://thumbnails.roblox.com/v1/users/avatar-headshot',{'params':{'userIds':uid,'size':'420x420','format':'Png','isCircular':'false'}})]]
            profile,fr,fo,fg,avatars=[job.result() for job in jobs]
        images=avatars.get('data') or []
        thumb=image_url(images[0].get('imageUrl')) if images and isinstance(images[0],dict) and images[0].get('state')=='Completed' else ''
        created=profile.get('created')
        bio=str(profile.get('description') or 'Sin descripción publicada.')[:650] if profile else 'No disponible'
        verified=' · ✓ Verificado' if profile.get('hasVerifiedBadge') or d.get('hasVerifiedBadge') else ''
        return Result(profile.get('displayName') or d.get('displayName') or d['name'],f"### Perfil de Roblox{verified}\n**Usuario:** @{d['name']}\n**ID:** `{uid}`\n**Amigos / conexiones:** {count(fr)}\n**Seguidores:** {count(fo)}\n**Siguiendo:** {count(fg)}\n**Cuenta creada:** {str(created)[:10] if created else 'No disponible'}\n\n**Biografía**\n{bio}",f'https://www.roblox.com/users/{uid}/profile',thumb)
    if platform=='minecraft':
        if not re.fullmatch(r'[A-Za-z0-9_]{3,16}',q): raise IntegrationError('Usa un nombre de Minecraft Java.')
        d=fetch('https://api.mojang.com/users/profiles/minecraft/'+quote(q,safe=''))
        uid=str(d['id'])
        thumb='https://crafatar.com/avatars/'+uid+'?size=256&overlay' if re.fullmatch(r'[a-fA-F0-9]{32}',uid) else ''
        return Result(d['name'],f"### Minecraft Java\n**Jugador:** {d['name']}\n**UUID:** `{uid}`\n> Minecraft no publica contadores globales de amigos o seguidores.",'https://www.minecraft.net/',thumb)
    if platform=='spotify':
        cid=os.getenv('SPOTIFY_CLIENT_ID'); secret=os.getenv('SPOTIFY_CLIENT_SECRET')
        if not cid or not secret: raise IntegrationError('Spotify aún no está configurado por el propietario.')
        t=fetch('https://accounts.spotify.com/api/token',method='POST',auth=(cid,secret),data={'grant_type':'client_credentials'})['access_token']
        market=os.getenv('SPOTIFY_MARKET','CO').strip().upper()
        if not re.fullmatch(r'[A-Z]{2}',market):raise IntegrationError('SPOTIFY_MARKET debe ser un código de país de dos letras.')
        rows=fetch('https://api.spotify.com/v1/search',headers={'Authorization':'Bearer '+t},params={'q':q,'type':'track','limit':3,'market':market}).get('tracks',{}).get('items',[])
        if not rows: raise IntegrationError('No encontré canciones.')
        return Result('Resultados de Spotify','\n\n'.join(f"**{r['name']}** — {', '.join(a['name'] for a in r['artists'])}\n{r['external_urls']['spotify']}" for r in rows),rows[0]['external_urls']['spotify'],image_url(((rows[0].get('album') or {}).get('images') or [{}])[0].get('url')))
    if platform in ('instagram','tiktok'):
        p=urlsplit(q)
        hosts={'instagram':{'instagram.com','www.instagram.com'},'tiktok':{'tiktok.com','www.tiktok.com'}}
        if p.scheme!='https' or p.netloc.lower() not in hosts[platform]: raise IntegrationError('Usa un enlace HTTPS oficial a una publicación pública.')
        if platform=='tiktok':
            if not re.fullmatch(r'/@[\w.-]+/video/\d+/?',p.path): raise IntegrationError('Usa la URL completa del vídeo, no un enlace corto.')
            d=fetch('https://www.tiktok.com/oembed',params={'url':q})
        else:
            if not re.fullmatch(r'/(?:p|reel|tv)/[\w-]+/?',p.path): raise IntegrationError('Usa un enlace a una publicación o reel.')
            token=os.getenv('META_OEMBED_TOKEN')
            if not token: raise IntegrationError('Instagram requiere un token oEmbed de Meta configurado por el propietario.')
            d=fetch('https://graph.facebook.com/'+os.getenv('META_GRAPH_VERSION','v23.0')+'/instagram_oembed',params={'url':q,'access_token':token})
        return Result(platform.capitalize(),f"### Publicación pública\n**{d.get('title') or 'Publicación pública'}**\n**Autor:** {shown(d.get('author_name'))}\n> Los likes, vistas y seguidores no se incluyen en esta consulta oEmbed.",q,image_url(d.get('thumbnail_url')))
    raise IntegrationError('Plataforma desconocida.')

def install(bot):
    import discord
    from discord import app_commands
    from nexus_ui import studio_embed,auto_banner,set_style_context,emoji
    from urllib.parse import urlsplit
    import time
    from collections import OrderedDict
    recent=OrderedDict()
    labels={k:n for n,_,k,_ in INTEGRATIONS}
    examples={'spotify':'Nombre de una canción o artista','instagram':'URL HTTPS de un reel o publicación','tiktok':'URL completa de un vídeo público','roblox':'Nombre de usuario de Roblox','github':'usuario o propietario/repositorio','minecraft':'Nombre de jugador Java','youtube':'URL de un vídeo público','discord':'Código o enlace de invitación'}
    group=app_commands.Group(name='integraciones',description='Nexus Connect · plataformas públicas')
    legacy=app_commands.Group(name='integraciones',description='Consulta plataformas públicas')
    async def run(i,plataforma,consulta):
        key=(i.guild_id,i.user.id); now=time.monotonic()
        if now-recent.get(key,-100)<4:
            return await i.response.send_message('Espera unos segundos antes de otra consulta.',ephemeral=True)
        recent[key]=now; recent.move_to_end(key)
        while len(recent)>4096: recent.popitem(last=False)
        if not integration_enabled(plataforma):
            return await i.response.send_message('Esta integración está desactivada: necesita credenciales del propietario del bot.',ephemeral=True)
        await i.response.defer(thinking=True)
        set_style_context(bot,i.guild)
        try:
            title,desc,url,thumbnail=await asyncio.to_thread(lookup,plataforma,consulta)
            if urlsplit(url).scheme!='https': raise IntegrationError('Enlace no válido.')
        except (IntegrationError,KeyError,TypeError,ValueError) as exc:
            detail=str(exc) if isinstance(exc,IntegrationError) else 'Respuesta inesperada de la plataforma.'
            e=studio_embed('Consulta no disponible',detail,kind='error',color=0xEF5675)
            return await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        e=studio_embed(str(title)[:200],str(desc)[:3500],kind='web',color=0xD4AF37)
        e.set_author(name='NEXUS CONNECT / '+labels[plataforma].upper(),icon_url=bot.user.display_avatar.url if bot.user else None)
        if thumbnail: e.set_thumbnail(url=thumbnail)
        e.set_footer(text='NexusGuard · Información pública de la plataforma')
        v=discord.ui.View(); v.add_item(discord.ui.Button(label='Abrir '+labels[plataforma],url=url))
        await i.followup.send(embed=e,view=v,allowed_mentions=discord.AllowedMentions.none(),**auto_banner(e,i.guild,kind='web',channel=i.channel))
    def make_command(platform):
        @app_commands.describe(consulta=examples[platform])
        async def callback(i:discord.Interaction,consulta:app_commands.Range[str,1,250]):
            await run(i,platform,consulta)
        return app_commands.Command(name=platform,description='Consultar '+labels[platform],callback=callback)
    for platform in labels: group.add_command(make_command(platform))
    @legacy.command(name='buscar',description='Busca contenido público en una plataforma')
    @app_commands.choices(plataforma=[app_commands.Choice(name=n,value=k) for n,_,k,_ in INTEGRATIONS])
    async def buscar(i:discord.Interaction,plataforma:str,consulta:app_commands.Range[str,1,250]):
        await run(i,plataforma,consulta)
    bot.nexus_groups['informacion'].add_command(legacy)
    bot.tree.add_command(group)
