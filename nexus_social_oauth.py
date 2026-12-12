"""Server-side OAuth and encrypted, guild-scoped credential vault (one bot worker)."""
import asyncio, hashlib, json, os, re, time
from urllib.parse import urlencode, urlsplit
from cryptography.fernet import Fernet, InvalidToken
import aiohttp
from nexus_social_sources import ProviderError, Sources

PROVIDERS = ('instagram', 'tiktok')
TABLE = 'ng_social_oauth'
ORIGIN = 'https://crimsonguard.onrender.com'
SCOPES = {'instagram': 'instagram_business_basic', 'tiktok': 'user.info.basic,video.list'}

def unified_config():
    return os.getenv('INSTAGRAM_CONFIG_ID','').strip()

def instagram_mode():
    return 'unified' if unified_config() else 'legacy'

def record_ready(rec):
    return configured(rec['platform']) and (rec['platform']!='instagram' or (rec.get('mode','legacy')==instagram_mode() and (rec.get('mode')!='unified' or rec.get('config_id')==unified_config())))

def renewable(rec):
    if rec.get('invalid'):return False
    if rec['platform']=='instagram':return rec['expires'] is None or rec['expires']>time.time()
    return rec.get('refresh_expires',0)>time.time()

def settings(p):
    if p not in PROVIDERS: raise ValueError('Plataforma OAuth inválida.')
    prefix = 'INSTAGRAM' if p == 'instagram' else 'TIKTOK'
    client = os.getenv(prefix + ('_APP_ID' if p == 'instagram' else '_CLIENT_KEY'), '').strip()
    secret = os.getenv(prefix + ('_APP_SECRET' if p == 'instagram' else '_CLIENT_SECRET'), '').strip()
    return client, secret, ORIGIN + '/oauth/social/' + p + '/callback'

def vault_config():
    url=os.getenv('SUPABASE_URL','').strip().rstrip('/')
    u=urlsplit(url); key=os.getenv('SUPABASE_SECRET_KEY','').strip()
    if u.scheme!='https' or not u.hostname or not re.fullmatch(r'[a-z0-9-]+\.supabase\.co',u.hostname) or u.netloc!=u.hostname or u.path or u.query or u.fragment or not key.startswith('sb_secret_'):
        raise ValueError('Configura Supabase para Social Connect.')
    namespace=os.getenv('NEXUS_STORAGE_NAMESPACE','nexusguard')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',namespace):raise ValueError('Namespace inválido.')
    try: cipher=Fernet(os.getenv('NEXUS_SOCIAL_ENCRYPTION_KEY','').encode())
    except (ValueError,TypeError):raise ValueError('Configura NEXUS_SOCIAL_ENCRYPTION_KEY.') from None
    return url+'/rest/v1/'+TABLE,key,namespace,cipher

def configured(p):
    try:
        client,secret,_=settings(p);vault_config()
        return bool(client and secret and (p!='instagram' or not unified_config() or re.fullmatch(r'[0-9]+',unified_config())))
    except (ValueError,TypeError):return False

def auth_url(p,state):
    if not configured(p):raise ValueError('OAuth no configurado por Nexus Studios.')
    client,_,redirect=settings(p)
    params=dict(response_type='code',redirect_uri=redirect,state=state,scope=SCOPES[p])
    if p=='instagram' and unified_config():
        params.pop('scope');params.update(client_id=client,config_id=unified_config(),prompt='login',override_default_response_type='true')
        base='https://www.facebook.com/dialog/oauth'
    elif p=='instagram':
        params.update(client_id=client,enable_fb_login='false',force_reauth='true')
        base='https://www.instagram.com/oauth/authorize'
    else:
        params.update(client_key=client,disable_auto_auth='1');base='https://www.tiktok.com/v2/auth/authorize/'
    return base+'?'+urlencode(params)

def legacy_allowed(gid):
    return str(gid) in {v.strip() for v in os.getenv('NEXUS_SOCIAL_LEGACY_GUILDS','').split(',')}

def graph_version():
    v=os.getenv('INSTAGRAM_GRAPH_VERSION','v27.0' if unified_config() else 'v25.0')
    if not re.fullmatch(r'v\d+\.\d+',v):raise ValueError('Versión Graph inválida.')
    return v

def record_id(p,subject):return 'oauth-'+hashlib.sha256((p+':'+subject).encode()).hexdigest()[:32]

def seal(cipher,namespace,gid,rid,record):
    return cipher.encrypt(json.dumps({'namespace':namespace,'guild':str(gid),'id':rid,'record':record},separators=(',',':')).encode()).decode()

def unseal(cipher,namespace,gid,rid,token):
    try:
        d=json.loads(cipher.decrypt(token.encode()))
        if (d['namespace'],d['guild'],d['id'])!=(namespace,str(gid),rid):raise ValueError()
        return d['record']
    except (InvalidToken,ValueError,KeyError,TypeError,AttributeError):raise ProviderError('Credencial no legible. Revisa la clave de cifrado.') from None

def token_data(p,d,old=None):
    if not isinstance(d,dict) or not isinstance(d.get('access_token'),str) or not d['access_token']:raise ProviderError('La plataforma no concedió acceso. Vuelve a conectar.')
    now=int(time.time())
    try:
        ttl=int(d['expires_in'])
        if ttl<=0:raise ValueError()
        out=dict(old or {},access_token=d['access_token'],expires=now+ttl)
        if p=='tiktok':
            scopes=set(str(d.get('scope',old.get('scope','') if old else '')).split(','))
            if not set(SCOPES[p].split(',')).issubset(scopes):raise ProviderError('Autoriza user.info.basic y video.list.')
            rt=d.get('refresh_token')
            if not isinstance(rt,str) or not rt:raise ValueError()
            expiry=int(d['refresh_expires_in'])
            if expiry<=0:raise ValueError()
            out.update(refresh_token=rt,refresh_expires=now+expiry,scope=','.join(sorted(scopes)))
            if old and d.get('open_id',old['subject'])!=old['subject']:raise ProviderError('Identidad de TikTok no coincide.')
        return out
    except (KeyError,ValueError,TypeError,AssertionError):raise ProviderError('Respuesta de autorización incompleta.') from None

async def vault_http_error(response):
    # Never propagate a raw PostgREST error: it may contain credentials or row data.
    code = ''
    try:
        raw = await response.content.read(8192)
        payload = json.loads(raw)
        candidate = payload.get('code', '') if isinstance(payload, dict) else ''
        if isinstance(candidate, str) and re.fullmatch(r'(?:PGRST[0-9]{3}|[0-9A-Z]{5})', candidate):
            code = candidate
    except (ValueError, TypeError, aiohttp.ClientError, asyncio.TimeoutError):
        pass
    status = response.status
    prefix = f'Supabase Social Connect: HTTP {status}' + (f' [{code}]' if code else '')
    if code == 'PGRST205' or status == 404:
        message = 'No se encuentra la tabla o ruta ng_social_oauth. Nexus Studios debe ejecutar SUPABASE-V13-SOCIAL.sql en el proyecto correcto y recargar el esquema.'
    elif code == 'PGRST106':
        message = 'El esquema public no está expuesto en Data API. Contacta con Nexus Studios.'
    elif code == 'PGRST204' or code == '42703':
        message = 'La estructura de ng_social_oauth no coincide. Contacta con Nexus Studios.'
    elif status in (401, 403) or code == '42501':
        message = 'Acceso al almacén denegado. Nexus Studios debe revisar la clave secreta y los permisos de la tabla.'
    elif status == 409 and code == '23505':
        return ProviderError('Esta cuenta ya está conectada a otro servidor. Desconéctala allí primero.')
    elif status == 429 or status >= 500:
        message = 'Almacén temporalmente no disponible. Intenta actualizar más tarde.'
    else:
        message = 'No se pudo completar la consulta. Contacta con Nexus Studios.'
    return ProviderError(prefix + ' · ' + message)

class Vault:
    def __init__(self):self.source=Sources();self.locks={};self.metadata={}
    def lock(self,gid):return self.locks.setdefault(str(gid),asyncio.Lock())
    async def db(self,session,method,gid,rid=None,body=None):
        try:url,key,ns,cipher=vault_config()
        except ValueError as e:raise ProviderError(str(e)) from None
        params={'namespace':'eq.'+ns,'guild_id':'eq.'+str(gid)}
        if rid:params['connection_id']='eq.'+rid
        headers={'apikey':key,'Accept':'application/json','Accept-Profile':'public','Content-Profile':'public'}
        if method=='GET':params['select']='connection_id,ciphertext'
        if method=='POST':
            params={'on_conflict':'namespace,guild_id,connection_id'};headers['Prefer']='resolution=merge-duplicates,return=minimal'
        elif method=='DELETE':headers['Prefer']='return=minimal'
        try:
            async with session.request(method,url,headers=headers,params=params,json=body,allow_redirects=False) as r:
                if not 200<=r.status<300:raise await vault_http_error(r)
                if method!='GET':return None
                raw=bytearray()
                async for chunk in r.content.iter_chunked(16384):
                    raw.extend(chunk)
                    if len(raw)>2_000_000:raise ProviderError('Respuesta del almacén demasiado grande.')
                rows=json.loads(raw)
                if not isinstance(rows,list):raise ValueError()
                return [(x['connection_id'],unseal(cipher,ns,gid,x['connection_id'],x['ciphertext'])) for x in rows]
        except ProviderError:raise
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,KeyError,TypeError):raise ProviderError('No se pudo consultar Supabase Social Connect.') from None
    async def put(self,s,gid,rid,rec):
        _,_,ns,cipher=vault_config()
        await self.db(s,'POST',gid,body={'namespace':ns,'guild_id':str(gid),'connection_id':rid,'ciphertext':seal(cipher,ns,gid,rid,rec)})
    def session(self):return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
    async def list(self,gid):
        try:vault_config()
        except ValueError:return []
        async with self.lock(gid),self.session() as s:
            rows=await self.db(s,'GET',gid)
            return [dict(id=rid,platform=r['platform'],label=r['label'],owner=r['owner'],expires=r['expires'],ready=record_ready(r),renewable=renewable(r)) for rid,r in rows]
    async def connect(self,gid,uid,p,code,limit):
        if not configured(p):raise ProviderError('OAuth no configurado por Nexus Studios.')
        client,secret,redirect=settings(p)
        async with self.lock(gid),self.session() as s:
            rows=await self.db(s,'GET',gid)
            # Limit credential inventory, including dormant accounts; allow reconnects at limit.
            if p=='instagram' and unified_config():
                base='https://graph.facebook.com/'+graph_version()
                d=await self.source.request(s,'GET',base+'/oauth/access_token',params=dict(client_id=client,client_secret=secret,code=code,redirect_uri=redirect))
                if not isinstance(d,dict) or not isinstance(d.get('access_token'),str) or not d['access_token']:raise ProviderError('Meta no concedió acceso.')
                # SUAT configured with Never: no expires_in (or zero). Expiring grants require reconnect.
                try:
                    ttl=int(d.get('expires_in') or 0)
                    if ttl<0:raise ValueError()
                except (ValueError,TypeError):raise ProviderError('Caducidad de Meta inválida.') from None
                rec=dict(access_token=d['access_token'],expires=int(time.time())+ttl if ttl else None,mode='unified',config_id=unified_config())
                headers={'Authorization':'Bearer '+rec['access_token']}
                business=await self.source.request(s,'GET',base+'/me',headers=headers,params={'fields':'client_business_id'})
                bid=str(business.get('client_business_id','')) if isinstance(business,dict) else ''
                if not bid.isdigit():raise ProviderError('Meta no confirmó el portafolio comercial.')
                assigned=await self.source.request(s,'GET',base+'/me/assigned_instagram_accounts',headers=headers,params={'fields':'id,username','limit':'100'})
                assets=assigned.get('data') if isinstance(assigned,dict) else None
                if not isinstance(assets,list) or not assets:raise ProviderError('Selecciona una cuenta profesional de Instagram en Meta.')
                if len(assets)!=1 or assigned.get('paging',{}).get('next'):raise ProviderError('Selecciona exactamente una cuenta de Instagram por autorización. Puedes conectar otra por separado.')
                asset=assets[0];subject=str(asset.get('id','')) if isinstance(asset,dict) else ''
                if not subject.isdigit() or not asset.get('username'):raise ProviderError('Meta no confirmó la cuenta de Instagram.')
                label='@'+str(asset['username'])[:80];rec['business_id']=bid
                # Confirm the read permission and actual media access before storing the grant.
                probe=await self.source.request(s,'GET',base+'/'+subject+'/media',headers=headers,params={'fields':'id','limit':'1'})
                if not isinstance(probe,dict) or not isinstance(probe.get('data'),list):raise ProviderError('Meta no concedió lectura de contenido.')
            elif p=='instagram':
                d=await self.source.request(s,'POST','https://api.instagram.com/oauth/access_token',data=dict(client_id=client,client_secret=secret,grant_type='authorization_code',redirect_uri=redirect,code=code))
                if isinstance(d,dict) and isinstance(d.get('data'),list) and len(d['data'])==1:d=d['data'][0]
                if not isinstance(d,dict) or not d.get('access_token'):raise ProviderError('Instagram no concedió acceso.')
                if 'permissions' in d and SCOPES[p] not in (d['permissions'] if isinstance(d['permissions'],list) else str(d['permissions']).split(',')):raise ProviderError('Autoriza instagram_business_basic.')
                long=await self.source.request(s,'GET','https://graph.instagram.com/access_token',params=dict(grant_type='ig_exchange_token',client_secret=secret,access_token=d['access_token']))
                rec=token_data(p,long);rec['mode']='legacy'
                profile=await self.source.request(s,'GET','https://graph.instagram.com/'+graph_version()+'/me',headers={'Authorization':'Bearer '+rec['access_token']},params={'fields':'user_id,username'})
                if isinstance(profile,dict) and isinstance(profile.get('data'),list) and len(profile['data'])==1:profile=profile['data'][0]
                if not isinstance(profile,dict):raise ProviderError('Instagram no confirmó la identidad.')
                subject=str(profile.get('user_id') or profile.get('id') or '')
                if not subject.isdigit() or not profile.get('username'):raise ProviderError('Instagram requiere una cuenta profesional autorizada.')
                label='@'+str(profile['username'])[:80]
            else:
                d=await self.source.request(s,'POST','https://open.tiktokapis.com/v2/oauth/token/',data=dict(client_key=client,client_secret=secret,grant_type='authorization_code',redirect_uri=redirect,code=code))
                rec=token_data(p,d);subject=str(d.get('open_id') or '')
                profile=await self.source.request(s,'GET','https://open.tiktokapis.com/v2/user/info/',headers={'Authorization':'Bearer '+rec['access_token']},params={'fields':'open_id,display_name'})
                if not isinstance(profile,dict):raise ProviderError('TikTok no confirmó la identidad.')
                user=profile.get('data',{}).get('user',{})
                if not subject or user.get('open_id')!=subject or profile.get('error',{}).get('code')!='ok':raise ProviderError('TikTok no confirmó la identidad.')
                label=str(user.get('display_name') or 'TikTok')[:80]
            rid=record_id(p,subject);old=next((r for k,r in rows if k==rid),None)
            if old and str(old['owner'])!=str(uid):raise ProviderError('Esta conexión pertenece a otro administrador. Pide que la desconecte primero.')
            if not old and sum(r['platform']==p for _,r in rows)>=limit:raise ProviderError('Límite de conexiones del plan alcanzado. Desconecta una cuenta.')
            rec.update(platform=p,subject=subject,label=label,owner=str(uid))
            await self.put(s,gid,rid,rec)
            return rid
    async def disconnect(self,gid,uid,owner_id,rid):
        if not isinstance(rid,str) or not re.fullmatch(r'oauth-[0-9a-f]{32}',rid):raise ValueError('Conexión inválida.')
        async with self.lock(gid),self.session() as s:
            rows=await self.db(s,'GET',gid,rid)
            if not rows:raise ValueError('Conexión no encontrada.')
            if str(uid) not in (str(owner_id),str(rows[0][1]['owner'])):raise PermissionError('Solo quien conectó la cuenta o el propietario del servidor puede desconectarla.')
            rec=rows[0][1]; revoked=False
            if rec['platform']=='tiktok' and configured('tiktok'):
                client,secret,_=settings('tiktok')
                try:
                    response=await self.source.request(s,'POST','https://open.tiktokapis.com/v2/oauth/revoke/',empty=True,data=dict(client_key=client,client_secret=secret,token=rec['access_token']))
                    revoked=response=={}
                except ProviderError:pass
            await self.db(s,'DELETE',gid,rid)
            return revoked
    async def credentials(self,s,gid,p,rid):
        if not configured(p):raise ProviderError('OAuth desactivado · faltan credenciales.')
        async with self.lock(gid):
            rows=await self.db(s,'GET',gid,rid)
            if not rows or rows[0][1]['platform']!=p:raise ProviderError('Cuenta desconectada. Conecta de nuevo desde el dashboard.')
            rec=rows[0][1];now=time.time();margin=7*86400 if p=='instagram' else 3600
            if not record_ready(rec) or not renewable(rec):raise ProviderError('Autorización vencida o configuración cambiada. Reconecta desde el dashboard.')
            if p=='instagram' and rec.get('mode')=='unified':
                return {'id':rec['subject'],'access_token':rec['access_token'],'label':rec['label'],'mode':'unified'}
            if rec['expires']-now<margin:
                client,secret,_=settings(p)
                if p=='instagram':
                    if rec['expires']<=now:raise ProviderError('Instagram venció. Conecta nuevamente.')
                    d=await self.source.request(s,'GET','https://graph.instagram.com/refresh_access_token',params={'grant_type':'ig_refresh_token','access_token':rec['access_token']})
                else:
                    if rec.get('refresh_expires',0)<=now:raise ProviderError('TikTok venció. Conecta nuevamente.')
                    d=await self.source.request(s,'POST','https://open.tiktokapis.com/v2/oauth/token/',data=dict(client_key=client,client_secret=secret,grant_type='refresh_token',refresh_token=rec['refresh_token']))
                rec=token_data(p,d,rec)
                # Persist rotated refresh token before using it.
                await self.put(s,gid,rid,rec)
            return {'id':rec['subject'],'access_token':rec['access_token'],'label':rec['label']}

    async def invalidate(self,s,gid,rid,access_token):
        # Only invalidate the exact grant that failed, not a concurrent reconnect.
        async with self.lock(gid):
            rows=await self.db(s,'GET',gid,rid)
            if rows and rows[0][1].get('access_token')==access_token:
                rec=rows[0][1];rec['invalid']=True
                await self.put(s,gid,rid,rec)
