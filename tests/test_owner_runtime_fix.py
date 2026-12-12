import asyncio
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, patch
import pytest
import discord
from discord import app_commands
from nexus_ui import NexusBot
from nexus_owner_scope import prepare, prepare_guild
from nexus_owner_panel import execute, install, install_native_controls
from nexus_premium import Premium

OWNER=1550668533904572561
OTHER=123456789012345678
TARGET=123456789012345679
GUILD=123456789012345680


def make_bot():
    bot=NexusBot(command_prefix='!',intents=discord.Intents.none())
    bot.nexus_initialized=True
    group=app_commands.Group(name='ajustes',description='Ajustes')
    premium=app_commands.Group(name='premium',description='Premium')
    @premium.command(name='darbits')
    async def bits(i:discord.Interaction,cantidad:int):pass
    @premium.command(name='estado')
    async def state(i:discord.Interaction):pass
    group.add_command(premium);bot.tree.add_command(group)
    install(bot);install_native_controls(bot)
    return bot


@pytest.mark.parametrize('data',[
    {'name':'mensajeservers','type':1},
    {'name':'crimson_msg_owners','type':1,'guild_id':str(GUILD)},
    {'name':'ajustes','type':1,'options':[{'name':'forcesync','type':1}]},
    {'name':'ajustes','type':1,'options':[{'name':'mantenimiento','type':1}]},
    {'name':'ajustes','type':1,'options':[{'name':'premium','type':2,'options':[{'name':'darbits','type':1,'options':[{'name':'cantidad','type':4,'value':123}]}]}]},
])
def test_stale_schema_resolves_and_checks_owner(data):
    b=make_bot();prepare(b)
    # Public schema intentionally does not contain owner leaves.
    cmd,options=b.tree._get_app_command_options(data)
    async def run():
        i=N(client=b,command=cmd,user=N(id=OWNER),guild=None,response=N(send_message=AsyncMock()))
        assert await b.tree.check_and_acknowledge(i)
        i.user.id=OTHER
        with patch('nexus_ui.send_access_denied',new_callable=AsyncMock) as deny:
            assert not await b.tree.check_and_acknowledge(i)
            deny.assert_awaited_once()
    asyncio.run(run())
    with pytest.raises(app_commands.CommandNotFound):b.tree._get_app_command_options({'name':'not_a_command'})


def test_native_control_callbacks():
    b=make_bot(); b.nexus_owner_maintenance=lambda mode: mode=='on'
    b.nexus_owner_sync=AsyncMock(return_value=(['global OK'],[]))
    cmd=b.tree.get_command('ajustes').get_command('mantenimiento')
    async def run():
        i=N(user=N(id=OWNER),response=N(is_done=lambda:False,defer=AsyncMock(),send_message=AsyncMock()),followup=N(send=AsyncMock()))
        await cmd.callback(i,estado='on');i.followup.send.assert_awaited_once();assert 'activado' in i.followup.send.call_args.kwargs['embed'].description
        i.user.id=OTHER;await cmd.callback(i,estado='on');i.response.send_message.assert_awaited_once();assert i.followup.send.await_count==1
        with patch('nexus_rate_limits.DISCORD_COOLDOWN.remaining',return_value=0):
            x=await execute(b,OWNER,{'action':'sync','confirmed':True});assert x['state']=='running';await b.nexus_owner_sync_task
        assert b.nexus_owner_sync_status['state']=='completed'
    asyncio.run(run())


def test_real_storage_owner_actions(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    b=N(premium=Premium(),get_guild=lambda _:None,guilds=[])
    async def run():
        p={'action':'balance','target':str(TARGET),'amount':500,'type':'bits','confirmed':True}
        with pytest.raises(PermissionError):await execute(b,OTHER,p)
        with pytest.raises(ValueError):await execute(b,OWNER,{**p,'confirmed':False})
        assert not (tmp_path/'ng_commerce.json').exists()
        assert (await execute(b,OWNER,p))['ok']
        assert (await execute(b,OWNER,{'action':'lookup','target':str(TARGET)}))['wallet']['bits']==500
        assert (await execute(b,OWNER,{'action':'grant','target':str(TARGET),'key':'ai_business','months':1,'guilds':[],'confirmed':True}))['ok']
        account=await execute(b,OWNER,{'action':'lookup','target':str(TARGET)})
        assert account['grants'][0]['product']['key']=='ai_business'
        await execute(b,OWNER,{'action':'revoke','id':account['grants'][0]['id'],'confirmed':True})
        with patch('nexus_premium_features.auto_vip',new_callable=AsyncMock,return_value='not_assigned'):
            result=await execute(b,OWNER,{'action':'personal_grant','target':str(TARGET),'plan':'aegis','days':30,'confirmed':True})
        assert result['membership']['active']
        result=await execute(b,OWNER,{'action':'personal_revoke','target':str(TARGET),'confirmed':True});assert not result['membership']['active']
    asyncio.run(run())


def test_web_owner_operation_routes():
    import dashboard
    session={'profile':{'id':str(OWNER),'username':'Owner'},'csrf':'valid'}
    p={'action':'maintenance','mode':'on','confirmed':True}
    with dashboard.app.test_client() as c,patch.object(dashboard,'current',return_value=session),patch.object(dashboard,'bridge',return_value={'ok':True}) as bridge:
        response=c.get('/dashboard/owner');assert response.status_code==200 and b'Conceder Premium personal' in response.data
        assert c.post('/api/owner-panel',json=p).status_code==403
        assert c.post('/api/owner-panel',json=p,headers={'X-CSRF-Token':'valid'}).status_code==200
        bridge.assert_called_with('owner_panel',uid=OWNER,payload=p)
        session['profile']['id']=str(OTHER)
        assert c.post('/api/owner-panel',json=p,headers={'X-CSRF-Token':'valid'}).status_code==403
        assert c.get('/api/owner-panel?view=operations').status_code==403


def test_user_id_not_a_guild(monkeypatch):
    from nexus_owner_scope import owner_guild_id,private_guilds
    monkeypatch.setenv('NEXUS_OWNER_GUILD_ID',str(OWNER))
    b=N(guilds=[N(id=GUILD,owner_id=OWNER,name='own'),N(id=GUILD+1,owner_id=OTHER,name='other')],get_guild=lambda _:None)
    assert owner_guild_id() is None and [g.id for g in private_guilds(b)]==[GUILD]
