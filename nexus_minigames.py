"""Local games, no extra credentials, network calls or persistent user data."""
import random
import asyncio
import logging
LOG=logging.getLogger(__name__)
import discord
from discord import app_commands

GAMES={'numero':'games_guess','trivia':'games_trivia','personaje':'games_akinator','ppt':'games_rps','rueda':'games_wheel','dados':'games_dice'}
TRIVIA=[('¿Qué planeta es conocido como el planeta rojo?',('Marte','Venus','Júpiter'),0),('¿Cuántos lados tiene un hexágono?',('Cinco','Seis','Ocho'),1),('¿Qué lenguaje utiliza NexusGuard?',('Python','Lua','Swift'),0),('¿Cuál es el océano más grande?',('Atlántico','Índico','Pacífico'),2),('¿Qué unidad mide la frecuencia?',('Watt','Hertz','Volt'),1),('¿Cuál es el símbolo químico del oro?',('Ag','Au','Fe'),1),('¿Cuántos bits tiene un byte?',('8','16','32'),0)]
QUESTIONS=['¿Es un personaje ficticio?','¿Es humano o humanoide?','¿Tiene poderes sobrenaturales?','¿Se originó principalmente en un videojuego?','¿Es conocido por vestir de rojo?','¿Está asociado al espacio?','¿Es un animal?','¿Usa una espada?','¿Es conocido por la ciencia?','¿Es un detective?','¿Tiene relación con el mundo de la magia?','¿Es conocido por el fútbol?']
CHARACTERS=[('Mario',(1,1,0,1,1,0,0,0,0,0,0,0)),('Sonic',(1,0,1,1,0,0,1,0,0,0,0,0)),('Link',(1,1,0,1,0,0,0,1,0,0,1,0)),('Pikachu',(1,0,1,1,0,0,1,0,0,0,0,0)),('Harry Potter',(1,1,1,0,0,0,0,0,0,0,1,0)),('Darth Vader',(1,1,1,0,0,1,0,1,0,0,0,0)),('Superman',(1,1,1,0,1,1,0,0,0,0,0,0)),('Sherlock Holmes',(1,1,0,0,0,0,0,0,0,1,0,0)),('Albert Einstein',(0,1,0,0,0,0,0,0,1,0,0,0)),('Lionel Messi',(0,1,0,0,0,0,0,0,0,0,0,1)),('Spider-Man',(1,1,1,0,1,0,0,0,1,0,0,0)),('Batman',(1,1,0,0,0,0,0,0,0,1,0,0)),('Yoda',(1,1,1,0,0,1,0,1,0,0,0,0)),('Elsa',(1,1,1,0,0,0,0,0,0,0,1,0)),('Mickey Mouse',(1,0,0,0,1,0,1,0,0,0,0,0))]

def card(title,body):
    e=discord.Embed(title='✦ '+title,description=body,color=0xD4AF37);e.set_author(name='NEXUSGUARD / GAME LOUNGE');e.set_footer(text='Nexus Studios · Play together');return e

class Game(discord.ui.View):
    def __init__(self,uid,game,active,allowed,lang='es'):
        super().__init__(timeout=300);self.lang=lang;self.uid=uid;self.game=game;self.active=active;self.allowed=allowed;self.message=None;self.finished=False;self.secret=random.randint(1,10);self.attempts=0;self.trivia_deck=random.sample(TRIVIA,5);self.trivia=self.trivia_deck.pop();self.score=0;self.rounds=0;self.bot_score=0;self.candidates=list(CHARACTERS);self.asked=set();self.q=None;self.build()
    def tr(self,text):
        from nexus_translation import local_text
        return local_text(self.lang,text)
    async def interaction_check(self,i):
        if i.user.id!=self.uid:
            await i.response.send_message(self.tr('Esta partida pertenece a otro jugador.'),ephemeral=True);return False
        if not self.allowed(i,self.game):await i.response.send_message(self.tr('El juego está desactivado o cambió de canal.'),ephemeral=True);self.active.pop(self.uid,None);self.stop();return False
        return not self.finished
    def button(self,label,fn,value=None):
        b=discord.ui.Button(label=self.tr(label),style=discord.ButtonStyle.secondary)
        async def callback(i):await fn(i,value)
        b.callback=callback;self.add_item(b)
    def build(self):
        self.clear_items()
        if self.game=='numero':
            for x in range(1,11):self.button(str(x),self.guess,x)
        elif self.game=='trivia':
            for k,x in enumerate(self.trivia[1]):self.button(x,self.answer,k)
        elif self.game=='ppt':
            for x in ('Piedra','Papel','Tijera'):self.button(x,self.rps,x)
        elif self.game=='rueda':self.button('Girar rueda',self.wheel)
        elif self.game=='dados':self.button('Lanzar dados',self.dice)
        else:
            self.q=self.next_question()
            for x,v in [('Sí',1),('No',0),('No sé',None)]:self.button(x,self.character,v)
        self.button('Terminar',self.cancel)
    def next_question(self):
        possible=[x for x in range(len(QUESTIONS)) if x not in self.asked and len({row[1][x] for row in self.candidates})>1]
        return min(possible,key=lambda x:abs(sum(row[1][x] for row in self.candidates)-len(self.candidates)/2)) if possible else None
    def start(self):
        if self.game=='numero':return card('Adivina el número','Elegí un número entre 1 y 10. Tienes 5 intentos.')
        if self.game=='trivia':return card('Trivia · 1/5',self.trivia[0])
        if self.game=='ppt':return card('Piedra, papel o tijera','Mejor de 5 rondas. Elige tu jugada.')
        if self.game=='rueda':return card('Rueda arcade','Gira la rueda de puntos de la partida. No utiliza saldos de NexusGuard.')
        if self.game=='dados':return card('Dados arcade','Lanza dos dados contra NexusGuard. Sin apuestas ni cambios de saldo.')
        return card('Adivina el personaje','Piensa en un personaje popular de videojuegos, películas, ciencia o fútbol.\n\n'+QUESTIONS[self.q])
    async def end(self,i,text):
        if self.finished:return
        self.finished=True;self.clear_items();self.active.pop(self.uid,None);self.stop();await i.response.edit_message(embed=card('Resultado',text),view=None)
    async def cancel(self,i,_):await self.end(i,'Partida terminada.')
    async def guess(self,i,x):
        self.attempts+=1
        if x==self.secret:return await self.end(i,f'¡Correcto! Era **{self.secret}**.')
        if self.attempts>=5:return await self.end(i,f'El número era **{self.secret}**. ¡Intenta otra vez!')
        await i.response.edit_message(embed=card('Adivina el número',f'Es {"mayor" if x<self.secret else "menor"} que {x}. Intentos restantes: {5-self.attempts}.'),view=self)
    async def answer(self,i,k):
        correct=k==self.trivia[2];self.score+=int(correct);self.rounds+=1
        detail=('¡Correcto!' if correct else 'Respuesta incorrecta.')+f' Era **{self.trivia[1][self.trivia[2]]}**.'
        if not self.trivia_deck:return await self.end(i,detail+f'\nPuntuación final: **{self.score}/5**')
        self.trivia=self.trivia_deck.pop();self.build()
        await i.response.edit_message(embed=card(f'Trivia · {self.rounds+1}/5',detail+f'\nMarcador: {self.score}/{self.rounds}\n\n'+self.trivia[0]),view=self)
    async def rps(self,i,x):
        y=random.choice(('Piedra','Papel','Tijera'));win=(x,y) in {('Piedra','Tijera'),('Papel','Piedra'),('Tijera','Papel')}
        self.rounds+=1;self.score+=int(win);self.bot_score+=int(x!=y and not win)
        detail=f'Tú: **{x}** · NexusGuard: **{y}**\nMarcador: **{self.score} — {self.bot_score}**'
        if self.rounds>=5 or max(self.score,self.bot_score)>=3:
            return await self.end(i,detail+'\n'+('Empate' if self.score==self.bot_score else '¡Ganaste!' if self.score>self.bot_score else 'Ganó NexusGuard.'))
        await i.response.edit_message(embed=card(f'Ronda {self.rounds+1}/5',detail),view=self)
    async def wheel(self,i,_):
        points=random.choice((0,10,20,30,50,100));await self.end(i,f'🎡 La rueda se detuvo en **{points} puntos arcade**. Puntuación de esta partida; no se abona a la cartera.')
    async def dice(self,i,_):
        a=[random.randint(1,6) for _ in range(2)];b=[random.randint(1,6) for _ in range(2)]
        result='¡Ganaste!' if sum(a)>sum(b) else 'Empate' if sum(a)==sum(b) else 'Ganó NexusGuard.'
        await self.end(i,f'🎲 Tú: {a[0]} + {a[1]} = **{sum(a)}**\nNexusGuard: {b[0]} + {b[1]} = **{sum(b)}**\n{result}')
    async def character(self,i,x):
        self.asked.add(self.q)
        if x is not None:self.candidates=[row for row in self.candidates if row[1][self.q]==x]
        q=self.next_question()
        if len(self.candidates)<=1 or q is None:
            names=', '.join(r[0] for r in self.candidates[:3]);return await self.end(i,'Creo que pensaste en **'+names+'**. ¿Acerté?' if names else 'No encontré coincidencias en mi catálogo local.')
        self.q=q;await i.response.edit_message(embed=card('Adivina el personaje',QUESTIONS[q]),view=self)
    async def on_timeout(self):
        self.active.pop(self.uid,None);self.finished=True
        if self.message:
            try:await self.message.edit(embed=card('Partida finalizada','Tiempo agotado. Usa /comunidad jugar para iniciar otra.'),view=None)
            except discord.HTTPException:pass

class OnlineCharacter(Game):
    """Optional third-party Akinator. Sends answers only, not Discord identities."""
    def __init__(self,uid,active,allowed,client,lang='es'):
        self.client=client;self.lock=asyncio.Lock()
        super().__init__(uid,'personaje',active,allowed,lang)
    def build(self):
        self.clear_items()
        if bool(getattr(self.client, 'win', False)):
            self.button('Sí, acertaste', self.confirm_guess)
            self.button('No, intenta otra vez', self.reject_guess)
        else:
            for label,value in [('Sí','yes'),('No','no'),('No sé',"i don't know"),('Probablemente','probably'),('Probablemente no','probably not')]:
                self.button(label,self.online_answer,value)
        self.button('Terminar',self.cancel)
    def start(self):
        if bool(getattr(self.client, 'win', False)):
            name=getattr(self.client,'name_proposition',None) or 'un personaje'
            confidence=getattr(self.client,'confidence',0) or 0
            return card('¿Adiviné?',f'🔮 Mi respuesta es **{name}**.\n\nConfianza: **{float(confidence)*100:.0f}%**\n¿Es correcto?')
        return card('Personajes · Akinator online',f'Pregunta {self.rounds+1}/40\n\n{self.client.question}')
    async def cancel(self,i,_):
        if self.lock.locked():return await i.response.send_message('Espera la respuesta anterior.',ephemeral=True)
        await super().cancel(i,_)
    async def _finish_guess(self,i,accepted):
        if self.lock.locked():return await i.response.send_message('Procesando la respuesta anterior.',ephemeral=True)
        async with self.lock:
            await i.response.defer()
            try:
                if accepted:
                    await asyncio.wait_for(self.client.choose(),timeout=12)
                    name=getattr(self.client,'name_proposition',None) or 'el personaje'
                    result=card('¡Akinator acertó!',f'🎯 Era **{name}**. ¡Buena partida!')
                    photo=getattr(self.client,'photo',None)
                    if isinstance(photo,str) and photo.startswith('https://'):result.set_thumbnail(url=photo)
                    self.finished=True;self.active.pop(self.uid,None);self.stop()
                    return await i.edit_original_response(embed=result,view=None)
                await asyncio.wait_for(self.client.exclude(),timeout=12)
                if bool(getattr(self.client,'finished',False)):
                    self.finished=True;self.active.pop(self.uid,None);self.stop()
                    return await i.edit_original_response(embed=card('Partida finalizada','Akinator no encontró otra propuesta.'),view=None)
                self.build()
                await i.edit_original_response(embed=self.start(),view=self)
            except Exception:
                self.finished=True;self.active.pop(self.uid,None);self.stop()
                await i.edit_original_response(embed=card('Servicio no disponible','Akinator online no pudo completar la propuesta. Inicia una nueva partida.'),view=None)
    async def confirm_guess(self,i,_):await self._finish_guess(i,True)
    async def reject_guess(self,i,_):await self._finish_guess(i,False)
    async def online_answer(self,i,value):
        if self.lock.locked():return await i.response.send_message('Procesando la respuesta anterior.',ephemeral=True)
        async with self.lock:
            await i.response.defer()
            try:
                await asyncio.wait_for(self.client.answer(value),timeout=15);self.rounds+=1
                if bool(getattr(self.client, 'finished', False)) or self.rounds>=40:
                    name=getattr(self.client,'name_proposition',None)
                    result=card('Resultado',f'Creo que pensaste en **{name}**.' if name else 'Akinator terminó la partida sin una propuesta confirmada.')
                    self.finished=True;self.active.pop(self.uid,None);self.stop()
                    return await i.edit_original_response(embed=result,view=None)
                self.build()
                await i.edit_original_response(embed=self.start(),view=self)
            except Exception:
                self.finished=True;self.active.pop(self.uid,None);self.stop()
                await i.edit_original_response(embed=card('Servicio no disponible','Akinator online no respondió. Inicia una nueva partida; el staff puede cambiar al motor local.'),view=None)

class Lobby(discord.ui.View):
    def __init__(self,start):
        super().__init__(timeout=None);self.start_game=start
    @discord.ui.select(custom_id='nexus:games:lobby:v1',placeholder='Elige tu partida',options=[discord.SelectOption(label=n,value=v,emoji=e) for n,v,e in [('Adivina el número','numero','🔢'),('Trivia · 5 rondas','trivia','🧠'),('Adivina el personaje','personaje','🔮'),('Piedra, papel o tijera','ppt','✊'),('Rueda arcade','rueda','🎡'),('Dados arcade','dados','🎲'),('Póker competitivo · 5 cartas','poker','♠️')]])
    async def choose(self,i,select):
        await self.start_game(i,select.values[0])

async def publish_panel(bot,guild,actor,cfg):
    from nexus_privacy import staff_allowed
    if not staff_allowed(actor,guild):raise PermissionError()
    if not cfg.get('games_enabled'):raise ValueError('Activa y guarda los minijuegos.')
    c=guild.get_channel(int(cfg.get('games_channel') or 0))
    if not isinstance(c,discord.TextChannel) or not c.permissions_for(actor).view_channel or not c.permissions_for(guild.me).send_messages or not c.permissions_for(guild.me).embed_links:raise ValueError('Canal de minijuegos no disponible.')
    has_games=any(cfg.get(k) for k in GAMES.values()) or (cfg.get('games_competitive') and cfg.get('games_poker'))
    if not has_games and not cfg.get('games_count'):raise ValueError('Activa al menos un minijuego del panel.')
    e=card('Game Lounge','Elige un juego del menú. Usa /comunidad duelo para competir en hilos públicos con puntos arcade sin valor monetario.');e.set_thumbnail(url=bot.user.display_avatar.url)
    msg=await c.send(embed=e,view=Lobby(bot.nexus_start_game),allowed_mentions=discord.AllowedMentions.none()) if has_games else None
    if cfg.get('games_count'):
        dest=guild.get_channel(int(cfg.get('games_count_channel') or 0))
        if isinstance(dest,discord.TextChannel) and dest.permissions_for(actor).view_channel and dest.permissions_for(guild.me).send_messages and dest.permissions_for(guild.me).embed_links:
            from nexus_community_live import COUNT_FILE
            from nexus_storage import read_json
            last=read_json(COUNT_FILE,{}).get(f'{guild.id}:{dest.id}',{}).get('last',0)
            count_msg=await dest.send(embed=card('Conteo infinito',f'Próximo número: **{last+1}**. Alterna con otra persona. Si alguien se equivoca, el contador vuelve a 0.'),allowed_mentions=discord.AllowedMentions.none())
            if msg is None:msg=count_msg
        else:raise ValueError('No se pudo publicar el conteo: revisa canal y permisos.')
    return {'url':msg.jump_url}

def install(bot,get_cfg):
    group=bot.tree.get_command('comunidad');active={}
    def allowed(i,game):
        if not i.guild:return False
        c=get_cfg(i.guild.id)
        return c.get('games_enabled') and str(c.get('games_channel'))==str(i.channel_id) and c.get(GAMES[game])
    async def start_game(i,game):
        from nexus_translation import local_text
        lang=get_cfg(i.guild.id).get('control_lang','es') if i.guild else 'es'
        if game=='poker':
            from nexus_arcade import blocked_reason
            if not i.guild:return await i.response.send_message('Usa el panel en el servidor.',ephemeral=True)
            error=blocked_reason(get_cfg(i.guild.id),i.channel_id,'poker',getattr(bot,'maintenance_check',lambda:False)())
            return await i.response.send_message(error or '♠ Póker de cinco cartas: usa `/comunidad duelo`, elige un rival, Póker y los puntos de partida. Se abrirá un hilo público.',ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        if game not in GAMES or not allowed(i,game):return await i.response.send_message(local_text(lang,'Este juego no está habilitado en este canal. Consulta al staff.'),ephemeral=True)
        if i.user.id in active:return await i.response.send_message(local_text(lang,'Termina tu partida anterior primero.'),ephemeral=True)
        if len(active)>=100:return await i.response.send_message(local_text(lang,'Hay muchas partidas activas. Intenta más tarde.'),ephemeral=True)
        v=Game(i.user.id,game,active,allowed,lang);active[i.user.id]=v
        deferred=False;fallback=False
        try:
            if game=='personaje' and get_cfg(i.guild.id).get('games_akinator_engine','online')=='online':
                await i.response.defer(thinking=True);deferred=True
                try:
                    from akinator import AsyncClient
                    client=AsyncClient();await asyncio.wait_for(client.start_game(language=lang if lang in ('es','en','pt','de','fr') else 'es',child_mode=True,theme='c'),timeout=12)
                    if not client.question:raise ValueError('No question')
                    v=OnlineCharacter(i.user.id,active,allowed,client,lang);active[i.user.id]=v
                except Exception as exc:
                    LOG.warning('Akinator online start failed: %s',type(exc).__name__)
                    active.pop(i.user.id,None);v.stop()
                    return await i.followup.send(embed=card('Akinator online no disponible','El proveedor no respondió. Vuelve a intentar o selecciona el motor local explícitamente en el dashboard.'),ephemeral=True)
            e=v.start()
            if fallback:e.description='Motor online no disponible. Partida local de respaldo.\n\n'+e.description
            if deferred: v.message=await i.followup.send(embed=e,view=v,wait=True,allowed_mentions=discord.AllowedMentions.none())
            else:
                await i.response.send_message(embed=e,view=v,allowed_mentions=discord.AllowedMentions.none());v.message=await i.original_response()
        except Exception:active.pop(i.user.id,None);v.stop();raise
    bot.nexus_start_game=start_game
    @bot.listen('on_ready')
    async def register_lobby():
        if not getattr(bot,'nexus_games_view_registered',False):
            bot.add_view(Lobby(start_game));bot.nexus_games_view_registered=True
    @group.command(name='jugar',description='Juega minigames de NexusGuard en el canal configurado')
    @app_commands.choices(juego=[app_commands.Choice(name=n,value=v) for n,v in [('Adivina el número','numero'),('Trivia','trivia'),('Adivina el personaje (estilo Akinator)','personaje'),('Piedra, papel o tijera','ppt'),('Rueda arcade','rueda'),('Dados arcade','dados')]])
    async def jugar(i:discord.Interaction,juego:app_commands.Choice[str]):
        await start_game(i,juego.value)
    from nexus_arcade import install as install_arcade
    install_arcade(bot,get_cfg,group)
    return jugar
