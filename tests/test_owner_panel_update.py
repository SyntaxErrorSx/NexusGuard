import asyncio
from types import SimpleNamespace as N
from unittest.mock import AsyncMock,patch
import pytest
import discord
from discord.ext import commands
from nexus_owner_panel import install,start,status,validate_message
from nexus_owner_scope import prepare,prepare_guild,owner_only

OWNER=1550668533904572561
P=dict(action='broadcast',mode='servers',title='Aviso',body='Hola',image='',confirmed=True)

@pytest.mark.parametrize('mode',['servers','owners'])
def test_native_commands(mode):
    async def run():
        b=commands.Bot(command_prefix='!',intents=discord.Intents.none());install(b)
        cmd=b.tree.get_command('mensajeservers' if mode=='servers' else 'crimson_msg_owners')
        i=N(user=N(id=OWNER),response=N(is_done=lambda:False,send_modal=AsyncMock(),send_message=AsyncMock()))
        await cmd.callback(i);m=i.response.send_modal.call_args.args[0];assert m.mode==mode and len(m.children)==3
        i.user.id=3;await cmd.callback(i);i.response.send_message.assert_awaited_once();assert i.response.send_modal.await_count==1
    asyncio.run(run())

def test_job_security_and_result():
    async def run():
        b=N(is_ready=lambda:True,nexus_initialized=True,nexus_promotion_args=(None,None,None,None))
        with patch('nexus_announcements.broadcast',new_callable=AsyncMock,return_value=(3,1)) as broadcast,patch('nexus_rate_limits.DISCORD_COOLDOWN.remaining',return_value=0):
            with pytest.raises(PermissionError):start(b,7,P)
            with pytest.raises(ValueError):start(b,OWNER,{**P,'confirmed':False})
            assert start(b,OWNER,P)['state']=='running'
            with pytest.raises(ValueError):start(b,OWNER,P)
            await b.nexus_owner_job
            assert status(b)['delivered']==3 and status(b)['failed']==1
            broadcast.assert_awaited_once()
    asyncio.run(run())

@pytest.mark.parametrize('changes',[{'image':'javascript:alert(1)'},{'image':'http://example.com/a.png'},{'mode':'all'},{'title':' '},{'body':'x'*2001}])
def test_validation(changes):
    with pytest.raises(ValueError):validate_message({**P,**changes})

def test_provider_private_schema():
    b=commands.Bot(command_prefix='!',intents=discord.Intents.none());install(b)
    group=discord.app_commands.Group(name='ia',description='IA')
    @group.command(name='proveedor')
    async def p(i:discord.Interaction):pass
    @group.command(name='preguntar')
    async def ask(i:discord.Interaction):pass
    b.tree.add_command(group);prepare(b)
    assert owner_only('ia proveedor')
    assert b.tree.get_command('ia').get_command('proveedor') is None
    assert b.tree.get_command('ia').get_command('preguntar')
    with patch.dict('os.environ',{'NEXUS_OWNER_GUILD_ID':'123'}):
        prepare_guild(b,discord.Object(id=123))
        assert b.tree.get_command('ia',guild=discord.Object(id=123)).get_command('proveedor')
        prepare_guild(b,discord.Object(id=456))
        assert b.tree.get_command('ia',guild=discord.Object(id=456)).get_command('proveedor') is None

def test_web_permissions_and_csrf():
    import dashboard
    sess={'profile':{'id':str(OWNER),'username':'Owner'},'csrf':'valid'}
    with dashboard.app.test_client() as client,patch.object(dashboard,'current',return_value=sess),patch.object(dashboard,'bridge',return_value={'state':'running'}) as bridge:
        assert client.get('/dashboard/owner').status_code==200
        assert b'Owner Studio' in client.get('/dashboard/owner').data
        assert client.post('/api/owner-panel',json=P).status_code==403
        assert client.post('/api/owner-panel',json=P,headers={'X-CSRF-Token':'valid'}).status_code==200
        bridge.assert_called_once_with('owner_panel',uid=OWNER,payload=P)
        sess['profile']['id']='123456789012345678'
        assert client.get('/dashboard/owner').status_code==403
        assert client.get('/api/owner-panel').status_code==403
        assert client.post('/api/owner-panel',json=P,headers={'X-CSRF-Token':'valid'}).status_code==403

def test_bridge_provider_denied_before_discord():
    from dashboard_bridge import make_handler
    b=N(is_ready=lambda:True,nexus_initialized=True)
    handler=make_handler(b,None,None,None,None,None)
    with pytest.raises(PermissionError):
        asyncio.run(handler('save',uid=123,gid=456,patch={'ai_provider':'gemini'}))


def test_provider_field_visibility():
    import dashboard
    data={'access_level':'owner','access_owner':True,'moderation':True,'showcase_allowed':True}
    sess={'profile':{'id':'123456789012345678','username':'Guild owner'},'csrf':'valid'}
    with dashboard.app.test_request_context('/server/123456789012345678'),patch.object(dashboard,'current',return_value=sess),patch.object(dashboard,'bridge',return_value=data),patch.object(dashboard,'render_template',return_value='ok') as render:
        dashboard.server('123456789012345678')
        fields=[f[0] for _,_,_,fs in render.call_args.kwargs['sections'] for f in fs]
        assert 'ai_provider' not in fields and 'ai_shared_enabled' in fields
        sess['profile']['id']=str(OWNER)
        dashboard.server('123456789012345678')
        assert 'ai_provider' not in [f[0] for _,_,_,fs in render.call_args.kwargs['sections'] for f in fs]
