"""Owner-managed global appearance, trusted operator IDs, partner inbox and web tickets."""
import re, threading
from urllib.parse import urlsplit
from nexus_storage import atomic_json, read_json

FILE='ng_owner_extras.json'
LOCK=threading.RLock()
DEFAULT={'theme':'ocean','background_url':'','cards':{},'support_ids':[],'global_ban_ids':[],'premium_ids':[],'music_urls':[],'partners':{},'tickets':{}}
THEMES=('ocean','midnight','violet','emerald','rose','sunset')

def _url(value, optional=True):
    if not isinstance(value,str) or len(value)>2048: raise ValueError('URL inválida.')
    value=value.strip()
    if not value and optional:return ''
    try:
        p=urlsplit(value)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443) or p.fragment: raise ValueError()
        if not re.fullmatch(r'[A-Za-z0-9.-]+',p.hostname) or p.hostname.startswith('.') or '..' in p.hostname: raise ValueError()
    except ValueError: raise ValueError('Usa una URL HTTPS pública y directa.') from None
    return value

def _ids(value):
    if not isinstance(value,list) or len(value)>100: raise ValueError('La lista debe contener hasta 100 IDs.')
    out=[]
    for x in value:
        s=str(x).strip()
        if not re.fullmatch(r'\d{15,22}',s): raise ValueError('Cada ID debe ser un ID de Discord válido.')
        if s not in out:out.append(s)
    return out

def _music_urls(value):
    if not isinstance(value,list) or len(value)>30: raise ValueError('Añade hasta 30 enlaces de YouTube.')
    out=[]
    for raw in value:
        if not isinstance(raw,str) or len(raw)>2048: raise ValueError('Enlace de música inválido.')
        raw=raw.strip()
        if not raw: continue
        p=urlsplit(raw)
        host=(p.hostname or '').lower()
        if p.scheme!='https' or host not in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be','www.youtube-nocookie.com') or p.username or p.password:
            raise ValueError('Usa enlaces HTTPS de YouTube o youtu.be.')
        if raw not in out: out.append(raw)
    return out

def load():
    with LOCK:
        try:
            d=read_json(FILE,DEFAULT)
            if not isinstance(d,dict):d={}
            out={**DEFAULT,**d}
            out['theme']=out['theme'] if out['theme'] in THEMES else 'ocean'
            out['background_url']=_url(out.get('background_url',''))
            out['support_ids']=_ids(out.get('support_ids',[]));out['global_ban_ids']=_ids(out.get('global_ban_ids',[]));out['premium_ids']=_ids(out.get('premium_ids',[]))
            out['cards']=out.get('cards',{}) if isinstance(out.get('cards'),dict) else {}
            out['music_urls']=_music_urls(out.get('music_urls',[]))
            out['partners']=out.get('partners',{}) if isinstance(out.get('partners'),dict) else {}
            out['tickets']=out.get('tickets',{}) if isinstance(out.get('tickets'),dict) else {}
            return out
        except Exception:return dict(DEFAULT)

def save_settings(payload):
    if not isinstance(payload,dict):raise ValueError('Configuración inválida.')
    d=load();theme=payload.get('theme',d['theme'])
    if theme not in THEMES:raise ValueError('Tema no válido.')
    d['theme']=theme;d['background_url']=_url(payload.get('background_url',d['background_url']))
    cards=payload.get('cards',d['cards'])
    if not isinstance(cards,dict) or len(cards)>20:raise ValueError('Catálogo de tarjetas inválido.')
    d['cards']={}
    for k,v in cards.items():
        if not isinstance(k,str) or not re.fullmatch(r'[a-z0-9_-]{1,40}',k):raise ValueError('Clave de tarjeta inválida.')
        d['cards'][k]=_url(v)
    d['music_urls']=_music_urls(payload.get('music_urls',d.get('music_urls',[])))
    for key in ('support_ids','global_ban_ids','premium_ids'):
        d[key]=_ids(payload.get(key,d[key]))
    with LOCK:atomic_json(FILE,d)
    return public_settings(d)

def public_settings(d=None):
    d=d or load()
    return {k:d[k] for k in ('theme','background_url','cards','support_ids','global_ban_ids','premium_ids','music_urls')}

def _save(d):
    with LOCK:atomic_json(FILE,d)

def create_partner(uid,profile,payload):
    if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
    kind=payload.get('kind','bot');name=str(payload.get('name','')).strip()[:80];description=str(payload.get('description','')).strip()[:1200]
    invite=str(payload.get('invite','')).strip()[:300];guild=str(payload.get('guild_id','')).strip()
    if kind not in ('bot','site') or len(name)<2 or len(description)<20:raise ValueError('Completa el nombre y una descripción de al menos 20 caracteres.')
    if guild and not re.fullmatch(r'\d{15,22}',guild):raise ValueError('ID de servidor inválido.')
    if invite and not invite.startswith(('https://discord.gg/','https://discord.com/invite/','https://')):raise ValueError('Enlace inválido.')
    d=load();key=str(uid);old=d['partners'].get(key)
    if old and old.get('status') in ('pending','approved'):raise ValueError('Ya tienes una solicitud pendiente o aprobada.')
    row={'id':key,'user_id':key,'username':str(profile.get('global_name') or profile.get('username') or 'Usuario')[:80],'avatar':str(profile.get('avatar') or ''),'kind':kind,'name':name,'description':description,'invite':invite,'guild_id':guild,'status':'pending','messages':[],'created':__import__('time').time()}
    d['partners'][key]=row;_save(d);return row

def partner_chat(uid,owner=False,partner_id=None,message=None):
    d=load();key=str(partner_id if owner else uid);row=d['partners'].get(key)
    if not row:raise KeyError('Solicitud no encontrada.')
    if not owner and key!=str(uid):raise PermissionError()
    if message is not None:
        msg=str(message).strip()
        if not msg or len(msg)>1500:raise ValueError('El mensaje debe tener entre 1 y 1500 caracteres.')
        row.setdefault('messages',[]).append({'from':'owner' if owner else 'user','text':msg,'at':__import__('time').time()})
        row['messages']=row['messages'][-100:];_save(d)
    return {'partner':{k:v for k,v in row.items() if k!='messages'},'messages':row.get('messages',[])}

def partner_review(uid,partner_id,decision,note=''):
    d=load();row=d['partners'].get(str(partner_id))
    if not row:raise KeyError('Solicitud no encontrada.')
    if decision not in ('approved','rejected'):raise ValueError('Decisión inválida.')
    row['status']=decision;row['review_note']=str(note)[:500];row['reviewed_by']=str(uid)
    row.setdefault('messages',[]).append({'from':'system','text':'Tu solicitud fue aprobada.' if decision=='approved' else 'Tu solicitud no fue aprobada.'+((' '+str(note)[:400]) if note else ''),'at':__import__('time').time()})
    _save(d);return row

def create_ticket(uid,profile,payload):
    if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
    subject=str(payload.get('subject','')).strip()[:100];body=str(payload.get('body','')).strip()[:1500]
    if len(subject)<4 or len(body)<10:raise ValueError('Escribe un asunto y explica el problema.')
    d=load();key=f"{uid}-{int(__import__('time').time()*1000)}"
    d['tickets'][key]={'id':key,'user_id':str(uid),'username':str(profile.get('global_name') or profile.get('username') or 'Usuario')[:80],'avatar':str(profile.get('avatar') or ''),'subject':subject,'status':'open','messages':[{'from':'user','text':body,'at':__import__('time').time()}]}
    _save(d);return d['tickets'][key]

def ticket_message(uid,ticket_id,message,owner=False):
    d=load();row=d['tickets'].get(str(ticket_id))
    if not row:raise KeyError('Ticket no encontrado.')
    if not owner and row['user_id']!=str(uid):raise PermissionError()
    msg=str(message).strip()
    if not msg or len(msg)>1500:raise ValueError('Mensaje inválido.')
    row['messages'].append({'from':'owner' if owner else 'user','text':msg,'at':__import__('time').time()});row['messages']=row['messages'][-100:];_save(d);return row



def edit_ticket(uid,ticket_id,payload,owner=False):
    if not isinstance(payload,dict): raise ValueError('Edición inválida.')
    d=load(); row=d['tickets'].get(str(ticket_id))
    if not row: raise KeyError('Ticket no encontrado.')
    if not owner and row.get('user_id')!=str(uid): raise PermissionError()
    if row.get('status')=='deleted': raise ValueError('El ticket ya fue eliminado.')
    subject=str(payload.get('subject',row.get('subject',''))).strip()[:100]
    body=str(payload.get('body','')).strip()[:1500]
    if len(subject)<4: raise ValueError('El asunto debe tener al menos 4 caracteres.')
    if body:
        msgs=row.setdefault('messages',[])
        if not msgs or msgs[0].get('from')!='user': raise ValueError('No se puede editar el mensaje inicial.')
        msgs[0]['text']=body; msgs[0]['edited']=True
    row['subject']=subject; row['updated']=__import__('time').time(); _save(d); return row

def delete_ticket(uid,ticket_id,owner=False):
    d=load(); row=d['tickets'].get(str(ticket_id))
    if not row: raise KeyError('Ticket no encontrado.')
    if not owner and row.get('user_id')!=str(uid): raise PermissionError()
    # Soft-delete preserves the audit trail for support staff.
    row['status']='deleted'; row['deleted_at']=__import__('time').time(); row['deleted_by']=str(uid)
    _save(d); return {'ok':True,'id':str(ticket_id)}

def is_support(uid):
    import config
    return int(uid) in config.OWNER_IDS or str(uid) in load().get('support_ids',[])

def global_ban_operators():
    import config
    return tuple(set(config.OWNER_IDS)|{int(x) for x in load().get('global_ban_ids',[])})

def is_global_ban_operator(uid):
    return int(uid) in global_ban_operators()
