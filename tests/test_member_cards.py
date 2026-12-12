import asyncio
import io
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import pytest
import discord
from PIL import Image
from dashboard_fields import validate_patch, FIELDS
import nexus_member_cards as cards
from nexus_rank_card import render_card,progress_values
from nexus_storage import table_for


def raw_image(color='red',size=(128,128)):
    f=io.BytesIO();Image.new('RGB',size,color).save(f,'PNG');return f.getvalue()

@pytest.mark.parametrize('kind',['welcome','goodbye'])
@pytest.mark.parametrize('style',['glass','center','minimal'])
def test_templates(kind,style):
    cfg={kind+'_card_template':style,kind+'_card_title':'{server}',kind+'_card_name':'{user}',kind+'_card_subtitle':'Somos {miembros}',kind+'_card_accent':'#00FF00'}
    assert validate_patch(cfg)==cfg
    im=Image.open(io.BytesIO(cards.render_member_card('Member','Guild',15,kind,False,cfg,raw_image())))
    assert im.format=='PNG' and im.size==(1000,420)
    x,y={'glass':(165,210),'center':(500,111),'minimal':(845,210)}[style]
    assert im.getpixel((x,y))==(255,0,0)

@pytest.mark.parametrize('patch_value',[{'welcome_card_title':'{user.__class__}'},{'welcome_card_name':'{unknown}'},{'goodbye_card_subtitle':'x'*181},{'welcome_card_accent':'red'},{'goodbye_card_template':'gif'},{'welcome_card_title':'{user!r}'},{'welcome_card_title':'abc\nhi'}])
def test_validation(patch_value):
    with pytest.raises(ValueError):validate_patch(patch_value)

def test_history_bound_and_guild_isolation(tmp_path,monkeypatch):
    monkeypatch.setattr(cards,'HISTORY',str(tmp_path/'history.json'))
    assert not cards.is_returning(1,2,100)
    cards.record_departure(1,2,100)
    assert cards.is_returning(1,2,101)
    assert not cards.is_returning(3,2,101)
    assert not cards.is_returning(1,2,100+cards.HISTORY_TTL+1)
    cards.record_departure(3,2,100+cards.HISTORY_TTL+1)
    assert '1:2' not in (tmp_path/'history.json').read_text()
    assert table_for('ng_member_card_history.json')=='ng_community'

def test_gif_first_frame_and_custom_background():
    f=io.BytesIO();Image.new('RGB',(80,80),'red').save(f,'GIF',save_all=True,append_images=[Image.new('RGB',(80,80),'blue')],duration=100,loop=0)
    gif=f.getvalue();assert cards.load_image(gif,(20,20)).getpixel((10,10))==(255,0,0)
    a=cards.render_member_card('A','G',1,cfg={'welcome_card_template':'glass'},background=gif)
    b=cards.render_member_card('A','G',1,cfg={'welcome_card_template':'glass'},background=raw_image())
    assert a==b

def test_rank_pixels_and_badge():
    imgs=[]
    for xp in (100,250,399):
        im=Image.open(io.BytesIO(render_card('Member','Guild',xp,1,100,400,2,avatar=raw_image(),badge='owner')))
        assert im.getpixel((160,180))==(255,0,0)
        imgs.append(sum(im.getpixel((x,260))==(212,175,55) for x in range(322,968)))
    assert imgs[0]==0 and imgs[0]<imgs[1]<imgs[2]
    assert progress_values(250,100,400)==(150,300,.5)

def test_badges_and_custom_colors():
    cfg={'welcome_card_template':'glass','welcome_card_accent':'#FF0000'}
    a=cards.render_member_card('A','G',1,cfg=cfg)
    b=cards.render_member_card('A','G',1,returning=True,cfg=cfg)
    c=cards.render_member_card('A','G',1,cfg={**cfg,'welcome_card_badge':False})
    assert a!=b and a!=c and b!=c

def test_delivery_and_legacy_fallback():
    async def run():
        channel=NS(send=AsyncMock(),permissions_for=lambda _:NS(attach_files=True,embed_links=True))
        member=NS(guild=NS(id=10,me=object()))
        embed=discord.Embed(title='Welcome');embed.set_image(url='https://example.com/original.gif')
        raw=raw_image()
        with patch.object(cards,'make_member_card',new_callable=AsyncMock,return_value=raw):
            assert not await cards.send_member_card(channel,member,{},'welcome',embed,'hello',{})
            channel.send.assert_not_called()
            for mode in ('embed','text'):
                assert await cards.send_member_card(channel,member,{'welcome_card_template':'glass','welcome_mode':mode},'welcome',embed,'hello',{})
                kwargs=channel.send.call_args.kwargs
                assert kwargs['file'].filename=='nexus-welcome.png'
                assert ('embed' in kwargs)==(mode=='embed')
                if mode=='embed':assert kwargs['embed'].image.url=='attachment://nexus-welcome.png'
            assert embed.image.url=='https://example.com/original.gif'
            channel.send=AsyncMock(side_effect=[discord.Forbidden(NS(status=403,reason='Forbidden'),'no perms'),None])
            assert await cards.send_member_card(channel,member,{'welcome_card_template':'glass'},'welcome',embed,'hello',{})
            assert 'embed' not in channel.send.call_args.kwargs
            channel.permissions_for=lambda _:NS(attach_files=False,embed_links=True)
            assert not await cards.send_member_card(channel,member,{'welcome_card_template':'glass'},'welcome',embed,'hello',{})
    asyncio.run(run())
