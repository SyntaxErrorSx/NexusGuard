"""Durable JSON state for one NexusGuard writer. REST uses only modern API keys."""
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

log = logging.getLogger(__name__)
TABLE_FILES = {
    'ng_config': {'ng_owner_voice_channels.json','ng_community_plus.json','ng_ai_global.json','ng_native_automod.json','ng_owner_defense_logs.json','ng_embed_policy.json','ng_event_studio.json','ng_web_season.json','guild_configs.json','logs/log_channels.json','log_channels.json','admins.json','whitelist.json','bots_permitidos.json','mantenimiento_state.json','ticket_config.json','custom_embeds.json','vip_servers.json','ng_premium_accounts.json','ng_premium_features.json','ng_dashboard_access.json','anuncios_config.json','dominios_permitidos.json','idiomas.json'},
    'ng_moderation': {'ng_global_bans.json','global_blacklist.json','warns_data.json','warn_export.json','permisos_backup.json','reports_data.json','appeals_data.json','ng_moderation_runtime.json'},
    'ng_community': {'ng_freegames_seen.json','ng_member_card_history.json','ng_dashboard_news.json','faq_data.json','auto_messages.json','alianzas_data.json','perfiles_data.json','reputacion_data.json','trust_data.json','sugerencias_data.json','ng_community_runtime.json','ng_announcements.json','ng_games_count.json','ng_v14_runtime.json','ng_v14_personal.json','ng_v14_gifts.json'},
    'ng_economy': {'xp_data.json','economy_data.json','ng_commerce.json'},
    'ng_backups': {'ng_snapshots.json'},
    'ng_activity': {'ng_status_history.json'},
}

def table_for(name):
    for table, files in TABLE_FILES.items():
        if name in files: return table
    if re.fullmatch(r'(?:snapshot|backup|v12_backup|v12_restore|backup_capture|backup_settings|backup_history)_\d+\.json',name): return 'ng_backups'
    if re.fullmatch(r'logs/audit_\d+\.json',name): return 'ng_activity'
    return None

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

def atomic_json(path,value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.ngtmp')
    with tmp.open('w',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)
    os.chmod(tmp,0o600); os.replace(tmp,path)

def read_json(path,default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default

class StorageError(RuntimeError): pass

class Rest:
    def __init__(self,url,key):
        p=urlsplit(url.strip())
        if p.scheme!='https' or not p.hostname or not p.hostname.endswith('.supabase.co') or p.path not in ('','/') or p.query or p.fragment or p.username or p.password or p.port:
            raise StorageError('SUPABASE_URL debe ser https://<proyecto>.supabase.co')
        if not key.startswith('sb_secret_'):
            raise StorageError('SUPABASE_SECRET_KEY debe ser una clave sb_secret_ nueva')
        self.url=url.rstrip('/')+'/rest/v1/'; self.key=key
    def request(self,table,params,rows=None):
        headers={'apikey':self.key,'Accept':'application/json','User-Agent':'NexusGuard/4.0'}
        data=None
        if rows is not None:
            data=canonical(rows).encode(); headers.update({'Content-Type':'application/json','Prefer':'resolution=merge-duplicates,return=minimal'})
        req=Request(self.url+table+'?'+urlencode(params),data=data,headers=headers,method='GET' if rows is None else 'POST')
        try:
            with urlopen(req,timeout=12) as r:
                raw=r.read(); return json.loads(raw) if raw else None
        except HTTPError as e:
            try: code=json.loads(e.read()).get('code','')
            except Exception: code=''
            code=re.sub(r'[^A-Za-z0-9_-]','',str(code))[:30]
            raise StorageError(f'{table}: HTTP {e.code} {code}; revisa SQL, clave y permisos') from None
        except Exception as e:
            raise StorageError(f'{table}: {type(e).__name__}; revisa red/DNS') from None

class Store:
    def __init__(self,root='.',rest=None,namespace=None):
        self.root=Path(root).resolve(); self.namespace=namespace or os.getenv('NEXUS_STORAGE_NAMESPACE','nexusguard')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',self.namespace): raise StorageError('Namespace inválido')
        self.rest=rest; self.enabled=rest is not None; self.baseline={}; self.ready=False; self.last_error=''; self.last_sync=None
        if rest:
            self.manifest=self.root/('.nexus_sync_'+hashlib.sha256((rest.url+self.namespace).encode()).hexdigest()[:16]+'.json')
        else: self.manifest=None
    @classmethod
    def from_env(cls,root='.'):
        url=os.getenv('SUPABASE_URL','').strip(); key=os.getenv('SUPABASE_SECRET_KEY','').strip()
        if os.getenv('NEXUS_STORAGE_LOCAL_ONLY','0')=='1' or not (url or key): return cls(root)
        if not url or not key: raise StorageError('Configura SUPABASE_URL y SUPABASE_SECRET_KEY juntos')
        return cls(root,Rest(url,key))
    def files(self):
        names=set().union(*TABLE_FILES.values())
        for pattern in ('snapshot_*.json','backup_*.json','v12_backup_*.json','v12_restore_*.json','backup_capture_*.json','backup_settings_*.json','backup_history_*.json','logs/audit_*.json'):
            names.update(p.relative_to(self.root).as_posix() for p in self.root.glob(pattern) if p.is_file())
        result={}
        for n in sorted(names):
            p=self.root/n
            if table_for(n) and p.is_file() and p.resolve().is_relative_to(self.root):
                try: result[n]=read_json(p,None)
                except (ValueError,OSError): log.warning('JSON local inválido: %s; no se sincroniza',n)
        return result
    def _remote(self):
        out={}
        for table in TABLE_FILES:
            offset=0
            while True:
                rows=self.rest.request(table,{'namespace':'eq.'+self.namespace,'select':'name,data','order':'name.asc','limit':100,'offset':offset})
                if not isinstance(rows,list): raise StorageError('Respuesta de Supabase inválida')
                for r in rows:
                    if table_for(r['name'])==table: out[r['name']]=r['data']
                if len(rows)<100: break
                offset+=len(rows)
        return out
    def _save_manifest(self):
        if self.manifest: atomic_json(self.manifest,self.baseline)
    def restore(self):
        if not self.enabled: self.ready=True; return 0
        remote=self._remote(); local=self.files(); previous=read_json(self.manifest,{})
        # Compare three versions when possible; never silently discard conflicting edits.
        restore={}; conflicts=[]
        for n,r in remote.items():
            rh=digest(r); old=previous.get(n); lh=digest(local[n]) if n in local else None
            if old and lh is not None and lh!=old and lh!=rh:
                if rh!=old: conflicts.append(n)
                continue
            if lh!=rh: restore[n]=r
        if conflicts: raise StorageError('Conflicto entre copia local y nube: '+', '.join(conflicts[:8]))
        for n,value in restore.items(): atomic_json(self.root/n,value)
        self.baseline={n:digest(v) for n,v in remote.items()}; self._save_manifest()
        self.ready=True; self.flush(self.files()); return len(remote)
    def flush(self,files):
        if not self.enabled or not self.ready: return 0
        grouped={}; count=0
        for n,value in files.items():
            table=table_for(n); h=digest(value)
            if table and self.baseline.get(n)!=h:
                grouped.setdefault(table,[]).append((n,value,h))
        try:
            for table,items in grouped.items():
                # One document per request avoids oversized multi-document bodies.
                for n,value,h in items:
                    self.rest.request(table,{'on_conflict':'namespace,name'},[{'namespace':self.namespace,'name':n,'data':value,'updated_at':datetime.now(timezone.utc).isoformat()}])
                    self.baseline[n]=h; self._save_manifest(); count+=1
            self.last_error=''; self.last_sync=datetime.now(timezone.utc).isoformat(); return count
        except Exception as e:
            self.last_error=str(e); raise
    def status(self):
        if not self.enabled: return 'Solo local'
        if not self.ready: return 'Pendiente de restauración'
        return 'Pendiente de sincronizar (error de red/API)' if self.last_error else 'Operativo · sincronización incremental'
