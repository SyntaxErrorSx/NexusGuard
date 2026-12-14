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
