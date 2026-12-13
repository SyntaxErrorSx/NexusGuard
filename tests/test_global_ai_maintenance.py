import asyncio
import ast
import os
import sys
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, Mock, patch
import pytest
from nexus_ai import AIService, AIError, message_prompt, explicit_prompt, disabled_message
import nexus_commerce as commerce
from nexus_community_plus import global_status, global_save, roleplay
from nexus_storage import atomic_json, read_json

OWNER=1550668533904572561
BOT=123456789012345678
ROOT=Path(__file__).resolve().parents[1]

def service(monkeypatch,tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(commerce,'FILE',str(tmp_path/'ng_commerce.json'))
    for k,v in {'NEXUS_AI_ENABLED':'1','NEXUS_AI_PROVIDER':'nexus','NEXUS_API_KEY':'fake-nexus','GEMINI_API_KEY':'fake-gemini','OPENROUTER_API_KEY':'fake-router'}.items():monkeypatch.setenv(k,v)
    return AIService()

def test_switch_off_restore_and_reactivate(monkeypatch,tmp_path):
    s=service(monkeypatch,tmp_path);b=N(storage=N(enabled=True),storage_checkpoint=AsyncMock(return_value=True),nexus_roleplay_history={1:'old'},nexus_ai=s)
    async def run():
        calls=[]
        async def request(session,p,messages):calls.append(p.name);return 'ok',p.model,1
        s.request=request
        for n in ('gemini','openrouter','nexus'):
            await s.set_global_provider(b,OWNER,n)
            assert s.selected('nexus')==n
            assert global_status(b)['roleplay_provider']==n
            assert (await s.ask((1,2,len(calls)+1),'question','nexus')).provider==n
        assert calls==['gemini','openrouter','nexus']
        await s.set_global_provider(b,OWNER,'off')
        assert not s.enabled and not s.candidates() and not s.reserve_review((4,5,6))
        with pytest.raises(AIError):await s.ask((4,5,6),'hello')
        with pytest.raises(AIError):s.reserve((4,5,6))
        assert calls==['gemini','openrouter','nexus']
        assert not b.nexus_roleplay_history
        assert read_json('ng_ai_global.json',{})=={'provider':'off'}
        t=AIService();t.load_global_provider();assert not t.enabled
        # Old community form cannot change provider or reenable the service.
        atomic_json('ng_community_plus.json',{'roleplay_provider':'nexus','freegames':True})
        await global_save(b,OWNER,{'action':'community_set','roleplay_provider':'gemini','freegames':False})
        assert global_status(b)['roleplay_provider']=='off' and not global_status(b)['freegames']
        assert read_json('ng_community_plus.json',{})['roleplay_provider']=='nexus'
        with pytest.raises(PermissionError):await s.set_global_provider(b,1,'gemini')
        await s.set_global_provider(b,OWNER,'gemini');assert s.enabled
    asyncio.run(run())

def test_penalty_personal_only_and_deduplicated(monkeypatch,tmp_path):
    service(monkeypatch,tmp_path)
    d=commerce.load();d['wallets']={'1':{'credits':135,'bits':200},'2':{'credits':900,'bits':300}};d['usage']={'quota':12};commerce.save(d)
    assert '100 de 100' in disabled_message(1,1001)
    assert commerce.disabled_ai_penalty(1,1001)==0
    assert '35 de 100' in disabled_message(1,1002)
    assert '0 de 100' in disabled_message(1,1003)
    assert 'No se descontaron' in disabled_message(2,1004,charge=False)
    d=commerce.load();assert d['wallets']['1']=={'credits':0,'bits':200};assert d['wallets']['2']['credits']==900;assert d['usage']=={'quota':12}
    assert commerce.disabled_ai_penalty(3,1005)==0 and '3' not in commerce.load()['wallets']

def test_no_old_reply_after_switch(monkeypatch,tmp_path):
    s=service(monkeypatch,tmp_path);b=N(storage=N(enabled=False))
    async def run():
        async def request(*a):
            await s.set_global_provider(b,OWNER,'gemini');return 'old answer','old',1
        s.request=request
        with pytest.raises(AIError,match='cambió'):await s.ask((1,2,3),'question')
        assert not s.active and not s.memory
    asyncio.run(run())

def test_disabled_mention_only_explicit_and_plain_text(monkeypatch,tmp_path):
    s=service(monkeypatch,tmp_path);s.primary='off'
    d=commerce.load();commerce.wallet(d,1)['credits']=250;commerce.save(d)
    src=(ROOT/'nexus_ai_discord.py').read_text();install=next(n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef) and n.name=='install_ai');node=next(n for n in install.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='mention')
    send=AsyncMock();env={'bot':N(user=N(id=BOT)),'service':s,'send_text_reply':send,'message_prompt':message_prompt,'explicit_prompt':explicit_prompt,'disabled_message':disabled_message}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'mention','exec'),env)
    async def run():
        def msg(body,i,ref=None):return N(content=body,id=i,author=N(id=1,bot=False),guild=N(id=2),webhook_id=None,reference=ref,mentions=[])
        assert not await env['mention'](msg('hola',1))
        assert await env['mention'](msg('Nexx',2));assert commerce.load()['wallets']['1']['credits']==250
        assert await env['mention'](msg('Nexx hola',3));assert commerce.load()['wallets']['1']['credits']==150
        assert await env['mention'](msg(f'<@{BOT}> hola',4));assert commerce.load()['wallets']['1']['credits']==50
        assert await env['mention'](msg('gracias',5,N(resolved=N(author=N(id=BOT)))));assert commerce.load()['wallets']['1']['credits']==50
        assert send.await_count==4
    asyncio.run(run())

def test_roleplay_actual_provider_and_off(monkeypatch,tmp_path):
    s=service(monkeypatch,tmp_path);s.primary='gemini'
    atomic_json('ng_community_plus.json',{'roleplay_provider':'nexus'})
    b=N(nexus_ai=s,user=N(id=BOT),v12_get_cfg=lambda gid:{'roleplay_enabled':True,'roleplay_channel_1':2},nexus_roleplay_notice=lambda m:True)
    m=N(guild=N(id=1),channel=N(id=2),author=N(id=3,bot=False),webhook_id=None,attachments=[],content='hola',reply=AsyncMock())
    d=commerce.load();commerce.wallet(d,3)['credits']=5;commerce.save(d)
    monkeypatch.setitem(sys.modules,'discord',N(AllowedMentions=N(none=lambda:None)))
    monkeypatch.setitem(sys.modules,'nexus_v12',N(rank=lambda *a:1))
    monkeypatch.setitem(sys.modules,'nexus_v14',N(disabled=lambda *a:False))
    monkeypatch.setitem(sys.modules,'nexus_v142_guard',N(credential_kind=lambda *a:None))
    calls=[]
    async def request(session,p,messages):calls.append(p.name);return 'ok',p.model,1
    s.request=request
    async def run():
        assert await roleplay(b,m);assert calls==['gemini'];assert commerce.load()['wallets']['3']['credits']==4
        s.primary='off';assert not await roleplay(b,m);assert calls==['gemini'];assert commerce.load()['wallets']['3']['credits']==4
    asyncio.run(run())

def test_disabled_slash_plain_text_and_no_double_charge(monkeypatch,tmp_path):
    service(monkeypatch,tmp_path)
    d=commerce.load();commerce.wallet(d,1)['credits']=200;commerce.save(d)
    src=(ROOT/'nexus_ai_discord.py').read_text();node=next(n for n in ast.parse(src).body if isinstance(n,ast.AsyncFunctionDef) and n.name=='disabled_interaction')
    env={'disabled_message':disabled_message,'NO_MENTIONS':None}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'slash','exec'),env)
    i=N(id=123,user=N(id=1),response=N(is_done=lambda:False,send_message=AsyncMock()),followup=N(send=AsyncMock()))
    asyncio.run(env['disabled_interaction'](i));assert commerce.load()['wallets']['1']['credits']==100
    i.response.is_done=lambda:True
    asyncio.run(env['disabled_interaction'](i));assert commerce.load()['wallets']['1']['credits']==100
    assert i.response.send_message.await_args.kwargs=={'ephemeral':True,'allowed_mentions':None}
    assert '100 de 100' in i.response.send_message.await_args.args[0]
    assert '0 de 100' in i.followup.send.await_args.args[0]
    src=(ROOT/'nexus_ui.py').read_text()
    assert src.index("if path=='ia preguntar' and interaction.guild")<src.index('if disabled(bot,interaction.guild,path)')
