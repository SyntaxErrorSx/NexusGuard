import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from nexus_storage import Store, Rest, StorageError, TABLE_FILES, atomic_json, read_json

class FakeRest:
    url='https://example.supabase.co/rest/v1/'
    def __init__(self): self.rows={t:{} for t in TABLE_FILES}; self.writes=0; self.fail=False
    def request(self,t,params,rows=None):
        if self.fail: raise StorageError('simulated network failure')
        if rows is None:
            names=sorted(self.rows[t]); off=int(params.get('offset',0)); lim=int(params.get('limit',100)); return [{'name':n,'data':self.rows[t][n]} for n in names[off:off+lim]]
        self.writes+=len(rows)
        for row in rows: self.rows[t][row['name']]=row['data']

class TestStorage(unittest.TestCase):
    def test_import_and_restore(self):
        api=FakeRest()
        with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory() as b:
            atomic_json(Path(a)/'guild_configs.json',{'123':{'captcha':True}})
            atomic_json(Path(a)/'ng_moderation_runtime.json',{'warn_db':{'5':[{'razon':'test'}]}})
            atomic_json(Path(a)/'xp_data.json',{'7':{'xp':20}})
            atomic_json(Path(a)/'ng_community_runtime.json',{'active_polls':{}})
            atomic_json(Path(a)/'snapshot_123.json',{'roles':[]})
            atomic_json(Path(a)/'logs/audit_123.json',[{'title':'test'}])
            atomic_json(Path(a)/'firebase-admin.json',{'private_key':'FAKE'})
            store=Store(a,api); self.assertEqual(store.restore(),0); self.assertEqual(api.writes,6)
            self.assertEqual(store.flush(store.files()),0)
            store2=Store(b,api); self.assertEqual(store2.restore(),6); self.assertEqual(api.writes,6)
            self.assertEqual(read_json(Path(b)/'xp_data.json',{}),{'7':{'xp':20}})
            self.assertFalse((Path(b)/'firebase-admin.json').exists())
            atomic_json(Path(b)/'ng_moderation_runtime.json',{'warn_db':{}})
            self.assertEqual(store2.flush(store2.files()),1)
            self.assertEqual(api.rows['ng_moderation']['ng_moderation_runtime.json'],{'warn_db':{}})
    def test_retry_and_conflict(self):
        api=FakeRest()
        with tempfile.TemporaryDirectory() as a:
            p=Path(a)/'guild_configs.json'; atomic_json(p,{'value':1}); s=Store(a,api); s.restore()
            atomic_json(p,{'value':2}); api.fail=True
            with self.assertRaises(StorageError): s.flush(s.files())
            api.fail=False; s2=Store(a,api); s2.restore(); self.assertEqual(api.rows['ng_config']['guild_configs.json'],{'value':2})
            atomic_json(p,{'value':3}); api.rows['ng_config']['guild_configs.json']={'value':4}
            with self.assertRaises(StorageError): Store(a,api).restore()
            self.assertEqual(read_json(p,{}),{'value':3})
    def test_new_headers(self):
        import json
        from unittest.mock import MagicMock
        response=MagicMock(); response.__enter__.return_value.read.return_value=b'[]'
        with patch('nexus_storage.urlopen',return_value=response) as open_mock:
            Rest('https://example.supabase.co','sb_secret_FAKE').request('ng_config',{'select':'name,data'})
            req=open_mock.call_args.args[0]; self.assertEqual(req.get_header('Apikey'),'sb_secret_FAKE'); self.assertIsNone(req.get_header('Authorization'))
    def test_reject_legacy(self):
        with self.assertRaises(StorageError): Rest('https://example.supabase.co','legacy-jwt')

if __name__=='__main__': unittest.main()
