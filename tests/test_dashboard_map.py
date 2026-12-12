import unittest,tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
import discord
from nexus_dashboard_overview import module_map,news_action,audit_permissions,remove_permission,RISK
from nexus_storage import table_for

class Role:
    def __init__(self,id,name,position,**perms):
        self.id=id;self.name=name;self.position=position;self.permissions=discord.Permissions(**perms);self.managed=False;self.edit=AsyncMock()
    def is_default(self):return self.id==1
    def __lt__(self,other):return self.position<other.position
    def __ge__(self,other):return self.position>=other.position

class TestMap(unittest.IsolatedAsyncioTestCase):
    def test_real_flags_and_config_only(self):
        d=module_map({'anti_alts':True,'anti_scam':False,'captcha':False,'raid_mode':True,'v14':{'levels':{'enabled':True}}},staff=True,sections=['seguridad','verificacion'],defense={'nuke_enabled':False,'raid_auto':False})
        items={r['label']:r for g in d['groups'] for r in g['items']}
        self.assertEqual(items['AntiAlts']['state'],'on');self.assertEqual(items['Anti-Raid']['state'],'off');self.assertEqual(items['Niveles y XP']['state'],'on');self.assertEqual(items['Tickets']['state'],'settings')
        self.assertEqual(d['total'],sum(r['state']!='settings' for r in items.values()));self.assertEqual(d['active'],sum(r['state']=='on' for r in items.values()))
    def test_delegated_map(self):
        d=module_map({},sections=['bienvenida','ia']);targets={r['target'] for g in d['groups'] for r in g['items']};self.assertEqual(targets,{'bienvenida','ia'});self.assertIsNone(d['score'])
    def test_news_owner_and_storage(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'news.json';payload={'action':'publish','title':'Release','body':'<script>example</script>','version':'15'}
            with self.assertRaises(PermissionError):news_action(3,payload,[2],p)
            self.assertFalse(p.exists());created=news_action(2,payload,[2],p);self.assertTrue(created['owner']);self.assertEqual(news_action(3,None,[2],p)['items'][0]['title'],'Release')
            with self.assertRaises(PermissionError):news_action(3,{'action':'delete','id':created['items'][0]['id']},[2],p)
            self.assertEqual(news_action(2,{'action':'delete','id':created['items'][0]['id']},[2],p)['items'],[])
            with self.assertRaises(ValueError):news_action(2,{**payload,'body':'x'*4001},[2],p)
        self.assertEqual(table_for('ng_dashboard_news.json'),'ng_community')
    def guild(self):
        e=Role(1,'@everyone',0,mention_everyone=True,manage_channels=True);r=Role(2,'Staff',1,manage_roles=True);top=Role(3,'NexusGuard',2,administrator=True);top.managed=True
        me=NS(top_role=top,roles=[e,top],guild_permissions=discord.Permissions.all())
        c=NS(name='general',overwrites={e:discord.PermissionOverwrite(mention_everyone=True)},permissions_for=lambda _:NS(view_channel=True))
        g=NS(owner_id=11,roles=[e,r,top],default_role=e,me=me,channels=[c],get_role=lambda x:next((k for k in [e,r,top] if k.id==x),None),fetch_roles=AsyncMock(return_value=[e,r,top]))
        return g,e,r,top
    def test_audit_detects_actual_risks(self):
        g,e,r,t=self.guild();d=audit_permissions(g,NS(id=11),{'captcha_pending_role':'3'});self.assertEqual(d['roles'],3);self.assertEqual(d['channels'],1);self.assertGreaterEqual(d['urgent'],2);self.assertTrue(any(x['kind']=='channel' for x in d['findings']));self.assertTrue(any(x['fixable'] for x in d['findings'] if x['kind']=='role'));self.assertFalse(any(x.get('fixable') for x in audit_permissions(g,NS(id=12),{})['findings']))
        self.assertTrue(set(RISK)<=set(discord.Permissions.VALID_FLAGS))
    async def test_removal_only_owner_and_single_bit(self):
        g,e,r,t=self.guild();p={'action':'remove','role_id':'1','permission':'mention_everyone','expected':str(e.permissions.value)}
        with self.assertRaises(PermissionError):await remove_permission(g,NS(id=12),p)
        with self.assertRaises(ValueError):await remove_permission(g,NS(id=11),{**p,'expected':'0'})
        with self.assertRaises(PermissionError):await remove_permission(g,NS(id=11),{**p,'role_id':'3'})
        self.assertTrue((await remove_permission(g,NS(id=11),p))['removed']);new=e.edit.await_args.kwargs['permissions'];self.assertFalse(new.mention_everyone);self.assertTrue(new.manage_channels)
    def test_routes_and_csrf(self):
        import dashboard
        u={'profile':{'id':'11'},'csrf':'token'}
        gid='123456789012345678'
        with dashboard.app.test_client() as client,patch.object(dashboard,'require_guild',return_value=u),patch.object(dashboard,'bridge',return_value={'items':[]}) as bridge,patch('config.OWNER_IDS',[11]):
            self.assertEqual(client.get('/api/dashboard-news/'+gid).status_code,200)
            self.assertEqual(client.post('/api/dashboard-news/'+gid,json={'action':'publish'}).status_code,403)
            self.assertEqual(client.post('/api/dashboard-news/'+gid,json={'action':'publish'},headers={'X-CSRF-Token':'token'}).status_code,200)
            self.assertEqual(client.post('/api/permission-audit/'+gid,json={}).status_code,403)
            self.assertEqual(client.post('/api/permission-audit/'+gid,json={},headers={'X-CSRF-Token':'token'}).status_code,200)
            self.assertEqual(bridge.call_args.args[0],'permission_audit')
            u['profile']['id']='12';self.assertEqual(client.post('/api/dashboard-news/'+gid,json={},headers={'X-CSRF-Token':'token'}).status_code,403)

if __name__=='__main__':unittest.main()
