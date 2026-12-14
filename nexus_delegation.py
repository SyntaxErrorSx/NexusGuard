"""Guild-scoped dashboard access. Never grants Discord or global bot privileges."""
from threading import RLock
from nexus_storage import read_json, atomic_json
from nexus_premium import snow
FILE='ng_dashboard_access.json'
WRITE_LOCK=RLock()
SAFE_SETTINGS=frozenset({'welcome_channel','welcome_message','welcome_image_url','goodbye_channel','goodbye_message','welcome_button_channel','welcome_button_label','goodbye_button_channel','goodbye_button_label','ai_enabled','ai_channel_id','ai_response_mode'})

def read():
    data=read_json(FILE,{})
    if not isinstance(data,dict): raise RuntimeError('No se pudo guardar')
    return data

def policy(gid):
    data=read().get(str(gid),{})
    return dict(admins=list(data.get('admins',[])),excluded=list(data.get('excluded',[])))

def access(guild,member):
    if member.id==guild.owner_id:return 'owner'
    p=policy(guild.id if hasattr(guild,'id') else 0); uid=str(member.id)
    if uid in p['excluded']:return None
    perms=member.guild_permissions
    if getattr(perms,'administrator',False):return 'admin'
    if uid in p['admins']:return 'delegated'
    if getattr(perms,'manage_guild',False):return 'manager'
    return None

def can_publish_community(guild,member,access_level):
    """Only authorized members with native Discord management permissions."""
    if not access_level:return False
    perms=getattr(member,'guild_permissions',None)
    return bool(member.id==guild.owner_id or getattr(perms,'administrator',False) or getattr(perms,'manage_guild',False))

def change(gid,uid,action,owner):
    with WRITE_LOCK:
        return _change(gid,uid,action,owner)

def _change(gid,uid,action,owner):
    gid=snow(gid); uid=snow(uid)
    if uid==str(owner):raise ValueError('No puedes modificar el acceso del propietario / Cannot change owner access.')
    if not isinstance(action,str) or action not in ('add','remove','exclude','restore'):raise ValueError('Acción inválida / Invalid action.')
    data=read(); p=policy(gid); a=set(p['admins']); e=set(p['excluded'])
    if action=='add':a.add(uid); e.discard(uid)
    elif action=='remove':a.discard(uid)
    elif action=='exclude':e.add(uid);a.discard(uid)
    else:e.discard(uid)
    if len(a)>200 or len(e)>200:raise ValueError('Límite de 200 usuarios por lista / 200 users per list.')
    data[gid]={'admins':sorted(a),'excluded':sorted(e)};atomic_json(FILE,data);return data[gid]

def discovery(uid):
    uid=str(uid); data=read()
    return {'admins':[gid for gid,p in data.items() if uid in p.get('admins',[]) and uid not in p.get('excluded',[])], 'excluded':[gid for gid,p in data.items() if uid in p.get('excluded',[])]}
