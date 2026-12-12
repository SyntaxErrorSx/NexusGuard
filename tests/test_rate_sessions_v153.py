import os
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock, AsyncMock
from urllib.parse import urlsplit, parse_qs

import dashboard as d
from nexus_web_sessions import WebSessions
from nexus_storage import Store
from nexus_rate_limits import Cooldown, StatisticsBackoff, retry_after, login_with_backoff, install_http_guard, connect_with_backoff

class MemoryREST:
    url="https://mock.supabase.co/rest/v1/"
    def __init__(self):self.rows={}
    def request(self,table,params,rows=None):
        if rows is not None:
            for row in rows:self.rows[(row['namespace'],row['name'])]=row['data']
        else:
            key=(params['namespace'][3:],params['name'][3:]);return [{'data':self.rows[key]}] if key in self.rows else []

def response(status,body,headers=None):
    return NS(status_code=status,headers=headers or {},json=lambda:body)

class Sessions(unittest.TestCase):
    def setUp(self):
        self.remote=MemoryREST();self.store=Store(rest=self.remote,namespace='test')
        self.repo=WebSessions('test-secret',self.store)
        self.sid=secrets.token_urlsafe(32)
        self.row=dict(token='access-test',refresh_token='refresh-test',csrf='csrf',profile={'id':'123456789012345678','username':'Test'},expires=time.time()+3600,token_expires=time.time()+1200)
        self.repo.save(self.sid,self.row)
    def test_encrypted_and_persistent(self):
        self.assertNotIn('access-test',str(self.remote.rows));self.assertNotIn('refresh-test',str(self.remote.rows))
        self.assertEqual(WebSessions('test-secret',self.store).get(self.sid),self.row)
        self.assertIsNone(WebSessions('different-key',self.store).get(self.sid))
    def test_revoked_expired_and_bound(self):
        other=secrets.token_urlsafe(32);self.remote.rows[(self.repo.namespace,self.repo.name(other))]=next(iter(self.remote.rows.values()))
        self.assertIsNone(self.repo.get(other))
        self.repo.revoke(self.sid);self.assertIsNone(WebSessions('test-secret',self.store).get(self.sid))
        self.repo.save(self.sid,dict(self.row,expires=time.time()-1));self.assertIsNone(self.repo.get(self.sid))
    def test_local_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=WebSessions('test-secret',Store(),tmp);repo.save(self.sid,self.row)
            self.assertEqual(WebSessions('test-secret',Store(),tmp).get(self.sid),self.row)
            repo.revoke(self.sid);self.assertIsNone(repo.get(self.sid))
    def test_web_restart_cookie_and_logout(self):
        with patch.object(d,'_session_store',self.repo),patch.dict(d._sessions,{},clear=True):
            client=d.app.test_client()
            with client.session_transaction() as sess:sess['sid']=self.sid;sess.permanent=True
            self.assertEqual(client.get('/dashboard').status_code,200)
            d._sessions.clear()
            self.assertEqual(client.get('/dashboard').status_code,200)
            self.assertEqual(client.post('/logout',data={'csrf':'bad'}).status_code,403)
            self.assertEqual(client.post('/logout',data={'csrf':'csrf'}).status_code,302)
            d._sessions.clear();self.assertIsNone(self.repo.get(self.sid))
    def test_storage_outage_no_redirect(self):
        with patch.object(d,'_session_store',self.repo),patch.dict(d._sessions,{},clear=True),patch.object(self.repo,'get',side_effect=OSError):
            client=d.app.test_client()
            with client.session_transaction() as sess:sess['sid']=self.sid
            self.assertEqual(client.get('/dashboard').status_code,503)
            with client.session_transaction() as sess:self.assertEqual(sess['sid'],self.sid)
    def test_oauth_429_cooldown(self):
        with patch.object(d,'DISCORD_COOLDOWN',Cooldown()),patch.object(d,'CLIENT_ID','id'),patch.object(d,'CLIENT_SECRET','secret'),patch.dict(os.environ,{'SECRET_KEY':'test-secret'}),patch.object(d.requests,'post',return_value=response(429,{'retry_after':60})) as post:
            client=d.app.test_client();login=client.get('/login');state=parse_qs(urlsplit(login.location).query)['state'][0]
            res=client.get('/callback',query_string={'state':state,'code':'fake'})
            self.assertEqual(res.status_code,503);self.assertGreaterEqual(int(res.headers['Retry-After']),59)
            self.assertIn(b'Servicio temporalmente limitado',res.data)
            self.assertEqual(client.get('/login').status_code,503);post.assert_called_once()
            self.assertEqual(client.get('/').status_code,200)
    def test_oauth_success_persists_and_cookie_opaque(self):
        with patch.object(d,'_session_store',self.repo),patch.dict(d._sessions,{},clear=True),patch.object(d,'DISCORD_COOLDOWN',Cooldown()),patch.object(d,'CLIENT_ID','id'),patch.object(d,'CLIENT_SECRET','secret'),patch.dict(os.environ,{'SECRET_KEY':'test-secret'}),patch.object(d.requests,'post',return_value=response(200,{'access_token':'fresh','refresh_token':'refresh','expires_in':3600})),patch.object(d,'discord_get',return_value=self.row['profile']):
            client=d.app.test_client();state=parse_qs(urlsplit(client.get('/login').location).query)['state'][0]
            r=client.get('/callback',query_string={'state':state,'code':'fake','iss':'https://discord.com'})
            self.assertEqual(r.status_code,302);self.assertIn('Expires=',r.headers['Set-Cookie'])
            with client.session_transaction() as sess:
                sid=sess['sid'];self.assertTrue(sess.permanent);self.assertNotIn('token',sess)
            d._sessions.clear();self.assertEqual(self.repo.get(sid)['token'],'fresh');self.assertEqual(client.get('/dashboard').status_code,200)
    def test_refresh_and_discovery_cache(self):
        self.repo.save(self.sid,dict(self.row,token_expires=time.time()-1))
        rows=[{'id':'223456789012345678','name':'Guild','owner':True}]
        def bridge(action,**kw):return {'admins':[],'excluded':[]} if action=='delegated_guilds' else {rows[0]['id']:{'members':5}}
        with patch.object(d,'_session_store',self.repo),patch.dict(d._sessions,{},clear=True),patch.dict(d._guild_cache,{},clear=True),patch.object(d,'DISCORD_COOLDOWN',Cooldown()),patch.object(d,'bridge',side_effect=bridge),patch.object(d.requests,'post',return_value=response(200,{'access_token':'new','refresh_token':'rotated','expires_in':3600})) as post,patch.object(d,'discord_get',return_value=rows) as get:
            client=d.app.test_client()
            with client.session_transaction() as sess:sess['sid']=self.sid
            self.assertEqual(client.get('/api/guilds').status_code,200);self.assertEqual(client.get('/api/guilds').status_code,200)
            post.assert_called_once();get.assert_called_once();self.assertEqual(self.repo.get(self.sid)['refresh_token'],'rotated')
    def test_invalid_refresh_revokes(self):
        self.repo.save(self.sid,dict(self.row,token_expires=time.time()-1))
        with patch.object(d,'_session_store',self.repo),patch.dict(d._sessions,{},clear=True),patch.object(d,'DISCORD_COOLDOWN',Cooldown()),patch.object(d.requests,'post',return_value=response(400,{'error':'invalid_grant'})):
            client=d.app.test_client()
            with client.session_transaction() as sess:sess['sid']=self.sid
            self.assertEqual(client.get('/api/guilds').status_code,401);self.assertIsNone(self.repo.get(self.sid))
    def test_status_offline_public(self):
        from werkzeug.exceptions import ServiceUnavailable
        with patch.object(d,'bridge',side_effect=ServiceUnavailable()):
            r=d.app.test_client().get('/api/status');self.assertEqual(r.status_code,200);self.assertFalse(r.json['online']);self.assertTrue(r.json['maintenance'])

class Limits(unittest.IsolatedAsyncioTestCase):
    def test_retry_after_and_stats(self):
        self.assertEqual(retry_after(response(429,{'retry_after':100},{'Retry-After':'60'})),100)
        self.assertEqual(retry_after(response(429,{},{})),300)
        with patch('nexus_rate_limits.DISCORD_COOLDOWN',Cooldown()):
            s=StatisticsBackoff();k=(1,2);self.assertTrue(s.allowed(k));self.assertEqual(s.failure(k,403),300);self.assertFalse(s.allowed(k));self.assertEqual(s.failure(k,403),600);s.prune(set());self.assertTrue(s.allowed(k));s.success(k);self.assertFalse(s.allowed(k))
    async def test_startup_retry_and_connector_reset(self):
        import discord
        err=discord.HTTPException(NS(status=429,reason='Too Many Requests',headers={'Retry-After':'600'}),'rate')
        http=NS(close=AsyncMock(),clear=Mock(),connector=NS(closed=True))
        bot=NS(is_closed=lambda:False,login=AsyncMock(side_effect=[err,None]),http=http)
        with patch('nexus_rate_limits.DISCORD_COOLDOWN',Cooldown()),patch('nexus_rate_limits.wait_cooldown',new_callable=AsyncMock),patch('nexus_rate_limits.asyncio.sleep',new_callable=AsyncMock) as sleep:
            self.assertTrue(await login_with_backoff(bot,'fake'))
            self.assertEqual(bot.login.await_count,2);sleep.assert_awaited_once_with(600);http.close.assert_awaited_once();self.assertIs(http.connector,discord.utils.MISSING)
    async def test_gateway_retry_and_terminal(self):
        import discord
        err=discord.HTTPException(NS(status=429,reason='Too Many Requests',headers={'Retry-After':'90'}),'rate')
        bot=NS(is_closed=lambda:False,connect=AsyncMock(side_effect=[err,None]))
        with patch('nexus_rate_limits.DISCORD_COOLDOWN',Cooldown()),patch('nexus_rate_limits.wait_cooldown',new_callable=AsyncMock),patch('nexus_rate_limits.asyncio.sleep',new_callable=AsyncMock) as sleep:
            await connect_with_backoff(bot);self.assertEqual(bot.connect.await_count,2);self.assertGreaterEqual(sleep.call_args.args[0],90)
    async def test_http_guard_no_replay(self):
        import discord
        err=discord.HTTPException(NS(status=429,reason='Too Many Requests',headers={'Retry-After':'90'}),'rate')
        original=AsyncMock(side_effect=err);bot=NS(http=NS(request=original))
        with patch('nexus_rate_limits.DISCORD_COOLDOWN',Cooldown()) as cd:
            install_http_guard(bot)
            with self.assertRaises(discord.HTTPException):await bot.http.request('mutation')
            original.assert_awaited_once();self.assertGreater(cd.remaining(),89)

if __name__=='__main__':unittest.main()
