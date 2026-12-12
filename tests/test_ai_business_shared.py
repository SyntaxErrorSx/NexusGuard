import tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import patch
import nexus_commerce as c
from nexus_premium import Premium
from dashboard_fields import validate_patch
OWNER=123456789012345678
MEMBER=223456789012345678
G1=323456789012345678
G2=423456789012345678
ROLE=523456789012345678
class SharedAI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.object(c,'FILE',str(Path(self.tmp.name)/'ledger.json'));p.start();self.addCleanup(p.stop)
        self.g1=O(id=G1,owner_id=OWNER);self.g2=O(id=G2,owner_id=OWNER)
        self.m1=O(id=MEMBER,guild=self.g1,roles=[O(id=ROLE)],bot=False)
        self.m2=O(id=MEMBER,guild=self.g2,roles=[],bot=False)
        self.config={g:dict(ai_enabled=True,ai_shared_enabled=True,ai_shared_owner=str(OWNER),ai_shared_scope='all',ai_shared_daily='5') for g in [G1,G2]}
        self.bot=O(get_guild=lambda gid:{G1:self.g1,G2:self.g2}.get(gid),nexus_ai_config=lambda gid:self.config[gid],premium=Premium(Path(self.tmp.name)/'legacy.json'))
    def grant(self,k='ai_business',who=OWNER,guilds=(G1,G2)):
        d=c.load();key=c.grant(d,who,c.catalog(d)[k],1,guilds);c.save(d);return key
    def reserve(self,m=None):
        m=m or self.m1;return c.reserve_ai(self.bot,m.id,m.guild.id,member=m)
    def test_business_price_and_slots(self):
        p=c.catalog()['ai_business'];self.assertEqual((p['cents'],p['ai'],p['slots']),(3500,5000,5));self.assertTrue(p['months']);self.assertFalse(p.get('guild_rank'))
    def test_disabled_default_and_eligibility(self):
        self.assertIsNone(self.reserve());self.grant();self.config[G1]['ai_shared_enabled']=False;self.assertIsNone(self.reserve());self.assertIsNotNone(self.reserve(self.m2))
    def test_pool_not_duplicated(self):
        key=self.grant();a=self.reserve();b=self.reserve(self.m2);self.assertEqual(a[1],b[1]);self.assertEqual(c.load()['usage'][key+':0'],2);self.assertEqual(c.shared_summary(self.bot,self.g1)['remaining'],4998)
    def test_daily_limit_refund(self):
        self.grant();tickets=[self.reserve() for _ in range(5)];self.assertTrue(all(tickets));self.assertIsNone(self.reserve());c.refund_ai(tickets[-1]);self.assertIsNotNone(self.reserve());self.assertIsNone(self.reserve())
    def test_roles_and_membership(self):
        self.grant();self.config[G1].update(ai_shared_scope='roles',ai_shared_roles=[str(ROLE)]);self.assertIsNotNone(self.reserve());self.m1.roles=[];self.assertIsNone(self.reserve());self.assertIsNone(c.reserve_ai(self.bot,MEMBER,G1,member=self.m2))
    def test_owner_transfer_and_revocation(self):
        key=self.grant();self.g1.owner_id=MEMBER;self.assertIsNone(self.reserve());self.g1.owner_id=OWNER;d=c.load();d['grants'][key]['revoked']=True;c.save(d);self.assertIsNone(self.reserve())
    def test_expiry(self):
        key=self.grant();d=c.load();d['grants'][key]['expires']=time.time()-1;c.save(d);self.assertIsNone(self.reserve())
    def test_personal_priority_and_wallet_isolation(self):
        key=self.grant();personal=self.grant('ai_core',MEMBER,());t=self.reserve();self.assertEqual(t,('usage',personal+':0'));d=c.load();d['usage'][personal+':0']=120;d['usage'][key+':0']=5000;c.wallet(d,OWNER)['credits']=100;c.save(d);self.assertIsNone(self.reserve());self.assertEqual(c.load()['wallets'][str(OWNER)]['credits'],100)
    def test_bastion_needs_ai_plan(self):
        self.grant('server_i',guilds=(G1,));self.assertIsNone(self.reserve());self.grant('ai_core',guilds=());self.assertIsNotNone(self.reserve());self.assertIsNone(self.reserve(self.m2))
    def test_pack_and_legacy_linked(self):
        self.grant('pack_i',guilds=(G1,));self.assertIsNotNone(self.reserve());self.assertIsNone(self.reserve(self.m2));self.bot.premium.grant(OWNER,'eternity',30,OWNER);self.bot.premium.link(OWNER,G2);self.assertIsNotNone(self.reserve(self.m2))
    def test_review_not_shared_by_member(self):
        self.grant(guilds=(G1,));self.assertIsNone(c.reserve_ai(self.bot,MEMBER,G2,review=True));self.assertIsNotNone(c.reserve_ai(self.bot,MEMBER,G1,review=True))
    def test_patch_validation(self):
        self.assertEqual(validate_patch({'ai_shared_daily':'10','ai_shared_roles':[str(ROLE)]})['ai_shared_daily'],'10')
        for p in [{'ai_shared_daily':'5000'},{'ai_shared_scope':'any'},{'ai_shared_enabled':'true'},{'ai_shared_roles':['bad']},{'ai_shared_owner':str(MEMBER)}]:
            with self.assertRaises(ValueError):validate_patch(p)
