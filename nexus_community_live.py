"""Guild-scoped counting and weekly vote data; no message text stored."""
import asyncio
import re
import time
import discord
from nexus_storage import read_json, atomic_json
from nexus_v14 import runtime, save_runtime, personal, blocked

COUNT_FILE='ng_games_count.json'
_locks={}

def count_step(state, uid, number):
    last=int(state.get('last',0)); previous=state.get('user')
    if number!=last+1 or str(uid)==previous:
        return {'last':0,'user':None},False,last+1
    return {'last':number,'user':str(uid)},True,last+1

async def counting_message(message,cfg):
    if not cfg.get('games_enabled') or not cfg.get('games_count') or str(cfg.get('games_count_channel'))!=str(message.channel.id):return False
    # Chat and slash commands are not numbers; ignore unrelated text.
    raw=(message.content or '').strip()
    if not re.fullmatch(r'[0-9]{1,100}',raw):return False
    if not message.channel.permissions_for(message.guild.me).send_messages:return False
    key=str(message.guild.id)+':'+str(message.channel.id)
    lock=_locks.setdefault(key,asyncio.Lock())
    async with lock:
        data=read_json(COUNT_FILE,{});state=data.get(key,{})
        updated,ok,expected=count_step(state,message.author.id,int(raw))
        data[key]=updated;atomic_json(COUNT_FILE,data)
        try:
            await message.add_reaction('✅' if ok else '❌')
        except discord.HTTPException:pass
        if not ok:
            try:await message.channel.send(f'✦ ¡Lo arruinaste! Tocaba **{expected}** y debe jugar otra persona después de cada número. Volvemos a **0**; el siguiente número es **1**.',allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:pass
    return True

def record_vote(gid,voter,target,value,now=None):
    now=time.time() if now is None else now
    row=runtime(gid);votes=row.setdefault('weekly_votes',{})
    votes={k:v for k,v in votes.items() if v['at']>=now-7*86400}
    # Latest vote from each voter towards each target in this server.
    votes[f'{voter}:{target}']={'target':str(target),'voter':str(voter),'value':value,'at':now}
    row['weekly_votes']=votes;save_runtime(gid,row)

def weekly_counts(rows,now=None):
    now=time.time() if now is None else now
    out={}
    for v in rows.values():
        if v['at']<now-7*86400 or v['at']>now or v['value'] not in (-1,1):continue
        counts=out.setdefault(v['target'],[0,0]);counts[0 if v['value']==1 else 1]+=1
    return out

async def vote_result(ctx,target,value,counts,cfg):
    title='✦ Reputación positiva' if value==1 else '✦ Reputación negativa'
    if personal(target.id).get('hide_votes'):body='Voto registrado. Los totales son privados.'
    else:body=f'**{discord.utils.escape_markdown(target.display_name)}**\n👍 {counts["positivos"]} positivos  ·  👎 {counts["negativos"]} negativos'
    if cfg.get('votes_mode')=='text':return await ctx.send(f'**{title}**\n{body}',allowed_mentions=discord.AllowedMentions.none())
    e=discord.Embed(title=title,description=body,color=0x66C99A if value==1 else 0xC86D79,timestamp=discord.utils.utcnow());e.set_thumbnail(url=target.display_avatar.url);e.set_footer(text='NexusGuard · Community Reputation')
    from nexus_embed_studio import event_style
    event_style(e,ctx.bot,ctx.guild,'evento votos')
    await ctx.send(embed=e,allowed_mentions=discord.AllowedMentions.none())

async def weekly_result(ctx,cfg):
    stats=weekly_counts(runtime(ctx.guild.id).get('weekly_votes',{}));members=[]
    for uid,counts in stats.items():
        m=ctx.guild.get_member(int(uid))
        if m and not personal(m.id).get('hide_votes') and not personal(m.id).get('reject_votes') and not blocked(ctx.author.id,m.id):members.append((m,counts))
    def top(i):
        return '\n'.join(f'**{n}.** {discord.utils.escape_markdown(m.display_name)[:70]} · **{c[i]}**' for n,(m,c) in enumerate(sorted((v for v in members if v[1][i]),key=lambda x:(-x[1][i],x[0].id))[:5],1)) or 'Sin votos registrados.'
    good,bad=top(0),top(1)
    body=f'**✦ Más votos positivos**\n{good}\n\n**✦ Más votos negativos**\n{bad}\n\nÚltimos siete días · Un voto vigente por votante y destinatario.'
    if cfg.get('votes_mode')=='text':return await ctx.send(body,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    e=discord.Embed(title='✦ Reputación semanal',description=body,color=0xD4AF37,timestamp=discord.utils.utcnow());e.set_footer(text='NexusGuard · Community Pulse')
    from nexus_embed_studio import event_style
    event_style(e,ctx.bot,ctx.guild,'evento votos')
    await ctx.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
