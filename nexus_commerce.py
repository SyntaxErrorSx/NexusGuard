"""Single-writer commerce ledger. All mutations run on the Discord event loop.
Prices are integer USD cents. Never store card data or trust browser payment claims.
"""
import copy, hashlib, re, secrets, time, os
from datetime import datetime, timezone
from nexus_storage import read_json, atomic_json
FILE='ng_commerce.json'
DAY=86400

def product(name,category,cents,features,**kw):
    return dict(name=name,category=category,cents=cents,features=features,**kw)

def defaults():
    from nexus_premium import PLANS
    d={k:product(v['name'],'personal',round(float(v['price'])*100),v['es'],personal=k,months=True,slots=v['limit'],guild_rank=v['rank']) for k,v in PLANS.items()}
    for k,n,c,s in [('server_i','Nexus Bastion I',399,1),('server_ii','Nexus Bastion II',899,3),('server_iii','Nexus Bastion III',1399,5)]:
        d[k]=product(n,'server',c,[f'Premium Eternity para {s} servidor(es) de tu propiedad','Música Premium para todos los miembros','Backups, identidad y defensa avanzada'],slots=s,guild_rank=4,months=True)
    for k,n,c,s,p,ai in [('pack_i','Nexus Vanguard',599,1,'sovereign',120),('pack_ii','Nexus Legend',1199,3,'ascendant',300),('pack_iii','Nexus Infinity',1999,5,'eternity',700)]:
        d[k]=product(n,'pack',c,[f"Incluye {PLANS[p]['name']} personal",f'Premium Eternity para {s} servidor(es) y música para sus miembros',f'{ai} consultas IA por ciclo de 30 días','Revisión IA en servidores vinculados (cuota compartida del pack)'],personal=p,slots=s,guild_rank=4,ai=ai,months=True)
    for k,n,c,ai in [('ai_core','Nexus AI Core',499,120),('ai_dreamer','Nexus AI Dreamer',899,300),('ai_ultra','Nexus AI Ultra',1499,700)]:
        d[k]=product(n,'ai',c,[f'{ai} consultas o revisiones IA por ciclo de 30 días','Chat con el modelo configurado; revisión visual si admite visión','No incluye generación de imágenes o vídeo'],ai=ai,months=True)
    d['ai_business']=product('Nexus AI Business','ai',3500,['5.000 consultas IA por ciclo de 30 días','IA compartida en hasta 5 servidores propios'],ai=5000,slots=5,months=True)
    d['server_once']=product('Nexus Bastion · 30 días','store',599,['Premium Eternity durante 30 días para un servidor','Pago único, sin renovación automática'],slots=1,guild_rank=4,days=30)
    d['credits100']=product('100 créditos Nexus AI','store',399,['+100 consultas IA permanentes','Requiere un plan con acceso a IA para consumirlos'],credits=100,bits_price=500)
    for b,c,bonus in [(200,199,0),(500,499,50),(1000,999,150),(2000,1999,400),(5000,4999,1250)]:
        d[f'bits{b}']=product(f'{b+bonus:,} NexusBits'.replace(',','.'),'store',c,[f'+{b} NexusBits',f'+{bonus} de bonus' if bonus else 'Saldo digital permanente'],bits=b+bonus)
    d['branding']=product('Personaliza NexusGuard · anual','annual',9999,['Identidad del bot en un servidor durante 365 días'],annual='branding',slots=1,days=365)
    d['private_bot']=product('Tu propio bot · anual','annual',14999,['Solicitud de aprovisionamiento manual de una aplicación independiente','Premium Eternity en un servidor durante 365 días'],annual='private_bot',slots=1,days=365,guild_rank=4)
    return d

def load():
    d=read_json(FILE,{})
    if not isinstance(d,dict):raise RuntimeError('No se pudo guardar')
    for k in ('catalog','campaign','orders','grants','wallets','gifts','usage'):d.setdefault(k,{})
    return d

def save(d):atomic_json(FILE,d)
def uid(v):
    if not re.fullmatch(r'[0-9]{15,22}',str(v)):raise ValueError('ID de Discord inválido.')
    return str(v)
def integer(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError('Cantidad fuera de límites.')
    return v
def txt(v,n):
    if not isinstance(v,str) or not v.strip() or len(v)>n:raise ValueError('Texto inválido.')
    return v.strip()
def owner(actor):
    import config
    if int(actor) not in config.OWNER_IDS:raise PermissionError('Solo el propietario de NexusGuard.')
def active_campaign(d,now):
    c=d['campaign'];return c if c.get('enabled') and c.get('start',0)<=now<c.get('end',0) else {}
def catalog(d=None,now=None):
    d=load() if d is None else d; now=time.time() if now is None else now
    c=active_campaign(d,now);out=defaults()
    for k,p in out.items():
        p.update(d['catalog'].get(k,{}));p.setdefault('enabled',True);discount=max(p.get('discount',0),c.get('discount',0) if not c.get('items') or k in c['items'] else 0)
        # Keep displayed quotas in sync with edited values.
        if p['category'] in ('server','pack'):p['features']=[f"Premium Eternity para {p['slots']} servidor(es) · música para sus miembros"]+([f"Plan personal {p['personal'].title()} · {p['ai']} consultas IA por 30 días"] if p['category']=='pack' else ['Backups, identidad y defensa avanzada'])
        if p['category']=='ai':p['features']=[f"{p['ai']} consultas o revisiones por 30 días",'Chat y revisión visual si el modelo admite visión; no generación visual']
        if k=='ai_business':p['features'] += [f"IA compartida en hasta {p['slots']} servidores propios (una cuota total)",'Límites diarios y roles configurables; no incluye otros beneficios Premium']
        if p['category']=='pack':p['features'].append('IA comunitaria opcional en servidores vinculados')
        if 'bits' in p:
            base=int(k.removeprefix('bits'));bonus=max(0,p['bits']-base)
            p['features']=[f"+{p['bits']} NexusBits permanentes"]+([f"Incluye {bonus} de bonus"] if bonus else [])
        if 'credits' in p:p['features']=[f"+{p['credits']} consultas IA permanentes",'Requiere acceso IA activo']
        p['key']=k;p['total']=max(50,(p['cents']*(100-discount)+50)//100);p['discount_now']=round(100*(p['cents']-p['total'])/p['cents']);p['price']=f"{p['total']/100:.2f}";p['original']=f"{p['cents']/100:.2f}"
    return out

def stripe_ready():
    key=os.getenv('STRIPE_SECRET_KEY','')
    return bool(os.getenv('STRIPE_WEBHOOK_SECRET') and (key.startswith('sk_live_') or (key.startswith('sk_test_') and os.getenv('NEXUS_STRIPE_TEST_MODE')=='1')))

def public():
    d=load();return {'products':catalog(d),'campaign':active_campaign(d,time.time()),'stripe':stripe_ready()}

def set_product(d,p):
    k=p.get('key');base=defaults().get(k)
    if not base:raise ValueError('Producto desconocido.')
    v=dict(name=txt(p.get('name'),80),cents=integer(p.get('cents'),50,1000000),discount=integer(p.get('discount'),0,90),enabled=p.get('enabled') is True)
    # Editable limits are enforced in runtime; capabilities/categories cannot be fabricated.
    for field,hi in [('slots',300),('ai',100000),('bits',1000000),('credits',1000000),('bits_price',1000000)]:
        if field in base and field in p:v[field]=integer(p[field],1,hi)
    d['catalog'][k]=v

def set_campaign(d,p):
    start=integer(p.get('start'),0,4102444800);end=integer(p.get('end'),start+1,4102444800)
    items=p.get('items',[])
    if not isinstance(items,list) or not all(isinstance(x,str) for x in items) or not set(items)<=set(defaults()):raise ValueError('Productos inválidos.')
    d['campaign']=dict(enabled=p.get('enabled') is True,title=txt(p.get('title'),140),start=start,end=end,discount=integer(p.get('discount'),0,90),items=items)

def guild_rank(gid):return max((g['product'].get('guild_rank',0) for g in active_grants(load(),gid=gid)),default=0)
def annual(gid):
    values=[g['product'].get('annual') for g in active_grants(load(),gid=gid)];return 'private_bot' if 'private_bot' in values else 'branding' if 'branding' in values else None

def personal_snapshot(who):
    from nexus_premium import PLANS
    rows=[g for g in active_grants(load(),who=who) if g['product'].get('personal') in PLANS]
    if not rows:return None
    g=max(rows,key=lambda x:(PLANS[x['product']['personal']]['rank'],x['expires']));key=g['product']['personal'];p=PLANS[key]
    return dict(plan=key,name=p['name'],active=True,rank=p['rank'],expires=g['expires'],limit=g['product'].get('slots',0),servers=list(g['guilds']),status='active',commerce=True)

def wallet(d,who):return d['wallets'].setdefault(str(who),{'bits':0,'credits':0})
def grant(d,who,p,months,guilds=(),days=None):
    who=uid(who);guilds=list(dict.fromkeys(uid(x) for x in guilds));slots=p.get('slots',0)
    if len(guilds)>slots:raise ValueError('Demasiados servidores.')
    w=wallet(d,who);w['bits']+=p.get('bits',0);w['credits']+=p.get('credits',0)
    if slots or p.get('ai') or p.get('personal') or p.get('annual'):
        key=secrets.token_hex(12);now=int(time.time());duration=days if days is not None else months*30 if p.get('months') else p['days']
        # Separate non-overlapping renewals for identical product and assignments.
        same=[g['expires'] for g in d['grants'].values() if g['user']==who and not g.get('revoked') and g['expires']>now and g['product'].get('key')==p.get('key') and g['guilds']==guilds]
        start=max([now,*same]);d['grants'][key]=dict(id=key,user=who,product=copy.deepcopy(p),guilds=guilds,start=start,expires=start+duration*DAY)
        return key
    return None

# Only started grants count as entitlements. Queued renewals are kept visible in account.
def active_grants(d,who=None,gid=None,now=None):
    now=time.time() if now is None else now
    return [g for g in d['grants'].values() if not g.get('revoked') and g.get('start',0)<=now<g['expires'] and (who is None or g['user']==str(who)) and (gid is None or str(gid) in g.get('guilds',[]))]

def owned(bot,who,ids):
    if not isinstance(ids,list) or len(ids)>300:raise ValueError('Servidores inválidos.')
    ids=list(dict.fromkeys(uid(x) for x in ids))
    for gid in ids:
        g=bot.get_guild(int(gid))
        if not g or str(g.owner_id)!=str(who):raise PermissionError('Debes ser propietario del servidor y NexusGuard debe estar dentro.')
    return ids

def assign(bot,d,who,gid,grant_id=None):
    gid=owned(bot,who,[gid])[0]
    rows=[g for g in active_grants(d,who) if g['product'].get('slots',0) and (not grant_id or g['id']==grant_id)]
    if any(gid in g['guilds'] for g in rows):return
    g=next((g for g in rows if len(g['guilds'])<g['product']['slots']),None)
    if not g:raise ValueError('No tienes una plaza de servidor disponible.')
    g['guilds'].append(gid)
    # Keep prepaid renewals tied to the same selection.
    for other in d['grants'].values():
        if other['user']==g['user'] and not other.get('revoked') and other['product'].get('key')==g['product'].get('key') and other['start']>=g['expires'] and len(other['guilds'])<other['product']['slots'] and gid not in other['guilds']:other['guilds'].append(gid)
    save(d)

def hash_code(code):
    if not isinstance(code,str) or len(code)>100:raise ValueError('Código inválido.')
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()

def gift_code():return 'NG-'+secrets.token_hex(16).upper()
def complete(d,row,actor):
    if row['status']=='fulfilled':return
    if row['status']!='pending':raise ValueError('Pedido no pendiente.')
    if row['gift']:
        code=gift_code();d['gifts'][hash_code(code)]={'product':row['product'],'months':row['months'],'order':row['id'],'redeemed':None};row['code']=code
    else:grant(d,row['buyer'],row['product'],row['months'],row['guilds'])
    row.update(status='fulfilled',verified_by=str(actor),paid_at=int(time.time()))

def preview(d,code):
    g=d['gifts'].get(hash_code(code))
    if not g or g['redeemed']:raise ValueError('Código inválido o ya canjeado.')
    return {'product':g['product'],'months':g['months']}

def redeem(bot,d,who,code,ids):
    g=d['gifts'].get(hash_code(code));preview(d,code)
    grant(d,who,g['product'],g['months'],owned(bot,who,ids));g['redeemed']=str(who);g['redeemed_at']=int(time.time());d['orders'][g['order']].pop('code',None)
    save(d)

def create_order(bot,d,who,p):
    key=p.get('key');prod=catalog(d).get(key)
    if not prod or not prod.get('enabled',True):raise ValueError('Producto no disponible.')
    months=integer(p.get('months',1),1,12) if prod.get('months') else 1
    isgift=p.get('gift') is True;ids=owned(bot,who,p.get('guilds',[])) if not isgift else []
    if len(ids)>prod.get('slots',0):raise ValueError('Demasiados servidores.')
    method=p.get('method','manual')
    if method not in ('manual','stripe'):raise ValueError('Forma de pago inválida.')
    if method=='stripe' and not public()['stripe']:raise ValueError('Pago con tarjeta no configurado.')
    if sum(r['status']=='pending' and r['buyer']==str(who) for r in d['orders'].values())>=15:raise ValueError('Demasiados pedidos pendientes. Cancela los que no uses.')
    key=secrets.token_hex(16);row=dict(id=key,buyer=str(who),product=prod,months=months,gift=isgift,guilds=ids,amount=prod['total']*months,status='pending',method=method,created=int(time.time()));d['orders'][key]=row;save(d);return row

def wallet_summary(d,who):
    # Read-only: do not create or modify a wallet just by viewing the dock.
    w=d['wallets'].get(str(who),{})
    return {'bits':w.get('bits',0),'credits':w.get('credits',0)}

def pending_orders(d):
    active=[]; removed=[]
    for row in d['orders'].values():
        if row['status']!='pending':continue
        case=d.get('payment_cases',{}).get(row['id'],{})
        target=removed if row['method']=='manual' and case.get('archived') else active
        target.append({k:v for k,v in row.items() if k!='code'})
    return active[-200:],removed[-200:]

def account(bot,d,who,admin=False):
    _,sources,_=ai_sources(bot,who,0)
    pending,removed=pending_orders(d) if admin else ([],[])
    return {'ai_active':bool(sources),'ai_remaining':sum(max(0,q-d['usage'].get(k,0)) for k,q in sources),'wallet':wallet_summary(d,who),'grants':[g for g in d['grants'].values() if g['user']==str(who) and not g.get('hidden')],'orders':[r for r in d['orders'].values() if r['buyer']==str(who) and not r.get('hidden')][-100:],'guilds':[{'id':str(g.id),'name':g.name} for g in getattr(bot,'guilds',[]) if str(g.owner_id)==str(who)],'pending':pending,'pending_without_chat':removed}

def ai_sources(bot,who,gid,review=False,*,ledger=None):
    d=load() if ledger is None else ledger; now=time.time(); sources=[]
    if review:
        # Security review consumes the server owner's eligible grant, not the sender's.
        guild=bot.get_guild(int(gid));who=getattr(guild,'owner_id',None)
        if who is None:return d,[],None
    who=str(who)
    for g in active_grants(d,who):
        p=g['product'];quota=p.get('ai',0)
        if not quota and p.get('personal')=='eternity':quota=300
        if quota and (not review or str(gid) in g['guilds'] or (p['category']=='ai' and p.get('key')!='ai_business')):
            cycle=int((now-g['start'])//(30*DAY));sources.append((g['id']+':'+str(cycle),quota))
    premium=getattr(bot,'premium',None)
    if premium:
        legacy=getattr(premium,'_legacy_snapshot',premium.snapshot)(who)
        if legacy.get('rank',0)>=4 and (not review or str(gid) in legacy.get('servers',[])):
            sources.append(('eternity:'+who+':'+datetime.now(timezone.utc).strftime('%Y-%m'),300))
    return d,sources,who

# Community access is opt-in by the actual owner. Never spend their permanent wallet
# on another member, and never multiply a subscription's quota by its server slots.
SHARED_FIELDS=frozenset({'ai_shared_enabled','ai_shared_scope','ai_shared_roles','ai_shared_daily'})

def shared_config(bot,gid):
    getter=getattr(bot,'nexus_ai_config',None)
    return getter(int(gid)) if getter and gid else {}

def shared_sources(bot,d,guild):
    if not guild:return []
    who=str(guild.owner_id);gid=str(guild.id);now=time.time();sources=[]
    grants=active_grants(d,who=who,now=now)
    premium=getattr(bot,'premium',None)
    legacy=getattr(premium,'_legacy_snapshot',premium.snapshot)(who) if premium else {}
    legacy_linked=bool(legacy.get('active') and gid in legacy.get('servers',[]))
    premium_linked=legacy_linked or any(gid in g['guilds'] and g['product'].get('guild_rank',0)>0 for g in grants)
    for g in grants:
        p=g['product'];quota=p.get('ai',0) or (300 if p.get('personal')=='eternity' else 0)
        linked=gid in g['guilds']
        # Standalone AI plans without slots can sponsor a Premium server the buyer owns.
        if quota and (linked or (premium_linked and p.get('category')=='ai' and not p.get('slots'))):
            sources.append((g['id']+':'+str(int((now-g['start'])//(30*DAY))),quota))
    if legacy_linked and legacy.get('rank',0)>=4:
        sources.append(('eternity:'+who+':'+datetime.now(timezone.utc).strftime('%Y-%m'),300))
    return sources

def shared_summary(bot,guild,cfg=None,*,ledger=None):
    cfg=shared_config(bot,guild.id) if cfg is None else cfg
    d=load() if ledger is None else ledger
    sources=shared_sources(bot,d,guild)
    return {'eligible':bool(sources),'enabled':cfg.get('ai_enabled',True) and cfg.get('ai_shared_enabled') is True and str(cfg.get('ai_shared_owner',''))==str(guild.owner_id),
            'total':sum(q for _,q in sources),
            'remaining':sum(max(0,q-d['usage'].get(k,0)) for k,q in sources)}

def _shared_access(bot,d,who,gid,member=None):
    if not gid:return [],None,None
    guild=bot.get_guild(int(gid))
    if not guild:return [],None,None
    cfg=shared_config(bot,gid)
    if cfg.get('ai_shared_enabled') is not True or not cfg.get('ai_enabled',True) or str(cfg.get('ai_shared_owner',''))!=str(guild.owner_id):return [],None,None
    if member is None:member=getattr(guild,'get_member',lambda _:None)(int(who))
    if (not member or str(member.id)!=str(who) or getattr(member,'bot',False)
            or str(getattr(getattr(member,'guild',None),'id',''))!=str(gid)):
        return [],None,None
    mode=cfg.get('ai_shared_scope','all')
    if mode=='roles':
        allowed=set(map(str,cfg.get('ai_shared_roles') or []))-{str(gid)}
        if not allowed.intersection(str(r.id) for r in getattr(member,'roles',())):return [],None,None
    elif mode!='all':return [],None,None
    try:limit=max(1,min(100,int(cfg.get('ai_shared_daily','10'))))
    except (TypeError,ValueError):limit=10
    day=datetime.now(timezone.utc).strftime('%Y-%m-%d')
    return shared_sources(bot,d,guild),f'{day}:{gid}:{who}',limit

def ai_access(bot,who,gid,review=False,*,member=None):
    d,sources,_=ai_sources(bot,who,gid,review)
    if sources:return True
    if review:return False
    shared,_,_=_shared_access(bot,d,who,gid,member)
    return bool(shared)

def reserve_ai(bot,who,gid,review=False,*,member=None):
    d,sources,payer=ai_sources(bot,who,gid,review)
    for key,quota in sources:
        if d['usage'].get(key,0)<quota:
            d['usage'][key]=d['usage'].get(key,0)+1;save(d);return ('usage',key)
    if sources and d['wallets'].get(payer,{}).get('credits',0)>0:
        wallet(d,payer)['credits']-=1;save(d);return ('credits',payer)
    if review:return None
    shared,day_key,limit=_shared_access(bot,d,who,gid,member)
    if not shared:return None
    daily=d.setdefault('shared_daily',{})
    if daily.get(day_key,0)>=limit:return None
    for key,quota in shared:
        if d['usage'].get(key,0)>=quota:continue
        # Daily buckets are bounded; leave yesterday for in-flight refunds at midnight.
        today=day_key.split(':',1)[0]
        from datetime import timedelta
        cutoff=(datetime.fromisoformat(today)-timedelta(days=1)).date().isoformat()
        for old in list(daily):
            if old.split(':',1)[0]<cutoff:daily.pop(old,None)
        daily[day_key]=daily.get(day_key,0)+1
        d['usage'][key]=d['usage'].get(key,0)+1
        save(d);return ('shared',key,day_key)
    return None

def disabled_ai_penalty(who,event):
    # A Discord message/interaction can be delivered again; debit only once.
    # Never touch subscription quotas, another member, NexusBits or shared funds.
    who=str(who);event=str(event)
    d=load();seen=d.setdefault('ai_disabled_attempts',{})
    if event in seen:return 0
    w=d['wallets'].get(who,{})
    balance=max(0,int(w.get('credits',0)))
    amount=min(100,balance)
    if amount:w['credits']=balance-amount
    seen[event]=amount
    while len(seen)>4096:seen.pop(next(iter(seen)))
    save(d)
    return amount

def refund_ai(ticket):
    if not ticket:return
    d=load();typ,key=ticket[:2]
    if typ in ('usage','shared'):d['usage'][key]=max(0,d['usage'].get(key,0)-1)
    elif typ=='credits':wallet(d,key)['credits']+=1
    else:return
    if typ=='shared':
        daily=d.setdefault('shared_daily',{});day_key=ticket[2]
        if day_key in daily:daily[day_key]=max(0,daily[day_key]-1)
    save(d)

async def action(bot,who,p):
    who=uid(who)
    if not isinstance(p,dict):raise ValueError('Solicitud inválida.')
    op=p.get('action');d=load()
    if op=='wallet_summary':return wallet_summary(d,who)
    if op=='account':
        import config
        return account(bot,d,who,int(who) in config.OWNER_IDS)
    if op=='notice_status':
        owner(who)
        from nexus_announcements import notice_summary, ensure_promotion_worker
        ensure_promotion_worker(bot)
        return notice_summary(d,bot)
    if op=='order':return create_order(bot,d,who,p)
    if op=='gift_preview':return preview(d,p.get('code'))
    if op=='redeem':redeem(bot,d,who,p.get('code'),p.get('guilds',[]));return {'ok':True}
    if op=='assign':assign(bot,d,who,p.get('guild'),p.get('grant'));return {'ok':True}
    if op=='cancel':
        r=d['orders'].get(p.get('id'))
        if not r or r['buyer']!=who or r['status']!='pending' or r['method']!='manual':raise ValueError('Solo puedes cancelar pedidos manuales pendientes.')
        r['status']='cancelled';save(d);return {'ok':True}
    if op=='cashshop':
        prod=catalog(d).get(p.get('key'));cost=prod.get('bits_price',0) if prod and prod.get('enabled',True) else 0
        if not cost or wallet(d,who)['bits']<cost:raise ValueError('Saldo insuficiente o producto no disponible.')
        wallet(d,who)['bits']-=cost;grant(d,who,prod,1);save(d);return {'ok':True,'wallet':wallet(d,who)}
    owner(who)
    if op in ('product','campaign'):
        from nexus_announcements import observe_ledger, wake_worker
        observe_ledger(d)
        if op=='product':set_product(d,p)
        else:set_campaign(d,p)
        queued=observe_ledger(d)
        save(d);wake_worker(bot);return {'ok':True,'notice_queued':queued}
    elif op=='announce_campaign':
        from nexus_announcements import announce_campaign, wake_worker
        announce_campaign(d,retry_unknown_dms=p.get('retry_unknown_dms') is True)
        save(d);wake_worker(bot);return {'ok':True,'notice_queued':True}
    elif op=='approve':
        r=d['orders'].get(p.get('id'))
        if not r or r['method']!='manual' or p.get('verified') is not True:raise ValueError('Confirma el pago manual primero.')
        complete(d,r,who)
    elif op=='grant':
        target=uid(p.get('target'));prod=catalog(d).get(p.get('key'))
        if not prod:raise ValueError('Producto inválido.')
        grant(d,target,prod,integer(p.get('months',1),1,12),owned(bot,target,p.get('guilds',[])))
    elif op=='balance':
        target=uid(p.get('target'));typ=p.get('type')
        if typ not in ('bits','credits'):raise ValueError('Saldo inválido.')
        delta=integer(p.get('amount'),-1000000,1000000);w=wallet(d,target)
        if w[typ]+delta<0:raise ValueError('Saldo insuficiente.')
        w[typ]+=delta
    elif op=='revoke':
        g=d['grants'].get(p.get('id'))
        if not g:raise ValueError('Concesión inexistente.')
        g['revoked']=True;g['revoked_by']=who
    elif op=='lookup':return account(bot,d,uid(p.get('target')))
    else:raise ValueError('Acción inválida.')
    save(d);return {'ok':True}
