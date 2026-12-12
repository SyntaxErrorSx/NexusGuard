import asyncio,base64,io,ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
import pytest,discord
from PIL import Image
from dashboard_fields import validate_patch,FIELDS,SECTIONS
from nexus_dm_welcome import DM_DEFAULTS,send_dm_welcome,message_parts
import nexus_member_cards as cards
from nexus_dashboard_overview import module_map


def member():
    return NS(id=2,display_name='Member',mention='<@2>',bot=False,display_avatar=NS(url='https://cdn.discordapp.com/avatar.png'),guild=NS(id=1,name='Guild',member_count=12),send=AsyncMock())


def sample(color='red'):
    f=io.BytesIO();Image.new('RGB',(80,80),color).save(f,'PNG');return f.getvalue()


def test_defaults_and_validation():
    assert DM_DEFAULTS['dmwelcome_enabled'] is False
    assert cards.DEFAULTS['dmwelcome_card_template']=='glass'
    assert validate_patch(DM_DEFAULTS)=={**DM_DEFAULTS,'dmwelcome_image_url':None}
    assert [s[0] for s in SECTIONS].index('bienvenida-dm')==[s[0] for s in SECTIONS].index('bienvenida')+1
    assert validate_patch({'dmwelcome_title':'','dmwelcome_message':''})=={'dmwelcome_title':'','dmwelcome_message':''}
    assert message_parts(member(),{})==message_parts(member(),{'dmwelcome_title':'','dmwelcome_message':''})
    for p in [{'dmwelcome_title':'{server.__class__}'},{'dmwelcome_message':'{user!r}'},{'dmwelcome_mode':'gif'},{'dmwelcome_enabled':'true'},{'dmwelcome_image_url':'http://bad.test'}]:
        with pytest.raises(ValueError):validate_patch(p)


@pytest.mark.parametrize('style',['glass','center','minimal'])
def test_preview_colors_and_actual_png(style):
    cfg={'dmwelcome_card_template':style,'dmwelcome_card_title':'¡Hola {user}!','dmwelcome_card_name':'{server}','dmwelcome_card_subtitle':'Somos {miembros}','dmwelcome_card_accent':'#FF00FF'}
    kind,returning,patch_cfg=cards.preview_patch({'kind':'dmwelcome','returning':True,'patch':cfg});assert (kind,returning,patch_cfg)==('dmwelcome',True,cfg)
    im=Image.open(io.BytesIO(cards.render_member_card('Member','Guild',12,kind,True,cfg,sample())))
    assert im.size==(1000,420) and (255,0,255) in set(im.getdata())
    assert cards.render_member_card('Member','Guild',12,kind,False,cfg,sample())!=cards.render_member_card('Member','Guild',12,kind,True,cfg,sample())


def test_opt_in_and_closed_dms():
    async def run():
        m=member();assert not await send_dm_welcome(m,{});m.send.assert_not_called()
        m.bot=True;assert not await send_dm_welcome(m,{'dmwelcome_enabled':True});m.send.assert_not_called();m.bot=False
        with patch.object(cards,'make_member_card',AsyncMock(return_value=sample())):
            m.send.side_effect=discord.Forbidden(NS(status=403,reason='Forbidden'),'closed')
            assert not await send_dm_welcome(m,{'dmwelcome_enabled':True});assert m.send.await_count==1
    asyncio.run(run())


@pytest.mark.parametrize('mode',['embed','text'])
def test_send_default_and_custom(mode):
    async def run():
        m=member();cfg={'dmwelcome_enabled':True,'dmwelcome_mode':mode,'dmwelcome_color':'#FF00FF','dmwelcome_title':'Hola {user}','dmwelcome_message':'{server} tiene {miembros} miembros'}
        with patch.object(cards,'make_member_card',AsyncMock(return_value=sample())) as render:
            assert await send_dm_welcome(m,cfg);assert render.await_args.args[2]=='dmwelcome'
        args,kwargs=m.send.await_args;assert kwargs['file'].filename=='nexus-dm-welcome.png';assert kwargs['allowed_mentions'].to_dict()=={'parse':[]}
        if mode=='embed':
            assert kwargs['embed'].title=='Hola Member';assert kwargs['embed'].description=='Guild tiene 12 miembros';assert kwargs['embed'].colour.value==0xFF00FF;assert kwargs['embed'].image.url=='attachment://nexus-dm-welcome.png'
        else:assert args[0]=='Hola Member\n\nGuild tiene 12 miembros';assert 'embed' not in kwargs
    asyncio.run(run())


def test_original_upload_priority_and_gif_frame():
    async def run():
        m=member();f=io.BytesIO();Image.new('RGB',(80,80),'red').save(f,'GIF',save_all=True,append_images=[Image.new('RGB',(80,80),'blue')],duration=100,loop=0)
        upload=base64.b64encode(f.getvalue()).decode();cfg={'dmwelcome_enabled':True,'dmwelcome_card_template':'original','dmwelcome_upload':upload,'dmwelcome_image_url':'https://example.org/banner.jpg'}
        assert await send_dm_welcome(m,cfg);assert m.send.await_args.kwargs['file'].filename.endswith('.gif')
        with patch.object(cards,'avatar_bytes',AsyncMock(return_value=sample('green'))):
            png=await cards.make_member_card(m,{**cfg,'dmwelcome_card_template':'glass'},'dmwelcome',returning=False)
        assert png==cards.render_member_card('Member','Guild',12,'dmwelcome',False,{**cfg,'dmwelcome_card_template':'glass'},sample('green'),f.getvalue())
    asyncio.run(run())


def test_map_permission_and_join_integration():
    d=module_map({'dmwelcome_enabled':True},sections=['bienvenida-dm']);assert d['groups'][0]['items'][0]['state']=='on'
    assert not module_map({'dmwelcome_enabled':True},sections=['bienvenida'])['groups'][0]['items'][-1]['target']=='bienvenida-dm'
    from nexus_delegation import SAFE_SETTINGS
    assert not set(DM_DEFAULTS)&SAFE_SETTINGS
    tree=ast.parse(Path('bot.py').read_text());join=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='on_member_join');assert sum(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='send_dm_welcome' for n in ast.walk(join))==2


def test_preview_bridge_does_not_mutate_and_denies_delegated():
    from dashboard_bridge import make_handler
    gid=123456789012345678;uid=123456789012345679;g=NS(id=gid,owner_id=uid,text_channels=[]);m=NS(id=uid,guild=g);g.fetch_member=AsyncMock(return_value=m)
    bot=NS(is_ready=lambda:True,nexus_initialized=True,get_guild=lambda _:g);cfg={};handler=make_handler(bot,lambda _:cfg,lambda:{gid:cfg},'unused',lambda _:None,lambda:None)
    p={'kind':'dmwelcome','returning':False,'patch':{'dmwelcome_card_template':'glass'}}
    async def run():
        with patch('nexus_delegation.access',return_value='owner'),patch('nexus_embed_studio.policy',return_value={}),patch.object(cards,'preview_member_card',AsyncMock(return_value=sample())):
            assert (await handler('member_card_preview',gid=gid,uid=uid,payload=p))['image'];assert cfg=={}
        with patch('nexus_delegation.access',return_value='delegated'):
            with pytest.raises(PermissionError):await handler('member_card_preview',gid=gid,uid=uid,payload=p)
    asyncio.run(run())


def test_default_original_banner_and_long_text_url():
    async def run():
        m=member()
        assert await send_dm_welcome(m,{'dmwelcome_enabled':True,'dmwelcome_card_template':'original'})
        assert m.send.await_args.kwargs['file'].filename.endswith('.gif')
        url='https://example.org/'+'x'*420
        assert await send_dm_welcome(m,{'dmwelcome_enabled':True,'dmwelcome_card_template':'original','dmwelcome_mode':'text','dmwelcome_message':'x'*1499,'dmwelcome_image_url':url})
        content=m.send.await_args.args[0];assert content.endswith(url) and len(content)<=2000
    asyncio.run(run())
