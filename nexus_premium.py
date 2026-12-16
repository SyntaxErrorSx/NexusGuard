"""Account entitlements, separate from legacy guild VIP. Never trust Discord roles as entitlement."""
import asyncio, os, time, re
from pathlib import Path
from copy import deepcopy
from nexus_storage import read_json, atomic_json

PLANS={
 'aegis':dict(name='Nexus Aegis',price='1.50',rank=1,limit=60,icon='◇',es=['Repetición y mezcla de cola','Soporte prioritario (contacto)'],en=['Queue repeat and shuffle','Priority support (contact)']),
 'sovereign':dict(name='Nexus Sovereign',price='2.50',rank=2,limit=100,icon='♛',es=['Todo Aegis','Banners de perfiles y servidores'],en=['Everything in Aegis','Profile and server banners']),
 'ascendant':dict(name='Nexus Ascendant',price='3.50',rank=3,limit=200,icon='✦',es=['Todo Sovereign','Rol VIP, perfil y título personalizado'],en=['Everything in Sovereign','VIP role, profile and custom title']),
 'eternity':dict(name='Nexus Eternity',price='4.50',rank=4,limit=300,icon='✧',es=['Todo Ascendant','Informe de comunidad y acceso beta cuando esté disponible'],en=['Everything in Ascendant','Community report and beta access when available'])}
REQUIRED={'loopqueue':1,'shuffle':1,'informacion banner':2,'informacion serverbanner':2,'ajustes premium perfil':3,'ajustes premium titulo':3,'ajustes premium comunidad':4}
FILE='ng_premium_accounts.json'
ROLE_NAME='Nexus VIP'
URL='https://www.nexusforms.lat/premium'

def tr(lang,es,en): return en if lang=='en' else es

def language(i):
    from nexus_v14 import personal
    saved=personal(i.user.id).get('lang') or getattr(i.client,'premium_language',lambda _:None)(i.user.id)
    if saved in ('es','en','pt','de','fr'):return saved if saved in ('es','en') else 'en'
    return 'en' if str(getattr(i,'locale','')).startswith(('en','pt','de','fr')) else 'es'

def snow(v):
    if not re.fullmatch(r'[0-9]{15,22}',str(v)): raise ValueError('ID de Discord inválido / Invalid Discord ID.')
    return str(v)

class Premium:
    def __init__(self,path=FILE,clock=time.time): self.path=Path(path); self.clock=clock; self.lock=asyncio.Lock()
    def read(self):
        data=read_json(self.path,{})
        if not isinstance(data,dict): raise RuntimeError('Premium storage invalid')
        return data
    def _legacy_snapshot(self,uid):
        row=self.read().get(str(uid),{})
        key=row.get('plan'); p=PLANS.get(key); active=bool(p and row.get('expires',0)>self.clock() and not row.get('revoked'))
        return dict(plan=key if active else None,name=p['name'] if active else 'No VIP',active=active,rank=p['rank'] if active else 0,expires=row.get('expires') if active else None,limit=p['limit'] if active else 0,servers=list(row.get('servers',[])),status='active' if active else 'inactive')
    def snapshot(self,uid):
        legacy=self._legacy_snapshot(uid)
        from nexus_commerce import personal_snapshot
        extra=personal_snapshot(uid)
        if extra and (extra['rank'],extra['expires'])>(legacy['rank'],legacy['expires'] or 0):return extra
        return legacy
    def grant(self,uid,plan,days,actor):
        uid=snow(uid); actor=snow(actor)
        if not isinstance(plan,str) or plan not in PLANS or type(days) is not int or not 1<=days<=3650: raise ValueError('Plan o duración inválidos / Invalid plan or duration.')
        data=self.read(); old=data.get(uid,{})
        base=max(self.clock(),old.get('expires',0)) if old.get('plan')==plan and not old.get('revoked') else self.clock()
        data[uid]=dict(plan=plan,expires=int(base+days*86400),actor=actor,revoked=False,servers=old.get('servers',[])[:PLANS[plan]['limit']],roles=old.get('roles',{}),gift_ids=old.get('gift_ids',[])); atomic_json(self.path,data); return self.snapshot(uid)
    def grant_gift(self,uid,plan,days,actor,gift_id):
        uid=snow(uid);actor=snow(actor)
        if plan not in PLANS or days!=30 or not re.fullmatch(r'[0-9a-f]{32}',gift_id):raise ValueError('Regalo inválido.')
        data=self.read();old=data.get(uid,{})
        if gift_id in old.get('gift_ids',[]):return self.snapshot(uid)
        active=self._legacy_snapshot(uid)
        if active['active'] and active['plan']!=plan:raise ValueError('El destinatario tiene otro plan activo; contacta con soporte antes de aplicar el regalo.')
        base=max(self.clock(),old.get('expires',0)) if active['active'] else self.clock()
        data[uid]=dict(plan=plan,expires=int(base+days*86400),actor=actor,revoked=False,servers=old.get('servers',[])[:PLANS[plan]['limit']],roles=old.get('roles',{}),gift_ids=old.get('gift_ids',[])+[gift_id]);atomic_json(self.path,data);return self.snapshot(uid)
    def revoke(self,uid,actor):
        uid=snow(uid); actor=snow(actor); data=self.read()
        if uid in data:
            data[uid].update(revoked=True,actor=actor); atomic_json(self.path,data)
        return self.snapshot(uid)
    def check(self,uid,path,gid=None,claim=False):
        rank=REQUIRED.get(path,0)
        if not rank:return True
        if gid is None:return False
        gid=str(gid)
        from nexus_commerce import guild_rank,active_grants,load
        if path in ('loopqueue','shuffle') and guild_rank(gid)>=rank:return True
        for grant in active_grants(load(),who=uid,gid=gid):
            plan=PLANS.get(grant['product'].get('personal'),{})
            if plan.get('rank',0)>=rank:return True
        s=self._legacy_snapshot(uid)
        if s['rank']<rank:return False
        if gid in s['servers']:return True
        if len(s['servers'])>=s['limit']:return False
        if claim:self.link(uid,gid)
        return True
    def link(self,uid,gid):
        uid=snow(uid); gid=snow(gid); s=self._legacy_snapshot(uid)
        if not s['active']:
            from nexus_commerce import assign,load
            if not getattr(self,'bot',None):raise PermissionError()
            assign(self.bot,load(),uid,gid);return
        if gid in s['servers']:return
        if len(s['servers'])>=s['limit']:raise ValueError('Límite de servidores alcanzado / Server limit reached.')
        data=self.read(); data[uid].setdefault('servers',[]).append(gid); atomic_json(self.path,data)
    async def role(self,guild,member):
        import discord
        async with self.lock:
            if self.snapshot(member.id)['rank']<3:raise PermissionError()
            if not guild.me or not guild.me.guild_permissions.manage_roles:raise ValueError('El bot necesita Gestionar roles / Manage Roles required.')
            self.link(member.id,guild.id)
            data=self.read(); key=str(member.id); gid=str(guild.id)
            # Only reuse a role ID created and tracked by this feature; never adopt arbitrary same-name roles.
            ids={r.get('roles',{}).get(gid) for r in data.values()}; ids.discard(None)
            role=next((guild.get_role(int(rid)) for rid in ids if guild.get_role(int(rid)) is not None),None)
            if role is None:role=await guild.create_role(name=ROLE_NAME,permissions=discord.Permissions.none(),colour=discord.Colour(0xD4AF37),reason='Nexus Premium VIP')
            if role.permissions.value or role.managed or role>=guild.me.top_role or any(c.overwrites_for(role).pair()[0].value for c in guild.channels):raise ValueError('Rol VIP inseguro o fuera de jerarquía / Unsafe VIP role or hierarchy.')
            data=self.read(); data.setdefault(key,{}).setdefault('roles',{})[gid]=str(role.id); atomic_json(self.path,data)
            # Revocation can happen during Discord API awaits; recheck before/after assignment.
            if self.snapshot(member.id)['rank']<3:raise PermissionError()
            await member.add_roles(role,reason='Nexus Premium subscription')
            if self.snapshot(member.id)['rank']<3 or str(guild.id) not in self.snapshot(member.id)['servers']:await member.remove_roles(role,reason='Nexus Premium expired');raise PermissionError()
            return role
    async def reconcile(self,bot):
        import discord
        async with self.lock:
            for uid,row in list(self.read().items()):
                status=self.snapshot(uid)
                for gid,rid in list(row.get('roles',{}).items()):
                    if status['rank']>=3 and gid in status['servers']:continue
                    guild=bot.get_guild(int(gid)); role=guild.get_role(int(rid)) if guild else None
                    if not guild:continue
                    try:
                        if role:
                            try: member=await guild.fetch_member(int(uid))
                            except discord.NotFound:member=None
                            if member and role in member.roles:await member.remove_roles(role,reason='Nexus Premium expired or revoked')
                        # Keep tracked role IDs for reuse. Remove only assignment tracking if role vanished.
                        if role is None:
                            data=self.read(); data[uid].get('roles',{}).pop(gid,None); atomic_json(self.path,data)
                    except (discord.HTTPException,OSError):continue

def plan_for(path):
    return next((p['name'] for p in PLANS.values() if p['rank']==REQUIRED.get(path)),None)

def embed(title,body,lang='es',status=None):
    from nexus_ui import NexusEmbed
    e=NexusEmbed(title=title,description=body,color=0xD4AF37); e.set_author(name='NEXUSGUARD / PREMIUM CLUB'); e.set_footer(text='Nexus Studios © · Premium')
    if status:
        e.add_field(name=tr(lang,'Suscripción','Subscription'),value=status['name'])
        e.add_field(name=tr(lang,'Estado','Status'),value=tr(lang,'Activa','Active') if status['active'] else tr(lang,'No VIP','Not VIP'))
        if status['active']:
            e.add_field(name=tr(lang,'Vence','Expires'),value=f"<t:{status['expires']}:R>")
            e.add_field(name=tr(lang,'Servidores','Servers'),value=f"{len(status['servers'])}/{status['limit']}")
    return e

async def send(i,e,lang='es'):
    import discord
    from nexus_ui import auto_banner
    v=discord.ui.View(timeout=None);v.add_item(discord.ui.Button(label=tr(lang,'Ver planes','View plans'),url=URL))
    opts=auto_banner(e,i.guild,kind='premium',channel=i.channel)
    try:await (i.followup.send if i.response.is_done() else i.response.send_message)(embed=e,view=v,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**opts)
    finally:
        if 'file' in opts:opts['file'].close()

async def deny(i,path):
    lang=language(i); await send(i,embed(tr(lang,'✦ Acceso Premium','✦ Premium access'),tr(lang,f'Este comando requiere {plan_for(path)} o superior y una plaza de servidor disponible.',f'This command requires {plan_for(path)} or higher and an available server slot.'),lang,i.client.premium.snapshot(i.user.id)),lang)

def install(bot,is_manager,language_get,set_title):
    import discord
    from discord import app_commands
    bot.premium=Premium(); bot.premium.bot=bot; bot.premium_manager=is_manager; bot.premium_language=language_get
    async def show_subscription_status(i:discord.Interaction):
        from nexus_premium_notices import subscription_rows
        lang=language(i); rows=subscription_rows(i.user.id); snap=bot.premium.snapshot(i.user.id)
        legacy=bot.premium._legacy_snapshot(i.user.id)
        if legacy.get('active'):
            rows.append({'id':'legacy','name':legacy['name'],'start':0,'expires':int(legacy['expires']),'active':True,'queued':False,'product':{'name':legacy['name']}})
        e=embed(tr(lang,'Tus suscripciones Nexus','Your Nexus subscriptions'),tr(lang,'Resumen de tus membresías y productos Premium activos.','Summary of your active Premium memberships and products.'),lang)
        active=[r for r in rows if r['active']]; queued=[r for r in rows if r['queued']]
        e.add_field(name=tr(lang,'Suscripciones activas','Active subscriptions'),value=str(len(active)),inline=True)
        e.add_field(name=tr(lang,'Programadas','Scheduled'),value=str(len(queued)),inline=True)
        for row in rows[:12]:
            state=tr(lang,'Activa','Active') if row['active'] else tr(lang,'Programada','Scheduled')
            e.add_field(name=f"{row['name']} · {state}"[:256],value=f"Vence: <t:{row['expires']}:F> (<t:{row['expires']}:R>)",inline=False)
        if snap.get('active') and not rows:
            e.add_field(name=snap['name'],value=f"{tr(lang,'Vence','Expires')}: <t:{snap['expires']}:F> · {tr(lang,'Servidores','Servers')}: {len(snap.get('servers',[]))}/{snap.get('limit',0)}",inline=False)
        if not rows and not snap.get('active'):
            e.description=tr(lang,'No tienes suscripciones activas. Puedes consultar los planes en nexusforms.lat/premium.','You have no active subscriptions. See plans at nexusforms.lat/premium.')
        view=discord.ui.View(timeout=180)
        view.add_item(discord.ui.Button(label=tr(lang,'Renovar Premium','Renew Premium'),url='https://www.nexusforms.lat/premium'))
        view.add_item(discord.ui.Button(label=tr(lang,'Abrir soporte / ticket','Open support ticket'),url='https://www.nexusforms.lat/pagos-soporte'))
        for row in active[:20]:
            button=discord.ui.Button(label='Cancelar '+row['name'][:35],style=discord.ButtonStyle.danger,custom_id='premium_cancel_'+row['id'])
            async def cancel_callback(interaction, grant_id=row['id'], plan_name=row['name']):
                if interaction.user.id!=i.user.id:return await interaction.response.send_message('Esta opción pertenece a otra cuenta.',ephemeral=True)
                from nexus_premium_notices import ConfirmCancelView
                await interaction.response.send_message(f'¿Confirmas cancelar **{plan_name}**? Los beneficios asociados se desactivarán.',view=ConfirmCancelView(interaction.user.id,grant_id,bot),ephemeral=True)
            button.callback=cancel_callback;view.add_item(button)
        from nexus_control_center import global_config
        if global_config().get('premium_status_format', 'embed') == 'text':
            lines = ['✦ NEXUS PREMIUM · ESTADO DE SUSCRIPCIONES', '',
                     f'Suscripciones activas: {len(active)}', f'Programadas: {len(queued)}']
            for row in rows[:12]:
                state = 'ACTIVA' if row['active'] else 'PROGRAMADA'
                lines.extend(['', f'◆ {row["name"]} · {state}',
                              f'Vence: <t:{row["expires"]}:F> · <t:{row["expires"]}:R>'])
            if not rows and not snap.get('active'):
                lines.extend(['', 'No tienes suscripciones activas.', 'Consulta los planes: https://www.nexusforms.lat/premium'])
            elif snap.get('active') and not rows:
                lines.extend(['', f'{snap["name"]} · ACTIVA',
                              f'Vence: <t:{snap["expires"]}:F>',
                              f'Servidores: {len(snap.get("servers", []))}/{snap.get("limit", 0)}'])
            await i.response.send_message(content='\n'.join(lines)[:1900], view=view, ephemeral=True,
                                          allowed_mentions=discord.AllowedMentions.none())
        else:
            await i.response.send_message(embed=e,view=view,ephemeral=True)

    # Keep the legacy /ajustes premium estado path while exposing the shorter
    # requested /premium estado command. Both execute exactly the same handler.
    group=app_commands.Group(name='premium',description='Nexus Premium · Membership and benefits')
    bot.tree.get_command('ajustes').add_command(group)
    @group.command(name='estado',description='Consulta tus suscripciones y vencimientos / View subscriptions')
    async def status_legacy(i:discord.Interaction):
        await show_subscription_status(i)

    root_group=bot.tree.get_command('premium')
    if root_group is None:
        root_group=app_commands.Group(name='premium',description='Nexus Premium · Membership and benefits')
        bot.tree.add_command(root_group)
    if isinstance(root_group,app_commands.Group) and root_group.get_command('estado') is None:
        @root_group.command(name='estado',description='Consulta tus suscripciones y vencimientos / View subscriptions')
        async def status(i:discord.Interaction):
            await show_subscription_status(i)
    @group.command(name='activar',description='Concede una suscripción / Grant a membership')
    @app_commands.choices(plan=[app_commands.Choice(name=p['name'],value=k) for k,p in PLANS.items()])
    async def activate(i:discord.Interaction,usuario:discord.User,plan:str,dias:app_commands.Range[int,1,3650]=30, servidor_id:str=None):
        from nexus_owner_panel import command_result
        await command_result(i,bot,{'action':'personal_grant','target':str(usuario.id),'plan':plan,'days':dias,'guild':servidor_id or os.getenv('NEXUS_VIP_GUILD_ID') or getattr(i.guild,'id',None)},'Suscripción activada')
    @group.command(name='revocar',description='Revoca una suscripción / Revoke a membership')
    async def revoke(i:discord.Interaction,usuario:discord.User):
        from nexus_owner_panel import command_result
        await command_result(i,bot,{'action':'personal_revoke','target':str(usuario.id)},'Suscripción revocada')
    @group.command(name='rol',description='Reclama tu rol VIP / Claim your VIP role')
    async def vip(i:discord.Interaction):
        lang=language(i)
        if bot.premium.snapshot(i.user.id)['rank']<3:return await send(i,embed('Nexus VIP',tr(lang,'Requiere Ascendant o Eternity.','Requires Ascendant or Eternity.'),lang),lang)
        await i.response.defer(ephemeral=True)
        try: role=await bot.premium.role(i.guild,i.user)
        except (ValueError,PermissionError,discord.HTTPException) as exc:return await send(i,embed('Nexus VIP',str(exc) if isinstance(exc,ValueError) else tr(lang,'No se pudo asignar el rol.','Could not assign the role.'),lang),lang)
        await send(i,embed('Nexus VIP',tr(lang,'Rol asignado: ','Role assigned: ')+role.name,lang),lang)
    @group.command(name='perfil',description='Tarjeta personal VIP / Premium profile card')
    async def profile(i:discord.Interaction):
        lang=language(i);e=embed('✦ '+i.user.display_name,tr(lang,'Miembro del club Nexus.','Nexus club member.'),lang,bot.premium.snapshot(i.user.id));e.set_thumbnail(url=i.user.display_avatar.url);await send(i,e,lang)
    @group.command(name='titulo',description='Personaliza tu título / Customize your title')
    async def title(i:discord.Interaction,titulo:app_commands.Range[str,1,50]):
        lang=language(i);set_title(i.user.id,titulo);await send(i,embed(tr(lang,'Título personalizado','Custom title'),discord.utils.escape_markdown(titulo),lang),lang)
    @group.command(name='comunidad',description='Informe de comunidad / Community overview')
    async def overview(i:discord.Interaction):
        lang=language(i);e=embed(i.guild.name,tr(lang,'Resumen público de esta comunidad.','Public community overview.'),lang);e.add_field(name=tr(lang,'Miembros','Members'),value=str(i.guild.member_count or '—'));e.add_field(name=tr(lang,'Canales','Channels'),value=str(len(i.guild.channels)));e.add_field(name=tr(lang,'Roles','Roles'),value=str(len(i.guild.roles)));await send(i,e,lang)

    from nexus_premium_features import install as install_features
    install_features(bot,group)
    from nexus_commerce_discord import install as install_commerce
    install_commerce(bot,group)
