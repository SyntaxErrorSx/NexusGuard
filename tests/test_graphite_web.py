import unittest
from types import SimpleNamespace as O
from nexus_public_web import overview, unavailable, latency_ms
from nexus_web_translate import catalog, translated
from dashboard_fields import validate_patch


def guild(i, name, features=(), members=10, shard=0):
    return O(id=i,name=name,features=features,member_count=members,icon=None,shard_id=shard)


def client(guilds, **kw):
    return O(guilds=guilds,is_ready=lambda:True,is_closed=lambda:False,latency=.042,get_cog=lambda name:None,**kw)


class GraphiteTests(unittest.TestCase):
    def test_no_private_guilds_or_ids(self):
        bot=client([guild(1,'Public',['DISCOVERABLE']),guild(2,'Private'),guild(3,'Allowed'),guild(4,'Hidden',['DISCOVERABLE'])])
        d=overview(bot,{3:{'web_showcase_public':True},'4':{'web_showcase_public':False}},0)
        self.assertEqual([g['name'] for g in d['guilds']],['Allowed','Public'])
        self.assertEqual(d['servers'],4)
        self.assertEqual(d['members'],40)
        self.assertTrue(all(set(g)=={'name','icon','members'} for g in d['guilds']))
    def test_single_gateway_and_missing_counts(self):
        d=overview(client([guild(1,'Partial',members=None)]),{},0)
        self.assertEqual(len(d['shards']),1)
        self.assertEqual(d['shards'][0]['latency_ms'],42)
        self.assertFalse(d['members_complete'])
        self.assertFalse(d['shards'][0]['members_complete'])
    def test_multiple_real_shards(self):
        bot=client([guild(1,'A',shard=0),guild(2,'B',shard=2)],shards={0:O(is_closed=lambda:False,latency=.05),2:O(is_closed=lambda:True,latency=float('nan'))})
        d=overview(bot,{},0)
        self.assertEqual([r['id'] for r in d['shards']],[0,2]);self.assertFalse(d['online']);self.assertIsNone(d['shards'][1]['latency_ms'])
    def test_offline(self):
        d=overview(O(is_ready=lambda:False),{},0)
        self.assertEqual(d['guilds'],[]);self.assertIsNone(d['members']);self.assertFalse(d['online'])
    def test_service_configuration_not_external_health(self):
        b=client([],storage=O(enabled=True,ready=True,last_error=''),nexus_ai=O(enabled=True,providers={'x':O(key='private',model='m')}))
        states={s['name']:s['state'] for s in overview(b,{},0)['services']}
        self.assertEqual(states['Supabase'],'configured');self.assertEqual(states['Nexus AI'],'configured')
        self.assertNotIn('private',str(overview(b,{},0)))
    def test_bool_field(self):
        self.assertEqual(validate_patch({'web_showcase_public':True}),{'web_showcase_public':True})
        with self.assertRaises(ValueError):validate_patch({'web_showcase_public':'true'})
    def test_static_translation_catalog(self):
        c=catalog();self.assertIn('Comandos',c);self.assertIn('Cada herramienta, un solo bot.',c)
        self.assertFalse(any('https://' in p for p in c));self.assertIsNone(translated('es','Comandos'))
    def test_latency_nan(self):
        self.assertIsNone(latency_ms(float('nan')));self.assertIsNone(latency_ms(-1))

if __name__=='__main__':unittest.main()
