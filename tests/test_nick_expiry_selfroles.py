import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import pytest
import nexus_v14 as v
from nexus_invite_roles import self_manage_reason

def test_verified_stale_pending_and_real_pending():
    verified=NS(id=4,name='verified'); pending_role=NS(id=5,name='pending')
    g=NS(id=1,roles=[verified,pending_role],get_role=lambda i:{4:verified,5:pending_role}.get(i))
    m=NS(id=2,bot=False,roles=[verified]); c={'captcha':True,'captcha_verified_role':'4','captcha_pending_role':'5'}
    assert self_manage_reason(g,m,c,{(1,2):{}}) is None
    m.roles.append(pending_role)
    assert self_manage_reason(g,m,c,{})
    m.roles=[]
    assert self_manage_reason(g,m,c,{})
    assert self_manage_reason(g,m,{'captcha':False},{(1,2):{}}) is None
    assert self_manage_reason(g,m,{'captcha':False,'raid_mode':True},{})

def test_expiry_timezone():
    _,stamp=v.nickname_expiry('2027-01-01T20:30','America/Bogota')
    from datetime import datetime, timezone
    assert datetime.fromtimestamp(stamp,timezone.utc).isoformat()=='2027-01-02T01:30:00+00:00'
    with pytest.raises(ValueError):v.nickname_expiry('not a date')
    with pytest.raises(ValueError):v.nickname_expiry('2027-01-01T20:30','not/a/zone')

def test_expired_nick_only_removes_managed(tmp_path):
    async def run():
        m=NS(id=2,nick='Pepe',top_role=1,edit=AsyncMock())
        changed=NS(id=3,nick='Otro',top_role=1,edit=AsyncMock())
        g=NS(id=1,owner_id=99,me=NS(id=100,top_role=10,guild_permissions=NS(manage_nicknames=True)),get_member=lambda uid:{2:m,3:changed}.get(uid))
        with patch.object(v,'RUNTIME',str(tmp_path/'runtime.json')),patch.object(v,'records',return_value=[{'id':'rule','remove_at':'2020-01-01T20:00'}]):
            v.save_nickname_entry(g.id,2,{'rule':'rule','nick':'Pepe','deadline':1})
            v.save_nickname_entry(g.id,3,{'rule':'rule','nick':'Pepe','deadline':1})
            await v.expire_nicknames(None,g)
            m.edit.assert_awaited_once_with(nick=None,reason='NexusGuard · fin del apodo programado')
            changed.edit.assert_not_called()
            assert not v.runtime(1)['managed_nicknames']
    asyncio.run(run())

def test_expired_rule_not_reapplied():
    async def run():
        g=NS(id=1,me=NS(id=100),owner_id=99)
        m=NS(id=2,guild=g,edit=AsyncMock())
        with patch.object(v,'records',return_value=[{'id':'rule','remove_at':'2020-01-01T00:00','enforce':True}]):
            await v.apply_nickname(None,m,joining=True)
        m.edit.assert_not_called()
    asyncio.run(run())


def test_relative_deadline_and_fixed_limit():
    assert v.nickname_deadline({'remove_hours':24},1000)==87400
    assert v.nickname_deadline({'remove_hours':24}) is None
    fixed=v.nickname_deadline({'remove_at':'2027-01-01T20:30'})
    assert v.nickname_deadline({'remove_hours':24,'remove_at':'2027-01-01T20:30'},fixed-100)==fixed


def test_relative_assignment_restart_and_expiry(tmp_path):
    async def run():
        rule={'id':'r','name':'Nuevo','target':'humans','on_join':True,'enforce':True,'roles':[],'remove_hours':2}
        g=NS(id=1,owner_id=99,me=NS(id=100,top_role=10,guild_permissions=NS(manage_nicknames=True)))
        m=NS(id=2,guild=g,name='Pepe',bot=False,roles=[],top_role=1,nick=None,edit=AsyncMock())
        g.get_member=lambda uid:m
        clock=[100000.0]
        async def edit(**kw):m.nick=kw['nick']
        m.edit.side_effect=edit
        with patch.object(v,'RUNTIME',str(tmp_path/'runtime.json')),patch.object(v,'records',return_value=[rule]),patch.object(v.time,'time',side_effect=lambda:clock[0]):
            await v.apply_nickname(None,m,joining=True)
            assert m.nick=='Nuevo'
            entry=v.runtime(1)['managed_nicknames']['2']
            assert entry['deadline']==107200 and entry['assigned_at']==100000
            clock[0]=103600
            m.nick='Otro'
            await v.apply_nickname(None,m,previous=m)
            assert v.runtime(1)['managed_nicknames']['2']['deadline']==107200
            await v.expire_nicknames(None,g)
            assert m.nick=='Nuevo'
            clock[0]=107201
            await v.expire_nicknames(None,g)
            assert m.nick is None
            assert v.runtime(1)['managed_nicknames']['2']['expired']
            await v.apply_nickname(None,m,previous=m)
            await v.expire_nicknames(None,g)
            assert m.nick is None and m.edit.await_count==3
    asyncio.run(run())


def test_duration_validation():
    p={'name':'Nuevo','target':'humans','remove_hours':48}
    assert v.validate_item(None,None,'nicknames',p)['remove_hours']==48
    assert v.validate_item(None,None,'nicknames',{'name':'Nuevo','target':'humans'})['remove_hours']==0
    for invalid in (-1,8761,True,2.5,'4'):
        with pytest.raises(ValueError):v.validate_item(None,None,'nicknames',{**p,'remove_hours':invalid})


def test_relative_expiry_preserves_manual_nickname(tmp_path):
    async def run():
        rule={'id':'r','name':'Nuevo','target':'humans','on_join':True,'enforce':True,'roles':[],'remove_hours':1}
        m=NS(id=2,nick='Manual',top_role=1,edit=AsyncMock())
        g=NS(id=1,owner_id=99,me=NS(id=100,top_role=10,guild_permissions=NS(manage_nicknames=True)),get_member=lambda uid:m)
        with patch.object(v,'RUNTIME',str(tmp_path/'runtime.json')),patch.object(v,'records',return_value=[rule]):
            v.save_nickname_entry(1,2,{'rule':'r','nick':'Nuevo','assigned_at':100,'deadline':3700,'relative':True})
            await v.expire_nicknames(None,g)
            assert v.runtime(1)['managed_nicknames']['2']['expired']
            m.edit.assert_not_called()
    asyncio.run(run())
