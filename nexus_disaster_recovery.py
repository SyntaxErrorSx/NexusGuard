"""Owner-controlled, bounded disaster recovery. No deletion of guild objects or webhook tokens."""
import asyncio
import base64
import io
import logging
import json
import re
import zipfile
from datetime import datetime, timezone
from nexus_storage import atomic_json, read_json

LOG = logging.getLogger(__name__)
REASON = 'NexusGuard Disaster Recovery'
MAX_BYTES = 3 * 1024 * 1024
MAX_FILE = 512 * 1024
MAX_MESSAGES = 300
MAX_THREADS = 100
MAX_MEMBERS = 10000
KEEP = 5


def now():
    return datetime.now(timezone.utc).isoformat()


def sid(obj):
    return str(obj.id)


def cfg(bot, guild):
    return bot.v12_get_cfg(guild.id)


def path(gid):
    return f'v12_backup_{gid}.json'


def state_path(gid):
    return f'v12_restore_{gid}.json'


def capture_path(gid):
    return f'backup_capture_{gid}.json'


def settings_path(gid):
    return f'backup_settings_{gid}.json'


def snapshots(gid):
    rows = read_json(path(gid), [])
    return [r for r in rows if isinstance(r, dict) and str(r.get('guild_id')) == str(gid)] if isinstance(rows,list) else []


def quota_limit(level):return 50 if level>=4 else 15 if level==3 else 5

def backup_quota(gid,level,at=None):
    month=(at or datetime.now(timezone.utc)).strftime('%Y-%m')
    row=schedule(gid);used=int(row.get('quota_used',0)) if row.get('quota_month')==month else 0
    limit=quota_limit(level)
    return {'month':month,'used':used,'limit':limit,'remaining':max(0,limit-used)}

def check_quota(gid,level):
    q=backup_quota(gid,level)
    if not q['remaining']:raise ValueError('Cuota mensual de copias agotada. Se renueva el primer día del próximo mes (UTC).')
    return q

def consume_quota(gid,level):
    q=check_quota(gid,level);row=schedule(gid)
    row.update(quota_month=q['month'],quota_used=q['used']+1);atomic_json(settings_path(gid),row)


def store(gid, data):
    rows = snapshots(gid)
    atomic_json(path(gid), [data] + [r for r in rows if r['created'] != data['created']][:KEEP-1])


def snapshot(g, source='manual'):
    from nexus_v12 import backup_data
    data = backup_data(g)
    data.update(schema=2, source=source, members={}, threads=[], emojis=[], stickers=[], webhooks=[], messages=[], warnings=[])
    for c, row in zip(g.channels, data['channels']):
        # Optional properties; never copy arbitrary object state or secrets.
        for name in ('topic','nsfw','slowmode_delay','bitrate','user_limit','default_auto_archive_duration','default_thread_slowmode_delay'):
            val = getattr(c, name, None)
            if isinstance(val, (str, int, bool)):
                row[name] = val
        if str(c.type) in ('forum','media'):
            row['tags'] = [{'name': t.name, 'moderated': t.moderated} for t in getattr(c,'available_tags',[])]
    for m in getattr(g, 'members', [])[:MAX_MEMBERS]:
        if not m.bot:
            data['members'][sid(m)] = [sid(r) for r in m.roles if not r.managed and r.id != g.id]
    if not getattr(g, 'chunked', False):
        data['warnings'].append('La caché de miembros puede estar incompleta.')
    for t in getattr(g,'threads',[])[:MAX_THREADS]:
        data['threads'].append(thread_row(t))
    return data


def thread_row(t):
    return dict(id=sid(t),name=t.name,parent_id=str(t.parent_id),type=str(t.type),archived=t.archived,locked=t.locked,auto_archive_duration=t.auto_archive_duration,slowmode_delay=t.slowmode_delay,tags=[x.name for x in getattr(t,'applied_tags',[])])


def pre_raid(bot, guild):
    """Fast snapshot before the first permission mutation; no CDN/network calls."""
    from nexus_v12 import rank
    if rank(bot, guild) < 3:
        return
    data = snapshot(guild, 'pre-raid')
    data['warnings'].append('Copia rápida previa al bloqueo: estructura, miembros en caché e hilos activos; sin archivos multimedia ni historial.')
    store(guild.id, data)


def active(bot, gid, attr='v142_restore_tasks'):
    task = getattr(bot, attr, {}).get(gid)
    return task if task is not None and not task.done() else None


def raid_busy(bot, g):
    c = cfg(bot,g)
    return bool(c.get('raid_mode') or c.get('raid_restore_pending') or c.get('emergency_mode') or g.id in getattr(getattr(bot,'defense',None),'jobs',{}))


def safe_text(text):
    from nexus_v142_guard import redact
    return redact(str(text or ''))


async def capture(bot, g, include_history, job, source):
    warnings = []
    budget = MAX_BYTES
    def update(stage):
        job.update(stage=stage, warnings=warnings[:100]); atomic_json(capture_path(g.id),job)
    async def blob(asset, label, size=None):
        nonlocal budget
        if budget <= 0 or (size is not None and (size > MAX_FILE or size > budget)):
            warnings.append(label+': límite de almacenamiento.'); return None
        try:
            raw = await asyncio.wait_for(asset.read(), 15)
            if len(raw) > min(MAX_FILE,budget):
                warnings.append(label+': archivo demasiado grande.'); return None
            budget -= len(raw)
            return base64.b64encode(raw).decode('ascii')
        except Exception as e:
            warnings.append(label+': '+type(e).__name__); return None
    try:
        data = snapshot(g, source);warnings.extend(data['warnings']);data['warnings']=warnings
        if job.get('quota_rank',0)<3:
            data['warnings'].append('Copia básica: estructura y permisos; sin historial ni recursos multimedia.')
            consume_quota(g.id,job['quota_rank']);store(g.id,data)
            job.update(status='done',created=data['created'],stage='Copia básica guardada',warnings=data['warnings']);return
        update('Miembros y roles')
        try:
            members = {}
            async for m in g.fetch_members(limit=MAX_MEMBERS):
                if not m.bot:members[sid(m)] = [sid(r) for r in m.roles if not r.managed and r.id != g.id]
            data['members'] = members
            if 'La caché de miembros puede estar incompleta.' in warnings:warnings.remove('La caché de miembros puede estar incompleta.')
            if (g.member_count or 0)>MAX_MEMBERS:warnings.append('Miembros limitados a 10.000.')
        except Exception as e:warnings.append('Lista completa de miembros: '+type(e).__name__)
        update('Foros e hilos')
        seen = {r['id'] for r in data['threads']}
        for c in g.channels:
            if len(seen)>=MAX_THREADS:break
            if not hasattr(c,'archived_threads'):continue
            try:
                async for t in c.archived_threads(limit=min(20,MAX_THREADS-len(seen))):
                    if sid(t) not in seen:data['threads'].append(thread_row(t));seen.add(sid(t))
            except Exception as e:warnings.append('Hilos archivados '+sid(c)+': '+type(e).__name__)
            if str(c.type)=='text' and len(seen)<MAX_THREADS:
                try:
                    async for t in c.archived_threads(private=True,limit=min(10,MAX_THREADS-len(seen))):
                        if sid(t) not in seen:data['threads'].append(thread_row(t));seen.add(sid(t))
                except Exception as e:warnings.append('Hilos privados archivados '+sid(c)+': '+type(e).__name__)
        # Private threads cannot safely be recreated without their complete member list.
        for t in list(data['threads']):
            if t['type']=='private_thread':
                obj=g.get_thread(int(t['id']))
                if not obj:
                    try:obj=await g.fetch_channel(int(t['id']))
                    except Exception:obj=None
                if obj:
                    try:t['members']=[sid(m) for m in await obj.fetch_members()]
                    except Exception as e:warnings.append('Miembros hilo privado '+t['id']+': '+type(e).__name__)
                else:warnings.append('Hilo privado sin miembros accesibles: '+t['id'])
        if len(seen)>=MAX_THREADS:warnings.append('Hilos limitados a 100 por copia.')
        update('Emojis y stickers')
        for e in g.emojis:
            if e.managed:continue
            raw=await blob(e,'Emoji '+sid(e))
            if raw:data['emojis'].append(dict(id=sid(e),name=e.name,roles=[sid(r) for r in e.roles],data=raw))
        for s in g.stickers:
            if s.format.name=='lottie':warnings.append('Sticker Lottie omitido: '+sid(s));continue
            raw=await blob(s,'Sticker '+sid(s))
            if raw:data['stickers'].append(dict(id=sid(s),name=s.name,description=s.description or '',emoji=s.emoji,format=s.format.name,data=raw))
        update('Webhooks')
        try:
            for w in await g.webhooks():
                if getattr(w.type,'name','')=='incoming':
                    data['webhooks'].append(dict(id=sid(w),name=w.name,channel_id=str(w.channel_id)))
        except Exception as e:warnings.append('Webhooks: '+type(e).__name__)
        if include_history:
            update('Historial y archivos')
            channels=[c for c in g.channels if hasattr(c,'history')]+list(g.threads)
            for c in channels[:50]:
                if len(data['messages'])>=MAX_MESSAGES:break
                try:
                    async for m in c.history(limit=min(20,MAX_MESSAGES-len(data['messages']))):
                        text=safe_text(m.content)
                        row=dict(id=sid(m),channel_id=sid(c),author_id=sid(m.author),author=safe_text(m.author.display_name),created=m.created_at.isoformat(),content=text,attachments=[])
                        if text==m.content:
                            for a in m.attachments[:5]:
                                raw=await blob(a,'Adjunto '+sid(a),a.size)
                                if raw:row['attachments'].append(dict(name=safe_text(a.filename),data=raw))
                        data['messages'].append(row)
                except Exception as e:warnings.append('Historial '+sid(c)+': '+type(e).__name__)
            warnings.append('Historial limitado: 50 canales/hilos, 20 mensajes por canal, 300 mensajes totales; los adjuntos no se analizan en busca de secretos.')
        if raid_busy(bot,g) or active(bot,g.id):raise RuntimeError('Se inició una defensa o recuperación durante la captura; copia cancelada.')
        consume_quota(g.id,job['quota_rank'])
        store(g.id,data)
        if getattr(getattr(bot,'storage',None),'enabled',False):
            checkpoint=getattr(bot,'storage_checkpoint',None)
            try:
                if not checkpoint or not await checkpoint():warnings.append('Copia local guardada; sincronización de Supabase pendiente.')
            except Exception:warnings.append('Copia local guardada; sincronización de Supabase pendiente.')
        job.update(status='partial' if warnings else 'done',created=data['created'],stage='Copia guardada',warnings=warnings[:100])
    except Exception as e:
        LOG.warning('Backup falló guild=%s',g.id,exc_info=True);job.update(status='failed',stage=str(e) if isinstance(e,RuntimeError) else type(e).__name__)
    finally:atomic_json(capture_path(g.id),job)


def start_capture(bot,g,include_history=False,source='manual'):
    if active(bot,g.id,'disaster_capture_tasks') or active(bot,g.id) or raid_busy(bot,g):raise ValueError('Hay una defensa o copia/recuperación activa.')
    from nexus_v12 import rank
    level=rank(bot,g);check_quota(g.id,level)
    if include_history and level<3:raise PermissionError('El historial y los archivos requieren Ascendant o Eternity.')
    if source=='scheduled' and level<3:raise PermissionError('Las copias automáticas requieren Premium.')
    job=dict(status='running',stage='Preparando copia',warnings=[],quota_rank=level)
    atomic_json(capture_path(g.id),job)
    tasks=getattr(bot,'disaster_capture_tasks',{});bot.disaster_capture_tasks=tasks
    tasks[g.id]=asyncio.create_task(capture(bot,g,include_history,job,source))
    return job


def summary(gid):
    return [dict(created=r['created'],source=r.get('source','legacy'),roles=len(r['roles']),channels=len(r['channels']),members=len(r.get('members',{})),threads=len(r.get('threads',[])),emojis=len(r.get('emojis',[])),stickers=len(r.get('stickers',[])),webhooks=len(r.get('webhooks',[])),messages=len(r.get('messages',[])),warnings=r.get('warnings',[])[:30]) for r in snapshots(gid)]


def selected(gid,created):
    data=next((r for r in snapshots(gid) if r['created']==created),None)
    if not data:raise ValueError('Copia no encontrada.')
    return data


def archive_zip(data):
    """Export captured files separately, with no user-controlled archive paths."""
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('backup.json',json.dumps(data,ensure_ascii=False,indent=2))
        lines=[]
        for i,m in enumerate(data.get('messages',[])):
            lines.append(f"[{m.get('created','')}] Canal {m.get('channel_id','')} · {m.get('author','')} ({m.get('author_id','')})\n{m.get('content','')}\n")
            for j,a in enumerate(m.get('attachments',[])):
                name=re.sub(r'[^a-zA-Z0-9._-]','_',str(a.get('name','file')))[:100].strip('.') or 'file'
                dest=f'attachments/{i+1:04d}-{j+1}-{name}'
                z.writestr(dest,base64.b64decode(a['data']));lines.append('  Archivo: '+dest)
        z.writestr('messages.txt','\n'.join(lines))
        for kind in ('emojis','stickers'):
            for i,a in enumerate(data.get(kind,[])):
                raw=base64.b64decode(a['data']);ext='gif' if raw.startswith(b'GIF') else 'png'
                z.writestr(f'{kind}/{i+1:04d}.{ext}',raw)
    return base64.b64encode(buffer.getvalue()).decode('ascii')


def preview(g,data):
    result=dict(roles_missing=sum(g.get_role(int(r['id'])) is None and not r.get('managed') for r in data['roles']),roles_existing=sum(g.get_role(int(r['id'])) is not None and not r.get('managed') for r in data['roles']),channels_missing=sum(g.get_channel(int(c['id'])) is None for c in data['channels']),channels_existing=sum(g.get_channel(int(c['id'])) is not None for c in data['channels']),members=len(data.get('members',{})),threads=len(data.get('threads',[])),emojis=len(data.get('emojis',[])),stickers=len(data.get('stickers',[])),webhooks=len(data.get('webhooks',[])),messages=len(data.get('messages',[])),warnings=data.get('warnings',[])[:30])

    result['items']=[{'kind':'Rol','name':r.get('name',r['id']),'exists':g.get_role(int(r['id'])) is not None} for r in data['roles'] if not r.get('managed')][:50]+[{'kind':'Canal','name':c.get('name',c['id']),'exists':g.get_channel(int(c['id'])) is not None} for c in data['channels']][:50]
    return result

def restore_state(bot,g):
    row=read_json(state_path(g.id),{})
    if row.get('status')=='running' and not active(bot,g.id):row['status']='interrupted'
    return row


def interrupt(bot,gid):
    task=active(bot,gid)
    if task:
        getattr(bot,'disaster_interrupt',set()).add(gid)
    return task


async def recover(bot,g,data,job):
    import discord
    reason=REASON; errors=job['errors']; roles={}; channels={}; permitted=set()
    def save():atomic_json(state_path(g.id),job)
    def check():
        if g.id in getattr(bot,'disaster_interrupt',set()):raise InterruptedError('Recuperación pausada por AntiRaid.')
    def step(label):
        check();job['stage']=label;save()
    def count(label, created=False):
        job['processed']+=1;job['recovered']+=1;job['created_count']+=int(created);job['last_item']=label;save()
    def problem(label,e):
        job['processed']+=1;errors.append(label+': '+(str(e) if isinstance(e,ValueError) else type(e).__name__));save()
    def lookup(kind,old):return int(job[kind].get(old,old))
    def remap(kind,old,obj):job[kind][old]=sid(obj);save()
    def role_allowed(r):return r is not None and not r.managed and (r.id==g.id or r<g.me.top_role)
    def perms(n):
        n=int(n)
        if not g.me.guild_permissions.administrator and n & ~g.me.guild_permissions.value:raise ValueError('Permisos superiores a los del bot')
        return discord.Permissions(n)
    async def overwrites(c):
        out={}
        for ow in c.get('overwrites',[]):
            if ow['kind']=='role':target=roles.get(ow['id'])
            else:
                target=g.get_member(int(ow['id']))
                if target is None:
                    try:target=await g.fetch_member(int(ow['id']))
                    except discord.NotFound:target=None
            if target is None:raise ValueError('Destino de permisos no disponible; canal intacto')
            out[target]=discord.PermissionOverwrite.from_pair(discord.Permissions(int(ow['allow'])),discord.Permissions(int(ow['deny'])))
        return out
    try:
        if str(data['guild_id'])!=sid(g):raise ValueError('Copia de otro servidor')
        if not g.me or not g.me.guild_permissions.manage_roles or not g.me.guild_permissions.manage_channels:raise ValueError('Requiere Gestionar roles y canales')
        for r in sorted(data['roles'],key=lambda x:x['position']):
            step('Roles y permisos');old=r['id'];obj=g.get_role(lookup('role_map',old))
            try:
                if r.get('managed'):
                    if obj:roles[old]=obj
                    raise ValueError('Rol administrado por Discord; no modificable')
                p=perms(r['permissions']);created=False
                if obj is None:
                    obj=await g.create_role(name=r['name'],permissions=p,colour=discord.Colour(r['color']),hoist=r.get('hoist',False),mentionable=r.get('mentionable',False),reason=reason);remap('role_map',old,obj);created=True
                else:
                    if not role_allowed(obj):raise ValueError('Rol fuera de jerarquía')
                    kw=dict(permissions=p,reason=reason)
                    if obj.id!=g.id:kw.update(name=r['name'],colour=discord.Colour(r['color']),hoist=r.get('hoist',False),mentionable=r.get('mentionable',False))
                    obj=await obj.edit(**kw) or obj
                roles[old]=obj;permitted.add(old);count('Rol '+old,created)
            except Exception as e:problem('Rol '+old,e)
        step('Jerarquía de roles')
        try:
            positions={roles[r['id']]:min(max(1,r['position']),g.me.top_role.position-1) for r in data['roles'] if r['id'] in permitted and roles[r['id']].id!=g.id}
            if positions:
                if any(r['position']>=g.me.top_role.position for r in data['roles'] if r['id'] in permitted and roles[r['id']].id!=g.id):errors.append('Jerarquía: posiciones limitadas por rol del bot')
                refreshed=await g.edit_role_positions(positions=positions,reason=reason)
                byid={r.id:r for r in refreshed}
                roles.update({old:byid.get(r.id,r) for old,r in roles.items()})
        except Exception as e:errors.append('Jerarquía: '+type(e).__name__);save()
        for c in sorted(data['channels'],key=lambda x:(x['type']!='category',x['position'])):
            step('Canales y permisos');old=c['id'];obj=g.get_channel(lookup('channel_map',old))
            try:
                typ=c['type'];parent=c.get('category_id');cat=channels.get(parent) if parent else None
                if parent and not cat:raise ValueError('Categoría no restaurada')
                ow=await overwrites(c);kwargs=dict(overwrites=ow,position=c['position'],reason=reason);created=False
                if typ!='category':kwargs['category']=cat
                if typ in ('text','news','forum','media'):kwargs.update({k:c[k] for k in ('topic','nsfw','slowmode_delay','default_auto_archive_duration','default_thread_slowmode_delay') if k in c})
                if typ in ('voice','stage_voice'):kwargs.update({k:c[k] for k in ('bitrate','user_limit') if k in c})
                if obj is not None:
                    if str(obj.type)!=typ:raise ValueError('Tipo de canal distinto; no se modifica')
                    if typ in ('forum','media') and 'tags' in c and not getattr(obj,'available_tags',[]):kwargs['available_tags']=[discord.ForumTag(**t) for t in c['tags']]
                    obj=await obj.edit(name=c['name'],**kwargs) or obj
                else:
                    if typ=='category':fn=g.create_category
                    elif typ in ('text','news'):fn=g.create_text_channel;kwargs['news']=typ=='news'
                    elif typ=='voice':fn=g.create_voice_channel
                    elif typ=='stage_voice':fn=g.create_stage_channel;kwargs.pop('user_limit',None)
                    elif typ in ('forum','media'):fn=g.create_forum;kwargs['media']=typ=='media';kwargs['available_tags']=[discord.ForumTag(**t) for t in c.get('tags',[])]
                    else:raise ValueError('Tipo de canal no compatible')
                    obj=await fn(c['name'],**kwargs);remap('channel_map',old,obj);created=True
                channels[old]=obj;count('Canal '+old,created)
            except Exception as e:problem('Canal '+old,e)
        for mid,oldroles in data.get('members',{}).items():
            step('Asignaciones de miembros')
            try:
                if not oldroles:count('Miembro '+mid);continue
                m=g.get_member(int(mid)) or await g.fetch_member(int(mid))
                if m.bot or m.id==g.owner_id or m.top_role>=g.me.top_role:raise ValueError('Miembro no modificable')
                missing=[roles[r] for r in oldroles if r in permitted and roles[r] not in m.roles and role_allowed(roles[r])]
                unresolved=[r for r in oldroles if r not in permitted]
                if missing:await m.add_roles(*missing,reason=reason)
                if unresolved:raise ValueError('Algunos roles no se pudieron recuperar')
                count('Miembro '+mid)
            except Exception as e:problem('Miembro '+mid,e)
        for t in data.get('threads',[]):
            step('Hilos y publicaciones');old=t['id']
            try:
                obj=g.get_thread(lookup('thread_map',old))
                if not obj:
                    try:obj=await g.fetch_channel(lookup('thread_map',old))
                    except discord.NotFound:pass
                if obj:
                    if str(obj.type)!=t['type']:raise ValueError('Tipo de hilo distinto')
                    if obj.archived and not t.get('archived'):obj=await obj.edit(archived=False,reason=reason)
                    if t['type']=='private_thread' and old in job['thread_map'] and 'members' in t:
                        if obj.archived:obj=await obj.edit(archived=False,reason=reason)
                        for uid in t['members']:
                            check();m=g.get_member(int(uid))
                            if m:await obj.add_user(m)
                    await obj.edit(name=t['name'],archived=t['archived'],locked=t['locked'],slowmode_delay=t['slowmode_delay'],auto_archive_duration=t['auto_archive_duration'],reason=reason)
                    count('Hilo '+old);continue
                parent=channels.get(t['parent_id']);typ=t['type']
                if parent is None:raise ValueError('Canal padre no restaurado')
                if typ=='private_thread' and 'members' not in t:raise ValueError('Sin lista de miembros privados; omitido')
                kw=dict(name=t['name'],auto_archive_duration=t['auto_archive_duration'],slowmode_delay=t['slowmode_delay'],reason=reason)
                if str(parent.type) in ('forum','media'):
                    kw['applied_tags']=[tag for tag in parent.available_tags if tag.name in t.get('tags',[])]
                    obj=(await parent.create_thread(content='Publicación recuperada por NexusGuard. Historial en el archivo de copia.',allowed_mentions=discord.AllowedMentions.none(),**kw)).thread
                else:
                    kw['type']=discord.ChannelType.private_thread if typ=='private_thread' else discord.ChannelType.public_thread
                    if typ=='private_thread':kw['invitable']=False
                    obj=await parent.create_thread(**kw)
                remap('thread_map',old,obj)
                for uid in t.get('members',[]):
                    check();m=g.get_member(int(uid))
                    if m:await obj.add_user(m)
                    else:errors.append('Miembro de hilo no disponible: '+uid)
                if t.get('archived') or t.get('locked'):await obj.edit(archived=t.get('archived',False),locked=t.get('locked',False),reason=reason)
                count('Hilo '+old,True)
            except Exception as e:problem('Hilo '+old,e)
        for key in ('emojis','stickers','webhooks'):
            for a in data.get(key,[]):
                step('Recuperando '+key);old=a['id'];mapping=key+'_map'
                try:
                    objs=await g.webhooks() if key=='webhooks' else (await g.fetch_emojis() if key=='emojis' else await g.fetch_stickers())
                    if any(x.id==lookup(mapping,old) for x in objs):count(key+' '+old);continue
                    if key=='emojis':
                        restrictions=[roles.get(r) for r in a.get('roles',[])]
                        if any(r is None for r in restrictions):raise ValueError('Roles de emoji no disponibles')
                        obj=await g.create_custom_emoji(name=a['name'],image=base64.b64decode(a['data']),roles=restrictions,reason=reason)
                    elif key=='stickers':
                        ext='gif' if a['format']=='gif' else 'png'
                        f=discord.File(io.BytesIO(base64.b64decode(a['data'])),filename='sticker.'+ext)
                        try:obj=await g.create_sticker(name=a['name'],description=a['description'] or 'Recuperado',emoji=a['emoji'],file=f,reason=reason)
                        finally:f.close()
                    else:
                        c=channels.get(a['channel_id'])
                        if c is None:raise ValueError('Canal del webhook no recuperado')
                        obj=await c.create_webhook(name=a['name'] or 'NexusGuard recovered',reason=reason)
                    remap(mapping,old,obj);count(key+' '+old,True)
                except Exception as e:problem(key+' '+old,e)
        if job.get('publish_archive') and data.get('messages'):
            step('Archivo privado de mensajes')
            try:
                owner=g.get_member(g.owner_id) or await g.fetch_member(g.owner_id)
                me=g.me
                if g.default_role.permissions.administrator:raise ValueError('No se puede proteger un canal con @everyone Administrador')
                archive_channel=g.get_channel(int(job.get('archive_channel_id') or 0))
                if archive_channel is None:
                    archive_channel=await g.create_text_channel('nexus-recovery-archive',overwrites={g.default_role:discord.PermissionOverwrite(view_channel=False),owner:discord.PermissionOverwrite(view_channel=True,read_message_history=True),me:discord.PermissionOverwrite(view_channel=True,send_messages=True,attach_files=True,read_message_history=True)},reason=reason)
                    job['archive_channel_id']=sid(archive_channel);save()
                # Verify actual overwrites before exposing any archived content. Admins bypass restrictions.
                current=await g.fetch_channel(archive_channel.id)
                if current.overwrites_for(g.default_role).view_channel is not False or any(t.id not in (g.id,g.owner_id,me.id) and ow.view_channel is True for t,ow in current.overwrites.items()):raise ValueError('El canal de archivo ya no es privado; no se publica')
                if not job.get('archive_message_id'):
                    f=discord.File(io.BytesIO(base64.b64decode(archive_zip(data))),filename='NexusGuard-recovered-history.zip')
                    try:
                        sent=await current.send('Archivo histórico recuperado. Autores y fechas originales se conservan dentro del ZIP; no es una publicación de los autores originales.',file=f,allowed_mentions=discord.AllowedMentions.none())
                        job['archive_message_id']=sid(sent);save()
                    finally:f.close()
                count('Archivo privado')
            except Exception as e:problem('Archivo privado',e)
        job['status']='partial' if errors else 'done';job['stage']='Recuperación terminada' 
    except InterruptedError as e:job.update(status='interrupted',stage=str(e))
    except Exception as e:LOG.exception('Recovery failed guild=%s',g.id);errors.append(type(e).__name__);job.update(status='partial',stage='Recuperación incompleta')
    finally:
        job['finished']=now();save();getattr(bot,'disaster_interrupt',set()).discard(g.id)
        hist=read_json(f'backup_history_{g.id}.json',[])
        entry={k:job[k] for k in ('created','started','finished','status','processed','recovered','created_count','stage') if k in job}
        entry.update(errors=errors[:100],error_count=len(errors));atomic_json(f'backup_history_{g.id}.json',[entry]+hist[:19])


def start_restore(bot,g,actor,created,confirm,publish_archive=False):
    if actor.id!=g.owner_id:raise PermissionError('Solo el propietario.')
    if confirm!=sid(g):raise ValueError('Confirmación inválida.')
    if type(publish_archive) is not bool:raise ValueError('Opción de archivo inválida.')
    if raid_busy(bot,g) or active(bot,g.id) or active(bot,g.id,'disaster_capture_tasks'):raise ValueError('Desactiva AntiRaid y finaliza otras operaciones antes de restaurar.')
    data=selected(g.id,created);old=restore_state(bot,g)
    keys=('role_map','channel_map','thread_map','emojis_map','stickers_map','webhooks_map')
    job=dict(status='running',created=created,started=now(),stage='Preparando',processed=0,recovered=0,created_count=0,errors=[],total=sum(len(data.get(k,[])) for k in ('roles','channels','members','threads','emojis','stickers','webhooks')))
    for k in keys:job[k]=old.get(k,{}) if old.get('created')==created else {}
    job['publish_archive']=publish_archive
    if publish_archive and data.get('messages'):job['total']+=1
    if old.get('created')==created:
        for k in ('archive_channel_id','archive_message_id'):
            if old.get(k):job[k]=old[k]
    atomic_json(state_path(g.id),job);tasks=getattr(bot,'v142_restore_tasks',{});bot.v142_restore_tasks=tasks
    if not hasattr(bot,'disaster_interrupt'):bot.disaster_interrupt=set()
    tasks[g.id]=asyncio.create_task(recover(bot,g,data,job));return {'ok':True}


def schedule(gid):return read_json(settings_path(gid),{'hours':0,'last':''})


async def scheduler(bot):
    from nexus_v12 import rank
    while not bot.is_closed():
        try:
            if getattr(bot,'nexus_initialized',False) and bot.is_ready():
                for g in bot.guilds:
                    try:
                        s=schedule(g.id);hours=s.get('hours',0)
                        if not hours or rank(bot,g)<3 or raid_busy(bot,g) or active(bot,g.id) or active(bot,g.id,'disaster_capture_tasks'):continue
                        last=datetime.fromisoformat(s['last']) if s.get('last') else None
                        if not last or (datetime.now(timezone.utc)-last).total_seconds()>=hours*3600:
                            if backup_quota(g.id,rank(bot,g))['remaining']:
                                start_capture(bot,g,False,'scheduled');s['last']=now();atomic_json(settings_path(g.id),s)
                    except Exception:LOG.warning('Scheduled backup failed guild=%s',g.id,exc_info=True)
        except Exception:LOG.exception('Backup scheduler failed')
        await asyncio.sleep(60)


def install(bot):
    async def ready():
        if not active(bot,0,'disaster_scheduler_tasks'):
            bot.disaster_scheduler_tasks={0:asyncio.create_task(scheduler(bot))}
    bot.add_listener(ready,'on_ready')
