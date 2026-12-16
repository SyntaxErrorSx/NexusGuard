"""Owner-only broadcast jobs shared by Discord and the web dashboard."""
import asyncio
import logging
import time
from urllib.parse import urlsplit

LOG = logging.getLogger(__name__)


def require_owner(uid):
    import config
    if uid not in config.OWNER_IDS:
        raise PermissionError('Solo el propietario global de NexusGuard.')


def validate_message(payload):
    if not isinstance(payload, dict):
        raise ValueError('Solicitud inválida.')
    mode = payload.get('mode')
    if mode not in ('servers', 'owners'):
        raise ValueError('Destino inválido.')
    message_format = payload.get('format', 'embed')
    if message_format not in ('embed', 'text'):
        raise ValueError('Formato de comunicado inválido.')
    result = [mode, message_format]
    for key, limit in [('title', 100), ('body', 2000), ('image', 500)]:
        value = payload.get(key, '')
        if not isinstance(value, str) or len(value) > limit or (key != 'image' and not value.strip()):
            raise ValueError('Revisa el título, mensaje y URL de imagen.')
        result.append(value.strip())
    if result[4]:
        try:
            url = urlsplit(result[3])
            if url.scheme != 'https' or not url.hostname or url.username or url.password or any(c.isspace() for c in result[3]):
                raise ValueError()
        except ValueError:
            raise ValueError('La imagen debe tener una URL HTTPS válida.') from None
    return (result[0], result[1], result[2], result[3], result[4])




def expiry_notice_status(uid):
    require_owner(uid)
    from nexus_premium_notices import settings
    return settings()


def expiry_notice_save(uid, message, fmt):
    require_owner(uid)
    from nexus_premium_notices import save
    return save(message, fmt)



def premium_status_format(uid):
    require_owner(uid)
    from nexus_control_center import global_config
    return {'format': global_config().get('premium_status_format', 'embed')}


def set_premium_status_format(uid, fmt):
    require_owner(uid)
    if fmt not in ('embed', 'text'):
        raise ValueError('Formato de estado Premium inválido.')
    from nexus_control_center import GLOBAL_FILE, global_config
    from nexus_storage import atomic_json
    row = global_config()
    row['premium_status_format'] = fmt
    atomic_json(GLOBAL_FILE, row)
    return {'format': fmt, 'ok': True}


def set_join_mode(bot, uid, mode):
    require_owner(uid)
    if mode not in ('embed', 'text'):
        raise ValueError('Formato de llegada inválido.')
    from nexus_control_center import GLOBAL_FILE, global_config
    from nexus_storage import atomic_json
    row = global_config()
    row['join_mode'] = mode
    atomic_json(GLOBAL_FILE, row)
    return {'join_mode': mode, 'ok': True}


def set_bot_join_mode(bot, uid, mode):
    require_owner(uid)
    if mode not in ('embed', 'text'):
        raise ValueError('Formato de avisos de bots inválido.')
    from nexus_control_center import GLOBAL_FILE, global_config
    from nexus_storage import atomic_json
    row = global_config()
    row['bot_join_mode'] = mode
    atomic_json(GLOBAL_FILE, row)
    return {'bot_join_mode': mode, 'ok': True}


def emoji_catalog(bot, uid):
    require_owner(uid)
    rows=[]
    for item in list(getattr(bot, 'emojis', ()) or ()):
        try:
            rows.append({'id':str(item.id),'name':str(item.name)[:32],'value':str(item),
                'animated':bool(getattr(item,'animated',False)),'url':str(item.url)})
        except Exception:
            continue
    return {'emojis': rows[:250]}

def status(bot):
    return dict(getattr(bot, 'nexus_owner_job_status', {'state': 'idle'}))


def start(bot, uid, payload):
    require_owner(uid)
    mode, message_format, title, body, image = validate_message(payload)
    if payload.get('confirmed') is not True:
        raise ValueError('Confirma el envío global primero.')
    from nexus_rate_limits import DISCORD_COOLDOWN
    if DISCORD_COOLDOWN.remaining():
        raise ValueError('Discord ha limitado temporalmente las solicitudes. No se inició el envío.')
    if not bot.is_ready() or not getattr(bot, 'nexus_initialized', False):
        raise ValueError('El bot todavía no está disponible.')
    task = getattr(bot, 'nexus_owner_job', None)
    if task and not task.done():
        raise ValueError('Ya hay un comunicado en curso.')
    args = getattr(bot, 'nexus_promotion_args', None)
    if not args:
        raise ValueError('El sistema de anuncios no está inicializado.')
    row = {'state': 'running', 'mode': mode, 'started': time.time()}
    bot.nexus_owner_job_status = row
    async def run():
        try:
            from nexus_announcements import broadcast
            ok, failed = await broadcast(bot, title, body, image, *args, owners=mode == 'owners', message_format=message_format)
            row.update(state='completed', delivered=ok, failed=failed)
        except asyncio.CancelledError:
            row.update(state='interrupted')
            raise
        except Exception:
            LOG.exception('Owner broadcast failed')
            row.update(state='error')
        finally:
            row['finished'] = time.time()
    bot.nexus_owner_job = asyncio.create_task(run(), name='nexus-owner-broadcast')
    return dict(row)


def install(bot):
    import discord
    from discord import app_commands
    class BroadcastModal(discord.ui.Modal):
        heading = discord.ui.TextInput(label='Título', max_length=100)
        body = discord.ui.TextInput(label='Mensaje', style=discord.TextStyle.paragraph, max_length=2000)
        image = discord.ui.TextInput(label='URL HTTPS de imagen (opcional)', required=False, max_length=500)
        def __init__(self, mode, message_format='embed'):
            super().__init__(title='Enviar comunicado a '+('propietarios' if mode=='owners' else 'servidores'), timeout=300)
            self.mode = mode
            self.message_format = message_format
        async def on_submit(self, i):
            try:
                start(bot, i.user.id, dict(mode=self.mode, title=self.heading.value, body=self.body.value, image=self.image.value, format=self.message_format, confirmed=True))
            except (PermissionError, ValueError) as exc:
                return await i.response.send_message(str(exc), ephemeral=True)
            await i.response.send_message('Comunicado iniciado. Consulta el resultado en https://www.nexusforms.lat/dashboard/owner', ephemeral=True)
        async def on_error(self, i, error):
            LOG.error('Owner modal error: %s', type(error).__name__, exc_info=error)
            if not i.response.is_done():
                await i.response.send_message('No se pudo iniciar el comunicado. Consulta los logs de Render.', ephemeral=True)
    class BroadcastFormatSelect(discord.ui.Select):
        def __init__(self, mode):
            self.mode = mode
            super().__init__(placeholder='Elige cómo se enviará el comunicado', min_values=1, max_values=1,
                options=[discord.SelectOption(label='Embed · Tarjeta', value='embed', description='Mensaje dentro de una tarjeta de Discord'),
                         discord.SelectOption(label='Texto normal', value='text', description='Texto plano conservando el GIF adjunto')])
        async def callback(self, i):
            await i.response.send_modal(BroadcastModal(self.mode, self.values[0]))

    class BroadcastFormatView(discord.ui.View):
        def __init__(self, mode):
            super().__init__(timeout=120)
            self.add_item(BroadcastFormatSelect(mode))

    async def open_modal(i, mode):
        try: require_owner(i.user.id)
        except PermissionError as exc: return await i.response.send_message(str(exc), ephemeral=True)
        if i.response.is_done():
            return await i.followup.send('La interacción ya fue respondida. Usa el panel Owner Studio.', ephemeral=True)
        await i.response.send_message('Selecciona el formato del comunicado antes de redactarlo:', view=BroadcastFormatView(mode), ephemeral=True)
    @bot.tree.command(name='mensajeservers', description='Owner: enviar un comunicado a los servidores')
    async def servers(i: discord.Interaction): await open_modal(i, 'servers')
    @bot.tree.command(name='crimson_msg_owners', description='Owner: enviar un comunicado privado a propietarios')
    async def owners(i: discord.Interaction): await open_modal(i, 'owners')


# All privileged operations below require a global owner, independently of the UI.
OPERATIONS = frozenset({'maintenance','sync','personal_grant','personal_revoke','annual_grant','annual_revoke','grant','balance','revoke','lookup'})

def operations_status(bot):
    from nexus_commerce import catalog
    from nexus_premium import PLANS
    from nexus_premium_features import ANNUAL
    from nexus_owner_scope import private_guilds
    from nexus_control_center import global_config
    return {'maintenance':bool(bot.maintenance_check()),'join_mode':global_config().get('join_mode','embed'),'bot_join_mode':global_config().get('bot_join_mode','embed'),
            'sync':dict(getattr(bot,'nexus_owner_sync_status',{'state':'idle'})),
            'products':[{'id':k,'name':v['name']} for k,v in catalog().items()],
            'plans':[{'id':k,'name':v['name']} for k,v in PLANS.items()],
            'annual':[{'id':k,'name':v[0]} for k,v in ANNUAL.items()],
            'private_guilds':[{'id':str(g.id),'name':g.name} for g in private_guilds(bot)]}


def start_sync(bot,uid):
    require_owner(uid)
    from nexus_rate_limits import DISCORD_COOLDOWN
    if DISCORD_COOLDOWN.remaining():raise ValueError('Discord está limitando solicitudes; no se inició la sincronización.')
    task=getattr(bot,'nexus_owner_sync_task',None)
    if task and not task.done():raise ValueError('Ya hay una sincronización en curso.')
    state={'state':'running','started':time.time()}
    bot.nexus_owner_sync_status=state
    async def run():
        try:
            result,errors=await bot.nexus_owner_sync()
            state.update(state='partial' if errors else 'completed',results=result,errors=errors)
        except asyncio.CancelledError:
            state.update(state='interrupted');raise
        except Exception as exc:
            LOG.exception('Owner sync failed')
            state.update(state='error',errors=[type(exc).__name__])
        finally:state['finished']=time.time()
    bot.nexus_owner_sync_task=asyncio.create_task(run(),name='nexus-owner-sync')
    return dict(state)


async def execute(bot,uid,payload):
    require_owner(uid)
    if not isinstance(payload,dict) or payload.get('action') not in OPERATIONS:raise ValueError('Operación desconocida.')
    op=payload['action']
    if op!='lookup' and not (op=='maintenance' and payload.get('mode')=='status') and payload.get('confirmed') is not True:
        raise ValueError('Confirma la operación antes de continuar.')
    from nexus_commerce import action as commerce_action
    from nexus_premium import snow
    if op=='sync':return start_sync(bot,uid)
    if op=='maintenance':
        mode=payload.get('mode')
        return {'maintenance':bot.nexus_owner_maintenance(mode),'ok':True}
    if op in {'grant','balance','revoke','lookup'}:
        return await commerce_action(bot,uid,payload)
    target=snow(payload.get('target'))
    if op=='personal_grant':
        guild=payload.get('guild') or None
        if guild:snow(guild)
        result=bot.premium.grant(target,payload.get('plan'),payload.get('days'),uid)
        # Grant is already saved. A failed optional role must not suggest repeating it.
        from nexus_premium_features import auto_vip
        try:vip=await auto_vip(bot,target,guild)
        except Exception:
            LOG.exception('Owner grant saved; optional VIP assignment failed');vip='not_assigned'
        return {'ok':True,'membership':result,'vip':vip}
    if op=='personal_revoke':return {'ok':True,'membership':bot.premium.revoke(target,uid)}
    from nexus_premium_features import grant_annual,revoke_annual
    if op=='annual_grant':
        if not bot.get_guild(int(target)):raise ValueError('Servidor no conectado.')
        return {'ok':True,'annual':grant_annual(target,payload.get('plan'),uid)}
    return {'ok':True,'annual':revoke_annual(target,uid)}


async def command_result(i,bot,payload,title):
    import discord
    try:
        require_owner(i.user.id)
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        result=await execute(bot,i.user.id,dict(payload,confirmed=True))
    except (ValueError,PermissionError) as exc:
        send=i.followup.send if i.response.is_done() else i.response.send_message
        return await send(str(exc) or 'Sin permisos.',ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    text='Operación guardada correctamente.'
    if 'maintenance' in result:text='Mantenimiento '+('activado' if result['maintenance'] else 'desactivado')+'.'
    if result.get('state')=='running':text='Sincronización iniciada. Consulta el resultado en Owner Studio.'
    if 'vip' in result:text+=' Rol VIP: '+{'assigned':'asignado','not_eligible':'no incluido','choose_server':'elige servidor','server_unavailable':'servidor no conectado','not_assigned':'pendiente de asignación'}.get(result['vip'],'pendiente')+'.'
    if result.get('membership'):text+='\nPlan: '+result['membership']['name']
    e=discord.Embed(title=title,description=text,colour=0x779989)
    e.set_footer(text='Nexus Studios · Owner Studio')
    await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())


def install_native_controls(bot):
    import discord
    from discord import app_commands
    group=bot.tree.get_command('ajustes')
    if not isinstance(group,app_commands.Group):return
    for name in ('forcesync','sync','mantenimiento'):group.remove_command(name)
    @group.command(name='forcesync',description='Owner: sincroniza los comandos de NexusGuard')
    async def force(i:discord.Interaction,servidor:bool=False):
        await command_result(i,bot,{'action':'sync'},'Sincronización de comandos')
    @group.command(name='sync',description='Owner: sincroniza los comandos de NexusGuard')
    async def sync(i:discord.Interaction,servidor:bool=False):
        await command_result(i,bot,{'action':'sync'},'Sincronización de comandos')
    @group.command(name='mantenimiento',description='Owner: controla el mantenimiento global')
    @app_commands.choices(estado=[app_commands.Choice(name=x,value=x) for x in ('on','off','status')])
    async def maintenance(i:discord.Interaction,estado:str='status'):
        await command_result(i,bot,{'action':'maintenance','mode':estado},'Modo mantenimiento')
