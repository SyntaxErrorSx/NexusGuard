"""Commands nested in /ajustes premium: do not add a top-level slash command."""
from pathlib import Path
import discord
from discord import app_commands
from nexus_commerce import action, catalog, load, ai_sources, wallet, ai_access

async def reply(i,title,text,received=False):
    e=discord.Embed(title=title,description=str(text)[:4000],colour=0xD4AF37)
    e.set_author(name='NEXUSGUARD / DIGITAL WALLET');e.set_footer(text='Nexus Studios © · Commerce')
    name='nexusbits_received.gif' if received else 'nexusbits.gif';path=Path(__file__).parent/'assets'/name
    opts={}
    if path.is_file():
        opts['file']=discord.File(path,filename=name);e.set_image(url='attachment://'+name)
    try:await (i.followup.send if i.response.is_done() else i.response.send_message)(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**opts)
    finally:
        if 'file' in opts:opts['file'].close()

def install(bot,group):
    async def run(i,p,title='Nexus Store'):
        try:r=await action(bot,i.user.id,p)
        except (ValueError,PermissionError) as e:return await reply(i,'✦ Operación rechazada',str(e) or 'Sin permisos.')
        return await reply(i,title,'Operación completada.',p['action'] in ('balance','grant','redeem','cashshop'))
    @group.command(name='saldo',description='Consulta NexusBits y créditos de IA')
    async def balance(i:discord.Interaction):
        d,sources,_=ai_sources(bot,i.user.id,getattr(i.guild,'id',0));w=wallet(d,i.user.id);remaining=sum(max(0,q-d['usage'].get(k,0)) for k,q in sources)
        community=bool(i.guild and not sources and ai_access(bot,i.user.id,i.guild.id,member=i.user))
        await reply(i,'✦ Nexus Wallet',f"**{w['bits']:,} NexusBits**\nCréditos permanentes IA: **{w['credits']}**\nCuota disponible IA: **{remaining}**\nAcceso IA: {'personal' if sources else 'comunitario (ver /ia estado)' if community else 'requiere plan'}")
    @group.command(name='cashshop',description='Consulta o canjea artículos por NexusBits')
    @app_commands.choices(producto=[app_commands.Choice(name='100 créditos IA',value='credits100')])
    async def cashshop(i:discord.Interaction,producto:str=None):
        if producto:return await run(i,{'action':'cashshop','key':producto})
        rows=[f"**{p['name']}** · {p['bits_price']} NexusBits" for p in catalog().values() if p.get('bits_price') and p['enabled']]
        await reply(i,'✦ Nexus Cashshop','\n'.join(rows)+'\nhttps://crimsonguard.onrender.com/tienda')
    @group.command(name='canjear',description='Canjea un código de regalo privado')
    async def redeem(i:discord.Interaction,codigo:str):await run(i,{'action':'redeem','code':codigo,'guilds':[]},'✦ Regalo canjeado')
    @group.command(name='tienda',description='Abre Nexus Store y el catálogo de planes')
    async def store(i:discord.Interaction):await reply(i,'✦ Nexus Store','https://crimsonguard.onrender.com/tienda\nhttps://crimsonguard.onrender.com/premium')
    @group.command(name='darbits',description='Owner: ajusta NexusBits o créditos de una cuenta')
    @app_commands.choices(tipo=[app_commands.Choice(name='NexusBits',value='bits'),app_commands.Choice(name='Créditos IA',value='credits')])
    async def give(i:discord.Interaction,usuario:discord.User,cantidad:int,tipo:str='bits'):
        from nexus_owner_panel import command_result
        await command_result(i,bot,{'action':'balance','target':str(usuario.id),'amount':cantidad,'type':tipo},'Saldo actualizado')
    @group.command(name='darpack',description='Owner: concede cualquier producto del catálogo')
    @app_commands.choices(producto=[app_commands.Choice(name=p['name'][:100],value=k) for k,p in catalog().items()])
    async def givepack(i:discord.Interaction,usuario:discord.User,producto:str,meses:app_commands.Range[int,1,12]=1,servidor_id:str=None):
        from nexus_owner_panel import command_result
        await command_result(i,bot,{'action':'grant','target':str(usuario.id),'key':producto,'months':meses,'guilds':[servidor_id] if servidor_id else []},'Producto concedido')
    @group.command(name='asignar',description='Vincula un servidor propio a una plaza Premium')
    async def assign(i:discord.Interaction,servidor_id:str):await run(i,{'action':'assign','guild':servidor_id})

    @group.command(name='revocarproducto',description='Owner: revoca una concesión mediante su ID')
    async def revoke(i:discord.Interaction,concesion_id:str):
        from nexus_owner_panel import command_result
        await command_result(i,bot,{'action':'revoke','id':concesion_id},'Concesión revocada')
