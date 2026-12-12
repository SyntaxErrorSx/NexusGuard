"""Additive restoration of missing guild structure. Never deletes existing objects."""
import asyncio, logging
from nexus_storage import read_json,atomic_json
LOG=logging.getLogger(__name__)

def copies(gid):
    rows=read_json(f'v12_backup_{gid}.json',[])
    return [r for r in rows if str(r.get('guild_id'))==str(gid)] if isinstance(rows,list) else []

def summary(gid):
    return [{'created':r['created'],'roles':len(r['roles']),'channels':len(r['channels'])} for r in copies(gid)]

def job_state(gid):return read_json(f'v12_restore_{gid}.json',{})

async def restore(g, data, job):
    import discord
    # Persist remappings after every successful creation, so retry does not duplicate.
    path=f'v12_restore_{g.id}.json';roles={};channels={};errors=job['errors'];reason='NexusGuard: recuperación de estructura faltante'
    def save():atomic_json(path,job)
    def mapped(kind,old):return int(job[kind].get(old,old))
    def remembered(kind,old,obj):job[kind][old]=str(obj.id);job['created_count']+=1;save()
    def problem(label,exc):errors.append(f'{label}: {type(exc).__name__}');save()
    try:
        if str(data['guild_id'])!=str(g.id):raise ValueError('Backup de otro servidor')
        me=g.me
        if not me or not me.guild_permissions.manage_roles or not me.guild_permissions.manage_channels:raise PermissionError('Permisos insuficientes')
        for r in sorted(data['roles'],key=lambda r:r['position']):
            old=r['id'];existing=g.get_role(mapped('role_map',old))
            if existing:roles[old]=existing;continue
            if r.get('managed'):errors.append('Rol administrado omitido: '+r['name']);continue
            # Do not recreate privileged roles with permissions beyond bot's own; no member assignment.
            perms=int(r['permissions']);allowed=me.guild_permissions.value
            if not me.guild_permissions.administrator and perms & ~allowed:errors.append('Rol con permisos superiores omitido: '+r['name']);continue
            try:
                obj=await g.create_role(name=r['name'],permissions=discord.Permissions(perms),colour=discord.Colour(r['color']),hoist=r.get('hoist',False),mentionable=r.get('mentionable',False),reason=reason);roles[old]=obj;remembered('role_map',old,obj)
            except discord.HTTPException as exc:problem('Rol '+r['name'],exc)
        ordered=sorted(data['channels'],key=lambda c:(c['type']!='category',c['position']))
        for c in ordered:
            old=c['id'];existing=g.get_channel(mapped('channel_map',old))
            if existing:channels[old]=existing;continue
            if c['type'] not in ('category','text','voice','news','stage_voice'):errors.append('Tipo no restaurado: '+c['name']);continue
            parent=c.get('category_id');cat=channels.get(parent) if parent else None
            if parent and cat is None:errors.append('Categoría faltante: '+c['name']);continue
            overwrites={};missing=False
            for ow in c.get('overwrites',[]):
                t=roles.get(ow['id']) if ow['kind']=='role' else g.get_member(int(ow['id']))
                if t is None:
                    # Older snapshots could label members as roles. Do not guess or weaken access.
                    missing=True;break
                overwrites[t]=discord.PermissionOverwrite.from_pair(discord.Permissions(int(ow['allow'])),discord.Permissions(int(ow['deny'])))
            if missing:errors.append('Permisos sin destino, canal omitido: '+c['name']);continue
            try:
                kwargs=dict(overwrites=overwrites,reason=reason,position=c['position'])
                if c['type']=='category':obj=await g.create_category(c['name'],**kwargs)
                elif c['type'] in ('text','news'):obj=await g.create_text_channel(c['name'],category=cat,news=c['type']=='news',**kwargs)
                elif c['type']=='voice':obj=await g.create_voice_channel(c['name'],category=cat,**kwargs)
                else:obj=await g.create_stage_channel(c['name'],category=cat,**kwargs)
                channels[old]=obj;remembered('channel_map',old,obj)
            except (discord.HTTPException,TypeError) as exc:problem('Canal '+c['name'],exc)
        job['status']='partial' if errors else 'done'
    except Exception as exc:
        LOG.exception('Restore failed guild=%s',g.id);errors.append(type(exc).__name__);job['status']='partial'
    finally:save()

async def start(bot,g,actor,created,confirm):
    if actor.id!=g.owner_id:raise PermissionError('Solo el propietario puede restaurar el servidor.')
    if confirm!=str(g.id):raise ValueError('Confirmación de servidor inválida.')
    data=next((x for x in copies(g.id) if x['created']==created),None)
    if not data:raise ValueError('Copia no encontrada.')
    tasks=getattr(bot,'v142_restore_tasks',{});bot.v142_restore_tasks=tasks
    if g.id in tasks and not tasks[g.id].done():raise ValueError('Ya hay una recuperación en curso.')
    old=job_state(g.id);job=dict(status='running',created=created,created_count=0,errors=[],role_map=old.get('role_map',{}) if old.get('created')==created else {},channel_map=old.get('channel_map',{}) if old.get('created')==created else {})
    atomic_json(f'v12_restore_{g.id}.json',job);tasks[g.id]=asyncio.create_task(restore(g,data,job));return {'ok':True}
