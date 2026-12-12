import io,time
from PIL import Image
from nexus_community_plus import epic_rows,gp_rows,game_matches,achievement_card,DEFAULTS
from nexus_unicode_cards import runs
from nexus_storage import table_for
from dashboard_fields import validate_patch
from nexus_rank_card import render_card
from nexus_member_cards import render_member_card

def epic(offer_type='BASE_GAME',price=0):
    return {'data':{'Catalog':{'searchStore':{'elements':[{'id':'test','title':'Test','offerType':offer_type,'productSlug':'test/home','price':{'totalPrice':{'discountPrice':price,'originalPrice':2000}},'promotions':{'promotionalOffers':[{'promotionalOffers':[{'startDate':'2026-01-01T00:00:00Z','endDate':'2026-01-02T00:00:00Z','discountSetting':{'discountPercentage':0}}]}]}}]}}}}

def test_epic_active_only():
    from nexus_community_plus import timestamp
    now=timestamp('2026-01-01T12:00:00Z')
    assert len(epic_rows(epic(),now))==1
    assert epic_rows(epic(),now-86400)==[]
    assert epic_rows(epic(),now+86400)==[]
    assert epic_rows(epic('ADD_ON'),now)==[]
    assert epic_rows(epic(price=1),now)==[]

def test_gp_filters():
    game={'id':12,'title':'Test','type':'Game','status':'Active','platforms':'PC, Steam','end_date':'N/A','open_giveaway_url':'https://www.gamerpower.com/open/test'}
    rows=gp_rows([game,{**game,'type':'Loot'},{**game,'status':'Expired'},{**game,'open_giveaway_url':'http://bad.test'}],time.time())
    assert len(rows)==1 and game_matches(rows[0],{'freegames_stores':'steam'}) and not game_matches(rows[0],{'freegames_stores':'gog'})

def test_new_config_and_storage():
    assert validate_patch({'freegames_enabled':True,'roleplay_prompt_2':'Narrador de fantasía','memes_mode':'text','afk_destination':'server'})['memes_mode']=='text'
    assert table_for('ng_community_plus.json')=='ng_config'
    assert table_for('ng_freegames_seen.json')=='ng_community'
    assert DEFAULTS['roleplay_enabled'] is False

def test_cards():
    text='ඞ — 𝓙𝓲𝔁 💜 日本語 你好 한글 👩‍🚀'
    assert 'ඞ' in ''.join(t for _,t in runs(text,40,True))
    for k in ('welcome','goodbye','dmwelcome'):
        assert Image.open(io.BytesIO(render_member_card(text,'Moon ඞ',1,k))).size==(1000,420)
    assert Image.open(io.BytesIO(render_card(text,'Moon ඞ',105,1,100,400,18,0,0xD4AF37,None,None))).size==(1000,360)
    assert Image.open(io.BytesIO(achievement_card(text,None,5,10))).size==(1000,360)
