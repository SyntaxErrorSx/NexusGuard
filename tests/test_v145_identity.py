import asyncio,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock,patch
from nexus_premium import Premium
import nexus_premium_features as f
UID=123456789012345678;GID=223456789012345678;STAFF=323456789012345678
class ProfileTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.object(f,'FILE',str(Path(self.tmp.name)/'features.json'));p.start();self.addCleanup(p.stop)
        premium=Premium(Path(self.tmp.name)/'accounts.json');premium.feature_lock=asyncio.Lock();premium.grant(UID,'eternity',30,STAFF);premium.link(UID,GID)
        self.bot=O(premium=premium);self.g=O(id=GID,owner_id=UID,me=O(display_name='Old name',display_avatar=O(url='https://cdn.discordapp.com/avatars/old.png'),edit=AsyncMock()));self.owner=O(id=UID)
    async def test_bio_save_and_reset(self):
        result=await f.manage(self.bot,self.g,self.owner,{'action':'brand','field':'bio','value':'Bio new'})
        self.assertEqual(result['profile']['bio'],'Bio new');self.assertEqual(f.status(self.bot,self.g)['profile']['bio'],'Bio new')
        await f.manage(self.bot,self.g,self.owner,{'action':'brand','field':'bio','value':None});self.assertEqual(f.status(self.bot,self.g)['profile']['bio'],'')
    async def test_updated_member_snapshot(self):
        self.g.me.edit.return_value=O(display_name='Updated',display_avatar=O(url='https://cdn.discordapp.com/avatars/new.png'),display_banner=O(url='https://cdn.discordapp.com/banners/new.gif'))
        result=await f.manage(self.bot,self.g,self.owner,{'action':'brand','field':'nick','value':'Updated'})
        self.assertEqual(result['profile']['nick'],'Updated');self.assertTrue(result['profile']['banner'].endswith('.gif'))
    async def test_style_confirmation_persistence(self):
        style={'display_name_font_id':5,'display_name_effect_id':2,'display_name_colors':[0xff0000,0x123456]}
        with patch('nexus_name_style.apply_style',new=AsyncMock(return_value=style)):
            await f.manage(self.bot,self.g,self.owner,{'action':'name_style'});self.assertEqual(f.status(self.bot,self.g)['profile']['style'],style)
        with patch('nexus_name_style.apply_style',new=AsyncMock(side_effect=ValueError('Discord rejected'))):
            with self.assertRaises(ValueError):await f.manage(self.bot,self.g,self.owner,{'action':'name_style','reset':True})
        self.assertEqual(f.status(self.bot,self.g)['profile']['style'],style)
        with patch('nexus_name_style.apply_style',new=AsyncMock(return_value={} )):
            await f.manage(self.bot,self.g,self.owner,{'action':'name_style','reset':True})
        self.assertIsNone(f.status(self.bot,self.g)['profile']['style'])
    async def test_owner_permissions(self):
        with self.assertRaises(PermissionError):await f.manage(self.bot,self.g,O(id=STAFF),{'action':'brand','field':'nick','value':'Unauthorized'})
        self.g.me.edit.assert_not_awaited()
if __name__=='__main__':unittest.main()
