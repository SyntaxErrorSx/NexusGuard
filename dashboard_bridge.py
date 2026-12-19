"""Runs on Discord's event loop; Flask never writes bot state directly."""
from copy import deepcopy
import time
from nexus_public_web import overview
from dashboard_fields import FIELDS,validate_patch
from nexus_welcome_links import CHANNEL_KEYS as WELCOME_LINK_CHANNELS
from nexus_storage import atomic_json
from nexus_privacy import staff_allowed, private_info, public_command, global_data
from nexus_embed_studio import assets_for,validate_style,editable_path,BANNERS
from nexus_audit_logs import CHANNEL_KEYS as LOG_CHANNELS, KEYS as LOG_KEYS, effective as log_effective, validate_channels as validate_log_channels, configured_notice as log_configured_notice

def make_handler(bot,get_cfg,all_cfg,filename,invalidate,persist,audit=None):
    started=time.monotonic()
    async def handler(action,**kw):
        if action=='owner_voice_channels':
            import config
            if kw.get('uid') not in config.OWNER_IDS: raise PermissionError('Solo el propietario del bot.')
            from nexus_owner_voice import list_channels, create_channel, refresh
            payload=kw.get('payload') or {}
            if payload.get('action')=='list':
                await refresh(bot)
                return {'channels':list_channels()}
            if payload.get('action')=='create': return {'channel':await create_channel(bot,kw['uid'],payload.get('guild_id'),payload.get('label'))}
            raise ValueError('Acción de canal de voz inválida.')
        if action=='owner_partner_approve':
            import config, discord
            if kw.get('uid') not in config.OWNER_IDS:raise PermissionError('Solo el propietario del bot.')
            partner=kw.get('partner') or {};gid=partner.get('guild_id');target=partner.get('user_id')
            if not gid or not target:return {'role_assigned':False,'dm_sent':False,'reason':'No se indicó servidor.'}
            guild=bot.get_guild(int(gid))
            if guild is None:return {'role_assigned':False,'dm_sent':False,'reason':'El bot no está en el servidor indicado.'}
            try:
                member=await guild.fetch_member(int(target))
                role=discord.utils.get(guild.roles,name='Nexus Partner')
                if role is None:role=await guild.create_role(name='Nexus Partner',colour=discord.Colour.from_rgb(226,190,92),reason='Partner aprobado desde NexusGuard Owner Studio')
                await member.add_roles(role,reason='Partner aprobado por NexusGuard')
                dm=True
                try:await member.send(embed=discord.Embed(title='Solicitud Partner aprobada',description='Tu proyecto ha sido aceptado en Nexus Partner Network. Gracias por colaborar con NexusGuard.',colour=0xE2BE5C))
                except discord.HTTPException:dm=False
                return {'role_assigned':True,'dm_sent':dm,'role_id':str(role.id)}
            except (discord.NotFound,discord.Forbidden,discord.HTTPException) as exc:
                return {'role_assigned':False,'dm_sent':False,'reason':type(exc).__name__}
        if action=='save' and isinstance(kw.get('patch'),dict) and 'ai_provider' in kw['patch']:
            raise PermissionError('El proveedor solo se configura globalmente desde Owner Studio.')
        if not bot.is_ready() or not getattr(bot,'nexus_initialized',False): raise RuntimeError('Bot no listo')
        if action=='owner_panel':
            from nexus_owner_panel import require_owner, start, status, execute, operations_status, set_join_mode, set_bot_join_mode, set_premium_status_format, premium_status_format, emoji_catalog, expiry_notice_status, expiry_notice_save
            require_owner(kw['uid'])
            payload=kw.get('payload') or {}
            if payload.get('action')=='status':return status(bot)
            if payload.get('action') in ('community_status','community_set'):
                from nexus_community_plus import global_status,global_save
                return global_status(bot) if payload['action']=='community_status' else await global_save(bot,kw['uid'],payload)
            if payload.get('action')=='provider_status':return bot.nexus_ai.provider_status()
            if payload.get('action')=='join_mode_set':return set_join_mode(bot,kw['uid'],payload.get('mode'))
            if payload.get('action')=='bot_join_mode_set':return set_bot_join_mode(bot,kw['uid'],payload.get('mode'))
            if payload.get('action')=='premium_status_format_set':return set_premium_status_format(kw['uid'],payload.get('format'))
            if payload.get('action')=='premium_status_format_status':return premium_status_format(kw['uid'])
            if payload.get('action')=='emoji_status':return emoji_catalog(bot,kw['uid'])
            if payload.get('action')=='expiry_notice_status':return expiry_notice_status(kw['uid'])
            if payload.get('action')=='expiry_notice_save':return expiry_notice_save(kw['uid'],payload.get('message'),payload.get('format'))
            if payload.get('action')=='provider_set':return await bot.nexus_ai.set_global_provider(bot,kw['uid'],payload.get('provider'))
            if payload.get('action')=='broadcast':return start(bot,kw['uid'],payload)
            if payload.get('action')=='operations_status':return operations_status(bot)
            return await execute(bot,kw['uid'],payload)
        if action=='payments':
            from nexus_payments import action as payments_action
            return await payments_action(bot,kw['uid'],kw['payload'])
        if action=='commerce':
            from nexus_commerce import action as commerce_action
            return await commerce_action(bot,kw['uid'],kw.get('payload'))
        if action=='commerce_checkout':
            from nexus_commerce import load,save
            import asyncio
            from nexus_checkout import create
            row=load()['orders'].get(kw.get('id'))
            if not row or row['buyer']!=str(kw['uid']) or row['method']!='stripe' or row['status']!='pending':raise PermissionError()
            data=await asyncio.to_thread(create,row)
            d=load();d['orders'][row['id']]['session']=data['session'];save(d)
            return data
        if action=='commerce_webhook':
            from nexus_checkout import fulfill
            return fulfill(kw['event'])
        if action=='v142_global':
            import config, asyncio, discord
            from nexus_v142_guard import global_action, global_rows, remember_global_user, apply_existing
            uid=kw['uid'];payload=kw.get('payload') or {}
            from nexus_owner_extras import global_ban_operators
            if uid not in global_ban_operators():raise PermissionError('No tienes permiso para gestionar el ban global.')
            if not isinstance(payload,dict):raise ValueError('Solicitud inválida')
            op=payload.get('action')
            if op=='resolve':
                target=payload.get('id')
                if not isinstance(target,str) or target not in global_rows():raise ValueError('Usuario no registrado.')
                from nexus_rate_limits import DISCORD_COOLDOWN
                if DISCORD_COOLDOWN.remaining():raise ValueError('Discord está limitado temporalmente. Intenta más tarde.')
                user=bot.get_user(int(target))
                if user is None:
                    try:user=await asyncio.wait_for(bot.fetch_user(int(target)),timeout=7)
                    except (discord.HTTPException,asyncio.TimeoutError):raise ValueError('Discord no devolvió el usuario. Se conserva su ID y ban.') from None
                changed=remember_global_user(user)
                result={'rows':list(global_rows().values()),'changed':[target] if changed else []}
            else:
                result=global_action(uid,payload,global_ban_operators(),bot.user.id)
                if op in ('ban','ban_many'):
                    targets=result['changed']
                    for target in targets:
                        user=bot.get_user(int(target))
                        if user:remember_global_user(user)
                    async def scan():
                        from nexus_rate_limits import DISCORD_COOLDOWN
                        for target in targets:
                            # Removal while a scan is queued stops enforcement for that ID.
                            if target not in global_rows():continue
                            if not DISCORD_COOLDOWN.remaining() and not global_rows()[target].get('username'):
                                try:
                                    user=bot.get_user(int(target)) or await asyncio.wait_for(bot.fetch_user(int(target)),timeout=5)
                                    remember_global_user(user)
                                except (discord.HTTPException,asyncio.TimeoutError,ValueError,OSError):pass
                            if target in global_rows():await apply_existing(bot,int(target))
                            await asyncio.sleep(.5)
                    if targets:asyncio.create_task(scan())
                    result['scan_started']=bool(targets)
                    result['rows']=list(global_rows().values())
            storage=getattr(bot,'storage',None)
            result['cloud_enabled']=bool(getattr(storage,'enabled',False))
            if result.get('changed') and result['cloud_enabled']:
                # Use the same serialized checkpoint as the existing periodic sync.
                result['cloud_saved']=bool(await persist())
            else:result['cloud_saved']=False
            return result
        if action=='v14_identity':
            from nexus_v14 import save_identity
            return save_identity(kw['uid'],kw['platform'],kw['identity'])
        if action=='v14_personal':
            from nexus_v14 import personal_action
            return await personal_action(bot,kw['uid'],kw.get('payload'))
        if action=='premium_request':
            from nexus_v12 import request_plan
            return await request_plan(bot,kw['uid'],kw.get('plan'))
        if action in {'premium_me','premium_role','premium_lookup','premium_grant','premium_revoke','premium_annual','premium_annual_revoke'}:
            from config import OWNER_IDS
            premium=bot.premium; uid=kw['uid']; manager=uid in OWNER_IDS
            if action=='premium_me':
                from nexus_premium_features import annual_memberships
                return dict(premium.snapshot(uid),manager=manager,annual_memberships=annual_memberships(bot,uid))
            if action=='premium_role':
                from nexus_premium import snow
                import discord
                gid=int(snow(kw.get('guild'))); guild=bot.get_guild(gid)
                if not guild: raise LookupError()
                try: member=await guild.fetch_member(uid); role=await premium.role(guild,member)
                except (discord.NotFound,discord.Forbidden): raise PermissionError() from None
                except discord.HTTPException: raise RuntimeError('Discord no disponible') from None
                return dict(premium.snapshot(uid),role=role.name)
            if not manager: raise PermissionError()
            target=kw.get('target')
            from nexus_premium import snow
            snow(target)
            if action=='premium_lookup': return premium.snapshot(target)
            if action=='premium_annual_revoke':
                from nexus_premium_features import revoke_annual
                return revoke_annual(target,uid)
            if action=='premium_annual':
                from nexus_premium_features import grant_annual
                if not bot.get_guild(int(snow(target))):raise LookupError()
                return grant_annual(target,kw.get('plan'),uid)
            if action=='premium_grant':
                result=premium.grant(target,kw.get('plan'),kw.get('days'),uid)
                from nexus_premium_features import auto_vip
                vip=await auto_vip(bot,target,kw.get('guild'))
                result=dict(premium.snapshot(target),vip=vip)
            elif action=='premium_revoke': result=premium.revoke(target,uid)
            else: raise ValueError('Acción inválida')
            result['saved']=True; result['cloud_pending']=bool(getattr(bot.storage,'enabled',False)); return result
        if action=='public_overview': return overview(bot,all_cfg(),started)
        if action=='status':
            import datetime
            online=bool(bot.is_ready())
            latency=round(bot.latency*1000) if bot.latency==bot.latency and bot.latency>=0 else None
            grouped={}
            for guild in bot.guilds:
                sid=getattr(guild,'shard_id',0) or 0
                row=grouped.setdefault(sid,{'id':sid,'online':online,'latency_ms':latency,'servers':0,'members':0,'members_complete':True})
                row['servers']+=1
                if guild.member_count is None: row['members_complete']=False
                else: row['members']+=guild.member_count
            if not grouped: grouped[0]={'id':0,'online':online,'latency_ms':latency,'servers':0,'members':0,'members_complete':True}
            storage=getattr(bot,'storage',None)
            services=[{'name':'Discord Gateway','state':'online' if online else 'unavailable','latency_ms':latency},
                      {'name':'Dashboard API','state':'online'},
                      {'name':'Almacenamiento','state':'online' if getattr(storage,'ready',False) else 'local'}]
            return {'online':online,'servers':len(bot.guilds),'members':sum(g.member_count or 0 for g in bot.guilds),'latency_ms':latency,
                    'members_complete':all(g.member_count is not None for g in bot.guilds),'shards':list(grouped.values()),'services':services,
                    'uptime_seconds':max(0,int(time.monotonic()-started)),'updated':datetime.datetime.now(datetime.timezone.utc).isoformat()}
        from discord import app_commands
        from nexus_routes import GLOBAL_ONLY
        def command_info(c):
            params=[{'name':p.name,'required':p.required,'description':p.description,'choices':[str(ch.name) for ch in getattr(p,'choices',[]) or []]} for p in c.parameters]
            return {'name':c.qualified_name,'description':c.description,'category':c.qualified_name.split()[0] if ' ' in c.qualified_name else 'general','parameters':params,'owner_only':c.qualified_name in {'antinukelogs','bot nexus-unido-en','ajustes premium darbits','ajustes premium darpack','ajustes premium revocarproducto'} or c.name in GLOBAL_ONLY or global_data(c.qualified_name),'admin_only':c.name=='nivelset' or c.qualified_name.startswith('bot ') or private_info(c.qualified_name) or c.name in {'ban','unban','kick','mute','unmute','timeout','untimeout','antibots','allowbot','denybot','antibots_allow','antibots_deny'},'public':public_command(c.qualified_name),'premium':__import__('nexus_premium').plan_for(c.qualified_name),'premium_admin':c.qualified_name in {'ajustes premium activar','ajustes premium revocar','ajustes premium anual','ajustes premium anual-revocar'}}
        def commands_list():
            return [c for c in sorted(bot.tree.walk_commands(),key=lambda c:c.qualified_name) if isinstance(c,app_commands.Command)]
        if action=='commands':
            documented={'seguridad antibots','seguridad antiscam','seguridad antiscam_accion','seguridad antiraid','bot antiraid-auto','bot antinuke','bot antinuke-premium','bot antiraid-premium'}
            return [dict(command_info(c),admin_only=True) if c.qualified_name in documented else command_info(c) for c in commands_list() if public_command(c.qualified_name) or c.qualified_name in documented]
        if action=='delegated_guilds':
            from nexus_delegation import discovery
            return discovery(kw['uid'])
        if action=='verification_activity':
            from nexus_verification_panel import activity_action
            return await activity_action(bot.verification_service,kw['uid'],kw['instance_id'],kw['step'],kw.get('challenge',''))
        if action=='guilds': return {str(g.id):{'members':g.member_count} for g in bot.guilds}
        gid=kw['gid']; guild=bot.get_guild(gid)
        if not guild: raise LookupError('Servidor no conectado')
        # The session identifies the user; live Discord membership and permissions
        # authorize every operation, including reads and mutations. No OAuth guild-list dependency.
        import discord
        from nexus_rate_limits import DISCORD_COOLDOWN, retry_after
        if DISCORD_COOLDOWN.remaining():raise RuntimeError('Discord no disponible')
        try: member=await guild.fetch_member(kw['uid'])
        except (discord.NotFound,discord.Forbidden): raise PermissionError() from None
        except discord.HTTPException as exc:
            if exc.status==429:DISCORD_COOLDOWN.block(retry_after(getattr(exc,'response',None)))
            import logging
            logging.getLogger(__name__).warning('Dashboard membership: Discord HTTP %s (code %s)',exc.status,exc.code)
            raise RuntimeError('Discord no disponible') from None
        except (OSError,TimeoutError): raise RuntimeError('Discord no disponible') from None
        from nexus_delegation import access,policy,change,SAFE_SETTINGS,can_publish_community
        access_level=access(guild,member)
        if action=='event_studio':
            from nexus_event_studio import action as event_action,owner as event_owner
            if not access_level and not event_owner(member.id):raise PermissionError()
            return await event_action(bot,guild,member,kw.get('payload'))
        if not access_level: raise PermissionError()
        if action=='member_card_preview':
            from nexus_member_cards import preview_patch,preview_member_card
            from nexus_embed_studio import policy as embed_policy
            from config import OWNER_IDS
            import base64
            if access_level=='delegated':raise PermissionError('Solo administradores y gestores del servidor pueden editar tarjetas.')
            import asyncio
            kind,returning,patch=await asyncio.to_thread(preview_patch,kw.get('payload'))
            event='evento bienvenida' if kind=='welcome' else 'evento despedida' if kind=='goodbye' else 'evento bienvenida dm'
            if embed_policy().get(event,{}).get('locked') and member.id not in OWNER_IDS:
                raise PermissionError('Personalización bloqueada por Nexus Studios.')
            raw=await preview_member_card(member,{**get_cfg(gid),**patch},kind,returning)
            if not raw:raise RuntimeError('No se pudo generar la vista previa.')
            return {'image':base64.b64encode(raw).decode('ascii'),'mime':'gif' if raw.startswith(b'GIF') else 'png'}
        showcase_allowed=can_publish_community(guild,member,access_level)
        if action=='control_center':
            from nexus_control_center import manage
            def save_control():
                atomic_json(filename,{str(k):v for k,v in all_cfg().items()});invalidate(gid)
            return await manage(bot,guild,member,get_cfg(gid),kw.get('payload'),save_control,getattr(bot,'audit_legacy_channel',lambda _:None)(gid))
        if action in {'defense','v142_guard','permission_audit'} and kw.get('payload') is not None:
            from nexus_control_center import security_allowed
            if not security_allowed(member,guild,get_cfg(gid)):raise PermissionError('Este módulo está reservado a la lista de confianza.')
        if action=='dashboard_news':
            from config import OWNER_IDS
            from nexus_dashboard_overview import news_action
            result=news_action(member.id,kw.get('payload'),OWNER_IDS)
            if (kw.get('payload') or {}).get('action')=='publish' and result['items'][0].get('broadcast'):
                from nexus_control_center import publish_news_notice
                import asyncio
                asyncio.create_task(publish_news_notice(bot,get_cfg,result['items'][0]))
            return result
        if action=='permission_audit':
            if not staff_allowed(member,guild):raise PermissionError()
            from nexus_dashboard_overview import audit_permissions,remove_permission
            if kw.get('payload') is not None:return await remove_permission(guild,member,kw['payload'])
            try: roles=await guild.fetch_roles()
            except discord.HTTPException as exc:
                if exc.status==429:DISCORD_COOLDOWN.block(retry_after(getattr(exc,'response',None)))
                raise RuntimeError('No se pudo consultar Discord.') from None
            return audit_permissions(guild,member,get_cfg(gid),roles, getattr(bot,'audit_legacy_channel',lambda _:None)(gid))
        if action=='v142_guard':
            from nexus_v142_guard import scam_config,change_config
            if not staff_allowed(member,guild):raise PermissionError()
            old=get_cfg(gid);patch=deepcopy(old);change_config(patch,kw.get('payload'))
            if kw['payload'].get('action')!='list':
                try:atomic_json(filename,{str(k):patch if k==gid or str(k)==str(gid) else v for k,v in all_cfg().items()})
                except OSError:raise RuntimeError('No se pudo guardar') from None
                before=scam_config(old);old.update(patch);invalidate(gid)
                after=scam_config(old)
                changes=[label+(': activado' if after[key] else ': desactivado') for key,label in [('enabled','AntiScam'),('credential','ProtectUser'),('generic','Claves genéricas'),('uuid','UUID'),('image_bait','Cebo con imagen'),('image_bait_sanction','Sanción de cebo con imagen'),('suffix_sanction','Sanción de dominios bloqueados')] if before[key]!=after[key]]
                if before['scam_action']!=after['scam_action']:changes.append('Acción AntiScam: '+before['scam_action']+' → '+after['scam_action'])
                if before['scam_timeout_hours']!=after['scam_timeout_hours']:changes.append(f"Timeout AntiScam: {before['scam_timeout_hours']} → {after['scam_timeout_hours']} horas")
                from nexus_v12 import audit_web
                await audit_web(bot,guild,member,'ProtectUser & AntiScam · '+('; '.join(changes) or 'Reglas actualizadas'))
            return scam_config(old)
        if action=='v14_manage':
            from nexus_v14 import manage
            return await manage(bot,guild,member,kw.get('payload'),[command_info(c) for c in commands_list()])
        if action=='v12_manage':
            from nexus_v12 import manage
            return await manage(bot,guild,member,kw.get('payload'))
        if action=='social_oauth':
            return await bot.social.oauth_action(guild,member,kw.get('payload'))
        if action=='social':
            if not staff_allowed(member,guild):raise PermissionError('Solo administradores del servidor.')
            payload=kw.get('payload')
            if isinstance(payload,dict) and payload.get('action') in ('list','save'):
                await bot.social.load_connections(guild)
            return bot.social.manage(guild,member,payload)
        if action=='defense':
            if not staff_allowed(member,guild): raise PermissionError()
            payload=kw.get('payload'); service=bot.defense
            if not isinstance(payload,dict): raise ValueError('Solicitud inválida.')
            op=payload.get('action')
            if op=='status' and set(payload)=={'action'}:
                return service.snapshot(guild)
            if op=='settings' and set(payload)=={'action','patch'}:
                result=service.change(guild,member,payload['patch'])
                if 'nuke_enabled' in payload['patch'] or 'nuke_premium' in payload['patch']:
                    import asyncio
                    asyncio.create_task(service.audit(guild,member,'AntiNuke',result['nuke_active']))
                return result
            if op=='legacy_reset' and set(payload)=={'action'}:
                return service.clear_legacy(guild,member)
            if op=='raid' and set(payload)=={'action','enabled'} and type(payload['enabled']) is bool:
                service.start(guild,member,payload['enabled'])
                return service.snapshot(guild)
            raise ValueError('Solicitud de defensa inválida.')
        if action=='premium_features':
            from nexus_premium_features import manage
            return await manage(bot,guild,member,kw.get('payload'))
        if action in {'access_list','access_change'}:
            if member.id!=guild.owner_id: raise PermissionError()
            def access_snapshot(p):
                ids=set(p['admins'])|set(p['excluded'])
                members={str(m.id):m for m in getattr(guild,'members',()) if not getattr(m,'bot',False) and m.id!=guild.owner_id}
                rows=sorted(members.values(),key=lambda m:(m.display_name.casefold(),m.id))[:250]
                for uid in ids:
                    m=members.get(uid)
                    if m and m not in rows:rows.append(m)
                return {**p,'members':[{'id':str(m.id),'name':m.display_name,'username':m.name} for m in rows]}
            if action=='access_list':return access_snapshot(policy(gid))
            payload=kw.get('payload')
            if not isinstance(payload,dict) or set(payload)!={'action','target'}:raise ValueError('Solicitud inválida / Invalid request.')
            if payload['action']=='add':
                from nexus_premium import snow
                try: target=await guild.fetch_member(int(snow(payload['target'])))
                except discord.NotFound:raise ValueError('El usuario debe pertenecer al servidor / User must be a member.') from None
                if getattr(target,'bot',False):raise ValueError('No puedes delegar a bots / Cannot delegate to bots.')
            return dict(access_snapshot(change(gid,payload['target'],payload['action'],guild.owner_id)),saved=True,cloud_pending=bool(getattr(bot.storage,'enabled',False)))
        channels=[{'id':str(c.id),'name':c.name} for c in guild.text_channels if guild.me and c.permissions_for(guild.me).send_messages and c.permissions_for(guild.me).view_channel and c.permissions_for(member).view_channel]
        link_channels=[{'id':str(c.id),'name':c.name} for c in guild.text_channels if guild.me and c.permissions_for(guild.me).view_channel and c.permissions_for(member).view_channel]
        cfg=get_cfg(gid)
        if action=='native_automod':
            from nexus_native_automod import manage
            return await manage(bot,guild,member,kw.get('payload'))
        if action=='games_publish':
            if not staff_allowed(member,guild):raise PermissionError()
            from nexus_minigames import publish_panel
            return await publish_panel(bot,guild,member,cfg)
        if action=='selfroles_publish':
            if not staff_allowed(member,guild):raise PermissionError()
            return await bot.nexus_community_access.publish(guild,member)
        if action=='verification_publish':
            if not staff_allowed(member,guild):raise PermissionError()
            return await bot.verification_service.publish(guild,member)
        if action in {'moderation_list','moderation_action','moderation_history'}:
            from nexus_moderation import list_members,perform,row
            from nexus_ui import set_style_context
            if not staff_allowed(member,guild): raise PermissionError()
            if action=='moderation_history':
                from nexus_storage import read_json
                rows=read_json('logs/audit_'+str(gid)+'.json',[])
                return {'rows':list(reversed(rows[-50:])) if isinstance(rows,list) else []}
            if action=='moderation_list':
                try: return await list_members(guild,member,kw.get('mode','members'),kw.get('query',''),kw.get('after'))
                except discord.Forbidden: raise PermissionError() from None
                except discord.HTTPException: raise RuntimeError('No se pudo consultar Discord.') from None
            payload=kw.get('payload')
            if not isinstance(payload,dict) or set(payload)!={'action','id','reason','minutes'}: raise ValueError('Solicitud inválida.')
            target=await perform(guild,member,payload['action'],payload['id'],payload['reason'],payload['minutes'])
            if audit:
                set_style_context(bot,guild)
                try: await audit(guild,'Moderación web · '+payload['action'],f'Usuario: {target.id} · Staff: {member.id}\nMotivo: {payload["reason"]}',miembro=target)
                except Exception: return {'ok':True,'audit_warning':True,'target':row(target)}
            return {'ok':True,'target':row(target)}
        if action=='guild_commands':
            return [dict(command_info(c),disabled=c.qualified_name in bot.v12_get_cfg(gid).get('v14',{}).get('disabled',[])) for c in commands_list() if (staff_allowed(member,guild) or public_command(c.qualified_name)) and (c.qualified_name not in {'ajustes premium activar','ajustes premium revocar','ajustes premium anual','ajustes premium anual-revocar'} or getattr(bot,'premium_manager',lambda _:False)(member.id))]
        if action in {'embed_studio','embed_save','embed_publish','embed_global'}:
            if not staff_allowed(member,guild) and not (access_level=='delegated' and action in {'embed_studio','embed_save'}): raise PermissionError()
            emojis,stickers=assets_for(bot,guild)
            paths=[c.qualified_name for c in commands_list() if editable_path(c)]
            from nexus_embed_studio import policy,global_update
            owner=member.id in __import__('config').OWNER_IDS
            # Automatic events use the separate, subscription-gated editor. Votes are command responses.
            paths=sorted(set(paths)|{'evento votos'})
            def studio_snapshot():
                return {'paths':paths,'owner':owner,'locked_paths':[k for k,v in policy().items() if v.get('locked')],'global_styles':{k:v.get('style',{}) for k,v in policy().items()} if owner else {},'styles':deepcopy(cfg.get('embed_styles',{})),'emojis':emojis,'stickers':stickers,'banners':list(BANNERS),'channels':channels}
            if action=='embed_studio': return studio_snapshot()
            if action=='embed_global':
                if not owner:raise PermissionError('Solo el propietario global del bot.')
                path=kw.get('path');locked=kw.get('locked');payload=kw.get('style')
                if path not in paths or type(locked) is not bool:raise ValueError('Política inválida.')
                style=validate_style(payload,emojis,stickers)
                global_update(path,style,locked,gid)
                return dict(studio_snapshot(),saved=True,cloud_pending=bool(getattr(bot.storage,'enabled',False)))
            if action=='embed_save':
                path=kw.get('path'); payload=kw.get('style')
                if path not in paths: raise ValueError('Comando no compatible.')
                if policy().get(path,{}).get('locked') and not owner:raise PermissionError('Personalización bloqueada por Nexus Studios.')
                style=validate_style(payload,emojis,stickers)
                old=deepcopy(cfg.get('embed_styles',{})); new=deepcopy(old)
                if style: new[path]=style
                else: new.pop(path,None)
                cfg['embed_styles']=new
                try: atomic_json(filename,{str(k):v for k,v in all_cfg().items()})
                except OSError:
                    cfg['embed_styles']=old; raise RuntimeError('No se pudo guardar') from None
                invalidate(gid)
                return dict(studio_snapshot(),saved=True,cloud_pending=bool(getattr(bot.storage,'enabled',False)))
            # Publication is separate from command responses: actual stickers only on regular messages.
            from nexus_ui import banner,set_style_context,apply_default_branding
            from nexus_embed_studio import apply_style
            from nexus_ui import NexusEmbed
            set_style_context(bot,guild)
            payload=kw.get('payload')
            if not isinstance(payload,dict) or set(payload)!={'channel','title','body','style'}: raise ValueError('Publicación inválida.')
            title,body=payload['title'],payload['body']
            if not isinstance(title,str) or not 1<=len(title.strip())<=180 or not isinstance(body,str) or not 1<=len(body.strip())<=3500: raise ValueError('Título o descripción inválidos.')
            style=validate_style(payload['style'],emojis,stickers)
            cid=payload['channel']; channel=next((c for c in guild.text_channels if str(c.id)==cid),None)
            if not channel or not guild.me: raise ValueError('Canal inválido.')
            bp=channel.permissions_for(guild.me); up=channel.permissions_for(member)
            if not (bp.view_channel and bp.send_messages and bp.embed_links and up.view_channel and up.send_messages): raise PermissionError()
            if (style.get('banner') or style.get('banner_upload')) and not bp.attach_files: raise ValueError('El bot necesita permiso para adjuntar archivos.')
            e=NexusEmbed(title=title,description=body,color=0xD4AF60)
            # No dynamic command context here; preserve plain user-authored Markdown.
            e.title=title; e.description=body
            e.set_author(name='NEXUSGUARD / EMBED STUDIO')
            apply_default_branding(e)
            apply_style(e,bot,guild,'custom',dict(style,sticker=''))
            options=banner(e,style['banner']) if style.get('banner') and not (style.get('banner_upload') or style.get('banner_url')) else {}
            if style.get('banner_upload'):
                from nexus_embed_studio import uploaded_banner
                options=uploaded_banner(e,style['banner_upload'])
            elif style.get('banner_url'):e.set_image(url=style['banner_url'])
            sticker=next((st for st in guild.stickers if str(st.id)==style.get('sticker') and st.available),None)
            if sticker: options['stickers']=[sticker]
            try: msg=await channel.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**options)
            except discord.HTTPException: raise ValueError('Discord rechazó el mensaje. Revisa permisos, tamaño y sticker.') from None
            return {'published':True,'url':msg.jump_url}
        def snapshot():
            from nexus_member_cards import DEFAULTS as card_defaults, CARD_KEYS
            from nexus_dm_welcome import DM_DEFAULTS
            from nexus_community_plus import DEFAULTS as COMMUNITY_DEFAULTS
            from nexus_invite_roles import DEFAULTS as ACCESS_DEFAULTS, safe_self_role
            defaults={**card_defaults,**DM_DEFAULTS,**COMMUNITY_DEFAULTS,**ACCESS_DEFAULTS}
            vals={k:deepcopy(cfg.get(k,defaults.get(k,True if k=='ai_enabled' else None))) for k in FIELDS}
            for k in LOG_CHANNELS:
                vals[k]=log_effective(cfg,k.removeprefix('audit_log_'),getattr(bot,'audit_legacy_channel',lambda _:None)(gid))
            vals['memes_enabled']=bool(cfg.get('memes_enabled',False))
            vals['memes_recommendations']=bool(cfg.get('memes_recommendations',True))
            vals['audit_log_content']=bool(cfg.get('audit_log_content',False))
            vals['web_showcase_public']=cfg.get('web_showcase_public', 'DISCOVERABLE' in getattr(guild,'features',())) is True
            from nexus_v12 import filter_config,rank
            vals.update(filter_config(cfg,rank(bot,guild)))
            vals.pop('ai_provider',None)
            vals.update(ai_shared_enabled=cfg.get('ai_shared_enabled') is True and str(cfg.get('ai_shared_owner',''))==str(guild.owner_id),ai_shared_scope=cfg.get('ai_shared_scope') or 'all',ai_shared_roles=cfg.get('ai_shared_roles') or [],ai_shared_daily=str(cfg.get('ai_shared_daily') or '10'))
            from nexus_commerce import shared_summary
            ai_community=shared_summary(bot,guild,cfg) if member.id==guild.owner_id else None
            for key,default in {'welcome_title':'✦ ¡Bienvenido a la comunidad!','welcome_button_emoji':'','welcome_mode':'embed','goodbye_mode':'embed','votes_mode':'embed','games_akinator_engine':'online','memes_category':'mix','captcha_method':'code','captcha_length':'6','captcha_pending_role':'','captcha_verified_role':'','trap_dm_title':'','trap_dm_body':'','trap_dm_banner':'','trap_mode':'embed','welcome_gif_enabled':False,'goodbye_gif_enabled':False}.items():vals[key]=cfg.get(key) or default
            for k in ('welcome_channel','goodbye_channel','ai_channel_id','bot_join_channel','trap_channel','captcha_channel','ai_review_channel','games_channel','games_count_channel','memes_channel',*WELCOME_LINK_CHANNELS,*LOG_CHANNELS):
                if vals[k] is not None: vals[k]=str(vals[k])
            for k in {*COMMUNITY_DEFAULTS,*ACCESS_DEFAULTS}:
                if FIELDS[k][2]=='channel' and vals[k] is not None:vals[k]=str(vals[k])
            from nexus_v142_security import verification_role
            roles=[dict(id=str(r.id),name=r.name) for r in getattr(guild,"roles",()) if verification_role(guild,r) and (member.id==guild.owner_id or member.top_role>r)]
            from dashboard_fields import SECTIONS
            from nexus_dashboard_overview import module_map
            from nexus_defense import settings as defense_settings
            staff=staff_allowed(member,guild)
            if staff:
                from nexus_v14 import runtime
                from nexus_community_plus import ACHIEVEMENTS
                row=runtime(gid);uid=str(member.id)
                vals['achievement_progress']={
                    'levels':bool(cfg.get('v14',{}).get('levels',{}).get('enabled')),
                    'enabled':bool(vals.get('achievements_enabled')),
                    'counts':{kind:row.get('achievement_'+kind,{}).get(uid,{}).get('count',0) for kind in ACHIEVEMENTS},
                    'pending':len(row.get('achievement_pending',{}).get(uid,[])),
                    'notification_ok':not vals.get('achievements_channel') or str(vals['achievements_channel']) in {c['id'] for c in channels},
                }
                for k in ('achievements_allow_channels','achievements_ignore_channels'):
                    vals[k]=[str(cid) for cid in (vals.get(k) or [])]
            available_sections=[section[0] for section in SECTIONS if access_level!='delegated' or section[0] in {'bienvenida','ia','public-showcase'}]
            if not staff:available_sections=[k for k in available_sections if k not in {'logs','minigames','memes','freegames','achievements','boost-notices','afk-notices','roleplay','invite-notices','selfroles'}]
            if not showcase_allowed:available_sections=[k for k in available_sections if k!='public-showcase']
            map_cfg={**cfg,'web_showcase_public':vals['web_showcase_public']}
            map_data=module_map(map_cfg,staff=staff,sections=available_sections,defense=defense_settings(cfg) if staff else None,logs=any(vals[k] for k in LOG_CHANNELS))
            from nexus_event_studio import allowed as event_studio_allowed
            try:event_studio=event_studio_allowed(bot,guild,member)
            except (ValueError,OSError,RuntimeError):event_studio=False
            return dict(selfroles_emojis=[dict(value=str(e),name=e.name) for e in guild.emojis if e.is_usable()] if staff else [],selfroles_stickers=[dict(id=str(st.id),name=st.name) for st in getattr(guild,'stickers',()) if st.available] if staff else [],selfroles_options=[dict(id=str(r.id),name=r.name) for r in guild.roles if safe_self_role(guild,r,cfg) and (member.id==guild.owner_id or r<member.top_role)] if staff else [],event_studio=event_studio,module_map=map_data,ai_community=ai_community,ai_roles=[dict(id=str(r.id),name=r.name) for r in getattr(guild,'roles',()) if r.id!=guild.id] if member.id==guild.owner_id else [],verification_roles=roles,filter_rank=rank(bot,guild),access_level=access_level,access_owner=member.id==guild.owner_id,showcase_allowed=showcase_allowed,moderation=staff_allowed(member,guild),embed_publish=staff_allowed(member,guild),premium=bot.premium.snapshot(member.id) if getattr(bot,'premium',None) else {'name':'No VIP','active':False},id=str(gid),name=guild.name,icon=str(guild.icon.url) if guild.icon else '',members=guild.member_count,channels=channels,link_channels=link_channels,config=vals,embed_studio=staff_allowed(member,guild) or access_level=='delegated')
        if action=='guild': return snapshot()
        if action!='save': raise ValueError('Acción inválida')
        # Validate twice, and verify channel ownership and bot access.
        patch=validate_patch({k:str(v) if FIELDS.get(k, ('','',''))[2]=='channel' and type(v) is int else '' if FIELDS.get(k, ('','',''))[2]=='url' and v is None else v for k,v in kw['patch'].items()})
        from nexus_community_plus import DEFAULTS as COMMUNITY_DEFAULTS
        if set(patch)&set(COMMUNITY_DEFAULTS):
            if not staff_allowed(member,guild):raise PermissionError('Solo administradores y propietarios.')
            merged={**COMMUNITY_DEFAULTS,**cfg,**patch}
            for k in set(patch)&set(COMMUNITY_DEFAULTS):
                if FIELDS[k][2]=='channel' and patch[k] is not None and str(patch[k]) not in {c['id'] for c in channels}:raise ValueError('Canal inválido o sin permisos.')
            for k in ('achievements_allow_channels','achievements_ignore_channels'):
                if k in patch and not set(patch[k])<={c['id'] for c in channels}:raise ValueError('Canal de logros inválido o sin permisos.')
            for flag,channel in [('freegames_enabled','freegames_channel'),('boost_notice_enabled','boost_notice_channel')]:
                if merged[flag] and not merged[channel] and set(patch)&{flag,channel}:raise ValueError('Selecciona un canal.')
            if 'freegames_role' in patch and merged['freegames_role']:
                role=guild.get_role(int(merged['freegames_role']))
                if not role or role.is_default():raise ValueError('Rol inválido.')
            if any(k.startswith('roleplay_') for k in patch) and merged['roleplay_enabled']:
                from nexus_v12 import rank
                if rank(bot,guild)<1:raise PermissionError('Roleplay requiere Premium de servidor.')
                ids=[merged[f'roleplay_channel_{n}'] for n in range(1,4) if merged[f'roleplay_channel_{n}']]
                if not ids or len(set(ids))!=len(ids):raise ValueError('Elige entre uno y tres canales distintos.')
        from nexus_invite_roles import DEFAULTS as ACCESS_DEFAULTS, safe_self_role
        if set(patch)&set(ACCESS_DEFAULTS):
            if not staff_allowed(member,guild):raise PermissionError('Solo administradores y propietarios.')
            merged={**ACCESS_DEFAULTS,**cfg,**patch}
            for k in ('invite_notice_channel','selfroles_channel'):
                if k in patch and patch[k] is not None and str(patch[k]) not in {c['id'] for c in channels}:raise ValueError('Canal inválido o sin permisos.')
            if set(patch)&{'invite_notice_enabled','invite_notice_channel'} and merged['invite_notice_enabled']:
                if not merged['invite_notice_channel']:raise ValueError('Selecciona el canal de invitaciones.')
                if not guild.me or not guild.me.guild_permissions.manage_guild:raise ValueError('NexusGuard necesita Gestionar servidor para contar invitaciones.')
            if (set(patch)&{'selfroles_custom_buttons','selfroles_button_style'}) and merged.get('selfroles_custom_buttons'):
                from nexus_v12 import rank
                if rank(bot,guild)<1:raise PermissionError('Personalizar botones requiere Premium de servidor vinculado.')
                for line in merged.get('selfroles_button_style','').splitlines():
                    parts=line.split('|',2)
                    if len(parts)<2 or not parts[0].strip().isdigit() or not guild.get_role(int(parts[0].strip())) or not 1<=len(parts[1].strip())<=80:raise ValueError('Formato: ID del rol | Nombre | emoji.')
                    if len(parts)==3 and len(parts[2].strip())>100:raise ValueError('Emoji inválido.')
            if set(patch)&{'selfroles_use_stickers','selfroles_sticker_ids'} and merged.get('selfroles_use_stickers'):
                from nexus_v12 import rank
                if rank(bot,guild)<1:raise PermissionError('Los stickers requieren Premium de servidor vinculado.')
                available={str(st.id) for st in guild.stickers if st.available}
                if not set(merged.get('selfroles_sticker_ids',[]))<=available:raise ValueError('Selecciona stickers disponibles de tu servidor.')
            if 'selfroles_ids' in patch:
                for rid in patch['selfroles_ids']:
                    role=guild.get_role(int(rid))
                    if not safe_self_role(guild,role,merged) or (member.id!=guild.owner_id and role>=member.top_role):raise ValueError('Autorol inseguro o superior a tu rol.')
        from nexus_commerce import SHARED_FIELDS, shared_summary
        if set(patch)&SHARED_FIELDS:
            if member.id!=guild.owner_id:raise PermissionError('Solo el propietario del servidor puede compartir su saldo IA.')
            merged={**cfg,**patch}
            if str(cfg.get('ai_shared_owner',''))!=str(guild.owner_id) and 'ai_shared_enabled' not in patch:
                patch['ai_shared_enabled']=False;merged['ai_shared_enabled']=False
            roles=merged.get('ai_shared_roles') or []
            if 'ai_shared_roles' in patch and any(str(guild.id)==rid or not guild.get_role(int(rid)) for rid in roles):raise ValueError('Selecciona roles de este servidor distintos de @everyone.')
            if merged.get('ai_shared_enabled'):
                if not shared_summary(bot,guild,merged)['eligible']:raise ValueError('Vincula un plan con cuota de IA a este servidor desde tu cartera antes de compartirlo.')
                if merged.get('ai_shared_scope')=='roles' and not roles:raise ValueError('Selecciona al menos un rol autorizado.')
        from nexus_embed_studio import policy
        from nexus_member_cards import CARD_KEYS
        from nexus_control_center import security_allowed
        if cfg.get('control_trust_only') and any(k.startswith(('anti_','captcha','trap_','audit_log_','link_','invite_','protectuser')) for k in patch) and not security_allowed(member,guild,cfg):raise PermissionError('Configuración reservada a la lista de confianza.')
        if any(patch.get(k) is True for k in ('welcome_gif_enabled','goodbye_gif_enabled')):
            from nexus_v12 import rank as nexus_rank
            if nexus_rank(bot,guild)<4:raise PermissionError('Los GIF animados de bienvenida y despedida requieren Nexus Eternity (nivel 4), personal vinculado o de servidor.')
            current=get_cfg(gid)
            for kind in ('welcome','goodbye'):
                if patch.get(kind+'_gif_enabled') is True:
                    upload=patch.get(kind+'_upload',current.get(kind+'_upload',''))
                    url=patch.get(kind+'_image_url',current.get(kind+'_image_url',''))
                    is_upload_gif=isinstance(upload,str) and upload.startswith('R0lG')
                    is_url_gif=isinstance(url,str) and url.lower().split('?',1)[0].endswith('.gif')
                    if not (is_upload_gif or is_url_gif):raise ValueError(f'{kind.title()}: sube un GIF o configura una URL directa terminada en .gif.')
        if policy().get('evento bienvenida',{}).get('locked') and member.id not in __import__('config').OWNER_IDS and set(patch)&({'welcome_title','welcome_message','welcome_mode','welcome_image_url','welcome_upload','welcome_button_label','welcome_button_emoji','welcome_button_channel'} | {k for k in CARD_KEYS if k.startswith('welcome_')}):raise PermissionError('Personalización de bienvenida bloqueada por Nexus Studios.')
        if policy().get('evento despedida',{}).get('locked') and member.id not in __import__('config').OWNER_IDS and set(patch)&{k for k in CARD_KEYS if k.startswith('goodbye_')}:raise PermissionError('Personalización de despedida bloqueada por Nexus Studios.')
        if set(patch)&{'anti_alts_confirmed_ids','anti_alts_review_ids'} and member.id!=guild.owner_id and member.id not in __import__('config').OWNER_IDS:raise PermissionError('Solo el propietario puede confirmar cuentas para baneo.')
        if 'welcome_button_emoji' in patch and patch['welcome_button_emoji']:
            import re
            raw=patch['welcome_button_emoji']; match=re.fullmatch(r'<a?:[A-Za-z0-9_]{2,32}:(\d{15,22})>',raw)
            if match and not any(e.id==int(match.group(1)) and e.is_usable() for e in guild.emojis):raise ValueError('Emoji no disponible.')
            if not match and (raw.isascii() or len(raw)>12):raise ValueError('Emoji inválido.')
        if 'web_showcase_public' in patch and not showcase_allowed:raise PermissionError('Solo el propietario o miembros con Administrador o Gestionar servidor pueden publicar la comunidad.')
        if access_level=='delegated' and not set(patch)<=(SAFE_SETTINGS | ({'web_showcase_public'} if showcase_allowed else set())):raise PermissionError()
        from nexus_v12 import rank
        if set(patch)&{'link_mode','invite_mode','link_domains','invite_codes'} and rank(bot,guild)<1:raise PermissionError('Las listas personalizadas requieren Premium vinculado al servidor.')
        if any(k.startswith('anti_bots_') or k in {'bot_join_channel','trap_channel'} for k in patch) and not staff_allowed(member,guild): raise PermissionError()
        if any(k in patch and patch[k] is not None and str(patch[k]) not in {c['id'] for c in channels} for k in ('welcome_channel','goodbye_channel','ai_channel_id','bot_join_channel','trap_channel','captcha_channel','ai_review_channel','games_channel','games_count_channel','memes_channel')): raise ValueError('Canal inválido o sin permisos del bot.')
        if any(k in patch and patch[k] is not None and str(patch[k]) not in {c['id'] for c in link_channels} for k in WELCOME_LINK_CHANNELS): raise ValueError('El canal de destino no existe o no es visible para el bot y el administrador.')
        if patch.get('ai_review_channel') is not None:
            from nexus_audit_logs import staff_channel
            if not staff_channel(guild,guild.get_channel(patch['ai_review_channel']),member):raise ValueError('El canal de IA debe ser privado del staff y admitir embeds y archivos.')
        if any(k.startswith(('games_','votes_','memes_')) for k in patch) and not staff_allowed(member,guild):raise PermissionError('Solo staff puede configurar juegos, votos y memes.')
        if set(patch)&{'memes_enabled','memes_channel','memes_category','memes_recommendations'} and patch.get('memes_enabled',cfg.get('memes_enabled')):
            meme_channel=guild.get_channel(int(patch.get('memes_channel',cfg.get('memes_channel')) or 0))
            if not meme_channel or not guild.me or not meme_channel.permissions_for(guild.me).embed_links or not meme_channel.permissions_for(guild.me).send_messages or not meme_channel.permissions_for(guild.me).view_channel or not meme_channel.permissions_for(member).view_channel:raise ValueError('Selecciona un canal de memes visible con permisos de mensajes y embeds.')
        if patch.get('games_enabled',cfg.get('games_enabled')) and set(patch)&{'games_enabled','games_channel','games_count','games_count_channel','games_competitive','games_poker'}:
            if not patch.get('games_channel',cfg.get('games_channel')):raise ValueError('Selecciona el canal de juegos.')
            if patch.get('games_count',cfg.get('games_count')) and not patch.get('games_count_channel',cfg.get('games_count_channel')):raise ValueError('Selecciona el canal de conteo.')
        if set(patch)&LOG_KEYS: await validate_log_channels(guild,member,patch)
        if patch.get('bot_join_channel') is not None:
            from nexus_bot_joins import channel_ok
            if not channel_ok(guild,guild.get_channel(patch['bot_join_channel']),member): raise ValueError('El canal necesita permisos de mensajes, embeds y archivos.')
        for key in ('captcha_pending_role','captcha_verified_role'):
            if patch.get(key):
                from nexus_v142_security import verification_role
                r=guild.get_role(int(patch[key]))
                if not verification_role(guild,r) or (member.id!=guild.owner_id and r>=member.top_role):raise ValueError("Rol de verificación inseguro o superior al administrador.")
        if (patch.get('captcha_pending_role',cfg.get('captcha_pending_role')) and patch.get('captcha_pending_role',cfg.get('captcha_pending_role'))==patch.get('captcha_verified_role',cfg.get('captcha_verified_role'))):raise ValueError('Los roles verificado y pendiente deben ser distintos.')
        if 'trap_channel' in patch:
            if not set(patch)<= {'trap_channel','trap_mode','trap_dm_title','trap_dm_body','trap_dm_banner','trap_dm_upload'}: raise ValueError('Guarda el canal trampa por separado.')
            from nexus_trap import configure
            old_trap_mode=cfg.get('trap_mode','embed')
            cfg['trap_mode']=patch.get('trap_mode',old_trap_mode)
            try:
                await configure(bot,guild,member,guild.get_channel(patch['trap_channel']) if patch['trap_channel'] else None,cfg,all_cfg,filename,invalidate)
            except discord.HTTPException:
                cfg['trap_mode']=old_trap_mode
                raise ValueError('Discord rechazó la advertencia del canal trampa. Revisa los permisos.') from None
            except Exception:
                cfg['trap_mode']=old_trap_mode
                raise
            patch.pop('trap_channel')
            patch.pop('trap_mode',None)
            if not patch:
                result=snapshot(); result['saved']=True; result['cloud_pending']=bool(getattr(bot.storage,'enabled',False)); return result
        old=deepcopy(cfg); cfg.update(patch)
        if set(patch)&SHARED_FIELDS:
            cfg['ai_shared_owner']=str(member.id) if cfg.get('ai_shared_enabled') else None
        try: atomic_json(filename,{str(k):v for k,v in all_cfg().items()})
        except OSError:
            cfg.clear(); cfg.update(old); raise RuntimeError('No se pudo guardar') from None
        invalidate(gid)
        if 'invite_notice_enabled' in patch:
            import asyncio
            asyncio.create_task(bot.nexus_community_access.prime(guild))
        if set(patch)&LOG_KEYS: await log_configured_notice(guild,member,patch)
        if patch.get('ai_enabled') is False: bot.nexus_ai.clear_guild(gid)
        # Background loop persists every 15 seconds; report pending rather than falsely confirmed.
        result=snapshot(); result['saved']=True; result['cloud_pending']=bool(getattr(bot.storage,'enabled',False)); return result
    async def audited_handler(action,**kw):
        result=await handler(action,**kw)
        op=(kw.get('payload') or {}).get('action') if isinstance(kw.get('payload'),dict) else None
        changed=action in {'save','embed_save','embed_publish','access_change','moderation_action'} or action in {'social','defense','premium_features','v12_manage'} and op not in {None,'list','status','refresh','backup_list','backup_status'}
        if action=='v14_manage' and op not in {None,'list','history'}:changed=True
        if action=='permission_audit' and op=='remove':changed=True
        if action=='social_oauth' and op in {'connect','disconnect'}:changed=True
        if changed and kw.get('gid') and getattr(bot,'v12_get_cfg',None):
            import asyncio
            from types import SimpleNamespace
            from nexus_v12 import audit_web
            guild=bot.get_guild(kw['gid'])
            if guild:
                actor=guild.get_member(kw['uid']) or SimpleNamespace(id=kw['uid'])
                label=action+(' / '+op if op else '')
                if action=='v14_manage':
                    label+=' · '+str(kw['payload'].get('module') or kw['payload'].get('path') or '')[:100]
                    from datetime import datetime,timezone
                    from nexus_storage import read_json
                    f='logs/audit_'+str(guild.id)+'.json';rows=read_json(f,[]);rows.append({'title':'Cambio web V14','description':label,'member_id':actor.id,'at':datetime.now(timezone.utc).isoformat()});atomic_json(f,rows[-500:])
                if action=='save':label+=' · '+', '.join(sorted(kw['patch']))
                asyncio.create_task(audit_web(bot,guild,actor,label[:500]))
        return result
    return audited_handler
