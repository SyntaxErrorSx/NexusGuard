"""Regression tests for per-notification, guild-scoped Discord role pings."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_social
S=test_social.S


class RoleMentionTests(unittest.TestCase):
    manage=test_social.ServiceTests.manage
    def setUp(self):
        test_social.ServiceTests.setUp(self)
        self.first=SimpleNamespace(id=123456789012345681,name='YouTube',mentionable=True)
        self.second=SimpleNamespace(id=123456789012345682,name='TikTok',mentionable=False)
        self.guild.roles=[SimpleNamespace(id=self.guild.id,name='@everyone',mentionable=True),self.first,self.second]
        self.a=str(self.first.id);self.b=str(self.second.id)

    def test_save_edit_remove_persist_and_keep_seen(self):
        res=self.manage(dict(self.payload,role_ids=[self.a,self.b,self.a]))
        item=res['items'][0]
        self.assertEqual(item['role_ids'],[self.a,self.b])
        self.assertEqual({r['id'] for r in res['roles']},{self.a,self.b})
        self.assertFalse(res['channels'][0]['can_mention_all_roles'])
        self.assertEqual(json.loads(self.service.filename.read_text())['123'][S.KEY][0]['role_ids'],[self.a,self.b])
        row=self.service.rows(123)[0];S.remember(row,['old'])
        self.manage(dict(self.payload,id=item['id'])) # legacy clients preserve selection
        self.assertEqual(self.service.rows(123)[0]['role_ids'],[self.a,self.b])
        self.manage(dict(self.payload,id=item['id'],role_ids=[]))
        row=self.service.rows(123)[0]
        self.assertEqual(row['seen'],['old']);self.assertTrue(row['initialized']);self.assertEqual(row['role_ids'],[])

    def test_reject_invalid_cross_guild_everyone_and_excess(self):
        for bad in ([str(self.guild.id)],['987654321098765432'],['@everyone'],[self.first.id],self.a,[self.a]*11,[{}],None):
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.manage(dict(self.payload,role_ids=bad))
        self.assertEqual(self.service.rows(123),[])

    def test_independent_platform_roles(self):
        self.manage(dict(self.payload,role_ids=[self.a]))
        self.manage(dict(self.payload,platform='tiktok',account='rss:https://rss.app/feeds/creator.xml',role_ids=[self.b]))
        self.assertEqual([x['role_ids'] for x in self.service.rows(123)],[[self.a],[self.b]])

    def test_permission_and_removed_role_at_delivery(self):
        row={'role_ids':[self.a,self.b,str(self.guild.id),'deleted',{}]}
        self.assertEqual(S.resolve_mention_roles(self.guild,self.channel,row),[self.first])
        self.channel.permissions_for=lambda _:SimpleNamespace(mention_everyone=True)
        self.assertEqual(S.resolve_mention_roles(self.guild,self.channel,row),[self.first,self.second])
        self.guild.roles.remove(self.first)
        self.assertEqual(S.resolve_mention_roles(self.guild,self.channel,row),[self.second])
        self.assertEqual(S.resolve_mention_roles(self.guild,self.channel,{}),[])


class PublishTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_platforms_only_configured_roles_in_content(self):
        role=SimpleNamespace(id=123456789012345681,name='Video',mentionable=True)
        gid=123456789012345680
        guild=SimpleNamespace(id=gid,me=object(),roles=[role,SimpleNamespace(id=gid,mentionable=True)])
        channel=S.discord.TextChannel();channel.id=123456789012345689;channel.guild=guild
        channel.permissions_for=lambda _:SimpleNamespace(view_channel=True,send_messages=True,embed_links=True,attach_files=True,mention_everyone=False)
        channel.send=AsyncMock();guild.get_channel=lambda _:channel
        service=S.Social(None,None,None,None,None)
        class AllowedMentions:
            def __init__(self,**kw):self.kw=kw
            @classmethod
            def none(cls):return cls(everyone=False,users=False,roles=False,replied_user=False)
        with patch.object(S.discord,'AllowedMentions',AllowedMentions,create=True),patch.object(S,'rank_for',return_value=0),patch.object(S,'create_notice',return_value=('embed','view')):
            for platform in S.PLATFORMS:
                with self.subTest(platform=platform):
                    row={'channel':str(channel.id),'platform':platform,'style':{},'role_ids':[str(role.id),str(gid)]}
                    await service.publish(guild,row,{'title':'@everyone <@123>'})
                    args=channel.send.await_args.kwargs
                    self.assertEqual(args['content'],f'<@&{role.id}>')
                    self.assertEqual(args['allowed_mentions'].kw,dict(everyone=False,users=False,roles=[role],replied_user=False))
            await service.publish(guild,{'channel':str(channel.id),'platform':'youtube','style':{}},{})
            args=channel.send.await_args.kwargs
            self.assertIsNone(args['content']);self.assertFalse(args['allowed_mentions'].kw['roles'])
