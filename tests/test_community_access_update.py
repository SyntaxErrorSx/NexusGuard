import asyncio
from types import SimpleNamespace as NS
import sys
from unittest.mock import patch
import pytest
from nexus_invite_roles import infer_invite, role_request, validate_invite_template, safe_self_role, can_self_manage, find_role, DEFAULTS, CommunityAccess
from nexus_ai import message_prompt
from dashboard_fields import validate_patch
from nexus_storage import table_for
from nexus_dashboard_overview import module_map

ID='123456789012345678'

def test_invite_unambiguous():
    assert infer_invite({'a':(4,10),'b':(1,20)}, {'a':(5,10),'b':(1,20)})==(10,5)

@pytest.mark.parametrize('before,after',[(None,{'a':(1,10)}),({'a':(1,10)},{'a':(3,10)}),({'a':(1,10),'b':(1,20)},{'a':(2,10),'b':(2,20)}),({'a':(1,10)},{}),({}, {'a':(1,10)}),({'a':(1,None)},{'a':(2,None)}),({'a':(1,10)},{'a':(2,20)}),({'a':(1,10)},{'a':(1,10)})])
def test_invite_ambiguity(before,after):assert infer_invite(before,after) is None

def test_template():
    assert validate_invite_template('{inviter} invitó a {member} a {server} ({uses})')
    for invalid in ('{member.id}','{server!r}','{inviter:>20}','{unknown}','{',''):
        with pytest.raises(ValueError):validate_invite_template(invalid)

def test_config():
    data=validate_patch({'invite_notice_enabled':True,'invite_notice_channel':ID,'invite_notice_message':'{inviter} invitó a {member} a {server}','selfroles_ids':[ID,ID],'captcha_display_mode':'text'})
    assert data['invite_notice_channel']==int(ID) and data['selfroles_ids']==[ID]
    with pytest.raises(ValueError):validate_patch({'selfroles_ids':[str(int(ID)+n) for n in range(26)]})
    with pytest.raises(ValueError):validate_patch({'selfroles_title':'x'*101})
    with pytest.raises(ValueError):validate_patch({'captcha_display_mode':'invalid'})
    assert table_for('guild_configs.json')=='ng_config'

def test_role_requests_and_nickname():
    assert role_request('Nexx poner rol Azul')==('register','Azul')
    assert role_request('nexx, dame este rol '+ID)==('toggle',ID)
    assert role_request('nexx dame rol Azul')==('toggle','Azul')
    assert role_request('hola nexx dame rol Azul') is None
    assert role_request('nexx busca música') is None
    assert message_prompt(NS(content='Nexx, ¿cómo estás?'),123)=='¿cómo estás?'
    assert message_prompt(NS(content='nexxt hello'),123) is None
    assert message_prompt(NS(content='<@123> hola'),123)=='hola'
    assert message_prompt(NS(content='Nexx'),123)==''

def test_safe_roles():
    role=NS(id=int(ID),name='Azul');g=NS(me=NS(guild_permissions=NS(manage_roles=True)))
    with patch.dict(sys.modules,{'nexus_premium_features':NS(safe_role=lambda g,r:r is not None)}):
        assert safe_self_role(g,role,{})
        assert not safe_self_role(g,role,{'captcha_verified_role':ID})
        assert not safe_self_role(g,role,{'control_trust':{'roles':[ID]}})
        assert not safe_self_role(g,role,{'v14':{'automod':{'ignored_roles':[ID]}}})
        assert not safe_self_role(g,role,{'rol_verificacion':'Azul'})
    with patch.dict(sys.modules,{'nexus_premium_features':NS(safe_role=lambda g,r:False)}):assert not safe_self_role(g,role,{})

def test_pending_and_lockdown():
    g=NS(id=1,get_role=lambda _:None,roles=[]);m=NS(id=2,bot=False,roles=[],is_timed_out=lambda:False)
    assert can_self_manage(g,m,{}, {})
    assert not can_self_manage(g,m,{}, {(1,2):{}})
    assert not can_self_manage(g,m,{'raid_mode':True}, {})
    assert not can_self_manage(g,m,{'captcha':True}, {})
    m.bot=True;assert not can_self_manage(g,m,{}, {})

def test_find_role():
    a=NS(id=1,name='Azul');b=NS(id=2,name='Azul');g=NS(roles=[a,b],get_role=lambda i:a if i==1 else b)
    assert find_role(g,'1')==a
    assert find_role(g,'<@&2>')==b
    with pytest.raises(ValueError):find_role(g,'azul')

def test_dashboard_map():
    result=module_map({'selfroles_enabled':True,'invite_notice_enabled':True},staff=True,sections=['selfroles','invite-notices'])
    states={x['target']:x['state'] for group in result['groups'] for x in group['items']}
    assert states['selfroles']==states['invite-notices']=='on'

def test_toggle_and_revalidate():
    role=NS(id=int(ID),name='Azul');g=NS(id=1,me=NS(guild_permissions=NS(manage_roles=True)),get_role=lambda _:role)
    class Member:
        id=2;bot=False;guild=g
        def __init__(self):self.roles=[]
        async def add_roles(self,r,**kwargs):self.roles.append(r)
        async def remove_roles(self,r,**kwargs):self.roles.remove(r)
    m=Member()
    async def fetch(_):return m
    g.fetch_member=fetch
    cfg={'selfroles_enabled':True,'selfroles_ids':[ID]}
    svc=CommunityAccess(None,lambda _:cfg,lambda:None,{},lambda:False)
    async def run():
        assert 'Ahora tienes' in await svc.change_role(m,int(ID))
        assert role in m.roles
        assert 'retirado' in await svc.change_role(m,int(ID))
        assert role not in m.roles
        cfg['selfroles_ids']=[]
        with pytest.raises(ValueError):await svc.change_role(m,int(ID))
    with patch.dict(sys.modules,{'discord':NS(utils=NS(escape_markdown=lambda s:s)), 'nexus_premium_features':NS(safe_role=lambda g,r:True)}):asyncio.run(run())
