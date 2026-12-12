"""Music: bounded metadata queue, fresh streams and interactive controls."""
import asyncio
import os
import random
import shutil
import time
from collections import deque
from dataclasses import dataclass
from urllib.parse import urlparse
import discord
from discord.ext import commands
import yt_dlp
from nexus_ui import studio_embed, banner, set_style_context, auto_banner, set_command_style

@dataclass
class Track:
    url: str
    title: str
    requester: str
    duration: int = 0
    thumbnail: str = ''
    artist: str = ''
    stream: str = ''
    resolved: float = 0

def options(flat=False):
    opts={'format':'bestaudio/best','quiet':True,'no_warnings':True,'skip_download':True,'socket_timeout':12,'retries':1,'extractor_retries':1,'playlistend':25,'noplaylist':False,'extract_flat':'in_playlist' if flat else False}
    cookies=os.getenv('YTDLP_COOKIES_FILE','').strip()
    if cookies and os.path.isfile(cookies): opts['cookiefile']=cookies
    deno=shutil.which('deno')
    if deno: opts['js_runtimes']={'deno':{'path':deno}}
    return opts

def extract(query,flat=False):
    with yt_dlp.YoutubeDL(options(flat)) as ydl: return ydl.extract_info(query,download=False)

def valid_youtube(url):
    p=urlparse(url); return p.scheme in ('http','https') and (p.hostname in ('youtube.com','www.youtube.com','m.youtube.com','music.youtube.com','youtu.be')) and not p.username and not p.password

def track_from(data,requester):
    url=data.get('webpage_url') or data.get('original_url') or ''
    if not valid_youtube(url):
        ident=data.get('id',''); url='https://www.youtube.com/watch?v='+ident
    stream=data.get('url','') if data.get('format_id') else ''
    return Track(url,str(data.get('title') or 'Sin título')[:200],requester,int(data.get('duration') or 0),data.get('thumbnail') or '',data.get('uploader') or data.get('artist') or '',stream,time.monotonic() if stream else 0)

def duration(sec):
    sec=max(0,int(sec or 0)); return f'{sec//60}:{sec%60:02d}'

class Player:
    def __init__(self,guild):
        self.guild=guild; self.queue=deque(); self.current=None; self.channel=None; self.volume=.5; self.loop=False; self.loop_queue=False; self.lock=asyncio.Lock(); self.started=0; self.paused_at=None; self.paused_total=0; self.generation=0
    def progress(self):
        return max(0,(self.paused_at or time.monotonic())-self.started-self.paused_total) if self.current else 0
    def embed(self):
        t=self.current; elapsed=min(self.progress(),t.duration) if t.duration else self.progress(); bar_count=min(12,int(elapsed/max(t.duration,1)*12)) if t.duration else 0
        e=studio_embed('Nexus Music • Ahora suena',f'### [{discord.utils.escape_markdown(t.title)}]({t.url})\n> {discord.utils.escape_markdown(t.artist or "YouTube")}\n\n`{duration(elapsed)}` {"▰"*bar_count}{"▱"*(12-bar_count)} `{duration(t.duration) if t.duration else "EN VIVO"}`\n\n**Solicitó:** {discord.utils.escape_markdown(t.requester)}\n**Volumen:** {round(self.volume*100)}% · **Cola:** {len(self.queue)}\n**Estado:** {"Pausado" if self.paused_at else "Reproduciendo"}',kind='music',color=0x7856D9)
        if t.thumbnail.startswith('https://'): e.set_thumbnail(url=t.thumbnail)
        return e

class Controls(discord.ui.View):
    def __init__(self,cog,p): super().__init__(timeout=900); self.cog=cog; self.p=p; self.track=p.current
    async def interaction_check(self,i):
        v=self.p.guild.voice_client; member=i.user
        if v and getattr(member,'voice',None) and member.voice.channel==v.channel and self.p.current is self.track: return True
        await i.response.send_message('Entra al canal de voz actual y abre los controles de la canción vigente.',ephemeral=True); return False
    @discord.ui.button(label='Pausa / reanudar',emoji='⏯️',style=discord.ButtonStyle.primary)
    async def pause(self,i,b):
        self.cog.toggle_pause(self.p); await i.response.send_message(embed=self.p.embed(),ephemeral=True)
    @discord.ui.button(label='Saltar',emoji='⏭️',style=discord.ButtonStyle.secondary)
    async def skip(self,i,b):
        self.p.loop=False; self.p.guild.voice_client.stop(); await i.response.send_message('⏭️ Saltando canción.',ephemeral=True)
    @discord.ui.button(label='Detener',emoji='⏹️',style=discord.ButtonStyle.danger)
    async def stop(self,i,b):
        await i.response.defer(ephemeral=True); await self.cog.disconnect(self.p); await i.followup.send('Reproductor detenido.',ephemeral=True)

class Music(commands.Cog):
    def __init__(self,bot): self.bot=bot; self.players={}; self.extract_slots=asyncio.Semaphore(4)
    def get_player(self,ctx):
        if ctx.guild.id not in self.players: self.players[ctx.guild.id]=Player(ctx.guild)
        return self.players[ctx.guild.id]
    async def cog_check(self,ctx):
        if not ctx.guild: raise commands.NoPrivateMessage()
        if ctx.command.name in {'queue','nowplaying'}: return True
        voice=getattr(ctx.author,'voice',None); v=ctx.voice_client
        if not voice or not voice.channel: await ctx.send('Necesitas estar en un canal de voz.',ephemeral=True); return False
        if v and voice.channel!=v.channel: await ctx.send('Debes estar en mi mismo canal de voz.',ephemeral=True); return False
        return True
    async def resolve(self,q,flat=False):
        async with self.extract_slots: return await asyncio.to_thread(extract,q,flat)
    async def connect(self,ctx):
        if ctx.voice_client: return ctx.voice_client
        return await ctx.author.voice.channel.connect(timeout=20,reconnect=True)
    async def disconnect(self,p):
        async with p.lock:
            p.generation+=1; p.queue.clear(); p.current=None
            if p.guild.voice_client: await p.guild.voice_client.disconnect(force=True)
            self.players.pop(p.guild.id,None)
    async def advance(self,p,generation=None):
        async with p.lock:
            if generation is not None and generation!=p.generation: return
            v=p.guild.voice_client
            if not v or not v.is_connected(): return
            if generation is None and p.current: return
            old=p.current
            if old and p.loop: p.queue.appendleft(old)
            elif old and p.loop_queue: p.queue.append(old)
            p.current=None
            while p.queue:
                t=p.queue.popleft()
                try:
                    if not t.stream or time.monotonic()-t.resolved>1800:
                        d=await self.resolve(t.url); t=track_from(d,t.requester)
                    if not t.stream: raise ValueError('Audio no disponible')
                    audio=discord.PCMVolumeTransformer(discord.FFmpegPCMAudio(t.stream,before_options='-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',options='-vn'),volume=p.volume)
                    p.current=t; p.started=time.monotonic(); p.paused_at=None; p.paused_total=0; p.generation+=1; gen=p.generation
                    def done(error):
                        if error: p.loop=False; p.loop_queue=False
                        asyncio.run_coroutine_threadsafe(self.advance(p,gen),self.bot.loop)
                    try: v.play(audio,after=done)
                    except Exception: audio.cleanup(); raise
                except Exception:
                    p.current=None
                    if p.channel:
                        try: await p.channel.send(embed=studio_embed('Audio no disponible',f'No pude iniciar **{discord.utils.escape_markdown(t.title)}**. Revisa FFmpeg, Deno o la fuente.',kind='error'))
                        except discord.HTTPException: pass
                    continue
                set_style_context(self.bot,p.guild)
                if p.channel:
                    e=p.embed()
                    set_command_style(self.bot,p.guild,'play')
                    try: await p.channel.send(embed=e,view=Controls(self,p),**auto_banner(e,p.guild,kind='music',channel=p.channel))
                    except discord.HTTPException: pass
                return
    def toggle_pause(self,p):
        v=p.guild.voice_client
        if v and v.is_playing(): v.pause(); p.paused_at=time.monotonic()
        elif v and v.is_paused():
            v.resume(); p.paused_total+=time.monotonic()-(p.paused_at or time.monotonic()); p.paused_at=None
    async def say(self,ctx,title,desc,kind='music'):
        await ctx.send(embed=studio_embed(title,desc,kind=kind))
    @commands.hybrid_command(name='join',description='Conecta NexusGuard al canal de voz')
    async def cmd_join(self,ctx):
        p=self.get_player(ctx)
        async with p.lock: await self.connect(ctx)
        await self.say(ctx,'Conectado',f'Canal: {ctx.author.voice.channel.mention}')
    @commands.hybrid_command(name='leave',description='Desconecta el reproductor')
    async def cmd_leave(self,ctx):
        await self.disconnect(self.get_player(ctx)); await self.say(ctx,'Desconectado','Se limpió la cola musical.')
    @commands.hybrid_command(name='play',description='Reproduce música de YouTube por nombre o enlace')
    async def cmd_play(self,ctx,*,query:str):
        if not shutil.which('ffmpeg'): return await self.say(ctx,'FFmpeg no disponible','Instala FFmpeg en el servidor.','error')
        query=query.strip()
        if '://' in query and not valid_youtube(query): return await self.say(ctx,'Enlace no admitido','Usa una URL de YouTube o el nombre de la canción.','error')
        if not query or len(query)>500: return await self.say(ctx,'Búsqueda inválida','Escribe un nombre o enlace de YouTube.','error')
        p=self.get_player(ctx); p.channel=ctx.channel
        try:
            d=await self.resolve(query if valid_youtube(query) else 'ytsearch1:'+query,flat=True)
            entries=d.get('entries') if d else None
            tracks=[track_from(x,ctx.author.display_name) for x in (entries if entries is not None else [d]) if x]
            if not tracks: return await self.say(ctx,'Sin resultados','No encontré canciones.','error')
            # Resolve first item now only if needed; queue items keep metadata, not FFmpeg processes.
            async with p.lock:
                await self.connect(ctx)
                space=max(0,100-len(p.queue)); tracks=tracks[:space]; p.queue.extend(tracks)
            if not tracks: return await self.say(ctx,'Cola llena','Máximo 100 canciones pendientes.','error')
            t=tracks[0]; e=studio_embed('Añadido a la cola',f'### [{discord.utils.escape_markdown(t.title)}]({t.url})\n> {len(tracks)} canción(es) · {len(p.queue)} en cola\n**Solicitó:** {discord.utils.escape_markdown(ctx.author.display_name)}',kind='success',color=0x20C997)
            if t.thumbnail.startswith('https://'): e.set_thumbnail(url=t.thumbnail)
            await ctx.send(embed=e); await self.advance(p)
        except Exception:
            await self.say(ctx,'No pude cargar la música','Comprueba Deno, FFmpeg, las cookies si se necesitan y la disponibilidad del video.','error')
    @commands.hybrid_command(name='skip',description='Salta la canción actual')
    async def cmd_skip(self,ctx):
        v=ctx.voice_client
        if not v or not (v.is_playing() or v.is_paused()): return await self.say(ctx,'Sin música','No hay canción activa.','error')
        self.get_player(ctx).loop=False; v.stop(); await self.say(ctx,'Saltando','Pasando a la siguiente canción.')
    @commands.hybrid_command(name='stop',description='Detiene la música y limpia la cola')
    async def cmd_stop(self,ctx): await self.disconnect(self.get_player(ctx)); await self.say(ctx,'Detenido','Reproducción finalizada.')
    @commands.hybrid_command(name='pause',description='Pausa la canción actual')
    async def cmd_pause(self,ctx):
        p=self.get_player(ctx)
        if ctx.voice_client and ctx.voice_client.is_playing(): self.toggle_pause(p); await self.say(ctx,'Pausado','Usa `/resume` para continuar.')
        else: await self.say(ctx,'Sin música','No hay audio reproduciéndose.','error')
    @commands.hybrid_command(name='resume',description='Reanuda una canción pausada')
    async def cmd_resume(self,ctx):
        if ctx.voice_client and ctx.voice_client.is_paused(): self.toggle_pause(self.get_player(ctx)); await self.say(ctx,'Reanudado','Continúa la música.')
        else: await self.say(ctx,'Sin pausa','No hay audio pausado.','error')
    @commands.hybrid_command(name='queue',description='Muestra la cola musical')
    async def cmd_queue(self,ctx):
        p=self.get_player(ctx); lines=[f'`{i:02}` {discord.utils.escape_markdown(t.title[:100])}' for i,t in enumerate(list(p.queue)[:15],1)]
        await self.say(ctx,'Cola musical',f'**Ahora:** {discord.utils.escape_markdown(p.current.title) if p.current else "Nada"}\n**Pendientes:** {len(p.queue)}\n\n'+('\n'.join(lines) or 'Cola vacía.'))
    @commands.hybrid_command(name='volume',description='Consulta o ajusta el volumen del reproductor')
    async def cmd_volume(self,ctx,volumen:int=None):
        p=self.get_player(ctx)
        if volumen is not None:
            if not 0<=volumen<=100: return await self.say(ctx,'Volumen inválido','Usa un número de 0 a 100.','error')
            p.volume=volumen/100
            if ctx.voice_client and isinstance(ctx.voice_client.source,discord.PCMVolumeTransformer): ctx.voice_client.source.volume=p.volume
        await self.say(ctx,'Volumen',f'**{round(p.volume*100)}%**')
    @commands.hybrid_command(name='loop',description='Activa o desactiva la repetición de canción')
    async def cmd_loop(self,ctx):
        p=self.get_player(ctx); p.loop=not p.loop; await self.say(ctx,'Repetición',f'Canción: **{"activada" if p.loop else "desactivada"}**')
    @commands.hybrid_command(name='loopqueue',description='Activa o desactiva la repetición de la cola')
    async def cmd_loopqueue(self,ctx):
        p=self.get_player(ctx); p.loop_queue=not p.loop_queue; await self.say(ctx,'Repetición',f'Cola: **{"activada" if p.loop_queue else "desactivada"}**')
    @commands.hybrid_command(name='nowplaying',description='Muestra la canción actual y sus controles')
    async def cmd_nowplaying(self,ctx):
        p=self.get_player(ctx)
        if not p.current: return await self.say(ctx,'Sin música','No hay canción activa.','error')
        e=p.embed(); await ctx.send(embed=e,view=Controls(self,p))
    @commands.hybrid_command(name='shuffle',description='Mezcla la cola de canciones')
    async def cmd_shuffle(self,ctx):
        p=self.get_player(ctx); tracks=list(p.queue); random.shuffle(tracks); p.queue=deque(tracks); await self.say(ctx,'Cola mezclada',f'**{len(tracks)}** canciones.')
    @commands.hybrid_command(name='remove',description='Retira una canción de la cola por posición')
    async def cmd_remove(self,ctx,posicion:int):
        p=self.get_player(ctx)
        if not 1<=posicion<=len(p.queue): return await self.say(ctx,'Posición inválida','Consulta `/queue`.','error')
        t=p.queue[posicion-1]; del p.queue[posicion-1]; await self.say(ctx,'Canción retirada',discord.utils.escape_markdown(t.title))
    @commands.hybrid_command(name='clearqueue',description='Vacía las canciones pendientes')
    async def cmd_clearqueue(self,ctx): self.get_player(ctx).queue.clear(); await self.say(ctx,'Cola limpia','La canción actual no se interrumpe.')
