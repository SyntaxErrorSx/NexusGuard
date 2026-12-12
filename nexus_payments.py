"""Manual payment cases. All ledger mutations are on the bot loop; no automatic approval."""
import base64, binascii, io, os, re, time, asyncio, logging
from urllib.parse import urlsplit
from nexus_storage import digest
import nexus_commerce as c
LOG=logging.getLogger(__name__)

def settings(d):
    return d.get('payment_settings', {'methods':[], 'guild':os.getenv('NEXUS_PREMIUM_REQUEST_GUILD_ID',''), 'category':os.getenv('NEXUS_PREMIUM_REQUEST_CATEGORY_ID',''), 'staff_role':''})

def url(v):
    if not v:return ''
    if not isinstance(v,str) or len(v)>500 or any(x.isspace() for x in v):raise ValueError('Enlace HTTPS inválido.')
    try:
        p=urlsplit(v)
        if p.scheme!='https' or not p.hostname or p.username or p.password:raise ValueError()
    except ValueError:raise ValueError('Enlace HTTPS inválido.') from None
    return v

def manager(bot,who):
    import config
    return int(who) in config.OWNER_IDS or bool(getattr(bot,'premium_manager',lambda _:False)(int(who)))

def save_settings(bot,d,p):
    methods=p.get('methods')
    if not isinstance(methods,list) or len(methods)>8:raise ValueError('Máximo 8 métodos.')
    rows=[];seen=set()
    for m in methods:
        if not isinstance(m,dict):raise ValueError('Método inválido.')
        key=m.get('id','')
        if not isinstance(key,str) or not re.fullmatch(r'[a-z0-9_-]{1,32}',key) or key in seen:raise ValueError('ID de método inválido o duplicado.')
        seen.add(key);rows.append(dict(id=key,name=c.txt(m.get('name'),60),details=c.txt(m.get('details'),500),url=url(m.get('url','')),enabled=m.get('enabled') is True))
    ids={k:c.uid(p[k]) if p.get(k) else '' for k in ('guild','category','staff_role')}
    g=bot.get_guild(int(ids['guild'])) if ids['guild'] else None
    if ids['guild'] and not g:raise ValueError('El bot debe estar en el servidor de pagos.')
    if ids['category'] and (not g or not any(str(x.id)==ids['category'] for x in g.categories)):raise ValueError('Categoría inválida.')
    if ids['staff_role'] and (not g or not g.get_role(int(ids['staff_role'])) or g.get_role(int(ids['staff_role'])).is_default()):raise ValueError('Rol de pagos inválido.')
    d['payment_settings']={**ids,'methods':rows};c.save(d)

def receipt(value):
    if not value:return None
    if not isinstance(value,str) or len(value)>1340000:raise ValueError('Comprobante demasiado grande (máx. 1 MB).')
    try:
        from PIL import Image
        raw=base64.b64decode(value,validate=True)
        if len(raw)>1000000:raise ValueError()
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG','WEBP') or im.width*im.height>12000000:raise ValueError()
            im.load();im=im.convert('RGB');im.thumbnail((1600,1600));out=io.BytesIO();im.save(out,format='JPEG',quality=78)
        data=out.getvalue()
        if len(data)>400000:
            im.thumbnail((1000,1000));out=io.BytesIO();im.save(out,format='JPEG',quality=65);data=out.getvalue()
        if len(data)>400000:raise ValueError()
        return base64.b64encode(data).decode('ascii')
    except (ImportError, OSError, ValueError, binascii.Error):raise ValueError('Usa una imagen PNG/JPG/WebP válida de hasta 1 MB (Pillow requerido).') from None

def find(d,who,id,staff=False):
    row=d['orders'].get(id) if isinstance(id,str) else None
    if not row or (not staff and row['buyer']!=who):raise PermissionError('Pedido no disponible.')
    return row

def cases(d):return d.setdefault('payment_cases',{})
def is_owner(who):
    import config
    return int(who) in config.OWNER_IDS

def view(d,row,who=None,staff=False,known=None):
    p=cases(d).get(row['id'],{})
    revision=digest([row['status'],p])
    result={'id':row['id'],'buyer':row['buyer'],'product':row['product']['name'],'amount':row['amount'],'status':row['status'],'method':row['method'],'revision':revision,'can_review':bool(staff and who!=row['buyer'] and row['status']=='pending' and row['method']=='manual'),'can_message':bool(row['status']=='pending' and row['method']=='manual' and not p.get('archived'))}
    if known==revision:return {**result,'unchanged':True}
    return {**result,'case':p}

def inbox(d,who,staff,include_archived=False):
    rows=[]
    for r in d['orders'].values():
        case=cases(d).get(r['id'],{})
        if r['method']!='manual' or case.get('archived') or not (r['buyer']==who or staff) or (r['buyer']==who and r.get('hidden') and not staff):continue
        archived=bool(staff and case.get('inbox_archived'))
        if archived and not include_archived:continue
        messages=case.get('messages',[])
        rows.append({'id':r['id'],'product':r['product']['name'],'amount':r['amount'],'status':r['status'],'buyer':r['buyer'],'created':r.get('created',0),'updated':max(r.get('created',0),case.get('chat_updated',0),messages[-1].get('at',0) if messages else 0),'message_count':len(messages),'route':case.get('route','web'),'last_from_staff':bool(messages and messages[-1].get('staff')),'inbox_archived':archived})
    ordered=sorted(rows,key=lambda r:(r['updated'],r['created'],r['id']),reverse=True)
    return [r for r in ordered if not r['inbox_archived']][:200]+[r for r in ordered if r['inbox_archived']][:200]

def delete_chat(d,who,p):
    # Only the bot owner, not delegated payment managers or buyers.
    c.owner(who)
    if p.get('confirmed') is not True:raise ValueError('Confirma la eliminación de la conversación.')
    op=p['action'];now=int(time.time());removed=0;affected=0
    if op not in ('clear_all_chats','clear_chat','archive_chat','restore_chat','delete_chat','delete_message'):raise ValueError('Acción de chat inválida.')
    if op=='clear_all_chats':
        targets=[(k,v) for k,v in cases(d).items() if k in d['orders'] and d['orders'][k]['method']=='manual']
    else:
        row=find(d,who,p.get('id'),True)
        if row['method']!='manual':raise ValueError('Solo conversaciones de pagos manuales.')
        case=cases(d).setdefault(row['id'],{'route':'web','methods':[],'messages':[]})
        if case.get('archived'):raise ValueError('La conversación ya fue eliminada.')
        if op=='delete_message':
            if p.get('revision')!=digest([row['status'],case]):raise ValueError('La conversación cambió. Actualiza antes de eliminar.')
            i=p.get('index');messages=case.get('messages',[])
            if type(i) is not int or not 0<=i<len(messages):raise ValueError('Mensaje no disponible.')
            messages.pop(i);case['chat_updated']=now;removed=affected=1;targets=[]
        else:targets=[(row['id'],case)]
    for key,case in targets:
        messages=case.get('messages',[])
        if op in ('archive_chat','restore_chat'):
            case['inbox_archived']=op=='archive_chat';affected+=1
            continue
        if messages or op=='delete_chat':
            removed+=len(messages);affected+=1;case['messages']=[];case['chat_updated']=now
        if op=='delete_chat':
            case['archived']=True # legacy tombstone: hides chat without removing order
            case.pop('inbox_archived',None)
            case['deleted_at']=now
    audit=d.setdefault('payment_chat_audit',[])
    audit.append({'action':op,'actor':who,'order':p.get('id') if op!='clear_all_chats' else None,'at':now,'removed':removed,'affected':affected})
    del audit[:-200];c.save(d)
    return {'ok':True,'removed':removed,'affected':affected}

async def notify(bot,row,text):
    import discord
    try:
        target=bot.get_user(int(row['buyer'])) or await bot.fetch_user(int(row['buyer']))
        e=discord.Embed(title='✦ Nexus Payments',description=text,color=0xD4AF37)
        e.set_footer(text='NexusGuard · Soporte de pagos')
        from nexus_event_studio import decorate
        decorate(e,bot,None,'notice_payments')
        await target.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
        return True
    except discord.HTTPException:return False

async def safe_notify(bot,row,text):
    try:return await asyncio.wait_for(notify(bot,row,text),timeout=8)
    except Exception as exc:
        LOG.warning('No se pudo notificar pedido de pago (%s)',type(exc).__name__)
        return False

async def ticket(bot,who,id):
    import discord
    lock=getattr(bot,'_payment_ticket_lock',None)
    if lock is None:lock=bot._payment_ticket_lock=asyncio.Lock()
    async with lock:
        d=c.load();row=find(d,who,id);case=cases(d).get(id,{})
        if row['status']!='pending' or case.get('route')!='discord':raise ValueError('Pedido no disponible para ticket.')
        cfg=settings(d);gid=cfg.get('guild','');g=bot.get_guild(int(gid)) if gid else None
        if not g or not g.me or not g.me.guild_permissions.manage_channels:raise ValueError('Servidor de pagos no configurado o sin permisos.')
        try:user=await g.fetch_member(int(who))
        except discord.HTTPException:raise ValueError('Únete primero al servidor oficial de soporte.') from None
        category=g.get_channel(int(cfg['category'])) if cfg.get('category') else None
        if cfg.get('category') and not isinstance(category,discord.CategoryChannel):raise ValueError('Categoría de pagos no disponible.')
        role=g.get_role(int(cfg['staff_role'])) if cfg.get('staff_role') else None
        if cfg.get('staff_role') and (not role or role.is_default()):raise ValueError('Rol de pagos no disponible.')
        topic='Nexus Payments:'+id
        ch=next((x for x in g.text_channels if x.topic==topic),None)
        if ch and not ch.permissions_for(user).view_channel:raise ValueError('Contacta con soporte.')
        if not ch:
            perms={g.default_role:discord.PermissionOverwrite(view_channel=False),user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,attach_files=True),g.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,embed_links=True,attach_files=True)}
            if role:perms[role]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,attach_files=True)
            ch=await g.create_text_channel('pago-'+id[:10],category=category,topic=topic,overwrites=perms,reason='Nexus Payments')
        # Reload after network awaits: never overwrite concurrent ledger mutations.
        d=c.load();row=find(d,who,id);case=cases(d)[id];case['ticket']=ch.jump_url; c.save(d)
        if not case.get('ticket_notice'):
            e=discord.Embed(title='✦ Payments · Solicitud privada',description=f"Producto: **{row['product']['name']}**\nTotal: **{row['amount']/100:.2f} USD**\nPedido: `{id}`\nEnvía tu comprobante aquí o en el soporte web. Espera a que el staff verifique el pago.",color=0xD4AF37)
            for m in case['methods']:
                e.add_field(name=m['name'],value=(m['details']+ ('\n'+m['url'] if m['url'] else ''))[:1024],inline=False)
            if not case['methods']:e.add_field(name='Métodos de pago',value='El equipo de pagos te indicará cómo pagar.',inline=False)
            e.set_footer(text='Nexus Studios © · No envíes claves ni datos de tarjeta')
            path=os.path.join(os.path.dirname(__file__),'assets','payments_v151.gif')
            try:
                f=discord.File(path,filename='payments.gif')
                try:e.set_image(url='attachment://payments.gif');await ch.send(embed=e,file=f,allowed_mentions=discord.AllowedMentions.none())
                finally:f.close()
            except (OSError,discord.HTTPException):
                e.remove_image() if hasattr(e,'remove_image') else e.set_image(url=None)
                await ch.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
            d=c.load();cases(d)[id]['ticket_notice']=True;c.save(d)
        return {'url':ch.jump_url}

async def payment_staff(bot,who,d):
    if manager(bot,who):return True
    cfg=settings(d)
    if not cfg.get('guild') or not cfg.get('staff_role'):return False
    g=bot.get_guild(int(cfg['guild']))
    if not g:return False
    import discord
    try:m=await g.fetch_member(int(who))
    except discord.HTTPException:return False
    return any(str(r.id)==cfg['staff_role'] for r in m.roles)

async def action(bot,who,p):
    who=c.uid(who)
    if not isinstance(p,dict):raise ValueError('Solicitud inválida.')
    op=p.get('action');d=c.load()
    staff=await payment_staff(bot,who,d) if op in ('list','inbox','detail','message','approve','reject') else False
    d=c.load() # role verification may yield to other ledger writes

    if op=='settings':c.owner(who);return settings(d)
    if op=='save_settings':c.owner(who);save_settings(bot,d,p);return {'ok':True}
    if op in ('list','inbox'):
        result={'staff':staff,'owner':is_owner(who),'viewer':who,'orders':inbox(d,who,staff,include_archived=op=='inbox')}
        if op=='inbox' and p.get('id'):
            try:row=find(d,who,p['id'],staff)
            except PermissionError:result['detail']=None
            else:result['detail']=view(d,row,who,staff,p.get('revision'))
        return result
    if op in ('clear_chat','clear_all_chats','archive_chat','restore_chat','delete_chat','delete_message'):return delete_chat(d,who,p)
    if op=='order':
        route=p.get('route');cfg=settings(d);methods=[m for m in cfg['methods'] if m['enabled']]
        if route=='stripe':return c.create_order(bot,d,who,{**p,'method':'stripe'})
        if route not in ('web','discord'):raise ValueError('Elige una modalidad de pago.')
        if route=='web':methods=[m for m in methods if m['id']==p.get('payment_method')]
        if route=='web' and not methods:raise ValueError('No hay métodos disponibles. Contacta con soporte.')
        if route=='discord' and not cfg.get('guild'):raise ValueError('Servidor de pagos no configurado.')
        row=c.create_order(bot,d,who,{**p,'method':'manual'});cases(d)[row['id']]={'route':route,'methods':methods,'messages':[]};c.save(d);return row
    if op=='hide_grant':
        g=d['grants'].get(p.get('id'))
        if not g or g['user']!=who:raise PermissionError('Producto no disponible.')
        if not g.get('revoked') and g['expires']>time.time():raise ValueError('No puedes ocultar un producto activo o programado.')
        g['hidden']=True;c.save(d);return {'ok':True}
    row=find(d,who,p.get('id'),staff if op not in ('hide','ticket') else False);id=row['id']
    if op=='ticket':
        import discord
        try:return await ticket(bot,who,id)
        except discord.HTTPException:raise ValueError('Discord no pudo abrir o enviar el ticket. Revisa permisos y vuelve a intentarlo.') from None
    if op=='hide':
        if row['status']=='pending' or row.get('code'):raise ValueError('Cancela primero el pedido pendiente o canjea el regalo.')
        row['hidden']=True;c.save(d);return {'ok':True}
    if op=='detail':return view(d,row,who,staff,p.get('revision'))
    if row['method']!='manual':raise ValueError('Este pago se gestiona por Stripe.')
    case=cases(d).setdefault(id,{'route':'web','methods':[],'messages':[]})
    if op=='message':
        if row['status']!='pending' or case.get('archived'):raise ValueError('Pedido cerrado.')
        nonce=p.get('nonce')
        if nonce is not None and (not isinstance(nonce,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{8,80}',nonce)):raise ValueError('Identificador de mensaje inválido.')
        if nonce and any(m.get('nonce')==nonce and m.get('actor')==who for m in case.get('messages',[])):return {'ok':True,'duplicate':True}
        text=p.get('text','');link=url(p.get('link',''));img=receipt(p.get('image'))
        if not isinstance(text,str) or len(text)>2000 or not (text.strip() or link or img):raise ValueError('Mensaje inválido.')
        if len(case['messages'])>=60:raise ValueError('Límite de mensajes del pedido.')
        if img and sum(len(m.get('image') or '') for v in cases(d).values() for m in v.get('messages',[]))+len(img)>12000000:raise ValueError('Almacenamiento de comprobantes lleno. Envía un enlace privado.')
        if who==row['buyer']:case.pop('inbox_archived',None) # a new buyer message reopens the staff inbox
        case['messages'].append(dict(actor=who,staff=staff and who!=row['buyer'],text=text.strip(),link=link,image=img,at=int(time.time()),nonce=nonce));case['chat_updated']=int(time.time());c.save(d)
        delivered=await safe_notify(bot,row,'El staff ha respondido a tu pedido. Abre el soporte de pagos.\nhttps://crimsonguard.onrender.com/pagos-soporte?pedido='+id) if staff and who!=row['buyer'] else None
        return {'ok':True,'dm':delivered}
    if op in ('approve','reject'):
        if not staff or row['buyer']==who:raise PermissionError('Solo staff de pagos puede verificar pedidos ajenos.')
        if row['status']!='pending':raise ValueError('Pedido cerrado.')
        if op=='approve':
            if p.get('verified') is not True:raise ValueError('Confirma que verificaste el pago real.')
            c.complete(d,row,who)
        else:row['status']='cancelled';row['rejected_by']=who
        c.save(d)
        msg='Pago verificado. Consulta tu cartera.' if op=='approve' else 'Pedido rechazado. Contacta con soporte si necesitas ayuda.'
        delivered=await safe_notify(bot,row,msg+'\nhttps://crimsonguard.onrender.com/pagos-soporte?pedido='+id)
        ticket_url=case.get('ticket','');ticket_id=ticket_url.rsplit('/',1)[-1]
        if ticket_id.isdigit():
            import discord
            ch=getattr(bot,'get_channel',lambda _:None)(int(ticket_id))
            if ch and getattr(ch,'topic',None)=='Nexus Payments:'+id:
                try:await ch.send(embed=discord.Embed(title='✦ Nexus Payments',description=msg,color=0xD4AF37),allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:pass
        return {'ok':True,'dm':delivered}
    raise ValueError('Acción inválida.')
