"""Independent, guild-scoped AntiRaid and AntiNuke. No inferred audit actors."""
import asyncio
import logging
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
import discord
from discord import app_commands
from nexus_privacy import staff_allowed
from nexus_storage import atomic_json, read_json
from nexus_ui import banner, send_access_denied
import config

log=logging.getLogger(__name__)
URL='https://crimsonguard.onrender.com'
DEFAULTS=dict(raid_auto=True,raid_delete_auto=True,raid_permission_auto=True,nuke_lockdown=True,raid_premium=False,raid_joins=5,raid_seconds=10,raid_limit=0,raid_exclude=[],nuke_enabled=True,nuke_premium=False,nuke_actions=3,nuke_seconds=10,nuke_response='strip',nuke_allow=[])
BASIC_ACTIONS={'channel_create','channel_delete','role_create','role_delete','webhook_create'}
ADV_ACTIONS=BASIC_ACTIONS|{'channel_update','role_update','overwrite_create','overwrite_update','overwrite_delete','webhook_delete','webhook_update','ban','kick','member_role_update'}

def permission_change(entry):
    # Explicit permission overwrites, role permission bits and role assignments.
    action=entry.action.name
    if action in {'overwrite_create','overwrite_update','overwrite_delete','member_role_update'}:return True
    if action not in {'role_update','channel_update'}:return False
    fields=('permissions',) if action=='role_update' else ('overwrites','permission_overwrites')
    return any(hasattr(getattr(entry,side,None),field) for side in ('before','after') for field in fields)

def entitlement(bot,guild):
    from nexus_commerce import guild_rank
    if guild_rank(guild.id)>0:return True
    from nexus_premium_features import annual
    if annual(guild.id)=='private_bot': return True
    if not getattr(bot,'premium',None):return False
    s=getattr(bot.premium,'_legacy_snapshot',bot.premium.snapshot)(guild.owner_id)
    return bool(s['active'] and s['rank']>=1 and str(guild.id) in s['servers'])

def settings(cfg):
    return {k:cfg.get(k,v) for k,v in DEFAULTS.items()}

def effective(cfg, premium):
    s=settings(cfg)
    if not (premium and s['raid_premium']):
        s.update(raid_permission_auto=False,raid_joins=config.RAID_JOINS,raid_seconds=config.RAID_SEGUNDOS,raid_limit=0,raid_exclude=[])
    if not (premium and s['nuke_premium']):
        s.update(nuke_actions=config.NUKE_ACCIONES,nuke_seconds=config.NUKE_SEGUNDOS,nuke_response='ban' if config.NUKE_BAN_AUTO else 'strip',nuke_allow=[])
    return s

def validate_patch(p):
    if not isinstance(p,dict) or not p or not set(p)<=set(DEFAULTS):raise ValueError('Configuración de defensa inválida.')
    for k,v in p.items():
        if isinstance(DEFAULTS[k],bool):ok=type(v) is bool
        elif k in {'raid_joins','nuke_actions'}:ok=type(v) is int and 2<=v<=50
        elif k in {'raid_seconds','nuke_seconds'}:ok=type(v) is int and 5<=v<=100
        elif k=='raid_limit':ok=type(v) is int and 0<=v<=500
        elif k=='nuke_response':ok=v in ('alert','strip','ban')
        else:ok=isinstance(v,list) and len(v)<=100 and all(isinstance(x,str) and x.isascii() and x.isdigit() and 15<=len(x)<=22 for x in v)
        if not ok:raise ValueError('Valor inválido: '+k)
    return dict(p)

RAID_TEXT_FIELDS = ('send_messages','send_messages_in_threads','create_public_threads','create_private_threads','add_reactions')
RAID_VOICE_FIELDS = ('connect','speak')
RAID_CHANNEL_TYPES = {'text','news','forum','media','voice','stage_voice'}

def raid_channels(guild,excluded=()):
    # Threads inherit posting permissions from their parent; categories are not edited.
    channels=getattr(guild,'channels',None)
    if channels is None:channels=guild.text_channels
    return [c for c in channels if str(c.id) not in excluded and getattr(getattr(c,'type',None),'name','text') in RAID_CHANNEL_TYPES]

def raid_fields(channel):
    fields=RAID_TEXT_FIELDS
    if getattr(getattr(channel,'type',None),'name','') in {'voice','stage_voice'}:fields+=RAID_VOICE_FIELDS
    return fields

def target_kind(target):
    return 'role' if isinstance(target,discord.Role) or getattr(target,'type',None) is discord.Role else 'member'

def raid_plan(guild,channel):
    """Only change posting/voice bits, never visibility or unrelated permissions."""
    fields=raid_fields(channel);default=guild.default_role;me=guild.me
    entries={}
    def add(target,kind,ow,desired):
        changes={k:[getattr(ow,k),v] for k,v in desired.items() if getattr(ow,k) is not v}
        if changes:entries[str(target.id)]={'kind':kind,'fields':changes}
    add(default,'role',channel.overwrites_for(default),dict.fromkeys(fields,False))
    for target,ow in channel.overwrites.items():
        if target.id in (default.id,me.id):continue
        # An explicit allow at either layer can override @everyone's deny.
        add(target,target_kind(target),ow,{k:False for k in fields if getattr(ow,k) is True})
    if not me.guild_permissions.administrator:
        # Keep the bot's pre-lock abilities, not new access to private channels.
        before=channel.permissions_for(me)
        if before.view_channel:
            add(me,'member',channel.overwrites_for(me),{k:True for k in fields if getattr(before,k,False)})
    return entries


def notice(guild,actor,system,active,premium,state,detail=None):
    title=f'✦ {system} · '+('Activado' if active else 'Desactivado')
    if detail:title=detail
    if state.get('busy') and system=='AntiRaid':title='✦ AntiRaid · Aplicando permisos'
    e=discord.Embed(title=title,description='Centro de defensa de NexusGuard. Configuración independiente por servidor.',color=0xD4AF60 if premium else (0xE2A64E if active else 0x4EC68B),timestamp=datetime.now(timezone.utc))
    e.set_author(name='NEXUSGUARD / '+('PREMIUM DEFENSE' if premium else 'SECURITY OPERATIONS'))
    if getattr(guild,'icon',None):e.set_thumbnail(url=guild.icon.url)
    e.add_field(name='Servidor',value=str(guild.name)[:200],inline=True)
    e.add_field(name='Nivel',value='Premium' if premium else 'Estándar',inline=True)
    e.add_field(name='Responsable',value=f'<@{actor.id}>' if actor else 'Detección automática',inline=True)
    if system=='AntiRaid':
        e.add_field(name='Bloqueos registrados',value=str(state['locked']),inline=True)
        e.add_field(name='Canales elegibles (públicos y privados)',value=str(state['eligible']),inline=True)
        e.add_field(name='Umbral automático',value=f"{state['effective']['raid_joins']} entradas / {state['effective']['raid_seconds']} s",inline=True)
        e.add_field(name='Borrado masivo',value=(f"{state['effective']['nuke_actions']} canales / {state['effective']['nuke_seconds']} s por responsable" if state['effective']['raid_delete_auto'] else 'Desactivado'),inline=False)
        e.add_field(name='Restauración',value='Se guardan los permisos modificados de @everyone, roles y miembros. No se cambia la visibilidad. El propietario y los administradores pueden omitir el bloqueo.',inline=False)
    else:
        s=state['effective'];e.add_field(name='Umbral',value=f"{s['nuke_actions']} acciones / {s['nuke_seconds']} s",inline=True)
        e.add_field(name='Respuesta',value={'strip':'Retirar roles peligrosos','ban':'Banear','alert':'Solo avisar'}[s['nuke_response']],inline=True)
        e.add_field(name='Bloqueo coordinado',value='Activado' if s['nuke_lockdown'] else 'Desactivado',inline=True)
        e.add_field(name='Protección',value='Auditoría oficial de Discord; no se sanciona sin identificar al responsable.',inline=False)
    if state.get('warning'):e.add_field(name='Aviso',value=state['warning'][:1000],inline=False)
    e.set_footer(text='Nexus Studios © · Defensa y control')
    return e

def kind_for(system,premium,active=True):
    base=('premium_' if premium else '')+('antiraid' if system=='AntiRaid' else 'antinuke')
    return base if active else base+'_off'

async def deliver(destination,e,kind,**kwargs):
    opts=banner(e,kind) if os.getenv('NEXUS_ANIMATED_BANNERS','1')=='1' else {}
    try: return await destination.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**opts,**kwargs)
    finally:
        if opts.get('file'):opts['file'].close()

class Defense:
    def __init__(self,bot,get_cfg,all_cfg,filename,invalidate,legacy_backups,legacy_save,audit_channel,external,persist=None):
        self.bot=bot;self.get_cfg=get_cfg;self.all_cfg=all_cfg;self.filename=filename;self.invalidate=invalidate
        self.legacy_backups=legacy_backups;self.legacy_save=legacy_save;self.audit_channel=audit_channel;self.external=external;self.persist=persist
        self.locks=defaultdict(asyncio.Lock);self.jobs={};self.results={};self.joins=defaultdict(deque);self.actions=defaultdict(deque);self.deletions=defaultdict(deque);self.seen={};self.last={};self.delete_last={};self.permission_actions=defaultdict(deque);self.permission_last={};self.audit_modes={}
    def save(self,guild):
        atomic_json(self.filename,{str(k):v for k,v in self.all_cfg().items()});self.invalidate(guild.id)
    def snapshot(self,guild):
        cfg=self.get_cfg(guild.id);p=entitlement(self.bot,guild);s=effective(cfg,p);b=cfg.get('raid_defense_backup',{})
        legacy=bool(cfg.get('raid_mode') and 'raid_defense_backup' not in cfg)
        return dict(settings=settings(cfg),effective=s,premium=p,raid_active=bool(cfg.get('raid_mode')),nuke_active=bool(s['nuke_enabled']),locked=len(b),eligible=min(len(raid_channels(guild,s['raid_exclude'])),s['raid_limit'] or len(raid_channels(guild,s['raid_exclude']))),channels=[dict(id=str(c.id),name=c.name,kind=getattr(getattr(c,'type',None),'name','text')) for c in raid_channels(guild)],busy=guild.id in self.jobs,legacy=legacy,warning=self.results.get(guild.id,'') or ('Restauración pendiente: vuelve a pulsar Restaurar / desactivar.' if cfg.get('raid_restore_pending') else '') or cfg.get('raid_lock_warning','') or ('Modo Raid antiguo: revisa la copia de permisos antes de restaurar.' if legacy else ('AntiNuke y la detección de borrados de AntiRaid requieren Ver registro de auditoría.' if not guild.me or not guild.me.guild_permissions.view_audit_log else '')),legacy_reset=legacy and not bool(self.legacy_backups().get(guild.id)))
    def record_event(self,guild,title,description,actor=None):
        try:
            path=f'logs/audit_{guild.id}.json';rows=read_json(path,[])
            rows.append(dict(title=title,description=description,member_id=getattr(actor,'id',None),at=datetime.now(timezone.utc).isoformat()));atomic_json(path,rows[-500:])
        except Exception:log.warning('Defense audit storage unavailable for %s',guild.id,exc_info=True)
    async def audit(self,guild,actor,system,active,detail=None):
        state=self.snapshot(guild);p=state['premium'] and state['settings']['raid_premium' if system=='AntiRaid' else 'nuke_premium']
        self.record_event(guild,system+' · '+('Activado' if active else 'Desactivado'),detail or state.get('warning') or ('Premium' if p else 'Estándar'),actor)
        try:
            channel=self.audit_channel(guild)
            if channel:
                e=notice(guild,actor,system,active,p,state,detail)
                from nexus_event_studio import decorate
                decorate(e,self.bot,guild,'defense_status')
                await deliver(channel,e,kind_for(system,p,active))
        except Exception:log.warning('Defense notice failed for %s',guild.id,exc_info=True)
    def change(self,guild,actor,patch):
        from nexus_control_center import security_allowed
        if not security_allowed(actor,guild,self.get_cfg(guild.id)):raise PermissionError()
        patch=validate_patch(patch);cfg=self.get_cfg(guild.id)
        premium_keys=set(patch)-{'raid_auto','raid_delete_auto','nuke_lockdown','nuke_enabled'}
        if premium_keys and not entitlement(self.bot,guild):raise PermissionError('Requiere Premium activo y vinculado al servidor.')
        if premium_keys and actor.id!=guild.owner_id and actor.id not in config.OWNER_IDS:raise PermissionError('Solo el propietario puede cambiar los ajustes Premium.')
        if guild.id in self.jobs:raise ValueError('Hay una operación AntiRaid en curso.')
        if any(patch.get(k) for k in ('nuke_enabled','raid_delete_auto','raid_permission_auto','nuke_lockdown')) and (not guild.me or not guild.me.guild_permissions.view_audit_log):raise ValueError('NexusGuard necesita Ver registro de auditoría.')
        if 'raid_exclude' in patch and not set(patch['raid_exclude'])<={str(c.id) for c in raid_channels(guild)}:raise ValueError('Los canales excluidos deben pertenecer a este servidor.')
        old=dict(cfg);cfg.update(patch)
        try:self.save(guild)
        except OSError:cfg.clear();cfg.update(old);raise RuntimeError('No se pudo guardar') from None
        # Avoid counting historical actions after a reconfiguration.
        self.joins.pop(guild.id,None)
        for key in list(self.actions):
            if key[0]==guild.id:self.actions.pop(key,None)
        for tracker in (self.deletions,self.delete_last,self.last,self.permission_actions,self.permission_last):
            for key in list(tracker):
                if key[0]==guild.id:tracker.pop(key,None)
        return self.snapshot(guild)
    def clear_legacy(self,guild,actor):
        if actor.id!=guild.owner_id and actor.id not in config.OWNER_IDS:raise PermissionError()
        cfg=self.get_cfg(guild.id)
        if guild.id in self.jobs or not self.snapshot(guild)['legacy_reset'] or cfg.get('emergency_mode'):raise ValueError('No es posible marcar una restauración manual en este estado.')
        cfg['raid_mode']=False
        try:self.save(guild)
        except OSError:cfg['raid_mode']=True;raise RuntimeError('No se pudo guardar') from None
        self.joins.pop(guild.id,None);self.results[guild.id]='Estado antiguo reiniciado por el propietario; no se cambiaron permisos de Discord.'
        return self.snapshot(guild)
    def start(self,guild,actor,enable,*,automatic=False,only_channel=None):
        from nexus_control_center import security_allowed
        if not automatic and not security_allowed(actor,guild,self.get_cfg(guild.id)):raise PermissionError()
        if guild.id in self.jobs:raise ValueError('Ya hay una operación AntiRaid en curso.')
        if self.get_cfg(guild.id).get('emergency_mode'):raise ValueError('Desactiva el modo emergencia antes de cambiar AntiRaid.')
        if not guild.me or not guild.me.guild_permissions.manage_roles:raise ValueError('NexusGuard necesita Gestionar roles/permisos.')
        from nexus_disaster_recovery import active,interrupt
        if active(self.bot,guild.id):
            if not enable:raise ValueError('Recuperación en curso.')
            interrupt(self.bot,guild.id)
        self.results.pop(guild.id,None)
        task=asyncio.create_task(self._job(guild,actor,enable,only_channel));self.jobs[guild.id]=task
        return task
    async def _job(self,guild,actor,enable,only_channel=None):
        try:
            from nexus_disaster_recovery import active
            if recovery:=active(self.bot,guild.id):await asyncio.shield(asyncio.gather(recovery,return_exceptions=True))
            await self.raid(guild,enable,only_channel=only_channel)
        except Exception as exc:
            self.results[guild.id]=str(exc) if isinstance(exc,ValueError) else 'Operación parcial o fallida. Revisa los permisos y reintenta la restauración.'
            log.warning('Raid transition failed for %s',guild.id,exc_info=True)
        finally:self.jobs.pop(guild.id,None)
        asyncio.create_task(self.audit(guild,actor,'AntiRaid',bool(self.get_cfg(guild.id).get('raid_mode'))))
        return self.snapshot(guild)
    async def _raid_target(self,guild,tid,kind):
        if kind=='role':
            return guild.default_role if tid==guild.default_role.id else guild.get_role(tid)
        if guild.me and guild.me.id==tid:return guild.me
        member=guild.get_member(tid)
        if member:return member
        try:return await guild.fetch_member(tid)
        except discord.NotFound:return None

    async def _raid_channel(self,guild,cid):
        if hasattr(guild,'fetch_channel'):
            try:return await guild.fetch_channel(cid)
            except discord.NotFound:return None
        return guild.get_channel(cid)

    async def _raid_apply(self,guild,channel,entries,restore=False):
        """Return pending targets. Only restore bits still at the value we applied."""
        pending={}
        # Preserve the bot's own access before locking roles, and restore it last.
        items=sorted(entries.items(),key=lambda item: (item[0]==str(guild.me.id)) == restore)
        for tid,entry in items:
            try:
                target=await self._raid_target(guild,int(tid),entry['kind'])
                if target is None:
                    # Deleted roles/members without an overwrite no longer need restoration.
                    if any(str(t.id)==tid for t in channel.overwrites):pending[tid]=entry
                    continue
                ow=channel.overwrites_for(target);changed=False;conflict=False
                for field,(original,locked) in entry['fields'].items():
                    current=getattr(ow,field);source,dest=(locked,original) if restore else (original,locked)
                    if current is dest:continue
                    if current is not source:
                        # Do not overwrite concurrent manual permission edits.
                        if not restore:conflict=True
                        continue
                    setattr(ow,field,dest);changed=True
                if changed:
                    await channel.set_permissions(target,overwrite=None if ow.is_empty() else ow,reason='NexusGuard AntiRaid restore' if restore else 'NexusGuard AntiRaid')
                if conflict:pending[tid]=entry
                if not restore and tid==str(guild.me.id) and tid in pending:return entries
            except (discord.HTTPException,ValueError,TypeError):
                pending[tid]=entry
                log.warning('AntiRaid %s failed for channel %s target %s', 'restore' if restore else 'lock',channel.id,tid,exc_info=True)
                if not restore and tid==str(guild.me.id):return entries
        return pending

    async def raid(self,guild,enable,*,only_channel=None):
        async with self.locks[guild.id]:
            cfg=self.get_cfg(guild.id);s=effective(cfg,entitlement(self.bot,guild));fail=0
            if cfg.get('emergency_mode'):raise ValueError('Modo emergencia activo; desactívalo primero.')
            if enable:
                if cfg.get('raid_restore_pending'):raise ValueError('Finaliza la restauración pendiente antes de volver a bloquear.')
                if cfg.get('raid_mode') and ('raid_defense_backup' not in cfg or any(not isinstance(v,dict) or 'targets' not in v for v in cfg.get('raid_defense_backup',{}).values())):
                    raise ValueError('Bloqueo de una versión anterior: restaura antes de activar el nuevo AntiRaid.')
                import copy
                if not cfg.get('raid_mode') and only_channel is None and hasattr(self.bot,'v12_get_cfg'):
                    try:
                        from nexus_disaster_recovery import pre_raid
                        pre_raid(self.bot,guild)
                    except Exception:log.warning('No se pudo crear la copia estructural previa a AntiRaid',exc_info=True)
                was_active=bool(cfg.get('raid_mode'));had_backup='raid_defense_backup' in cfg;old=copy.deepcopy(cfg.get('raid_defense_backup',{}))
                b=copy.deepcopy(old);candidates=raid_channels(guild,s['raid_exclude']);limit=s['raid_limit'] or len(candidates)+len(b)
                if only_channel is not None:candidates=[c for c in candidates if c.id==only_channel]
                # Preserve previously tracked channels even when settings have changed.
                selected=[c for c in candidates if str(c.id) in b]
                selected += [c for c in candidates if str(c.id) not in b][:max(0,limit-len(b))]
                fresh={}
                for c in selected:
                    try:c=await self._raid_channel(guild,c.id)
                    except discord.HTTPException:fail+=1;continue
                    if c is None:continue
                    key=str(c.id);fresh[key]=c
                    plan=raid_plan(guild,c);entry=b.setdefault(key,{'targets':{}})
                    for tid,target in plan.items():
                        existing=entry['targets'].setdefault(tid,{'kind':target['kind'],'fields':{}})
                        for field,values in target['fields'].items():existing['fields'].setdefault(field,values)
                cfg['raid_defense_backup']=b;cfg['raid_mode']=True
                def rollback():
                    cfg['raid_mode']=was_active
                    if had_backup:cfg['raid_defense_backup']=old
                    else:cfg.pop('raid_defense_backup',None)
                try:self.save(guild)
                except OSError:rollback();raise RuntimeError('No se pudo guardar la copia de permisos.') from None
                # Make the complete backup durable before any Discord mutation.
                storage=getattr(self.bot,'storage',None)
                if getattr(storage,'enabled',False):
                    try:confirmed=bool(getattr(storage,'ready',False) and self.persist and await self.persist())
                    except Exception:confirmed=False;log.exception('AntiRaid backup sync failed')
                    if not confirmed:
                        rollback();self.save(guild)
                        raise ValueError('Supabase no confirmó la copia de permisos. No se iniciaron nuevos bloqueos.')
                for key,c in fresh.items():
                    # Refresh again just before writing to preserve other permission edits.
                    try:c=await self._raid_channel(guild,c.id)
                    except discord.HTTPException:fail+=1;continue
                    if c and await self._raid_apply(guild,c,b[key]['targets']):fail+=1
                if fail:
                    warning=f'{fail} canales con bloqueo parcial o no confirmado en la última operación. Revisa los permisos y pulsa Activar bloqueo para reintentar.'
                    self.results[guild.id]=warning;cfg['raid_lock_warning']=warning
                elif only_channel is None:cfg.pop('raid_lock_warning',None)
                self.save(guild)
            else:
                if not cfg.get('raid_mode') and not cfg.get('raid_defense_backup'):return
                if 'raid_defense_backup' not in cfg:
                    old=self.legacy_backups().get(guild.id,{})
                    if not old:raise ValueError('No existe copia del bloqueo antiguo. Restaura manualmente los permisos y confirma la restauración manual.')
                    cfg['raid_defense_backup']={str(c.id):old[c.id]['permissions'].get('send_messages') for c in guild.text_channels if c.id in old};cfg['raid_defense_legacy']=True;self.save(guild)
                cfg['raid_restore_pending']=True;self.save(guild)
                b=cfg['raid_defense_backup'];legacy=bool(cfg.get('raid_defense_legacy'))
                for key,original in list(b.items()):
                    try:c=await self._raid_channel(guild,int(key))
                    except discord.HTTPException:fail+=1;continue
                    if c:
                        if isinstance(original,dict) and 'targets' in original:
                            pending=await self._raid_apply(guild,c,original['targets'],restore=True)
                            if pending:
                                b[key]['targets']=pending;self.save(guild);fail+=1;continue
                        else:
                            # Backwards compatibility with the previous @everyone-only backup.
                            ow=c.overwrites_for(guild.default_role)
                            if ow.send_messages is False:
                                if legacy:
                                    previous=self.legacy_backups().get(guild.id,{}).get(c.id,{}).get('permissions',{})
                                    if previous and all(v is None for k,v in ow if k!='send_messages'):
                                        ow=discord.PermissionOverwrite(**{k:v for k,v in previous.items() if v is not None})
                                ow.send_messages=original
                                try:await c.set_permissions(guild.default_role,overwrite=None if ow.is_empty() else ow,reason='NexusGuard AntiRaid restore')
                                except discord.HTTPException:fail+=1;continue
                    b.pop(key,None);self.save(guild)
                if b:
                    self.results[guild.id]=f'{fail} canales pendientes de restauración. No se desactivó completamente.';return
                if legacy:
                    self.legacy_backups().pop(guild.id,None);self.legacy_save();cfg.pop('raid_defense_legacy',None)
                cfg['raid_mode']=False;cfg.pop('raid_restore_pending',None);cfg.pop('raid_lock_warning',None);self.save(guild);self.joins.pop(guild.id,None)
                if self.persist and getattr(getattr(self.bot,'storage',None),'enabled',False) and not await self.persist():
                    self.results[guild.id]='Permisos restaurados; sincronización de Supabase pendiente.'

    async def channel_created(self,channel):
        guild=channel.guild
        if not getattr(self.bot,'nexus_initialized',False) or not self.get_cfg(guild.id).get('raid_mode'):return
        if channel.id not in {c.id for c in raid_channels(guild)}:return
        while (running:=self.jobs.get(guild.id)) is not None:
            await asyncio.shield(running)
        cfg=self.get_cfg(guild.id);s=effective(cfg,entitlement(self.bot,guild))
        if cfg.get('raid_mode') and not cfg.get('raid_restore_pending') and str(channel.id) not in s['raid_exclude'] and guild.id not in self.jobs:
            try:self.start(guild,None,True,automatic=True,only_channel=channel.id)
            except ValueError:log.warning('AntiRaid could not protect new channel %s',channel.id)

    async def wait(self,task,guild):
        try:return await asyncio.wait_for(asyncio.shield(task),timeout=8)
        except TimeoutError:return self.snapshot(guild)
    async def joined(self,member):
        guild=member.guild;cfg=self.get_cfg(guild.id)
        from nexus_control_center import exempt
        if exempt(member,cfg):return False
        if member.bot or not getattr(self.bot,'nexus_initialized',False) or cfg.get('raid_mode') or cfg.get('emergency_mode') or not cfg.get('raid_auto',True) or guild.id in self.jobs:return False
        s=effective(cfg,entitlement(self.bot,guild));now=time.monotonic();q=self.joins[guild.id]
        while q and now-q[0]>s['raid_seconds']:q.popleft()
        q.append(now)
        if len(q)>=s['raid_joins']:
            try:
                count=len(q);task=self.start(guild,None,True,automatic=True);q.clear()
                async def report():
                    try:await asyncio.shield(task)
                    except Exception:pass
                    from nexus_control_center import global_incident
                    state=self.snapshot(guild)
                    await global_incident(self.bot,guild,'AntiRaid',None,count,'Bloqueo activo' if state['raid_active'] else 'Bloqueo no confirmado',state.get('warning') or 'Sin sanción individual confirmada')
                asyncio.create_task(report());return True
            except ValueError:log.warning('Auto raid could not start in %s',guild.id)
        return False
    async def removal_notice(self,guild,entry,actor):
        try:
            ch=self.audit_channel(guild)
            if not ch:return
            cfg=self.get_cfg(guild.id)
            member=guild.get_member(actor.id)
            if cfg.get('audit_log_staff')==ch.id and member and not getattr(actor,'bot',False) and staff_allowed(member,guild):return
            title='✦ Canal eliminado' if entry.action.name=='channel_delete' else '✦ Rol eliminado'
            e=discord.Embed(title=title,description='Evento confirmado por el registro oficial de Discord.',color=0xC74759,timestamp=entry.created_at)
            e.set_author(name='NEXUSGUARD / AUDIT CENTER');e.add_field(name='Responsable',value=f'<@{actor.id}> · `{actor.id}`');e.add_field(name='ID del recurso',value=str(getattr(entry.target,'id','No disponible')));e.set_footer(text='Nexus Studios © · Auditoría del servidor')
            from nexus_event_studio import decorate
            decorate(e,self.bot,guild,'audit_staff')
            await deliver(ch,e,'logs_general')
        except Exception:log.warning('Removal notice failed for %s',guild.id,exc_info=True)
    def _threshold(self, tracker, cooldown, key, entry, seconds, threshold):
        """One counter per guild and actor; use Discord's event time, not arrival time."""
        now=time.monotonic();end=datetime.now(timezone.utc).timestamp()
        q=tracker[key];stamp=entry.created_at.timestamp()
        q.append(stamp)
        stamps=sorted(t for t in q if end-seconds<=t<=end+2)
        q.clear();q.extend(stamps)
        if len(tracker)>10000:
            for k in list(tracker):
                if not tracker[k] or end-tracker[k][-1]>100:
                    tracker.pop(k,None);cooldown.pop(k,None)
        if len(q)<threshold or now-cooldown.get(key,-1000)<seconds:return 0
        count=len(q);q.clear();cooldown[key]=now
        return count

    def _attack_lockdown(self,guild,actor):
        cfg=self.get_cfg(guild.id)
        if cfg.get('raid_restore_pending') or cfg.get('emergency_mode'):
            return None,'Bloqueo no iniciado: restauración pendiente o modo emergencia activo.'
        if guild.id in self.jobs:
            return self.jobs[guild.id],'Operación AntiRaid ya en curso; consulta el resultado.'
        if cfg.get('raid_mode'):
            return None,'AntiRaid ya activo; revisa posibles avisos de bloqueo parcial.'
        try:
            return self.start(guild,actor,True,automatic=True),'Bloqueo AntiRaid solicitado.'
        except Exception:
            log.exception('Coordinated AntiRaid could not start in %s',guild.id)
            return None,'No se pudo iniciar AntiRaid; revisa permisos y estado.'

    async def _attack_notice(self,guild,actor,entry,count,outcome,lock_task,lock_note,nuke_hit):
        # Wait for the actual lockdown result; do not report a requested job as completed.
        if lock_task is not None:
            try:await asyncio.shield(lock_task)
            except Exception:log.exception('Coordinated AntiRaid failed in %s',guild.id)
        state=self.snapshot(guild);p=state['premium'];s=state['effective']
        if lock_task is not None:
            lock_note=('AntiRaid activo' if state['raid_active'] else 'AntiRaid no quedó activo')
            if state.get('warning'):lock_note+=' · '+state['warning']
        if state.get('warning') and lock_task is None and state['raid_active']:
            lock_note+=' · '+state['warning']
        system='AntiNuke' if nuke_hit else 'AntiRaid'
        self.record_event(guild,system+' · Actividad masiva detectada',f'{count} acciones · Última: {entry.action.name} · {outcome} · {lock_note}',actor)
        from nexus_control_center import global_incident,bot_inviter,global_config
        async def report_global():
            if not global_config().get('guild_id'):return
            await global_incident(self.bot,guild,system,actor,count,outcome,lock_note,await bot_inviter(guild,actor))
        asyncio.create_task(report_global())
        def make_embed():
            e=notice(guild,actor,system,True,p and s['nuke_premium' if nuke_hit else 'raid_premium'],state,'✦ Defensa coordinada · Ataque detectado')
            e.add_field(name='Actividad confirmada',value=f'{count} acciones · Última: {entry.action.name}',inline=False)
            e.add_field(name='Respuesta',value=outcome[:1000],inline=False)
            e.add_field(name='Estado del bloqueo',value=lock_note[:1000],inline=False)
            e.add_field(name='Recuperación',value='Si tienes una copia anterior al ataque, selecciónala en Backup Studio. La copia rápida previa al bloqueo puede haberse creado después de los borrados. Restaura primero los permisos de AntiRaid.',inline=False)
            from nexus_embed_studio import event_style
            event_style(e,self.bot,guild,'evento defensa')
            return e
        def view():
            v=discord.ui.View();v.add_item(discord.ui.Button(label='Abrir Backup Studio',url=f'{URL}/server/{guild.id}#backups-v12'));return v
        kind=kind_for(system,p and s['nuke_premium' if nuke_hit else 'raid_premium'])
        try:
            ch=self.audit_channel(guild)
            if not ch and self.get_cfg(guild.id).get('audit_log_staff'):
                from nexus_audit_logs import effective as audit_effective, staff_channel
                cid=audit_effective(self.get_cfg(guild.id),'staff')
                candidate=guild.get_channel(int(cid)) if cid else None
                if staff_channel(guild,candidate):ch=candidate
            if ch:await deliver(ch,make_embed(),kind,view=view())
        except Exception:log.warning('Coordinated defense log could not be delivered in %s',guild.id,exc_info=True)
        try:
            owner=getattr(guild,'owner',None) or guild.get_member(guild.owner_id)
            if owner is None and hasattr(self.bot,'fetch_user'):owner=await self.bot.fetch_user(guild.owner_id)
            if owner is not None:await deliver(owner,make_embed(),kind,view=view())
        except Exception:log.warning('Coordinated defense owner DM could not be delivered in %s',guild.id,exc_info=True)

    async def on_audit(self,entry):
        guild=entry.guild;actor=entry.user;action=entry.action.name
        if not getattr(self.bot,'nexus_initialized',False) or not self.bot.user:return
        if action not in ADV_ACTIONS:return
        if not actor and entry.user_id:
            # An audit user_id is authoritative even if the actor left the guild.
            # Do not delay detection with an HTTP fetch or infer an actor.
            actor=guild.get_member(entry.user_id) or discord.Object(id=entry.user_id)
        if not actor:return
        if actor.id==self.bot.user.id:return
        now=time.monotonic()
        if abs((datetime.now(timezone.utc)-entry.created_at).total_seconds())>30:return
        for k,t in list(self.seen.items()):
            if now-t>120:self.seen.pop(k,None)
        seen_key=(guild.id,entry.id)
        if seen_key in self.seen:return
        self.seen[seen_key]=now
        if action in {'channel_delete','role_delete'}:
            self.record_event(guild,'Canal eliminado' if action=='channel_delete' else 'Rol eliminado',f'ID: {getattr(getattr(entry,"target",None),"id","No disponible")} · Responsable: {actor.id}',actor)
            asyncio.create_task(self.removal_notice(guild,entry,actor))
        if actor.id in {*config.OWNER_IDS,guild.owner_id,self.bot.user.id}:return
        cfg=self.get_cfg(guild.id);p=entitlement(self.bot,guild);s=effective(cfg,p)
        from nexus_control_center import exempt
        if exempt(guild.get_member(actor.id) or actor,cfg):return
        # Drop historical advanced events when a plan expires or the mode changes.
        mode=(bool(p),bool(s['raid_permission_auto']),bool(p and s['nuke_premium']))
        if self.audit_modes.get(guild.id)!=mode:
            for tracker in (self.actions,self.last,self.permission_actions,self.permission_last):
                for k in list(tracker):
                    if k[0]==guild.id:tracker.pop(k,None)
            self.audit_modes[guild.id]=mode
        key=(guild.id,actor.id);delete_hit=nuke_hit=permission_hit=0
        if str(actor.id) not in s['nuke_allow']:
            if s['raid_delete_auto'] and action=='channel_delete':
                delete_hit=self._threshold(self.deletions,self.delete_last,key,entry,s['nuke_seconds'],s['nuke_actions'])
            if p and s['raid_permission_auto'] and permission_change(entry):
                permission_hit=self._threshold(self.permission_actions,self.permission_last,key,entry,s['nuke_seconds'],s['nuke_actions'])
            if s['nuke_enabled'] and action in (ADV_ACTIONS if p and s['nuke_premium'] else BASIC_ACTIONS):
                nuke_hit=self._threshold(self.actions,self.last,key,entry,s['nuke_seconds'],s['nuke_actions'])
        # Start the existing permission-safe lockdown without waiting for a DM, log or sanction request.
        lock_task=None;lock_note='Bloqueo coordinado desactivado.'
        if delete_hit or permission_hit or (nuke_hit and s['nuke_lockdown']):
            lock_task,lock_note=self._attack_lockdown(guild,actor)
        outcome='Solo alerta; no se aplicó sanción.'
        if nuke_hit:
            if s['nuke_response']!='alert':outcome='No se aplicó sanción: revisa los permisos del bot.'
            member=guild.get_member(actor.id);me=guild.me
            if member and me and member.top_role<me.top_role:
                try:
                    if s['nuke_response']=='ban' and me.guild_permissions.ban_members:
                        await guild.ban(member,reason='NexusGuard AntiNuke: umbral de auditoría superado',delete_message_seconds=0);outcome='Baneo confirmado por Discord.'
                    elif s['nuke_response']=='strip' and me.guild_permissions.manage_roles:
                        roles=[r for r in member.roles if not r.is_default() and not r.managed and r<me.top_role and any(getattr(r.permissions,k) for k in ('administrator','manage_channels','manage_roles','ban_members','kick_members','manage_guild','manage_webhooks'))]
                        if roles:await member.remove_roles(*roles,reason='NexusGuard AntiNuke: umbral de auditoría superado');outcome=f'{len(roles)} roles peligrosos retirados.'
                        else:outcome='No se encontraron roles peligrosos gestionables.'
                except discord.HTTPException:outcome='Discord rechazó la sanción; revisa la jerarquía y los permisos.'
            elif s['nuke_response']!='alert':outcome='No se aplicó sanción: miembro no disponible o jerarquía insuficiente.'
        elif delete_hit:outcome='AntiRaid detectó borrados; AntiNuke no alcanzó su umbral o está desactivado. Sin sanción AntiNuke.'
        elif permission_hit:outcome='AntiRaid Premium detectó cambios masivos de permisos; AntiNuke no alcanzó su umbral o está desactivado. Sin sanción AntiNuke.'
        if delete_hit or permission_hit or nuke_hit:
            asyncio.create_task(self._attack_notice(guild,actor,entry,max(delete_hit,permission_hit,nuke_hit),outcome,lock_task,lock_note,bool(nuke_hit)))
        if getattr(actor,'bot',False) and action in BASIC_ACTIONS|{'role_update'}:
            try:await self.external(guild,entry)
            except Exception:log.warning('AntiBots event failed in %s',guild.id,exc_info=True)

async def slash_reply(i,service,system,state,detail=None):
    p=state['premium'] and state['settings']['raid_premium' if system=='AntiRaid' else 'nuke_premium'];active=state['raid_active' if system=='AntiRaid' else 'nuke_active']
    if state.get('busy') and system=='AntiRaid':detail='✦ AntiRaid · Aplicando permisos'
    e=notice(i.guild,i.user,system,active,p,state,detail);v=discord.ui.View();v.add_item(discord.ui.Button(label='Abrir dashboard',url=URL+'/dashboard'))
    await deliver(i.followup,e,kind_for(system,p,active),view=v,ephemeral=True)

def install(bot,service):
    bot.defense=service;bot.add_listener(service.on_audit,'on_audit_log_entry_create');bot.add_listener(service.channel_created,'on_guild_channel_create')
    group=bot.tree.get_command('bot')
    async def run(i,system,estado,premium=False,patch=None):
        if not staff_allowed(i.user,i.guild):return await send_access_denied(i)
        await i.response.defer(ephemeral=True)
        try:
            if premium and not entitlement(bot,i.guild):raise PermissionError('Vincula un plan Premium activo desde Premium Studio.')
            if estado not in ('on','off','status'):raise ValueError('Usa on, off o status.')
            if premium and estado!='status':
                key='raid_premium' if system=='AntiRaid' else 'nuke_premium'
                service.change(i.guild,i.user,dict(patch or {},**{key:estado=='on'}))
                if system=='AntiNuke' and estado=='on':service.change(i.guild,i.user,{'nuke_enabled':True})
                if system=='AntiRaid' and estado=='on':state=await service.wait(service.start(i.guild,i.user,True),i.guild)
                else:
                    state=service.snapshot(i.guild)
                    if system=='AntiNuke':asyncio.create_task(service.audit(i.guild,i.user,system,state['nuke_active']))
            elif estado!='status':
                if system=='AntiRaid':state=await service.wait(service.start(i.guild,i.user,estado=='on'),i.guild)
                else:
                    state=service.change(i.guild,i.user,{'nuke_enabled':estado=='on'});asyncio.create_task(service.audit(i.guild,i.user,system,estado=='on'))
            else:state=service.snapshot(i.guild)
            await slash_reply(i,service,system,state,('✦ '+system+' · Modo avanzado desactivado (base conservada)' if premium and estado=='off' else None))
        except (PermissionError,ValueError,RuntimeError) as exc:
            e=discord.Embed(title='✦ NexusGuard · Acción no completada',description=str(exc) or 'Acceso restringido.',color=0xC74759);v=discord.ui.View();v.add_item(discord.ui.Button(label='Abrir dashboard',url=URL+'/dashboard'))
            if premium and isinstance(exc,PermissionError):v.add_item(discord.ui.Button(label='Explorar Premium',url=URL+'/premium'))
            await deliver(i.followup,e,'premium' if premium and isinstance(exc,PermissionError) else 'security',view=v,ephemeral=True)
    @group.command(name='antiraid-auto',description='Activa o desactiva la detección automática de entradas masivas')
    async def auto(i:discord.Interaction,estado:str='status'):
        if not staff_allowed(i.user,i.guild):return await send_access_denied(i)
        await i.response.defer(ephemeral=True)
        try:
            estado=estado.casefold()
            if estado not in {'on','off','status'}:raise ValueError('Usa on, off o status.')
            state=service.change(i.guild,i.user,{'raid_auto':estado=='on'}) if estado!='status' else service.snapshot(i.guild)
            e=notice(i.guild,i.user,'AntiRaid',state['raid_active'],state['premium'] and state['settings']['raid_premium'],state,'✦ AntiRaid automático · '+('Activado' if state['settings']['raid_auto'] else 'Desactivado'))
            e.add_field(name='Bloqueo manual',value='Activo' if state['raid_active'] else 'Inactivo');await deliver(i.followup,e,kind_for('AntiRaid',state['premium'] and state['settings']['raid_premium'],state['settings']['raid_auto']),ephemeral=True)
        except (PermissionError,ValueError,RuntimeError) as exc:
            await deliver(i.followup,discord.Embed(title='✦ Acción no completada',description=str(exc) or 'Acceso restringido.',color=0xC74759),'security',ephemeral=True)
    @group.command(name='antinuke',description='Activar, desactivar o consultar AntiNuke independiente')
    async def antinuke(i:discord.Interaction,estado:str='status'):
        await run(i,'AntiNuke',estado.casefold())
    @group.command(name='antinuke-premium',description='AntiNuke avanzado: umbral, ventana y respuesta')
    @app_commands.choices(respuesta=[app_commands.Choice(name='Solo alerta',value='alert'),app_commands.Choice(name='Retirar roles',value='strip'),app_commands.Choice(name='Banear',value='ban')])
    async def nuke_premium(i:discord.Interaction,estado:str='status',acciones:app_commands.Range[int,2,50]|None=None,segundos:app_commands.Range[int,5,100]|None=None,respuesta:app_commands.Choice[str]|None=None):
        patch={k:v for k,v in {'nuke_actions':acciones,'nuke_seconds':segundos,'nuke_response':respuesta.value if respuesta else None}.items() if v is not None};await run(i,'AntiNuke',estado.casefold(),True,patch)
    @group.command(name='antiraid-premium',description='AntiRaid avanzado: umbral, ventana y límite de canales')
    async def raid_premium(i:discord.Interaction,estado:str='status',entradas:app_commands.Range[int,2,50]|None=None,segundos:app_commands.Range[int,5,100]|None=None,canales:app_commands.Range[int,0,500]|None=None):
        patch={k:v for k,v in {'raid_joins':entradas,'raid_seconds':segundos,'raid_limit':canales}.items() if v is not None};await run(i,'AntiRaid',estado.casefold(),True,patch)
