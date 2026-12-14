"""Competitive public-thread games. Match-only scores; no wallet, prizes or cash value."""
import asyncio
import io
import random
from collections import Counter
from itertools import product
import discord
from discord import app_commands

RNG = random.SystemRandom()
RANKS = '23456789TJQKA'
SUITS = 'SHDC'
DECK = tuple(product(range(2, 15), SUITS))
NAMES = ('High card', 'One pair', 'Two pair', 'Three of a kind', 'Straight', 'Flush', 'Full house', 'Four of a kind', 'Straight flush')
ES = ('Carta alta', 'Pareja', 'Doble pareja', 'Trío', 'Escalera', 'Color', 'Full', 'Póker', 'Escalera de color')
HAND_NAMES={'es':ES,'en':NAMES,'pt':('Carta alta','Par','Dois pares','Trinca','Sequência','Flush','Full house','Quadra','Straight flush'),'de':('Höchste Karte','Paar','Zwei Paare','Drilling','Straße','Flush','Full House','Vierling','Straight Flush'),'fr':('Carte haute','Paire','Double paire','Brelan','Quinte','Couleur','Full','Carré','Quinte flush')}

def rank_hand(hand):
    if len(hand) != 5 or len(set(hand)) != 5 or any(c not in DECK for c in hand):
        raise ValueError('Invalid hand')
    counts = Counter(r for r, _ in hand)
    values = sorted(counts, reverse=True)
    groups = sorted(((n, r) for r, n in counts.items()), reverse=True)
    straight = 5 if values == [14, 5, 4, 3, 2] else values[0] if len(values) == 5 and values[0] - values[-1] == 4 else 0
    flush = len({s for _, s in hand}) == 1
    if straight and flush: return (8, straight)
    if groups[0][0] == 4: return (7, groups[0][1], groups[1][1])
    if [g[0] for g in groups] == [3, 2]: return (6, groups[0][1], groups[1][1])
    if flush: return (5, *values)
    if straight: return (4, straight)
    if groups[0][0] == 3: return (3, groups[0][1], *sorted((r for n,r in groups[1:]), reverse=True))
    if [g[0] for g in groups] == [2, 2, 1]: return (2, groups[0][1], groups[1][1], groups[2][1])
    if groups[0][0] == 2: return (1, groups[0][1], *sorted((r for n,r in groups[1:]), reverse=True))
    return (0, *values)

def hand_text(hand):
    return '  '.join(RANKS[r-2].replace('T','10') + {'S':'♠','H':'♥','D':'♦','C':'♣'}[s] for r,s in hand)

def hand_png(hand):
    from PIL import Image, ImageDraw, ImageFont
    im=Image.new('RGB',(750,220),'#0b2039');d=ImageDraw.Draw(im)
    try: font=ImageFont.truetype('DejaVuSans.ttf',36)
    except OSError: font=ImageFont.load_default()
    for i,(r,s) in enumerate(hand):
        x=15+146*i; ink='#bc2447' if s in 'HD' else '#102139'
        d.rounded_rectangle((x,13,x+132,207),radius=15,fill='#f5f8ff',outline='#88a6c5',width=2)
        label=RANKS[r-2].replace('T','10');d.text((x+12,23),label,fill=ink,font=font)
        cx,cy=x+66,116
        if s=='D':d.polygon([(cx,cy-35),(cx+28,cy),(cx,cy+35),(cx-28,cy)],fill=ink)
        elif s=='H':
            d.ellipse((cx-30,cy-28,cx+2,cy+4),fill=ink);d.ellipse((cx-2,cy-28,cx+30,cy+4),fill=ink);d.polygon([(cx-29,cy-9),(cx+29,cy-9),(cx,cy+35)],fill=ink)
        elif s=='C':
            for dx,dy in [(0,-19),(-17,3),(17,3)]:d.ellipse((cx+dx-16,cy+dy-16,cx+dx+16,cy+dy+16),fill=ink)
            d.polygon([(cx,cy),(cx-12,cy+34),(cx+12,cy+34)],fill=ink)
        else:
            d.polygon([(cx,cy-36),(cx-30,cy+2),(cx+30,cy+2)],fill=ink);d.ellipse((cx-30,cy-10,cx+3,cy+23),fill=ink);d.ellipse((cx-3,cy-10,cx+30,cy+23),fill=ink);d.polygon([(cx,cy),(cx-12,cy+35),(cx+12,cy+35)],fill=ink)
        d.text((x+12,160),label,fill=ink,font=font)
    b=io.BytesIO();im.save(b,format='PNG');b.seek(0);return b

class Match:
    def __init__(self, a, b, game, points):
        if a==b or game not in ('poker','dice','wheel') or type(points) is not int or not 1<=points<=100:
            raise ValueError('Invalid match')
        self.players=(a,b);self.game=game;self.points=points;self.ready={};self.deck=list(DECK);RNG.shuffle(self.deck)
        self.hands={u:[self.deck.pop() for _ in range(5)] for u in self.players} if game=='poker' else {}
    def play(self,uid,discard=()):
        if uid not in self.players or uid in self.ready:raise ValueError('Already played or invalid player')
        if self.game=='poker':
            discard=list(discard)
            if len(discard)>3 or len(set(discard))!=len(discard) or any(type(x) is not int or not 0<=x<5 for x in discard):raise ValueError('Invalid cards')
            for x in discard:self.hands[uid][x]=self.deck.pop()
            self.ready[uid]=rank_hand(self.hands[uid])
        elif self.game=='dice': self.ready[uid]=sum(RNG.randint(1,6) for _ in range(2))
        else:self.ready[uid]=RNG.choice((0,10,20,30,50,100))
    def winner(self):
        if len(self.ready)!=2:raise ValueError('Incomplete')
        a,b=self.players
        return a if self.ready[a]>self.ready[b] else b if self.ready[b]>self.ready[a] else None

# Offline UI text. The server language is chosen once at the beginning of a match.
WORDS={
 'es':('Duelo Nexus','Aceptar','Rechazar','Jugar / ver cartas','Cancelar','Esperando aceptación','Partida activa','Partida finalizada','Tiempo agotado / partida cancelada.','Solo los dos jugadores pueden participar.','Ya confirmaste tu jugada.','Selecciona hasta 3 cartas para cambiar, o conserva todas.','Conservar todas','Cambiar cartas','Listo. Esperando al rival.','Empate','Ganador','puntos de partida (sin valor monetario)','Este juego no está habilitado aquí.','No puedes retarte a ti mismo ni a un bot.','Ya hay una partida activa para alguno de los jugadores.','No se pudo crear el hilo público. Revisa los permisos del bot.'),
 'en':('Nexus duel','Accept','Decline','Play / view cards','Cancel','Awaiting acceptance','Match active','Match finished','Time expired / match cancelled.','Only the two players can participate.','You already confirmed your move.','Select up to 3 cards to discard, or keep all.','Keep all','Draw cards','Ready. Waiting for opponent.','Draw','Winner','match points (no monetary value)','This game is not enabled here.','You cannot challenge yourself or a bot.','One player already has an active match.','Could not create a public thread. Check bot permissions.'),
 'pt':('Duelo Nexus','Aceitar','Recusar','Jogar / ver cartas','Cancelar','Aguardando aceitação','Partida ativa','Partida encerrada','Tempo esgotado / partida cancelada.','Somente os dois jogadores podem participar.','Você já confirmou sua jogada.','Selecione até 3 cartas para trocar ou mantenha todas.','Manter todas','Trocar cartas','Pronto. Aguardando rival.','Empate','Vencedor','pontos da partida (sem valor monetário)','Este jogo não está ativado aqui.','Não desafie a si mesmo ou um bot.','Um jogador já está em uma partida.','Não foi possível criar o tópico público. Verifique as permissões.'),
 'de':('Nexus-Duell','Annehmen','Ablehnen','Spielen / Karten ansehen','Abbrechen','Warte auf Annahme','Spiel aktiv','Spiel beendet','Zeit abgelaufen / Spiel abgebrochen.','Nur die zwei Spieler dürfen teilnehmen.','Dein Zug ist bereits bestätigt.','Wähle bis zu 3 Karten zum Tauschen oder behalte alle.','Alle behalten','Karten tauschen','Bereit. Warte auf Gegner.','Unentschieden','Sieger','Spielpunkte (kein Geldwert)','Dieses Spiel ist hier deaktiviert.','Du kannst dich oder Bots nicht herausfordern.','Ein Spieler ist bereits in einem Spiel.','Öffentlicher Thread konnte nicht erstellt werden. Prüfe die Berechtigungen.'),
 'fr':('Duel Nexus','Accepter','Refuser','Jouer / voir les cartes','Annuler','En attente de confirmation','Partie en cours','Partie terminée','Temps écoulé / partie annulée.','Seuls les deux joueurs peuvent participer.','Tu as déjà confirmé ton choix.','Choisis jusqu’à 3 cartes à échanger ou garde-les toutes.','Tout garder','Échanger les cartes','Prêt. En attente du rival.','Égalité','Vainqueur','points de partie (sans valeur monétaire)','Ce jeu est désactivé ici.','Tu ne peux pas défier un bot ou toi-même.','Un joueur a déjà une partie en cours.','Impossible de créer le fil public. Vérifie les permissions.')}

def words(lang):return WORDS.get(lang,WORDS['es'])

GAME_FLAGS={'poker':'games_poker','dice':'games_dice','wheel':'games_wheel'}

def blocked_reason(cfg,channel,game,maintenance=False):
    if maintenance or any(cfg.get(k) for k in ('raid_mode','emergency_mode','lockdown_mode')):return 'Los juegos están pausados por mantenimiento o seguridad.'
    if not cfg.get('games_enabled'):return 'Activa Minigames activos en el dashboard y guarda.'
    if not cfg.get('games_competitive'):return 'Activa Duelos competitivos en Minijuegos y guarda.'
    if not cfg.get(GAME_FLAGS.get(game,'')):return 'Activa '+{'poker':'Póker de cinco cartas','dice':'Dados arcade','wheel':'Rueda arcade'}.get(game,'este juego')+' en Minijuegos y guarda.'
    dest=cfg.get('games_channel')
    if not dest:return 'Selecciona y guarda el canal de juegos en Minijuegos.'
    if str(dest)!=str(channel):return f'Usa el comando en el canal de juegos configurado: <#{dest}>.'
    return None

def install(bot,get_cfg,group):
    active={}
    def reason(gid,channel,game):
        return blocked_reason(get_cfg(gid),channel,game,getattr(bot,'maintenance_check',lambda:False)())
    def enabled(gid,channel,game):return reason(gid,channel,game) is None
    class Duel(discord.ui.View):
        def __init__(self,match,gid,channel,w):
            super().__init__(timeout=300);self.m=match;self.gid=gid;self.channel=channel;self.w=w;self.lock=asyncio.Lock();self.accepted=False;self.done=False;self.msg=None;self.thread=None;self.build()
        def button(self,n,callback,style=discord.ButtonStyle.secondary):
            b=discord.ui.Button(label=self.w[n],style=style);b.callback=callback;self.add_item(b)
        def build(self):
            self.clear_items()
            if not self.accepted:self.button(1,self.accept,discord.ButtonStyle.success);self.button(2,self.cancel)
            else:self.button(3,self.play,discord.ButtonStyle.primary);self.button(4,self.cancel)
        def embed(self,status,detail=''):
            a,b=self.m.players
            return discord.Embed(title=f'✦ {self.w[0]} · {self.m.game.upper()}',description=f'<@{a}> vs <@{b}>\n**{self.m.points}** {self.w[17]}\n\n**{self.w[status]}**\n{detail}',color=0x348cdf)
        async def interaction_check(self,i):
            if i.user.id not in self.m.players:
                await i.response.send_message(self.w[9],ephemeral=True);return False
            return not self.done
        async def close(self,detail):
            if self.done:return
            self.done=True;self.stop()
            for uid in self.m.players:active.pop((self.gid,uid),None)
            if self.msg:
                try:await self.msg.edit(embed=self.embed(7,detail),view=None,allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:pass
            if self.thread:
                try:await self.thread.edit(archived=True)
                except discord.HTTPException:pass
        async def accept(self,i):
            async with self.lock:
                if self.done or self.accepted or i.user.id!=self.m.players[1]:return await i.response.send_message(self.w[9],ephemeral=True)
                await i.response.defer()
                if not enabled(self.gid,self.channel,self.m.game):return await self.close(self.w[18])
                self.accepted=True;self.build();await self.msg.edit(embed=self.embed(6),view=self)
        async def cancel(self,i):
            async with self.lock:
                await i.response.defer();await self.close(self.w[8])
        async def play(self,i):
            async with self.lock:
                if not self.accepted or self.done or i.user.id in self.m.ready:return await i.response.send_message(self.w[10],ephemeral=True)
                if not enabled(self.gid,self.channel,self.m.game):
                    await i.response.defer(ephemeral=True);return await self.close(self.w[18])
                if self.m.game=='poker':
                    h=self.m.hands[i.user.id];view=Draw(self,i.user.id,h)
                    await i.response.send_message(self.w[11]+'\n'+hand_text(h),file=discord.File(hand_png(h),filename='hand.png'),view=view,ephemeral=True)
                else:await self.finish_move(i,())
        async def finish_move(self,i,discard):
            if self.done or not self.accepted or i.user.id in self.m.ready:return await i.response.send_message(self.w[10],ephemeral=True)
            if not enabled(self.gid,self.channel,self.m.game):
                await i.response.send_message(self.w[18],ephemeral=True);return await self.close(self.w[18])
            self.m.play(i.user.id,discard)
            await i.response.send_message(self.w[14],ephemeral=True)
            if len(self.m.ready)==2:
                winner=self.m.winner();lines=[]
                for u in self.m.players:
                    if self.m.game=='poker':lines.append(f'<@{u}> · {hand_text(self.m.hands[u])} · {HAND_NAMES[next((lang for lang,phrases in WORDS.items() if phrases is self.w),"es")][self.m.ready[u][0]]}')
                    else:lines.append(f'<@{u}> · {self.m.ready[u]}')
                lines.append(self.w[15] if winner is None else f'{self.w[16]}: <@{winner}> · +{self.m.points} {self.w[17]}')
                await self.close('\n'.join(lines))
            else:await self.msg.edit(embed=self.embed(6,' · '.join(f'<@{u}> ✓' for u in self.m.ready)),view=self)
        async def on_timeout(self):
            async with self.lock:await self.close(self.w[8])
    class Draw(discord.ui.View):
        def __init__(self,duel,uid,hand):
            super().__init__(timeout=240);self.duel=duel;self.uid=uid;self.discard=[]
            select=discord.ui.Select(placeholder=duel.w[11][:100],min_values=1,max_values=3,options=[discord.SelectOption(label=hand_text([c]),value=str(k)) for k,c in enumerate(hand)])
            async def choose(i):
                self.discard=[int(v) for v in select.values];await i.response.defer()
            select.callback=choose;self.add_item(select)
            for n,keep in [(12,True),(13,False)]:
                b=discord.ui.Button(label=duel.w[n],style=discord.ButtonStyle.primary)
                async def click(i,keep=keep):
                    async with duel.lock:await duel.finish_move(i,() if keep else self.discard)
                    self.stop()
                b.callback=click;self.add_item(b)
        async def interaction_check(self,i):
            if i.user.id!=self.uid:await i.response.send_message(self.duel.w[9],ephemeral=True);return False
            return True
    @group.command(name='duelo',description='Reta a otro miembro en un hilo público, con puntos arcade sin valor')
    @app_commands.choices(juego=[app_commands.Choice(name='Póker · 5 cartas',value='poker'),app_commands.Choice(name='Dados',value='dice'),app_commands.Choice(name='Rueda',value='wheel')])
    async def duel(i:discord.Interaction,rival:discord.Member,juego:app_commands.Choice[str],puntos:app_commands.Range[int,1,100]=10):
        w=words(get_cfg(i.guild_id).get('control_lang','es')) if i.guild_id else words('es')
        if not i.guild or not isinstance(i.channel,discord.TextChannel):return await i.response.send_message('Usa el comando en un canal de texto del servidor, no dentro de otro hilo.',ephemeral=True)
        error=reason(i.guild_id,i.channel_id,juego.value)
        if error:return await i.response.send_message(error,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        if rival.bot or rival.id==i.user.id:return await i.response.send_message(w[19],ephemeral=True)
        perms=i.channel.permissions_for(i.guild.me)
        if not (perms.view_channel and perms.send_messages and perms.create_public_threads and perms.send_messages_in_threads and perms.embed_links and (juego.value!='poker' or perms.attach_files)):return await i.response.send_message(w[21],ephemeral=True)
        if not i.channel.permissions_for(rival).view_channel or not i.channel.permissions_for(rival).send_messages_in_threads:return await i.response.send_message('El rival necesita acceso al canal y permiso para enviar mensajes en hilos.',ephemeral=True)
        if any((i.guild_id,u) in active for u in (i.user.id,rival.id)) or len(active)>=200:return await i.response.send_message(w[20],ephemeral=True)
        view=Duel(Match(i.user.id,rival.id,juego.value,puntos),i.guild_id,i.channel_id,w)
        for u in view.m.players:active[(i.guild_id,u)]=view
        try:
            await i.response.defer(ephemeral=True,thinking=True)
            view.thread=await i.channel.create_thread(name=f'Nexus Duel · {juego.value} · {i.id}',type=discord.ChannelType.public_thread,auto_archive_duration=60)
            view.msg=await view.thread.send(content=rival.mention,embed=view.embed(5),view=view,allowed_mentions=discord.AllowedMentions(users=[rival],roles=False,everyone=False))
            await i.followup.send(view.thread.mention,ephemeral=True)
        except Exception:
            await view.close(w[21]);
            if i.response.is_done():await i.followup.send(w[21],ephemeral=True)
            else:await i.response.send_message(w[21],ephemeral=True)
    return duel
