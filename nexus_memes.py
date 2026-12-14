"""Keyless Meme Center. No arbitrary URL fetching, limited requests and safe fallback."""
import asyncio
import logging
import random
import re
import time
import unicodedata
from collections import deque, OrderedDict
from urllib.parse import urlsplit, quote
import aiohttp

LOG=logging.getLogger(__name__)
CATEGORIES={'mix':('memes','wholesomememes','me_irl','gamingmemes'),'wholesome':('wholesomememes',),'animals':('AnimalMemes','catmemes'),'gaming':('gamingmemes','gaming'),'tech':('ProgrammerHumor',),'cats':('catmemes',)}
SITE_LINKS=(('Memedroid','https://es.memedroid.com/','Memes en español'),('Reddit','https://www.reddit.com/r/memes/','Comunidades y humor diario'),('Imgflip','https://imgflip.com/','Crea memes con plantillas'),('Know Your Meme','https://knowyourmeme.com/','Historia y tendencias de memes'),('GIPHY','https://giphy.com/','GIFs y reacciones'))
# Original Spanish captions, rendered by the open Memegen API if Reddit is unavailable.
LOCAL_CAPTIONS=(('drake','Reiniciar el servidor sin backup','Hacer backup antes de tocar nada'),('drake','Dormir temprano','Un meme más y ya'),('fine','Cuando dices que solo vas a cambiar una línea','Todo está bien'),('success','Por fin funciona','Y no tuve que reiniciar'),('buzz','Memes','Memes por todas partes'),('doge','Mucho meme','Muy comunidad'),('drake','Abrir veinte tickets','Leer las preguntas frecuentes'),('fine','Cuando el ping sube','Era mi conexión'),('success','El bot por fin responde','Momento de celebrar'),('buzz','Roles','Roles por todas partes'),('doge','Mucho código','Poco sueño'))
_cache={};_recent=OrderedDict();_cooldown=OrderedDict();_lock=asyncio.Lock();_last_fetch=0;_blocked_until=0

def safe_url(value,hosts):
    if not isinstance(value,str) or len(value)>500:return False
    try:
        p=urlsplit(value)
        return p.scheme=='https' and p.hostname in hosts and not (p.username or p.password or p.port not in (None,443))
    except ValueError:return False

def clean_meme(row,subreddit):
    if not isinstance(row,dict) or row.get('nsfw') is not False or row.get('spoiler') is not False:return None
    if str(row.get('subreddit','')).casefold()!=subreddit.casefold():return None
    url=row.get('url');post=row.get('postLink');title=row.get('title')
    if not safe_url(url,{'i.redd.it','i.imgur.com','preview.redd.it'}) or not re.search(r'\.(png|jpe?g|webp|gif)$',urlsplit(url).path,re.I):return None
    if not safe_url(post,{'reddit.com','www.reddit.com','redd.it'}):return None
    if not isinstance(title,str) or not title.strip() or len(title)>300:return None
    if type(row.get('ups')) is not int or row['ups']<10:return None
    return {'url':url,'post':post,'title':title[:180],'source':'Reddit · r/'+subreddit,'ups':row['ups']}

def fallback(category):
    # Retain the previous reaction GIFs as a separate, keyless fallback.
    from nexus_meme_pool import FALLBACK_GIFS
    if category in ('animals','cats'):
        gifs=FALLBACK_GIFS[24:29]+FALLBACK_GIFS[44:49]
        return {'url':random.choice(gifs or FALLBACK_GIFS),'post':'https://giphy.com/','title':'Una reacción para tu día','source':'GIPHY · colección de NexusGuard'}
    template,top,bottom=random.choice(LOCAL_CAPTIONS)
    def encode(t):return quote(t.replace('_','__').replace('-','--').replace(' ','_'),safe='')
    return {'url':f'https://api.memegen.link/images/{template}/{encode(top)}/{encode(bottom)}.png','post':'https://memegen.link/','title':'Un meme para tu día','source':'Memegen · humor de NexusGuard'}

async def get_meme(category,guild_id=0):
    global _last_fetch,_blocked_until
    category=category if category in CATEGORIES else 'mix';now=time.monotonic()
    history=_recent.setdefault(guild_id,deque(maxlen=20));_recent.move_to_end(guild_id)
    while len(_recent)>500:_recent.popitem(last=False)
    # Requests arriving during a refresh can use the local fallback instead of queuing.
    if _lock.locked():
        result=fallback(category);history.append(result['url']);return result
    async with _lock:
        for sub in random.sample(CATEGORIES[category],len(CATEGORIES[category])):
            expires,rows=_cache.get(sub,(0,[]))
            if expires>now:
                options=[r for r in rows if r['url'] not in history]
                if options:
                    result=random.choice(options);history.append(result['url']);return result
        if now>=_blocked_until and now-_last_fetch>=2:
            _last_fetch=now;sub=random.choice(CATEGORIES[category])
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5),headers={'User-Agent':'NexusGuard Meme Center/1.0'}) as session:
                    async with session.get(f'https://meme-api.com/gimme/{sub}/8',allow_redirects=False) as response:
                        if response.status==429:_blocked_until=now+60
                        elif response.status==200:
                            raw=bytearray()
                            async for chunk in response.content.iter_chunked(16384):
                                raw.extend(chunk)
                                if len(raw)>262144:break
                            if len(raw)<=262144:
                                import json
                                d=json.loads(raw);rows=[m for r in d.get('memes',[])[:8] if (m:=clean_meme(r,sub))]
                                _cache[sub]=(now+300,rows)
                                options=[r for r in rows if r['url'] not in history]
                                if options:
                                    result=random.choice(options);history.append(result['url']);return result
                        else:_blocked_until=now+20
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,AttributeError):
                _blocked_until=now+20;LOG.debug('Meme provider unavailable')
    result=fallback(category)
    for _ in range(5):
        if result['url'] not in history:break
        result=fallback(category)
    history.append(result['url']);return result

async def send_meme(dest,user,category='mix',mode='embed'):
    import discord
    guild=getattr(dest,'guild',None);gid=getattr(guild,'id',0)
    channel=getattr(dest,'channel',dest);key=(gid,getattr(channel,'id',0));now=time.monotonic()
    if _cooldown.get(key,0)>now:return False
    _cooldown[key]=now+7;_cooldown.move_to_end(key)
    while len(_cooldown)>1000:_cooldown.popitem(last=False)
    data=await get_meme(category,gid)
    e=discord.Embed(title='✦ '+discord.utils.escape_markdown(data['title']),color=0x719584)
    e.set_author(name='NEXUSGUARD / MEME CENTER');e.description='Un descanso para tu comunidad.';e.set_image(url=data['url']);e.set_footer(text=data['source'])
    view=discord.ui.View();view.add_item(discord.ui.Button(label='Ver fuente',url=data['post']))
    try:
        if mode=='text':await dest.send(f'✦ {discord.utils.escape_markdown(data["title"])}\n{data["url"]}\nFuente: {data["source"]}',view=view,allowed_mentions=discord.AllowedMentions.none())
        else:await dest.send(embed=e,view=view,allowed_mentions=discord.AllowedMentions.none())
        return True
    except discord.HTTPException:LOG.warning('Meme delivery failed guild=%s',gid);return False

async def recommend(dest,mode='embed'):
    import discord
    e=discord.Embed(title='✦ Páginas para encontrar memes',description='Explora comunidades, GIFs y creadores de memes. Los sitios externos pueden contener contenido no apto para todos.',color=0x719584)
    for name,url,desc in SITE_LINKS:e.add_field(name=name,value=f'[{desc}]({url})',inline=False)
    try:
        if mode=='text':await dest.send('✦ Páginas de memes\n'+'\n'.join(f'{n}: {u}' for n,u,_ in SITE_LINKS),allowed_mentions=discord.AllowedMentions.none())
        else:await dest.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
        return True
    except discord.HTTPException:return False


def trigger(content):
    text=' '.join(''.join(c for c in unicodedata.normalize('NFKD',content.casefold()) if not unicodedata.combining(c)).split()).strip('¿?¡!.')
    if text in ('meme','memes'):return 'meme'
    if text in ('paginas para memes','paginas de memes','donde encontrar memes','donde puedo encontrar memes','recomienda paginas de memes','recomiendame paginas de memes','recomiendame paginas para memes','webs de memes','sitios de memes'):return 'sites'
    return None

async def on_message(message,cfg):
    if not cfg.get('memes_enabled') or not message.guild or message.author.bot or str(cfg.get('memes_channel'))!=str(message.channel.id):return False
    kind=trigger(message.content or '')
    if not kind:return False
    p=message.channel.permissions_for(message.guild.me)
    if not (p.view_channel and p.send_messages and (p.embed_links or cfg.get('memes_mode')=='text')):return False
    if kind=='sites':
        if not cfg.get('memes_recommendations',True):return False
        key=(message.guild.id,message.channel.id,'sites');now=time.monotonic()
        if _cooldown.get(key,0)<=now:
            _cooldown[key]=now+15;_cooldown.move_to_end(key)
            while len(_cooldown)>1000:_cooldown.popitem(last=False)
            await recommend(message.channel,cfg.get('memes_mode','embed'))
    else:await send_meme(message.channel,message.author,cfg.get('memes_category','mix'),cfg.get('memes_mode','embed'))
    return True
