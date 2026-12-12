import asyncio
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, patch
import pytest
from nexus_ai import AIService
from nexus_storage import Store, table_for, read_json

OWNER=1550668533904572561

def test_global_save_restore_and_permissions(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('NEXUS_AI_PROVIDER','nexus')
    monkeypatch.setenv('NEXUS_API_KEY','test')
    monkeypatch.setenv('GEMINI_API_KEY','test')
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    s=AIService();s.memory[(1,2,3)]=('old',[],'nexus')
    bot=N(storage=N(enabled=True),storage_checkpoint=AsyncMock(return_value=True))
    with pytest.raises(PermissionError):asyncio.run(s.set_global_provider(bot,2,'gemini'))
    with pytest.raises(ValueError):asyncio.run(s.set_global_provider(bot,OWNER,'openrouter'))
    assert not (tmp_path/'ng_ai_global.json').exists()
    result=asyncio.run(s.set_global_provider(bot,OWNER,'gemini'))
    assert result['provider']=='gemini' and not result['cloud_pending'] and not s.memory
    bot.storage_checkpoint.assert_awaited_once()
    assert table_for('ng_ai_global.json')=='ng_config'
    assert Store(tmp_path).files()['ng_ai_global.json']=={'provider':'gemini'}
    fresh=AIService();fresh.load_global_provider();assert fresh.selected('nexus')=='gemini'
    assert 'test' not in str(fresh.provider_status())
    bot.storage_checkpoint.return_value=False
    assert asyncio.run(s.set_global_provider(bot,OWNER,'nexus'))['cloud_pending']

def test_legacy_per_guild_write_denied_even_owner():
    from dashboard_bridge import make_handler
    h=make_handler(N(is_ready=lambda:True,nexus_initialized=True),None,None,None,None,None)
    with pytest.raises(PermissionError):asyncio.run(h('save',uid=OWNER,gid=123,patch={'ai_provider':'gemini'}))

def test_global_web_route_permissions():
    import dashboard
    sess={'profile':{'id':str(OWNER),'username':'Owner'},'csrf':'valid'}
    payload={'action':'provider_set','provider':'gemini'}
    with dashboard.app.test_client() as c,patch.object(dashboard,'current',return_value=sess),patch.object(dashboard,'bridge',return_value={'provider':'gemini'}) as bridge:
        assert c.get('/api/owner-panel?view=provider').status_code==200
        bridge.assert_called_with('owner_panel',uid=OWNER,payload={'action':'provider_status'})
        assert c.post('/api/owner-panel',json=payload).status_code==403
        assert c.post('/api/owner-panel',json=payload,headers={'X-CSRF-Token':'valid'}).status_code==200
        bridge.assert_called_with('owner_panel',uid=OWNER,payload=payload)
        sess['profile']['id']='123456789012345678'
        assert c.get('/api/owner-panel?view=provider').status_code==403
        assert c.post('/api/owner-panel',json=payload,headers={'X-CSRF-Token':'valid'}).status_code==403

def test_cloud_round_trip(tmp_path,monkeypatch):
    from nexus_storage import atomic_json,TABLE_FILES
    class Rest:
        url='https://example.supabase.co/rest/v1/'
        def __init__(self):self.data={k:{} for k in TABLE_FILES}
        def request(self,table,params,rows=None):
            if rows is None:return [{'name':k,'data':v} for k,v in self.data[table].items()]
            for row in rows:self.data[table][row['name']]=row['data']
    api=Rest();a=tmp_path/'first';b=tmp_path/'second';a.mkdir();b.mkdir()
    atomic_json(a/'ng_ai_global.json',{'provider':'openrouter'})
    Store(a,api).restore()
    assert Store(b,api).restore()==1
    monkeypatch.chdir(b)
    s=AIService();s.load_global_provider();assert s.selected('gemini')=='openrouter'
