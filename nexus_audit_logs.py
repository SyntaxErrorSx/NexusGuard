"""Per-guild event logs; never copy private-channel content or command arguments."""
import logging
import asyncio
import os
import re
from datetime import datetime, timezone
import discord
from discord import app_commands
from nexus_privacy import staff_allowed
from nexus_storage import atomic_json
from nexus_ui import banner, send_access_denied

log = logging.getLogger(__name__)
KINDS = {'general':'General','edit':'Edición de mensajes','delete':'Eliminación de mensajes','voice':'Movimientos de voz','staff':'Actividad administrativa'}
CHANNEL_KEYS = tuple('audit_log_'+k for k in KINDS)
KEYS = frozenset((*CHANNEL_KEYS,'audit_log_content',*(f'audit_log_{kind}_format' for kind in KINDS)))
COLORS = {'general':0xD4AF60,'edit':0x65B6D9,'delete':0xC74759,'voice':0x8B91E8,'staff':0xD4AF60}
SECRET = re.compile(r'(?i)(?:mfa\.[\w-]{20,}|[\w-]{20,}\.[\w-]{6,}\.[\w-]{20,}|(?:sb_secret_|nxf_live_|sk-(?:proj-)?|gh[pousr]_)[\w-]{8,}|(?:password|contraseña|token|api[_ -]?key|authorization|secret)\s*[:=]\s*[^\s]+|https?://[^\s]+)')


def effective(cfg, kind, legacy=None):
    if cfg.get('control_audit_enabled') is False or kind not in cfg.get('control_audit_categories', ['general','edit','delete','voice','staff','members']):return None
    key='audit_log_'+kind
    if key in cfg: return cfg[key]
    if kind=='general': return legacy
    if kind in {'edit','delete'}: return effective(cfg,'general',legacy)
    return None


def staff_channel(guild, channel, actor=None):
    """Require a text channel hidden from @everyone and not explicitly exposed to non-staff."""
    if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id or not guild.me: return False
    if channel.permissions_for(guild.default_role).view_channel: return False
    for target, overwrite in channel.overwrites.items():
        if overwrite.view_channel is not True: continue
        if isinstance(target, discord.Role):
            # Only roles with administrative permission may explicitly view logs.
            if not target.permissions.administrator and getattr(getattr(target,'tags',None),'bot_id',None)!=guild.me.id: return False
        elif getattr(target,'id',None)!=guild.me.id and not staff_allowed(target,guild): return False
    p=channel.permissions_for(guild.me)
    return bool(p.view_channel and p.send_messages and p.embed_links and p.attach_files and (actor is None or channel.permissions_for(actor).view_channel))


def public_source(guild, channel):
    # Threads, private channels and inaccessible source channels are not recorded.
    return isinstance(channel,(discord.TextChannel,discord.VoiceChannel,discord.StageChannel)) and channel.guild.id==guild.id and channel.permissions_for(guild.default_role).view_channel


def clean(value):
    from nexus_v142_guard import redact
    value=redact(value)
    if not isinstance(value,str) or not value.strip(): return 'Sin texto / no disponible'
    return discord.utils.escape_mentions(discord.utils.escape_markdown(SECRET.sub('[oculto]',value)[:650]))[:950]


def embed(kind,title,description='',actor=None):
    # Plain Embed: audit information cannot be overwritten by a command's custom style.
    e=discord.Embed(title=title,description=description,color=COLORS[kind],timestamp=datetime.now(timezone.utc))
    e.set_author(name='NEXUSGUARD / AUDIT CENTER')
    e.set_footer(text='Nexus Studios © · Auditoría privada del servidor')
    if actor and getattr(actor,'display_avatar',None): e.set_thumbnail(url=actor.display_avatar.url)
    return e


def identity(user):
    return f'<@{user.id}> · `{user.id}`' if user else 'No disponible'


async def send(destination,e,kind,*,message_format='embed',**kwargs):
    if message_format=='text':
        from nexus_announcements import send_text
        content='\n\n'.join(x for x in [e.title or '',e.description or '',*[(f'{f.name}\n{f.value}') for f in e.fields]] if x).strip()[:1850]
        opts=banner(e,'logs_'+kind) if os.getenv('NEXUS_ANIMATED_BANNERS','1')=='1' else {}
        try:
            return await destination.send(content=content,allowed_mentions=discord.AllowedMentions.none(),**opts,**kwargs)
        finally:
            if 'file' in opts: opts['file'].close()
    opts=banner(e,'logs_'+kind) if os.getenv('NEXUS_ANIMATED_BANNERS','1')=='1' else {}
    try: return await destination.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**opts,**kwargs)
    finally:
        if 'file' in opts: opts['file'].close()


async def validate_channels(guild,actor,patch):
    if not staff_allowed(actor,guild): raise PermissionError()
    for key in CHANNEL_KEYS:
        if key in patch and patch[key] is not None:
            channel=guild.get_channel(int(patch[key]))
            if not staff_channel(guild,channel,actor):
                raise ValueError('Usa un canal privado de texto solo para administradores (sin acceso de @everyone), con permisos de enviar, embeds y archivos para el bot.')


async def configured_notice(guild,actor,patch):
    destinations={}
    for key in CHANNEL_KEYS:
        cid=patch.get(key)
        if cid is None: continue
        channel=guild.get_channel(int(cid))
        if staff_channel(guild,channel,actor): destinations.setdefault(int(cid),(channel,[]))[1].append(KINDS[key.removeprefix('audit_log_')])
    async def notify(channel,labels):
        e=embed('general','✦ Logs configurados','Centro de auditoría conectado. Los registros se enviarán a este canal.',actor)
        e.add_field(name='Categorías',value=' · '.join(labels)); e.add_field(name='Configurado por',value=identity(actor))
        try: await asyncio.wait_for(send(channel,e,'configured'),timeout=4)
        except (discord.HTTPException,TimeoutError): log.warning('Audit notice could not be sent in guild %s',guild.id)
    await asyncio.gather(*(notify(channel,labels) for channel,labels in destinations.values()))


class AuditEvents:
    def __init__(self,bot,get_cfg,legacy): self.bot=bot; self.get_cfg=get_cfg; self.legacy=legacy
    def destination(self,guild,kind,source=None):
        if not guild or not getattr(self.bot,'nexus_initialized',False): return None
        cfg=self.get_cfg(guild.id)
        if kind=='members':
            if cfg.get('control_audit_enabled') is False or 'members' not in cfg.get('control_audit_categories',[]):return None
            cid=cfg.get('audit_log_general') or self.legacy(guild.id)
        else:cid=effective(cfg,kind,self.legacy(guild.id))
        if not cid: return None
        target=guild.get_channel(int(cid))
        if not staff_channel(guild,target): return None
        if source is not None:
            if not public_source(guild,source): return None
            if source.id in {effective(cfg,k,self.legacy(guild.id)) for k in KINDS}: return None
        return target
    async def deliver(self,target,e,kind):
        if not target: return
        from nexus_translation import translate_embed
        await translate_embed(e,self.get_cfg(target.guild.id))
        from nexus_embed_studio import event_style
        event_style(e,self.bot,target.guild,'evento bitácora',studio_path='audit_'+kind)
        fmt=self.get_cfg(target.guild.id).get('audit_log_'+kind+'_format','embed')
        try: await send(target,e,kind,message_format=fmt if fmt in ('embed','text') else 'embed')
        except discord.HTTPException: log.warning('Audit %s delivery failed in guild %s',kind,target.guild.id)
    async def edit(self,payload):
        if not payload.guild_id or 'content' not in payload.data: return
        guild=self.bot.get_guild(payload.guild_id)
        if not guild: return
        source=guild.get_channel(payload.channel_id)
        if not source: return
        target=self.destination(guild,'edit',source)
        if not target: return
        old=payload.cached_message; raw=payload.data.get('author') or {}
        if (old and (old.author.bot or old.webhook_id)) or raw.get('bot') or payload.data.get('webhook_id'): return
        new=payload.data.get('content')
        if old and old.content==new: return
        uid=getattr(getattr(old,'author',None),'id',None) or raw.get('id')
        e=embed('edit','✦ Mensaje editado','Modificación registrada en un canal público.',getattr(old,'author',None))
        e.add_field(name='Autor / editor',value=f'<@{uid}> · `{uid}`' if uid else 'No disponible',inline=True)
        e.add_field(name='Canal',value=source.mention,inline=True)
        e.add_field(name='Mensaje',value=f'[Abrir mensaje](https://discord.com/channels/{guild.id}/{source.id}/{payload.message_id}) · `{payload.message_id}`',inline=False)
        if self.get_cfg(guild.id).get('audit_log_content',False):
            e.add_field(name='Antes',value=clean(old.content) if old else 'No disponible (fuera de caché)',inline=False)
            e.add_field(name='Después',value=clean(new),inline=False)
        e.add_field(name='Fecha de edición',value=f'<t:{int(e.timestamp.timestamp())}:F>',inline=False)
        await self.deliver(target,e,'edit')
    async def delete(self,payload):
        if not payload.guild_id: return
        guild=self.bot.get_guild(payload.guild_id)
        if not guild: return
        source=guild.get_channel(payload.channel_id)
        if not source: return
        target=self.destination(guild,'delete',source)
        if not target: return
        old=payload.cached_message
        if old and (old.author.bot or old.webhook_id): return
        e=embed('delete','✦ Mensaje eliminado','La eliminación fue detectada por Discord.',getattr(old,'author',None))
        e.add_field(name='Autor original',value=identity(old.author if old else None),inline=True)
        e.add_field(name='Eliminado por',value='No confirmado por Discord',inline=True)
        e.add_field(name='Canal',value=source.mention,inline=True)
        e.add_field(name='ID del mensaje',value=f'`{payload.message_id}`',inline=True)
        if self.get_cfg(guild.id).get('audit_log_content',False): e.add_field(name='Contenido anterior',value=clean(old.content) if old else 'No disponible (fuera de caché)',inline=False)
        e.add_field(name='Fecha de detección',value=f'<t:{int(e.timestamp.timestamp())}:F>',inline=False)
        await self.deliver(target,e,'delete')
    async def bulk(self,payload):
        if not payload.guild_id: return
        guild=self.bot.get_guild(payload.guild_id)
        if not guild: return
        source=guild.get_channel(payload.channel_id)
        if not source: return
        target=self.destination(guild,'delete',source)
        if not target: return
        e=embed('delete','✦ Eliminación masiva',f'**{len(payload.message_ids)} mensajes** eliminados en {source.mention}.\nResponsable: no confirmado por Discord.')
        await self.deliver(target,e,'delete')
    async def voice(self,member,before,after):
        if member.bot or before.channel==after.channel: return
        guild=member.guild
        if any(c and not public_source(guild,c) for c in (before.channel,after.channel)): return
        target=self.destination(guild,'voice')
        if not target:return
        e=embed('voice','✦ Movimiento de voz','Entrada, salida o cambio de canal.',member)
        e.add_field(name='Miembro',value=identity(member),inline=False)
        e.add_field(name='Desde',value=before.channel.mention if before.channel else 'Desconectado'); e.add_field(name='Hasta',value=after.channel.mention if after.channel else 'Desconectado')
        await self.deliver(target,e,'voice')
    async def interaction(self,i):
        if i.type != discord.InteractionType.application_command or not staff_allowed(i.user,i.guild): return
        target=self.destination(i.guild,'staff')
        if not target:return
        d=i.data or {}; names=[str(d.get('name','Comando'))]
        while True:
            sub=next((o for o in d.get('options',[]) if o.get('type') in (1,2)),None)
            if not sub: break
            names.append(str(sub.get('name',''))); d=sub
        e=embed('staff','✦ Comando del staff','Invocación recibida; no implica ejecución exitosa.',i.user)
        e.add_field(name='Responsable',value=identity(i.user));e.add_field(name='Comando',value='`/'+ ' '.join(names)[:150]+'`')
        if i.channel and public_source(i.guild,i.channel): e.add_field(name='Canal',value=i.channel.mention)
        await self.deliver(target,e,'staff')
    async def member_join(self,member):
        await self.member_event(member,'✦ Miembro incorporado')
    async def member_remove(self,member):
        await self.member_event(member,'✦ Miembro salió del servidor')
    async def member_event(self,member,title):
        target=self.destination(member.guild,'members')
        if target:
            e=embed('general',title,identity(member),member)
            await self.deliver(target,e,'general')
    async def native(self,entry):
        # Discord audit events establish the actor, unlike message-delete gateway events.
        guild=entry.guild; actor=guild.get_member(entry.user_id) if entry.user_id else None
        if not entry.user_id:return
        if not self.get_cfg(guild.id).get('control_audit_enabled',False) and (not actor or actor.bot or not staff_allowed(actor,guild)):return
        allowed={'kick','ban','unban','member_update','member_role_update','member_move','member_disconnect','channel_create','channel_update','channel_delete','role_create','role_update','role_delete','message_delete','message_bulk_delete','guild_update','bot_add','invite_create','invite_delete','thread_create','thread_update','thread_delete','emoji_create','emoji_update','emoji_delete','sticker_create','sticker_update','sticker_delete','guild_scheduled_event_create','guild_scheduled_event_update','guild_scheduled_event_delete','webhook_create','webhook_update','webhook_delete'}
        if entry.action.name not in allowed:return
        target=self.destination(guild,'staff')
        if not target:return
        e=embed('staff','✦ Acción administrativa','Registro oficial de auditoría de Discord.',actor)
        e.add_field(name='Responsable',value=identity(actor) if actor else f'`{entry.user_id}`');e.add_field(name='Acción',value=entry.action.name.replace('_',' '));e.add_field(name='ID de destino',value=f'`{getattr(entry.target,"id",None) or "No disponible"}`')
        await self.deliver(target,e,'staff')


def install(bot,get_cfg,all_cfg,filename,invalidate,legacy):
    events=AuditEvents(bot,get_cfg,legacy)
    for fn,name in ((events.edit,'on_raw_message_edit'),(events.delete,'on_raw_message_delete'),(events.bulk,'on_raw_bulk_message_delete'),(events.voice,'on_voice_state_update'),(events.interaction,'on_interaction'),(events.native,'on_audit_log_entry_create'),(events.member_join,'on_member_join'),(events.member_remove,'on_member_remove')): bot.add_listener(fn,name)
    bot.audit_legacy_channel=legacy
    group=bot.tree.get_command('bot')
    @group.command(name='logs',description='Configura canales de auditoría; omite canal para desactivar')
    @app_commands.choices(tipo=[app_commands.Choice(name=label,value=k) for k,label in KINDS.items()])
    @app_commands.describe(contenido='Opcional: guardar texto público de mensajes (por defecto no)')
    async def logs(i:discord.Interaction,tipo:app_commands.Choice[str],canal:discord.TextChannel|None=None,contenido:bool|None=None):
        if not staff_allowed(i.user,i.guild): return await send_access_denied(i)
        await i.response.defer(ephemeral=True)
        patch={'audit_log_'+tipo.value:canal.id if canal else None}
        if contenido is not None:patch['audit_log_content']=contenido
        cfg=get_cfg(i.guild.id); old=dict(cfg)
        try:
            await validate_channels(i.guild,i.user,patch)
            cfg.update(patch)
            try: atomic_json(filename,{str(k):v for k,v in all_cfg().items()})
            except OSError: cfg.clear();cfg.update(old);raise
            invalidate(i.guild.id)
        except (ValueError,PermissionError,OSError) as exc:
            return await i.followup.send(str(exc) if isinstance(exc,ValueError) else 'No se pudo guardar la configuración.',ephemeral=True)
        await configured_notice(i.guild,i.user,patch)
        e=embed('general','✦ Logs configurados',f'{KINDS[tipo.value]}: {canal.mention if canal else "Desactivado"}.\nContenido público: {"Activado" if cfg.get("audit_log_content") else "Desactivado"}.',i.user)
        await send(i.followup,e,'configured',ephemeral=True)
    @group.command(name='logs-estado',description='Consulta los canales de auditoría configurados')
    async def status(i:discord.Interaction):
        if not staff_allowed(i.user,i.guild):return await send_access_denied(i)
        await i.response.defer(ephemeral=True)
        cfg=get_cfg(i.guild.id);e=embed('general','✦ Centro de auditoría','Configuración de este servidor.',i.user)
        for k,label in KINDS.items():
            cid=effective(cfg,k,legacy(i.guild.id));ch=i.guild.get_channel(cid) if cid else None
            e.add_field(name=label,value=ch.mention if staff_channel(i.guild,ch) else 'Desactivado / canal no seguro',inline=False)
        e.add_field(name='Contenido público',value='Activado' if cfg.get('audit_log_content') else 'Desactivado')
        await send(i.followup,e,'configured',ephemeral=True)
    return events
