import asyncio, io, sys, types, copy
from datetime import datetime, timezone, timedelta
import pytest
from PIL import Image
import nexus_community_plus as cp
from dashboard_fields import validate_patch

@pytest.mark.parametrize('kind',list(cp.ACHIEVEMENTS))
def test_all_milestones_once(kind):
    row={}; rewards=[]; milestones,delay,_=cp.ACHIEVEMENTS[kind]
    for n in range(1,max(milestones)+1):
        result=cp.advance_achievement(row,1,kind,n,1000+n*(delay+1))
        assert result[0]==n
        if result[1]:rewards.append(result)
        assert cp.advance_achievement(row,1,kind,n,1000+n*(delay+1)+delay) is None
    assert dict(rewards)==milestones
    assert cp.advance_achievement(row,1,kind,99999,999999) is None

def test_legacy_reactions_and_separate_members():
    original={'ids':['1','2','3','4'],'count':4,'last':10}
    row={'achievement_reactions':{'7':copy.deepcopy(original)},'xp':{'7':{'xp':123}}}
    assert cp.advance_achievement(row,7,'messages',5,100)==(1,0)
    assert row['achievement_reactions']['7']==original
    assert cp.advance_achievement(row,7,'reactions',5,100)==(5,10)
    assert cp.advance_achievement(row,8,'reactions',5,100)==(1,0)
    assert row['xp']['7']['xp']==123

def test_duplicate_text_and_cooldown():
    row={}
    assert cp.advance_achievement(row,1,'edits',1,100,'a')==(1,0)
    assert cp.advance_achievement(row,1,'edits',2,159,'b') is None
    assert cp.advance_achievement(row,1,'edits',1,161,'c') is None
    assert cp.advance_achievement(row,1,'edits',2,161,'a') is None
    assert cp.advance_achievement(row,1,'edits',2,161,'b')==(2,0)

@pytest.mark.parametrize('kind',list(cp.ACHIEVEMENTS))
def test_card(kind):
    assert Image.open(io.BytesIO(cp.achievement_card('Awita',None,25,20,kind))).size==(1000,360)
    assert str(25) in cp.achievement_label(kind,25)

def test_config():
    keys=['achievements_'+k for k in cp.ACHIEVEMENTS]
    assert all(cp.DEFAULTS[k] is True for k in keys)
    assert cp.DEFAULTS['achievements_enabled'] is False
    assert validate_patch(dict.fromkeys(keys,False))==dict.fromkeys(keys,False)
    with pytest.raises(ValueError):validate_patch({keys[0]:'false'})

@pytest.fixture
def fake_discord(monkeypatch):
    class Message: pass
    now=datetime.now(timezone.utc)
    mod=types.SimpleNamespace(Message=Message,MessageType=types.SimpleNamespace(default=0,reply=1),utils=types.SimpleNamespace(utcnow=lambda:now))
    monkeypatch.setitem(sys.modules,'discord',mod)
    return mod,now

def test_events(fake_discord):
    d,now=fake_discord; g=object();ch=types.SimpleNamespace(id=1)
    a=types.SimpleNamespace(id=1,bot=False);b=types.SimpleNamespace(id=2,bot=False)
    target=d.Message();target.guild=g;target.channel=ch;target.author=b;target.id=50
    msg=d.Message();msg.guild=g;msg.channel=ch;msg.author=a;msg.id=51;msg.content='Hola mundo';msg.created_at=now;msg.type=1;msg.reference=types.SimpleNamespace(resolved=target)
    assert [(x,y) for x,y,_ in cp.activity_events(msg)]==[('messages',51),('replies',50)]
    target.author=a
    assert [x for x,_,_ in cp.activity_events(msg)]==['messages']
    target.author=types.SimpleNamespace(id=2,bot=True)
    assert [x for x,_,_ in cp.activity_events(msg)]==['messages']
    before=types.SimpleNamespace(content='hola   MUNDO')
    assert cp.activity_events(msg,before)==[]
    before.content='Hola';assert cp.activity_events(msg,before)[0][:2]==('edits',51)
    msg.created_at=now-timedelta(days=2);assert cp.activity_events(msg,before)==[]
    msg.webhook_id=2;assert cp.activity_events(msg)==[]

@pytest.mark.parametrize('disabled', [None,'achievements_enabled','achievements_messages','levels','raid_mode','private','ignored','achievement_ignored','achievement_not_allowed','achievement_overlap','achievement_allowed','notification_channel'])
def test_award_transaction(monkeypatch,disabled):
    state={'achievement_messages':{'7':{'ids':list(map(str,range(24))),'count':24,'last':0}},'xp':{'7':{'xp':95,'last':4,'last_voice':0}}}
    c={'achievements_enabled':True}; levels={'enabled':True}; calls=[]
    if disabled in ('achievements_enabled','achievements_messages'):c[disabled]=False
    if disabled=='levels':levels['enabled']=False
    if disabled=='raid_mode':c['raid_mode']=True
    if disabled=='ignored':levels['ignore_channels']=['3']
    if disabled=='achievement_ignored':c['achievements_ignore_channels']=['3']
    if disabled=='achievement_not_allowed':c['achievements_allow_channels']=['4']
    if disabled=='achievement_overlap':c.update(achievements_allow_channels=['3'],achievements_ignore_channels=['3'])
    if disabled=='achievement_allowed':c['achievements_allow_channels']=['3']
    if disabled=='notification_channel':c['achievements_channel']=4
    g=types.SimpleNamespace(id=1,me=object(),default_role=object())
    m=types.SimpleNamespace(id=7,guild=g,bot=False,roles=[],is_timed_out=lambda:False)
    ch=types.SimpleNamespace(id=3,guild=g,permissions_for=lambda actor:types.SimpleNamespace(view_channel=not(disabled=='private' and actor is g.default_role),send_messages=True))
    dest=types.SimpleNamespace(id=4,guild=g,permissions_for=ch.permissions_for)
    g.get_channel=lambda cid:dest if cid==4 else ch
    bot=types.SimpleNamespace(nexus_initialized=True,v12_get_cfg=lambda _:c)
    async def notice(*args):
        assert args[0] is (dest if disabled=='notification_channel' else ch)
        calls.append('notice');raise RuntimeError('delivery failed')
    async def roles(*args):calls.append('roles')
    async def level(*args):calls.append('level')
    def save(gid,row):state.clear();state.update(copy.deepcopy(row))
    fake=types.SimpleNamespace(runtime=lambda _:copy.deepcopy(state),save_runtime=save,cfg=lambda *_:{'levels':levels},level_for=lambda x:int(x>=100),apply_level_rewards=roles,announce_level=level)
    monkeypatch.setitem(sys.modules,'nexus_v14',fake);monkeypatch.setattr(cp,'achievement_notice',notice)
    asyncio.run(cp.award_activity(bot,g,m,ch,[('messages',25,'unique')]))
    if disabled in (None,'achievement_allowed','notification_channel'):
        assert state['xp']['7']['xp']==105 and state['xp']['7']['last']==4
        assert calls==['notice','roles','level']
        asyncio.run(cp.award_activity(bot,g,m,ch,[('messages',25,'unique')]))
        assert state['xp']['7']['xp']==105
    else:assert state['xp']['7']['xp']==95 and calls==[]


def test_achievement_channel_lists_config():
    keys=('achievements_allow_channels','achievements_ignore_channels')
    cid='123456789012345678'
    for key in keys:
        assert cp.DEFAULTS[key]==[]
        assert validate_patch({key:[cid,cid]})=={key:[cid]}
        with pytest.raises(ValueError):validate_patch({key:['invalid']})


def test_fast_distinct_messages_and_replies():
    row={}
    for n in range(1,26):
        assert cp.advance_achievement(row,7,'messages',n,100+n*.2,str(n))==(n,10 if n==25 else 0)
    assert cp.advance_achievement(row,7,'messages',26,106,'25') is None
    for n in range(1,6):
        assert cp.advance_achievement(row,7,'replies',n,100+n*.2,str(n))==(n,10 if n==5 else 0)


def test_short_messages_and_attachments(fake_discord):
    d,now=fake_discord
    m=d.Message();m.author=types.SimpleNamespace(bot=False);m.id=1;m.type=0;m.content='ok';m.created_at=now
    assert cp.activity_events(m)[0][:2]==('messages',1)
    m.content='';m.attachments=[object()]
    assert cp.activity_events(m)==[('messages',1,None)]
    m.attachments=[];assert cp.activity_events(m)==[]


@pytest.mark.parametrize('mode',['public','explicit_private','explicit_independent','xp_excluded','wrong_channel','pending_retry'])
def test_real_message_flow(monkeypatch,fake_discord,mode):
    d,now=fake_discord;state={};calls=[];clock=[1000.0]
    monkeypatch.setattr(cp.time,'time',lambda:clock[0])
    g=types.SimpleNamespace(id=1,me=object(),default_role=object())
    m=types.SimpleNamespace(id=7,guild=g,bot=False,roles=[],is_timed_out=lambda:False)
    ch=types.SimpleNamespace(id=3,guild=g,permissions_for=lambda actor:types.SimpleNamespace(view_channel=not(mode=='explicit_private' and actor is g.default_role),send_messages=True))
    dest=types.SimpleNamespace(id=4,guild=g,permissions_for=lambda actor:types.SimpleNamespace(view_channel=True,send_messages=True))
    g.get_channel=lambda cid:{3:ch,4:dest}.get(cid)
    conf={'achievements_enabled':True,'achievements_channel':'4'};levels={'enabled':True}
    if mode in ('explicit_private','explicit_independent','xp_excluded'):conf['achievements_allow_channels']=['3']
    if mode=='explicit_independent':levels['allow_channels']=['9']
    if mode=='xp_excluded':levels['ignore_channels']=[3]
    if mode=='wrong_channel':conf['achievements_allow_channels']=['9']
    bot=types.SimpleNamespace(nexus_initialized=True,v12_get_cfg=lambda _:conf)
    def save(gid,row):state.clear();state.update(copy.deepcopy(row))
    async def no_op(*args):pass
    async def notice(target,member,c,count,reward,kind):
        assert target is dest and member is m
        calls.append((kind,count,reward))
        if mode=='pending_retry' and len(calls)==1:raise RuntimeError('temporarily unavailable')
    monkeypatch.setitem(sys.modules,'nexus_v14',types.SimpleNamespace(runtime=lambda _:copy.deepcopy(state),save_runtime=save,cfg=lambda *_:{'levels':levels},level_for=lambda x:0,apply_level_rewards=no_op,announce_level=no_op))
    monkeypatch.setattr(cp,'achievement_notice',notice)
    async def scenario():
        for n in range(1,26):
            msg=d.Message();msg.guild=g;msg.author=m;msg.channel=ch;msg.id=n;msg.type=0;msg.content=f'Mensaje {n}';msg.created_at=now
            clock[0]+=.5;await cp.message_activity(bot,msg)
        if mode in ('xp_excluded','wrong_channel'):
            assert state=={} and not calls;return
        assert state['achievement_messages']['7']['count']==25
        assert state['xp']['7']['xp']==10 and calls==[('messages',25,10)]
        if mode=='pending_retry':
            assert len(state['achievement_pending']['7'])==1
            clock[0]+=31;await cp.message_activity(bot,msg)
            assert calls==[('messages',25,10)]*2 and not state['achievement_pending']
            assert state['xp']['7']['xp']==10
        else:assert not state['achievement_pending']
        await cp.message_activity(bot,msg);assert state['xp']['7']['xp']==10
    asyncio.run(scenario())


@pytest.mark.parametrize('attach,fail_card,fail_rich',[(False,False,False),(True,True,False),(True,False,True)])
def test_notice_fallback(monkeypatch,attach,fail_card,fail_rich):
    class HTTPException(Exception):
        status=400
    class File:
        def __init__(self,fp,filename):self.fp=fp;self.filename=filename
        def close(self):self.fp.close()
    calls=[]
    async def avatar(m):return None
    def card(*args):
        if fail_card:raise RuntimeError('PIL error')
        return b'png'
    async def send(**kwargs):
        calls.append(kwargs)
        if fail_rich and len(calls)==1:raise HTTPException()
    monkeypatch.setitem(sys.modules,'discord',types.SimpleNamespace(AllowedMentions=lambda **_:None,File=File,HTTPException=HTTPException))
    monkeypatch.setitem(sys.modules,'nexus_rank_card',types.SimpleNamespace(avatar_bytes=avatar))
    monkeypatch.setattr(cp,'achievement_card',card)
    m=types.SimpleNamespace(mention='<@7>',display_name='Miembro',guild=types.SimpleNamespace(me=object()))
    dest=types.SimpleNamespace(permissions_for=lambda _:types.SimpleNamespace(attach_files=attach,embed_links=False),send=send)
    asyncio.run(cp.achievement_notice(dest,m,{'achievements_mode':'text'},25,10,'messages'))
    assert '+10 XP' in calls[-1]['content']
    if fail_rich:assert len(calls)==2 and 'files' not in calls[-1]
    else:assert len(calls)==1 and not calls[-1]['files']
