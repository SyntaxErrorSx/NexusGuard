import asyncio
import base64
import io
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import pytest
from PIL import Image
import nexus_member_cards as cards
from dashboard_fields import validate_patch, FIELDS
from nexus_storage import atomic_json


def sample(color='red'):
    f=io.BytesIO(); Image.new('RGB',(128,128),color).save(f,'PNG'); return f.getvalue()


def test_departure_count_and_legacy(tmp_path,monkeypatch):
    path=tmp_path/'history.json';monkeypatch.setattr(cards,'HISTORY',path)
    atomic_json(path,{'1:2':100,'1:3':50,'4:2':{'last':100,'count':5}})
    assert cards.record_departure(1,2,101)==2
    assert cards.record_departure(1,2,102)==3
    assert cards.record_departure(4,2,103)==6
    assert cards.record_departure(9,2,104)==1
    assert cards.is_returning(1,2,105)
    assert json.loads(path.read_text())['1:2']=={'last':102,'count':3}
    assert cards.record_departure(1,2,102+cards.HISTORY_TTL+1)==1


@pytest.mark.parametrize('style',['glass','center','minimal'])
def test_goodbye_badges_and_colors(style):
    cfg={'goodbye_card_template':style,'goodbye_card_accent':'#00FF00','goodbye_card_name_color':'#FFFFFF','goodbye_card_text_color':'#E6E9E8','goodbye_card_badge':True}
    assert validate_patch(cfg)==cfg
    def render(cfg,repeat=False):return cards.render_member_card('Member','Guild',12,'goodbye',repeat,cfg,sample())
    first,repeat,off=render(cfg),render(cfg,True),render({**cfg,'goodbye_card_badge':False})
    assert len({first,repeat,off})==3
    for key in ('accent','name_color','text_color'):
        im=Image.open(io.BytesIO(render({**cfg,'goodbye_card_'+key:'#FF00FF'})))
        assert (255,0,255) in set(im.getdata())
    assert 'goodbye_card_badge' in FIELDS


@pytest.mark.parametrize('kind',['welcome','goodbye'])
def test_same_renderer_preview_and_send(kind,monkeypatch,tmp_path):
    monkeypatch.setattr(cards,'HISTORY',tmp_path/'history.json');cards._PREVIEW_MEDIA.clear()
    member=NS(id=2,display_name='Member',display_avatar=NS(url='https://cdn.discordapp.com/avatars/2/a.png'),guild=NS(id=1,name='Guild',member_count=12))
    cfg={kind+'_card_template':'glass',kind+'_card_accent':'#00FF00',kind+'_card_badge':True}
    async def run():
        with patch.object(cards,'avatar_bytes',AsyncMock(return_value=sample())) as avatar:
            preview=await cards.preview_member_card(member,cfg,kind,True)
            actual=await cards.make_member_card(member,cfg,kind,returning=True)
            again=await cards.preview_member_card(member,cfg,kind,True)
            assert preview==actual==again
            assert avatar.await_count==2
    asyncio.run(run());assert not cards.HISTORY.exists();cards._PREVIEW_MEDIA.clear()


def test_preview_rejects_other_fields():
    base={'kind':'goodbye','returning':True,'patch':{'goodbye_card_template':'center','goodbye_card_badge':True}}
    assert cards.preview_patch(base)==('goodbye',True,base['patch'])
    for bad in ({**base,'returning':1},{**base,'kind':'welcome'},{**base,'patch':{**base['patch'],'ai_enabled':True}},{**base,'patch':{'goodbye_card_template':'original'}},{**base,'patch':{**base['patch'],'goodbye_card_name':'{user.__class__}'}}):
        with pytest.raises(ValueError):cards.preview_patch(bad)


def test_preview_route_csrf_and_upload_size():
    import dashboard
    gid='123456789012345678';u={'profile':{'id':'123456789012345679'},'csrf':'token'}
    raw=base64.b64encode(sample()).decode()
    payload={'kind':'goodbye','returning':True,'patch':{'goodbye_card_template':'glass','goodbye_upload':raw}}
    with dashboard.app.test_client() as c,patch.object(dashboard,'require_guild',return_value=u),patch.object(dashboard,'bridge',return_value={'image':raw}) as bridge:
        url='/api/member-card-preview/'+gid
        assert c.post(url,json=payload).status_code==403;bridge.assert_not_called()
        assert c.post(url,json=payload,headers={'X-CSRF-Token':'token'}).get_json()['image']==raw
        assert bridge.call_args.args==('member_card_preview',)
        assert bridge.call_args.kwargs['payload']==payload
        assert c.post(url,json={'too_large':'x'*400001},headers={'X-CSRF-Token':'token'}).status_code==400
        # Larger than the previous 32KB gateway limit, still under the actual image limit.
        f=io.BytesIO();Image.effect_noise((256,256),90).convert('RGB').save(f,'PNG');upload=base64.b64encode(f.getvalue()).decode()
        assert len(upload)>32768
        assert c.post('/api/config/'+gid,json={'goodbye_upload':upload},headers={'X-CSRF-Token':'token'}).status_code==200


def test_bridge_permission_and_read_only():
    from dashboard_bridge import make_handler
    gid=123456789012345678; uid=123456789012345679
    g=NS(id=gid,owner_id=uid,text_channels=[]);member=NS(id=uid,guild=g);g.fetch_member=AsyncMock(return_value=member)
    bot=NS(is_ready=lambda:True,nexus_initialized=True,get_guild=lambda _:g)
    cfg={'goodbye_card_template':'original'};raw=sample()
    handler=make_handler(bot,lambda _:cfg,lambda:{gid:cfg},'unused',lambda _:None,lambda:None)
    payload={'kind':'goodbye','returning':True,'patch':{'goodbye_card_template':'center','goodbye_card_accent':'#FF0000'}}
    async def run():
        with patch('nexus_delegation.access',return_value='owner'),patch('nexus_embed_studio.policy',return_value={}),patch.object(cards,'preview_member_card',AsyncMock(return_value=raw)) as preview:
            data=await handler('member_card_preview',gid=gid,uid=uid,payload=payload)
            assert base64.b64decode(data['image'])==raw
            assert preview.call_args.args[1]['goodbye_card_template']=='center'
            assert cfg=={'goodbye_card_template':'original'}
        with patch('nexus_delegation.access',return_value='delegated'):
            with pytest.raises(PermissionError):await handler('member_card_preview',gid=gid,uid=uid,payload=payload)
        with patch('nexus_delegation.access',return_value='owner'),patch('nexus_embed_studio.policy',return_value={'evento despedida':{'locked':True}}),patch('config.OWNER_IDS',[]):
            with pytest.raises(PermissionError):await handler('member_card_preview',gid=gid,uid=uid,payload=payload)
    asyncio.run(run())
