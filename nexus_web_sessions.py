"""Server-side encrypted OAuth sessions. Uses existing Supabase ng_config schema.
No access or refresh token is ever placed in a browser cookie.
"""
import base64
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
from nexus_storage import Store, StorageError, atomic_json, read_json

FIELDS = ('token', 'refresh_token', 'profile', 'csrf', 'expires', 'token_expires')

class WebSessions:
    def __init__(self, secret, store=None, root=None):
        self.store = store if store is not None else Store.from_env()
        self.namespace = 'websessions-' + hashlib.sha256(self.store.namespace.encode()).hexdigest()[:32]
        key = hashlib.sha256(b'NexusGuard web sessions v1\0' + secret.encode()).digest()
        self.cipher = Fernet(base64.urlsafe_b64encode(key))
        self.root = Path(root or os.getenv('NEXUS_SESSION_DIR', '.nexus_web_sessions'))

    @staticmethod
    def name(sid):
        if not isinstance(sid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', sid):
            return None
        return hashlib.sha256(sid.encode()).hexdigest()

    def _write(self, name, data):
        if self.store.enabled:
            self.store.rest.request('ng_config', {'on_conflict':'namespace,name'}, [{'namespace':self.namespace,'name':name,'data':data,'updated_at':datetime.now(timezone.utc).isoformat()}])
        else:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            atomic_json(self.root / (name+'.json'), data)

    def save(self, sid, row):
        name = self.name(sid)
        if not name: raise ValueError('Invalid session ID')
        payload = {k:row[k] for k in FIELDS if k in row}
        # Bind ciphertext to its session identifier, preventing swapped records.
        payload['sid_hash'] = name
        blob = self.cipher.encrypt(json.dumps(payload,separators=(',',':')).encode()).decode()
        self._write(name, {'ciphertext':blob})

    def get(self, sid):
        name = self.name(sid)
        if not name: return None
        if self.store.enabled:
            rows = self.store.rest.request('ng_config', {'namespace':'eq.'+self.namespace,'name':'eq.'+name,'select':'data','limit':1})
            if not isinstance(rows,list): raise StorageError('Respuesta de sesiones inválida')
            data = rows[0]['data'] if rows else None
        else:
            data = read_json(self.root / (name+'.json'), None)
        if not isinstance(data,dict) or not data.get('ciphertext'): return None
        try:
            row = json.loads(self.cipher.decrypt(data['ciphertext'].encode()))
            if row.pop('sid_hash',None)!=name or float(row['expires'])<=time.time(): return None
            if not isinstance(row['profile'],dict) or not str(row['profile']['id']).isdigit() or not row['csrf']: return None
            return row
        except (InvalidToken, ValueError, KeyError, TypeError, AttributeError): return None

    def revoke(self, sid):
        name = self.name(sid)
        if not name: return
        # Existing Supabase schema grants update, not delete. Replace ciphertext.
        if self.store.enabled: self._write(name, {'revoked':True})
        else: (self.root / (name+'.json')).unlink(missing_ok=True)
