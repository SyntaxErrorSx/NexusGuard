import pytest
import nexus_community_plus as cp
from dashboard_fields import validate_patch

def test_continues_from_fourteen():
    row={'achievement_messages':{'7':{'count':14,'ids':[str(i) for i in range(1,15)],'last':100,'digest':'previous'}}}
    for n in range(15,26):
        assert cp.advance_achievement(row,7,'messages',n,100+n,'new-'+str(n))==(n,10 if n==25 else 0)
    assert cp.advance_achievement(row,7,'messages',25,999,'new') is None

def test_repeated_message_later_is_valid():
    row={}
    assert cp.advance_achievement(row,7,'messages',1,100,'same')==(1,0)
    assert cp.advance_achievement(row,7,'messages',2,101,'same') is None
    assert cp.advance_achievement(row,7,'messages',3,111,'same')==(2,0)

def test_sale_dedup_stable():
    data=[dict(storeID='1',gameID='99',dealID='abc%3D',title='Game',salePrice='4.99',normalPrice='20.00',thumb='https://example.com/image.jpg')]
    first=cp.deal_rows(data,0)[0];data[0]['dealID']='different'
    second=cp.deal_rows(data,600)[0]
    assert first['id']==second['id'] and first['sale']=='US$4.99' and 'abc%3D' in first['url']
    data[0]['salePrice']='20.00';assert cp.deal_rows(data,600)==[]

def test_role_panel_config():
    assert validate_patch({'selfroles_custom_buttons':True,'selfroles_button_style':'123456789012345678 | Música | 🎵','selfroles_use_stickers':True,'selfroles_sticker_ids':['123456789012345678']})['selfroles_use_stickers']
    with pytest.raises(ValueError):validate_patch({'selfroles_sticker_ids':[str(123456789012345678+x) for x in range(4)]})
