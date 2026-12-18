"""NexusGuard V10: public site + authenticated live control panel. One bot process."""
import asyncio, concurrent.futures, os, re, secrets, time, threading, math
from datetime import timedelta
from collections import OrderedDict
from werkzeug.exceptions import HTTPException
from nexus_web_sessions import WebSessions
from nexus_rate_limits import DISCORD_COOLDOWN, retry_after
import nexus_web_season as web_season
from urllib.parse import urlencode, urlsplit
from dotenv import load_dotenv
from flask import Flask, abort, jsonify, redirect, render_template, request, session, url_for, send_from_directory, g
import requests
from werkzeug.serving import make_server, WSGIRequestHandler

class SafeRequestHandler(WSGIRequestHandler):
    def log_request(self, code='-', size='-'):
        if self.path.split('?', 1)[0] == '/callback' or self.path.startswith(('/oauth/social/','/oauth/personal/')):
            self.log('info', 'OAuth callback · HTTP %s', code)
        else:
            super().log_request(code,size)
from dashboard_fields import SECTIONS, validate_patch
from nexus_integrations import INTEGRATIONS, integration_enabled
load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY','').strip() or secrets.token_hex(32)
SESSION_DAYS=30
REDIRECT = os.getenv('DISCORD_REDIRECT_URI','http://localhost:8080/callback').strip()
CLIENT_ID = os.getenv('DISCORD_CLIENT_ID','').strip()
CLIENT_SECRET = os.getenv('DISCORD_CLIENT_SECRET','').strip()
app.config.update(SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SECURE=REDIRECT.startswith('https://'),SESSION_COOKIE_SAMESITE='Lax',MAX_CONTENT_LENGTH=1500000,PERMANENT_SESSION_LIFETIME=timedelta(days=SESSION_DAYS),SESSION_REFRESH_EACH_REQUEST=False)
API='https://discord.com/api/v10'
_sessions={}; _lock=threading.RLock(); _bridge=None; _loop=None
_session_store=None
_guild_cache=OrderedDict()
_guild_lock=threading.Lock()
_refresh_lock=threading.Lock()

def https_url(s):
    try:
        p=urlsplit(s); return s if p.scheme=='https' and p.hostname and not p.username and not p.password else ''
    except ValueError: return ''

def invite(gid=None):
    base=https_url(os.getenv('NEXUS_INVITE_URL',''))
    if not base and CLIENT_ID.isdigit():
        base='https://discord.com/oauth2/authorize?'+urlencode(dict(client_id=CLIENT_ID,scope='bot applications.commands',permissions='0'))
    if base and gid: base+=('&' if '?' in base else '?')+urlencode(dict(guild_id=gid,disable_guild_select='true'))
    return base

def session_store():
    global _session_store
    if _session_store is None:
        _session_store=WebSessions(app.secret_key)
    return _session_store

def current():
    if hasattr(g,'nexus_session'): return g.nexus_session
    sid=session.get('sid'); g.nexus_session=None
    if not sid:return None
    now=time.time()
    with _lock:
        row=_sessions.get(sid)
        if row and row['expires']>now and row.get('_checked',0)>time.monotonic()-30:
            g.nexus_session=row;return row
        # Compatibility for in-memory transient/test sessions created before migration.
        if row and row['expires']<1_000_000_000 and row['expires']>time.monotonic():
            g.nexus_session=row;return row
        try: fresh=session_store().get(sid)
        except Exception as exc:
            app.logger.warning('Session storage unavailable: %s',type(exc).__name__)
            g.session_unavailable=True;return None
        if fresh:
            if row: row.update(fresh)
            else: row=fresh
            row['_checked']=time.monotonic()
            if len(_sessions)>=2048 and sid not in _sessions:_sessions.pop(next(iter(_sessions)))
            _sessions[sid]=row;g.nexus_session=row
        else: _sessions.pop(sid,None)
    return g.nexus_session

def rate_unavailable():
    seconds=max(1,math.ceil(DISCORD_COOLDOWN.remaining()))
    g.discord_retry_after=seconds
    abort(503,description='Discord limitó temporalmente las solicitudes. Tu sesión se conserva. Intenta nuevamente más tarde.')

def check_cooldown():
    if DISCORD_COOLDOWN.remaining():rate_unavailable()

def note_limit(response):
    delay=retry_after(response)
    app.logger.warning('Discord HTTP 429; retry after %.0fs',delay)
    DISCORD_COOLDOWN.block(delay);rate_unavailable()

def discord_get(path,token,params=None):
    check_cooldown()
    try:
        r=requests.get(API+path,headers={'Authorization':'Bearer '+token},params=params,timeout=8,allow_redirects=False)
        if r.status_code==401: abort(401,description='Tu autorización de Discord venció. Cierra sesión y vuelve a entrar.')
        if r.status_code==429: note_limit(r)
        if r.status_code==403: abort(403,description='Discord rechazó la autorización. Vuelve a iniciar sesión.')
        if r.status_code!=200: abort(503,description=f'Discord no respondió correctamente (HTTP {r.status_code}).')
        try: return r.json()
        except ValueError: abort(503,description='Discord devolvió una respuesta inválida.')
    except requests.RequestException: abort(503,description='No se pudo conectar con Discord.')

def oauth_token(data):
    check_cooldown()
    try:r=requests.post(API+'/oauth2/token',data=dict(data,client_id=CLIENT_ID,client_secret=CLIENT_SECRET),timeout=10,allow_redirects=False)
    except requests.RequestException:abort(503,description='No se pudo conectar con Discord para completar OAuth.')
    if r.status_code==429:note_limit(r)
    if r.status_code!=200:
        status,message=oauth_exchange_error(r)
        if data.get('grant_type')=='refresh_token':
            try:invalid=r.json().get('error')=='invalid_grant'
            except (ValueError,AttributeError):invalid=False
            if invalid:
                with _lock:
                    try:session_store().revoke(session.get('sid'))
                    except Exception:abort(503,description='No se pudo invalidar la sesión vencida.')
                    _sessions.pop(session.get('sid'),None)
                session.clear();g.nexus_session=None
                abort(401,description='Tu autorización de Discord venció o fue revocada. Inicia sesión nuevamente.')
        abort(status,description=message)
    try:
        result=r.json()
        if not isinstance(result.get('access_token'),str) or not result['access_token']:raise ValueError()
        ttl=int(result['expires_in'])
        if ttl<=0:raise ValueError()
        return result
    except (ValueError,KeyError,TypeError,AttributeError):abort(503,description='Discord devolvió una respuesta OAuth inválida.')

def access_token(u):
    with _refresh_lock:
        if u.get('token_expires',float('inf'))>time.time()+60:return u['token']
        if not u.get('refresh_token'):abort(401,description='Tu autorización venció. Vuelve a iniciar sesión.')
        data=oauth_token({'grant_type':'refresh_token','refresh_token':u['refresh_token']})
        updated=dict(u,token=data['access_token'],refresh_token=data.get('refresh_token') or u['refresh_token'],token_expires=time.time()+int(data['expires_in']))
        with _lock:
            # Do not resurrect a session concurrently revoked by logout.
            if _sessions.get(session.get('sid')) is not u:abort(401)
            try:session_store().save(session['sid'],updated)
            except Exception:abort(503,description='No se pudo guardar la renovación de sesión. Intenta iniciar sesión nuevamente.')
            u.update(updated)
        return u['token']

def authorized_guilds(u):
    # Cache discovery only. All server access is still checked live by the bridge.
    uid=str(u['profile']['id']); key=(uid,session.get('sid'))
    with _guild_lock:
        cached=_guild_cache.get(key)
        if cached and cached[0]>time.monotonic(): rows=cached[1]
        else:
            token=access_token(u);rows=[];after=None
            for _ in range(25):
                params={'limit':200,'with_counts':'true'}
                if after:params['after']=after
                page=discord_get('/users/@me/guilds',token,params)
                if not isinstance(page,list):abort(503)
                rows.extend(page)
                if len(page)<200:break
                after=page[-1]['id']
            _guild_cache[key]=(time.monotonic()+120,rows)
            _guild_cache.move_to_end(key)
            while len(_guild_cache)>512:_guild_cache.popitem(last=False)
    access=bridge('delegated_guilds',uid=int(uid))
    return [r for r in rows if r.get('owner') or (r['id'] not in access['excluded'] and (int(r.get('permissions',0)) & (8|32) or r['id'] in access['admins']))]

def bridge(action,**kw):
    if _loop is None or _bridge is None or not _loop.is_running(): abort(503,description='El bot aún no está conectado.')
    future=asyncio.run_coroutine_threadsafe(_bridge(action,**kw),_loop)
    try: return future.result(timeout=60 if action in ('social_oauth','v14_personal','commerce_checkout','payments','owner_panel','v142_global') else 25 if action in ('social','v14_manage','verification_publish','member_card_preview','event_studio') else 12)
    except concurrent.futures.TimeoutError:
        future.cancel(); abort(503,description='El bot tardó demasiado. Recarga para confirmar el estado.')
    except PermissionError as exc: abort(403,description=str(exc) or 'No tienes los permisos necesarios para esta acción / You do not have permission for this action.')
    except LookupError: abort(404)
    except ValueError as e: abort(400,description=str(e))
    except RuntimeError as exc:
        if str(exc)=='Discord no disponible' and DISCORD_COOLDOWN.remaining():rate_unavailable()
        # Only known, safe messages are exposed; log no credentials or payloads.
        safe={'Bot no listo':'El bot todavía está iniciando.', 'Discord no disponible':'No se pudo comprobar tu membresía en Discord. Intenta nuevamente.', 'No se pudo guardar':'No se pudo guardar en el almacenamiento del bot.', 'No se pudo consultar Discord.':'No se pudo consultar Discord.', 'No se pudo generar la vista previa.':'No se pudo generar la vista previa.', 'Discord no confirmó la acción; actualiza la lista antes de repetir.':'Discord no confirmó la acción; actualiza la lista antes de repetir.'}
        abort(503,description=safe.get(str(exc),'El bot no está disponible. Intenta nuevamente.'))

def require_user():
    u=current()
    if not u:
        if getattr(g,'session_unavailable',False):abort(503,description='Almacenamiento de sesiones temporalmente no disponible. Tu cookie se conserva.')
        abort(401)
    if u.get('token_expires',float('inf'))<=time.time()+60:access_token(u)
    return u

def verify_csrf(u):
    if not secrets.compare_digest(str(request.headers.get('X-CSRF-Token') or request.form.get('csrf') or ''),u['csrf']): abort(403,description='Sesión de seguridad desactualizada. Recarga la página / Security session outdated. Reload the page.')

def require_guild(gid):
    u=require_user()
    if not re.fullmatch(r'[0-9]{15,22}',gid): abort(403)
    # Every per-guild route calls the bridge, which fetches the current member
    # and checks live Discord permissions before reading or changing any data.
    # The OAuth guild list is only needed for discovering servers, not for writes.
    return u

@app.context_processor
def context():
    u=current()
    lang=session.get('lang') or (request.accept_languages.best_match(['es','en','pt','de','fr']) or 'es')
    from nexus_languages import label, UI
    from nexus_web_translate import translated
    from nexus_translation import local_text as control_text
    def local_label(value):
        return translated(lang,value) or (control_text(lang,value) if control_text(lang,value)!=value else label(lang,value))
    def local_text(es,en):
        if lang=='es':return es
        return translated(lang,es) or UI.get(lang,{}).get(es) or (label(lang,es) if label(lang,es)!=es else en)
    import config
    from nexus_commerce import load,active_campaign
    campaign=active_campaign(load(),time.time())
    seasonal_settings=web_season.load()
    seasonal=web_season.presentation(seasonal_settings,request.path,bool(campaign))
    from nexus_owner_extras import load as load_owner_extras
    owner_extras=load_owner_extras()
    origins=[seasonal.get('image_origin','')]
    for value in [owner_extras.get('background_url',''),*owner_extras.get('cards',{}).values()]:
        try:
            from nexus_web_season import image_origin
            origins.append(image_origin(value) if value else '')
        except ValueError:pass
    g.owner_image_origins=' '.join(dict.fromkeys(x for x in origins if x))
    g.seasonal_image_origin=seasonal['image_origin']
    uid=str(u['profile']['id']) if u else ''
    partner_row=owner_extras.get('partners',{}).get(uid,{}) if uid else {}
    is_partner=partner_row.get('status')=='approved'
    is_support_user=bool(u and (int(uid) in config.OWNER_IDS or uid in owner_extras.get('support_ids',[])))
    return dict(seasonal=seasonal,seasonal_settings=seasonal_settings,owner_extras=owner_extras,commerce_campaign=campaign,is_bot_owner=bool(u and int(uid) in config.OWNER_IDS),is_partner=is_partner,is_support_user=is_support_user,can_global_ban=bool(u and __import__('nexus_owner_extras').is_global_ban_operator(int(uid))),lang=lang,L=local_label,T=local_text,user=u['profile'] if u else None,csrf=u['csrf'] if u else '',invite_url=invite(),support_url='https://discord.gg/XmuCeFAKdy',integrations=INTEGRATIONS, integration_status={k:integration_enabled(k) for _,_,k,_ in INTEGRATIONS}, share_origin='https://www.nexusforms.lat')

@app.before_request
def limit_request():
    if request.content_length and request.path.startswith('/api/v12/') and request.content_length>400000:abort(400,description='Imagen o solicitud demasiado grande')
    if request.content_length and request.path.startswith(('/api/v14/','/api/v142/guard/')) and request.content_length>1450000:abort(400,description='Imagen o solicitud demasiado grande')
    if request.content_length and request.path.startswith('/api/member-card-preview/') and request.content_length>400000:abort(400,description='Imagen o solicitud demasiado grande')
    if request.content_length and request.content_length>32768 and not request.path.startswith(('/api/config/','/api/member-card-preview/','/api/premium-features/','/api/v12/','/api/v142/guard/','/api/v14/','/api/commerce/stripe-webhook','/api/payments')):
        abort(400,description='Solicitud demasiado grande')

@app.after_request
def security(r):
    r.headers['X-Content-Type-Options']='nosniff'; r.headers['X-Frame-Options']='DENY'; r.headers['Referrer-Policy']='no-referrer'
    r.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' https://cdn.discordapp.com https://media.discordapp.net https://cdn.simpleicons.org https://cdn.jsdelivr.net data:; script-src 'self' https://www.youtube.com https://s.ytimg.com; style-src 'self'; connect-src 'self' https://www.youtube.com https://youtubei.googleapis.com; frame-src https://www.youtube.com https://www.youtube-nocookie.com; media-src 'self' https://*.googlevideo.com; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if request.path in ('/activity','/activity/'):
        r.headers.pop('X-Frame-Options',None)
        r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors https://discord.com https://*.discord.com https://*.discordsays.com; base-uri 'none'; form-action 'none'"
    origins=getattr(g,'owner_image_origins','')
    if origins:
        r.headers['Content-Security-Policy']=r.headers['Content-Security-Policy'].replace('data:; script-src',f'data: {origins}; script-src',1)
    if not request.path.startswith('/static/'): r.headers['Cache-Control']='no-store'
    return r

@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(503)
@app.errorhandler(500)
def error(e):
    if request.path.startswith(('/api/','/activity/api/')): response=app.make_response((jsonify(error='Error interno del servicio. Revisa la consola del servidor (HTTP 500).' if e.code==500 else e.description),e.code))
    else: response=app.make_response((render_template('error.html',code=e.code,message=e.description),e.code))
    if e.code==503 and getattr(g,'discord_retry_after',0):response.headers['Retry-After']=str(g.discord_retry_after)
    return response

@app.get('/')
def index():
    return render_template('home.html')


from flask import Response

@app.get('/sitemap.xml')
def sitemap():
    base_url = 'https://www.nexusforms.lat'

    pages = [
        ('/', 'weekly', '1.0'),
        ('/premium', 'monthly', '0.8'),
        ('/tienda', 'weekly', '0.8'),
        ('/estado', 'daily', '0.5'),
    ]

    urls = ''.join(
        f'<url><loc>{base_url}{path}</loc>'
        f'<changefreq>{frequency}</changefreq>'
        f'<priority>{priority}</priority></url>'
        for path, frequency, priority in pages
    )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + urls +
        '</urlset>'
    )

    return Response(xml, mimetype='application/xml')


@app.get('/premium')
def premium_page():
    from nexus_premium import PLANS, REQUIRED, plan_for
    from nexus_commerce import public
    return render_template('premium.html',plans=PLANS,required=[(k,plan_for(k)) for k in REQUIRED],commerce=public())

@app.get('/tienda')
def shop_page():
    from nexus_commerce import public
    return render_template('tienda.html',commerce=public())

@app.get('/tienda.html')
def shop_old():return redirect('/tienda',301)

@app.get('/pagos')
@app.get('/pagos.html')
def payment_page():
    require_user()
    from nexus_commerce import public,load
    from nexus_payments import settings
    data=public(); product=data['products'].get(request.args.get('producto',''))
    if not product or not product['enabled']:abort(404)
    cfg=settings(load())
    return render_template('pagos.html',product=product,commerce=data,methods=[m for m in cfg['methods'] if m['enabled']],ticket_enabled=bool(cfg.get('guild')),gift=request.args.get('regalo')=='1')

@app.get('/pagos-soporte')
@app.get('/pagos y soporte.html')
def payment_support():
    require_user()
    return render_template('pagos_soporte.html')

@app.get('/tickets')
def web_tickets_page():
    require_user()
    return render_template('tickets.html')

@app.route('/api/payments',methods=['GET','POST'])
def payments_api():
    u=require_user()
    if request.method=='GET':p={'action':'list'}
    else:
        verify_csrf(u);p=request.get_json(silent=True)
        if not isinstance(p,dict):abort(400)
    return jsonify(bridge('payments',uid=int(u['profile']['id']),payload=p))

@app.get('/dashboard/owner')
def owner_panel():
    from nexus_owner_panel import require_owner
    u=require_user()
    try: require_owner(int(u['profile']['id']))
    except PermissionError:abort(403)
    return render_template('owner_panel.html')

@app.route('/api/owner-panel',methods=['GET','POST'])
def owner_panel_api():
    from nexus_owner_panel import require_owner, OPERATIONS
    u=require_user();uid=int(u['profile']['id'])
    try:require_owner(uid)
    except PermissionError:abort(403)
    if request.method=='POST':
        verify_csrf(u);p=request.get_json(silent=True)
        if not isinstance(p,dict) or p.get('action') not in ({'broadcast','provider_set','community_set','join_mode_set','bot_join_mode_set','premium_status_format_set','emoji_status','expiry_notice_save'} | OPERATIONS):abort(400)
    else:p={'action':{'provider':'provider_status','operations':'operations_status','community':'community_status','emojis':'emoji_status','expiry_notice':'expiry_notice_status','premium_status_format':'premium_status_format_status'}.get(request.args.get('view'),'status')}
    return jsonify(bridge('owner_panel',uid=uid,payload=p))

@app.get('/partners')
def partners_page():
    u=require_user()
    from nexus_owner_extras import load as load_extras
    mine=load_extras().get('partners',{}).get(str(u['profile']['id']))
    return render_template('partners.html',mine=mine)

@app.route('/api/partners',methods=['GET','POST'])
def partners_api():
    u=require_user();uid=int(u['profile']['id'])
    from nexus_owner_extras import load as load_extras,create_partner
    if request.method=='GET':return jsonify({'mine':load_extras().get('partners',{}).get(str(uid))})
    verify_csrf(u);payload=request.get_json(silent=True)
    try:return jsonify({'ok':True,'partner':create_partner(uid,u['profile'],payload)})
    except ValueError as exc:abort(400,description=str(exc))

@app.route('/api/partners/chat',methods=['GET','POST'])
def partners_chat_api():
    u=require_user();uid=int(u['profile']['id']);from nexus_owner_extras import partner_chat
    if request.method=='GET':
        try:return jsonify(partner_chat(uid))
        except KeyError:abort(404)
    verify_csrf(u);payload=request.get_json(silent=True) or {}
    try:return jsonify(partner_chat(uid,message=payload.get('message')))
    except (KeyError,ValueError) as exc:abort(400,description=str(exc))

@app.get('/api/site-music')
def site_music_api():
    from nexus_owner_extras import load as load_extras
    return jsonify({'music_urls':load_extras().get('music_urls',[])})

@app.route('/api/owner-extras',methods=['GET','POST'])
def owner_extras_api():
    from nexus_owner_panel import require_owner
    u=require_user();uid=int(u['profile']['id'])
    try:require_owner(uid)
    except PermissionError:abort(403)
    from nexus_owner_extras import load as load_extras,save_settings,public_settings
    if request.method=='GET':return jsonify(public_settings(load_extras()))
    verify_csrf(u)
    try:return jsonify({'ok':True,**save_settings(request.get_json(silent=True))})
    except ValueError as exc:abort(400,description=str(exc))

@app.route('/api/owner-partners',methods=['GET','POST'])
def owner_partners_api():
    from nexus_owner_panel import require_owner
    u=require_user();uid=int(u['profile']['id'])
    try:require_owner(uid)
    except PermissionError:abort(403)
    from nexus_owner_extras import load as load_extras,partner_review,partner_chat
    if request.method=='GET':return jsonify({'partners':list(load_extras().get('partners',{}).values())})
    verify_csrf(u);p=request.get_json(silent=True) or {};pid=str(p.get('id',''))
    try:
        if p.get('action')=='review':
            partner=partner_review(uid,pid,p.get('decision'),p.get('note',''))
            delivery=None
            if p.get('decision')=='approved' and partner.get('guild_id'):
                try:delivery=bridge('owner_partner_approve',uid=uid,partner=partner)
                except Exception as exc:delivery={'role_assigned':False,'dm_sent':False,'reason':type(exc).__name__}
            return jsonify({'ok':True,'partner':partner,'discord_delivery':delivery})
        if p.get('action')=='message':return jsonify(partner_chat(uid,owner=True,partner_id=pid,message=p.get('message')))
        abort(400)
    except (KeyError,ValueError) as exc:abort(400,description=str(exc))

@app.route('/api/web-tickets',methods=['GET','POST'])
def web_tickets_api():
    u=require_user();uid=int(u['profile']['id']);from nexus_owner_extras import load as load_extras,create_ticket,ticket_message
    if request.method=='GET':
        rows=load_extras().get('tickets',{})
        from nexus_owner_extras import is_support
        owner=is_support(uid)
        visible=list(rows.values()) if owner else [r for r in rows.values() if r.get('user_id')==str(uid)]
        return jsonify({'tickets':[r for r in visible if owner or r.get('status')!='deleted']})
    verify_csrf(u);p=request.get_json(silent=True) or {}
    try:return jsonify({'ok':True,'ticket':create_ticket(uid,u['profile'],p)})
    except ValueError as exc:abort(400,description=str(exc))

@app.route('/api/web-tickets/<ticket_id>/messages',methods=['GET','POST'])
def web_ticket_messages_api(ticket_id):
    u=require_user();uid=int(u['profile']['id']);from nexus_owner_extras import load as load_extras,ticket_message
    from nexus_owner_extras import is_support
    owner=is_support(uid)
    row=load_extras().get('tickets',{}).get(ticket_id)
    if not row or (not owner and row.get('user_id')!=str(uid)):abort(404)
    if request.method=='GET':return jsonify(row)
    verify_csrf(u);p=request.get_json(silent=True) or {}
    try:return jsonify(ticket_message(uid,ticket_id,p.get('message',''),owner=owner))
    except (KeyError,ValueError,PermissionError) as exc:abort(400,description=str(exc))

@app.route('/api/web-tickets/<ticket_id>',methods=['PATCH','DELETE'])
def web_ticket_manage_api(ticket_id):
    u=require_user();uid=int(u['profile']['id'])
    from nexus_owner_extras import is_support,edit_ticket,delete_ticket
    owner=is_support(uid);verify_csrf(u)
    try:
        if request.method=='PATCH': return jsonify({'ok':True,'ticket':edit_ticket(uid,ticket_id,request.get_json(silent=True) or {},owner=owner)})
        return jsonify(delete_ticket(uid,ticket_id,owner=owner))
    except KeyError: abort(404)
    except PermissionError: abort(403)
    except ValueError as exc: abort(400,description=str(exc))

@app.get('/dashboard/commerce')
def commerce_admin():
    import config
    u=require_user()
    if int(u['profile']['id']) not in config.OWNER_IDS:abort(403)
    from nexus_commerce import public
    from nexus_commerce import load
    data=public();data['campaign']=load()['campaign']
    return render_template('commerce_admin.html',commerce=data)

@app.post('/dashboard/commerce/season')
def commerce_season_save():
    import config
    u=require_user()
    if int(u['profile']['id']) not in config.OWNER_IDS:abort(403)
    verify_csrf(u)
    try:
        web_season.save(dict(effect=request.form.get('effect'),promo_icon=request.form.get('promo_icon'),image_url=request.form.get('image_url','')))
    except ValueError as exc:
        abort(400,description=str(exc))
    except OSError:
        abort(503,description='No se pudo guardar la configuración estacional.')
    return redirect('/dashboard/commerce?season_saved=1#ng-season-admin',code=303)

@app.get('/api/commerce/wallet')
def commerce_wallet_summary():
    u=require_user()
    return jsonify(bridge('commerce',uid=int(u['profile']['id']),payload={'action':'wallet_summary'}))

@app.route('/api/commerce',methods=['GET','POST'])
def commerce_api():
    u=require_user();uid=int(u['profile']['id'])
    if request.method=='GET':return jsonify(bridge('commerce',uid=uid,payload={'action':'account'}))
    verify_csrf(u);p=request.get_json(silent=True)
    if not isinstance(p,dict):abort(400)
    if p.get('action')=='checkout':return jsonify(bridge('commerce_checkout',uid=uid,id=p.get('id')))
    return jsonify(bridge('commerce',uid=uid,payload=p))

@app.post('/api/commerce/stripe-webhook')
def stripe_webhook():
    from nexus_checkout import event,configured
    if not configured():abort(404)
    try:ev=event(request.get_data(),request.headers.get('Stripe-Signature',''),os.environ['STRIPE_WEBHOOK_SECRET'])
    except PermissionError:abort(403)
    return jsonify(bridge('commerce_webhook',event=ev))

@app.route('/api/premium-features/<gid>',methods=['GET','POST'])
def premium_features(gid):
    u=require_guild(gid)
    if request.method=='POST':verify_csrf(u)
    payload=request.get_json(silent=True) if request.method=='POST' else {'action':'list'}
    return jsonify(bridge('premium_features',gid=int(gid),uid=int(u['profile']['id']),payload=payload))

@app.get('/language/<lang>')
def set_language(lang):
    if lang not in ('es','en','pt','de','fr'): abort(404)
    session['lang']=lang
    dest=request.args.get('next','/')
    # Only local absolute paths, never scheme-relative URLs.
    if not re.fullmatch(r'/(?:premium|tienda|dashboard|commands|estado|pagos|pagos-soporte|terminos|privacidad|terminos\.html|privacidad\.html|documentacion\.html|server/[0-9]{15,22})?',dest):dest='/'
    return redirect(dest)

@app.route('/api/premium',methods=['GET','POST'])
def premium_api():
    u=require_user(); uid=int(u['profile']['id'])
    if request.method=='GET':return jsonify(bridge('premium_me',uid=uid))
    verify_csrf(u); data=request.get_json(silent=True)
    if not isinstance(data,dict):abort(400)
    action=data.get('action')
    if action=='request' and set(data)=={'action','plan'}:return jsonify(bridge('premium_request',uid=uid,plan=data['plan']))
    if action=='role' and set(data)=={'action','guild'}:return jsonify(bridge('premium_role',uid=uid,guild=data['guild']))
    if action=='lookup' and set(data)=={'action','target'}:return jsonify(bridge('premium_lookup',uid=uid,target=data['target']))
    if action=='revoke' and set(data)=={'action','target'}:return jsonify(bridge('premium_revoke',uid=uid,target=data['target']))
    if action=='grant' and set(data) in ({'action','target','plan','days'},{'action','target','plan','days','guild'}):return jsonify(bridge('premium_grant',uid=uid,target=data['target'],plan=data['plan'],days=data['days'],guild=data.get('guild') or None))
    if action=='annual_revoke' and set(data)=={'action','target'}:return jsonify(bridge('premium_annual_revoke',uid=uid,target=data['target']))
    if action=='annual' and set(data)=={'action','target','plan'}:return jsonify(bridge('premium_annual',uid=uid,target=data['target'],plan=data['plan']))
    abort(400)

@app.route('/api/v12/<gid>',methods=['GET','POST'])
def v12_manage(gid):
    u=require_guild(gid)
    if request.method=='POST':verify_csrf(u)
    payload=request.get_json(silent=True) if request.method=='POST' else {'action':'list'}
    return jsonify(bridge('v12_manage',gid=int(gid),uid=int(u['profile']['id']),payload=payload))

@app.get('/terminos.html')
def terms_old():return redirect('/terminos',301)
@app.get('/terminos')
def terms():return render_template('legal_v12.html',page='terms')
@app.get('/privacidad.html')
def privacy_old():return redirect('/privacidad',301)
@app.get('/privacidad')
def privacy():return render_template('legal_v12.html',page='privacy')
@app.get('/documentacion.html')
def docs():return render_template('legal_v12.html',page='docs')

@app.get('/health')
def health(): return 'OK'

@app.get('/login')
def login():
    if not CLIENT_ID or not CLIENT_SECRET or not os.getenv('SECRET_KEY','').strip(): abort(503,description='Configura las credenciales OAuth y SECRET_KEY.')
    check_cooldown()
    state=secrets.token_urlsafe(32); session['state']=state
    session['state_at']=time.time()
    return redirect('https://discord.com/oauth2/authorize?'+urlencode(dict(client_id=CLIENT_ID,redirect_uri=REDIRECT,response_type='code',scope='identify guilds',state=state)))

def oauth_exchange_error(response):
    # Never log response bodies, descriptions, codes, tokens or credentials.
    known = {
        'invalid_client': 'Discord rechazó las credenciales OAuth de la aplicación (invalid_client).',
        'invalid_grant': 'La autorización de Discord no es válida o venció (invalid_grant). Inicia sesión nuevamente.',
        'invalid_request': 'Discord rechazó los parámetros de la autorización (invalid_request).',
        'unauthorized_client': 'La aplicación no tiene autorización para este flujo OAuth (unauthorized_client).',
        'unsupported_grant_type': 'Discord no admite el tipo de autorización solicitado (unsupported_grant_type).',
        'invalid_scope': 'Discord rechazó los permisos solicitados (invalid_scope).',
    }
    try:
        body = response.json()
    except ValueError:
        body = None
    raw = body.get('error') if isinstance(body, dict) else None
    kind = raw if isinstance(raw, str) and raw in known else 'unknown'
    status = response.status_code
    app.logger.warning('Discord OAuth token exchange failed: HTTP %s; error=%s', status, kind)
    if status == 429:
        return 503, 'Discord limitó temporalmente la autorización. Intenta iniciar sesión más tarde (HTTP 429).'
    if status >= 500:
        return 503, 'Discord no está disponible temporalmente. Intenta iniciar sesión más tarde.'
    if kind in known:
        return 400, known[kind]
    return 400, f'Discord rechazó la autorización (HTTP {status}). Consulta los logs de Render.'


@app.get('/callback')
def callback():
    state=request.args.get('state',''); code=request.args.get('code','')
    if request.args.get('iss','https://discord.com')!='https://discord.com':abort(400,description='Proveedor OAuth inválido.')
    # Bot installation can return to this registered URL without a login state.
    # Treat it only as navigation: do NOT exchange a code, grant access, or trust
    # guild_id/permissions from the query. /dashboard and the bridge still verify
    # the existing session, membership and permissions independently.
    if 'state' not in request.args and 'error' not in request.args:
        gid=request.args.get('guild_id','')
        install_return=bool(re.fullmatch(r'[0-9]{15,22}',gid))
        existing_return=not session.get('state') and not gid and bool(current())
        if install_return or existing_return:
            # Preserve any login in progress in a different tab.
            return redirect('/dashboard',code=303)
    expected=session.get('state',''); issued=session.get('state_at',0)
    if not expected or not secrets.compare_digest(expected,state) or not code or not 0<=time.time()-issued<=600: abort(400,description='Autorización inválida, vencida o cancelada. Inicia sesión nuevamente.')
    # Consume only a valid, matching login state.
    session.pop('state',None); session.pop('state_at',None)
    data=oauth_token({'grant_type':'authorization_code','code':code,'redirect_uri':REDIRECT})
    token=data['access_token'];profile=discord_get('/users/@me',token)
    if not isinstance(profile,dict) or not str(profile.get('id','')).isdigit():abort(503,description='Perfil Discord inválido.')
    sid=secrets.token_urlsafe(32);now=time.time()
    row=dict(token=token,refresh_token=data.get('refresh_token',''),profile=profile,csrf=secrets.token_urlsafe(32),expires=now+SESSION_DAYS*86400,token_expires=now+int(data['expires_in']),_checked=time.monotonic())
    with _lock:
        old=session.get('sid')
        try:
            session_store().save(sid,row)
            if old:session_store().revoke(old)
        except Exception as exc:
            app.logger.warning('OAuth session save failed: %s',type(exc).__name__)
            abort(503,description='No se pudo guardar tu sesión de forma segura. Intenta nuevamente.')
        _sessions.pop(old,None)
        if len(_sessions)>=2048:_sessions.pop(next(iter(_sessions)))
        _sessions[sid]=row
    lang=session.get('lang');session.clear();session['sid']=sid;session.permanent=True;g.nexus_session=row
    if lang:session['lang']=lang
    return redirect('/dashboard')

@app.post('/logout')
def logout():
    u=current()
    if not u:
        if getattr(g,'session_unavailable',False):abort(503,description='Almacenamiento de sesiones temporalmente no disponible.')
        abort(401)
    verify_csrf(u)
    with _lock:
        try:session_store().revoke(session.get('sid'))
        except Exception:abort(503,description='No se pudo cerrar la sesión de forma segura. Intenta nuevamente.')
        _sessions.pop(session.get('sid'),None)
    session.clear();g.nexus_session=None;return redirect('/')

@app.get('/dashboard')
def dashboard_home():
    if not current():
        if getattr(g,'session_unavailable',False):abort(503,description='Almacenamiento de sesiones temporalmente no disponible.')
        return redirect('/login')
    return render_template('guilds.html')

@app.get('/server/<gid>')
def server(gid):
    if not current():
        if getattr(g,'session_unavailable',False):abort(503,description='Almacenamiento de sesiones temporalmente no disponible.')
        return redirect('/login')
    u=require_guild(gid)
    data=bridge('guild',gid=int(gid),uid=int(u['profile']['id']))
    sections=SECTIONS if data.get('access_level')!='delegated' else [s for s in SECTIONS if s[0] in {'bienvenida','ia','public-showcase'}]
    if data.get('access_level')=='delegated':
        from nexus_member_cards import CARD_KEYS
        sections=[(k,t,d,[f for f in fs if f[0] not in CARD_KEYS]) for k,t,d,fs in sections]
    sections=[(k,t,d,[f for f in fs if f[0]!='ai_provider']) for k,t,d,fs in sections]
    if not data.get('access_owner',False): sections=[(k,t,d,[f for f in fs if not f[0].startswith('ai_shared_')]) for k,t,d,fs in sections]
    if not data.get('moderation',False): sections=[(k,t,d,[f for f in fs if not f[0].startswith('ai_review_')]) for k,t,d,fs in sections if k not in {'logs','minigames','votes','memes','freegames','achievements','boost-notices','afk-notices','roleplay','invite-notices','selfroles'}]
    if not data.get('showcase_allowed',False): sections=[s for s in sections if s[0]!='public-showcase']
    with _lock:
        notice=u.get('social_message',{})
        social_message=u.pop('social_message')['message'] if notice.get('gid')==gid else ''
    from nexus_premium import PLANS, REQUIRED, plan_for
    from nexus_commerce import public
    from nexus_verification_panel import activity_available
    return render_template('server.html',guild=data,sections=sections,social_message=social_message,plans=PLANS,required=[(k,plan_for(k)) for k in REQUIRED],commerce=public(),activity_ready=activity_available())

@app.get('/server/<gid>/premium2.html')
def dashboard_premium(gid):
    u=require_guild(gid)
    data=bridge('guild',gid=int(gid),uid=int(u['profile']['id']))
    from nexus_premium import PLANS, REQUIRED, plan_for
    from nexus_commerce import public
    return render_template('premium2.html',dashboard_guild=data,plans=PLANS,required=[(k,plan_for(k)) for k in REQUIRED],commerce=public())

@app.get('/api/static-translation/catalog')
def static_translation_catalog():
    from nexus_web_translate import catalog
    return jsonify(catalog())

@app.post('/api/static-translation')
def static_translation():
    # Same-origin only; inputs must be exact catalog phrases. Never proxy arbitrary text.
    if request.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none'):abort(403)
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict) or set(payload)!={'lang','mode','phrases'}:abort(400)
    from nexus_translation import LANGS,allowed,lookup
    lang=payload['lang'];mode=payload['mode'];phrases=payload['phrases']
    if not isinstance(lang,str) or lang not in LANGS or mode not in ('normal','soft') or not isinstance(phrases,list) or len(phrases)>64 or any(not isinstance(x,str) or len(x)>500 for x in phrases):abort(400)
    from nexus_web_translate import catalog
    valid=set(catalog())
    return jsonify({x:lookup(lang,x,mode,wait=0.4) for x in phrases if x in valid and allowed(x)})

@app.route('/api/control-center/<gid>',methods=['GET','POST'])
def control_center(gid):
    u=require_guild(gid);args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='GET':return jsonify(bridge('control_center',**args))
    verify_csrf(u);payload=request.get_json(silent=True)
    if not isinstance(payload,dict):abort(400)
    return jsonify(bridge('control_center',payload=payload,**args))

@app.route('/api/dashboard-news/<gid>',methods=['GET','POST'])
def dashboard_news(gid):
    u=require_guild(gid);args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='GET':return jsonify(bridge('dashboard_news',**args))
    verify_csrf(u)
    from config import OWNER_IDS
    if args['uid'] not in OWNER_IDS:abort(403)
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):abort(400)
    return jsonify(bridge('dashboard_news',payload=payload,**args))

@app.route('/api/permission-audit/<gid>',methods=['GET','POST'])
def permission_audit(gid):
    u=require_guild(gid);args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='GET':return jsonify(bridge('permission_audit',**args))
    verify_csrf(u);payload=request.get_json(silent=True)
    if not isinstance(payload,dict):abort(400)
    return jsonify(bridge('permission_audit',payload=payload,**args))

@app.route('/api/v14/<gid>',methods=['GET','POST'])
def v14_manage(gid):
    u=require_guild(gid)
    if request.method=='POST':verify_csrf(u)
    return jsonify(bridge('v14_manage',gid=int(gid),uid=int(u['profile']['id']),payload=request.get_json(silent=True) if request.method=='POST' else {'action':'list'}))

@app.post('/api/p14/connect/<platform>')
def v14_connect(platform):
    from nexus_v14_connections import authorization
    u=require_user();verify_csrf(u);state=secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(64)
    try:url=authorization(platform,state,verifier)
    except ValueError as e:abort(400,description=str(e))
    with _lock:u['p14_pending']={'platform':platform,'state':state,'verifier':verifier,'expires':time.monotonic()+600}
    return jsonify(url=url)

@app.get('/oauth/personal/<platform>/callback')
def v14_callback(platform):
    from nexus_v14_connections import exchange
    from werkzeug.exceptions import HTTPException
    u=require_user();state=request.args.get('state','')
    with _lock:
        p=u.get('p14_pending')
        if not p or p['platform']!=platform or p['expires']<=time.monotonic() or not secrets.compare_digest(p['state'],state):abort(400,description='Autorización inválida o vencida.')
        u.pop('p14_pending',None)
    code=request.args.get('code','')
    if request.args.get('error') or not code or len(code)>4096:message='Autorización cancelada.'
    else:
        try:
            identity=exchange(platform,code,p['verifier'])
            bridge('v14_identity',uid=int(u['profile']['id']),platform=platform,identity=identity)
            message='Identidad verificada.'
        except (ValueError,HTTPException):message='No se pudo verificar la identidad. Revisa la configuración de la plataforma.'
    with _lock:u['p14_notice']=message
    return redirect('/dashboard#personal',code=303)

@app.route('/api/p14',methods=['GET','POST'])
def v14_personal():
    u=require_user()
    if request.method=='POST':verify_csrf(u)
    result=bridge('v14_personal',uid=int(u['profile']['id']),payload=request.get_json(silent=True) if request.method=='POST' else {'action':'list'})
    if request.method=='POST' and (request.get_json(silent=True) or {}).get('action')=='settings':session['lang']=result['lang']
    with _lock: result['notice']=u.pop('p14_notice','')
    return jsonify(result)

@app.get('/api/guilds')
def guilds():
    u=require_user(); rows=authorized_guilds(u); live=bridge('guilds')
    return jsonify([dict(id=g['id'],name=g['name'],icon=g.get('icon'),installed=g['id'] in live,members=live.get(g['id'],{}).get('members'),invite=invite(g['id'])) for g in rows])

@app.get('/estado.html')
def status_legacy(): return redirect('/estado',code=301)

@app.get('/estado')
def status_page(): return render_template('estado.html')

@app.get('/api/public-overview')
def public_overview():
    # Read-only cache from the bot's gateway; never request member lists or API probes.
    try: return jsonify(bridge('public_overview'))
    except HTTPException as exc:
        if exc.code!=503:raise
        from nexus_public_web import unavailable
        return jsonify(unavailable())

@app.get('/api/status')
def status():
    try:data=bridge('status')
    except HTTPException as exc:
        if exc.code!=503:raise
        data=dict(online=False,servers=None,members=None,latency_ms=None,maintenance=True,shards=[],services=[{'name':'Discord Gateway','state':'unavailable'}],uptime_seconds=None,updated=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
    try:
        from nexus_status_history import record
        data['incidents']=record(data)
    except Exception:
        data['incidents']=[]
    return jsonify(data)

@app.route('/api/owner-voice-channels',methods=['GET','POST'])
def owner_voice_channels_api():
    from nexus_owner_panel import require_owner
    u=require_user();uid=int(u['profile']['id'])
    try:require_owner(uid)
    except PermissionError:abort(403)
    if request.method=='GET':return jsonify(bridge('owner_voice_channels',uid=uid,payload={'action':'list'}))
    verify_csrf(u);payload=request.get_json(silent=True) or {};payload['action']='create'
    return jsonify({'ok':True,**bridge('owner_voice_channels',uid=uid,payload=payload)})

@app.get('/api/commands')
def commands(): return jsonify(bridge('commands'))

@app.get('/api/commands/<gid>')
def guild_commands(gid):
    u=require_guild(gid)
    return jsonify(bridge('guild_commands',gid=int(gid),uid=int(u['profile']['id'])))

@app.get('/activity')
@app.get('/activity/')
def verification_activity_page():
    from nexus_verification_panel import activity_available
    if not activity_available():abort(404)
    return render_template('verification_activity.html',client_id=CLIENT_ID)

@app.get('/activity/assets/<name>')
def verification_activity_assets(name):
    from nexus_verification_panel import activity_available
    if not activity_available() or name not in ('verification-activity.bundle.js','verification-activity.css'):abort(404)
    return send_from_directory(app.static_folder,name)

@app.post('/activity/api/token')
def verification_activity_token():
    from nexus_verification_panel import activity_available
    if not activity_available():abort(404)
    data=request.get_json(silent=True)
    if not isinstance(data,dict) or not isinstance(data.get('code'),str) or not 1<=len(data['code'])<=256:abort(400)
    token=oauth_token({'grant_type':'authorization_code','code':data['code']})
    return jsonify({'access_token':token['access_token']})

@app.post('/activity/api/check')
def verification_activity_check():
    from nexus_verification_panel import activity_available
    if not activity_available():abort(404)
    bearer=request.headers.get('Authorization','')
    if not bearer.startswith('Bearer ') or len(bearer)>2048:abort(401)
    data=request.get_json(silent=True)
    if not isinstance(data,dict) or data.get('step') not in ('start','finish'):abort(400)
    profile=discord_get('/users/@me',bearer[7:]);uid=int(profile['id'])
    return jsonify(bridge('verification_activity',uid=uid,instance_id=data.get('instance_id'),step=data['step'],challenge=data.get('challenge','')))

@app.route('/api/native-automod/<gid>',methods=['GET','POST'])
def native_automod(gid):
    u=require_guild(gid);args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='POST':
        verify_csrf(u);payload=request.get_json(silent=True)
        if not isinstance(payload,dict):abort(400)
        args['payload']=payload
    return jsonify(bridge('native_automod',**args))

@app.post('/api/games-panel/<gid>')
def games_panel(gid):
    u=require_guild(gid);verify_csrf(u)
    return jsonify(bridge('games_publish',gid=int(gid),uid=int(u['profile']['id'])))

@app.post('/api/selfroles-panel/<gid>')
def selfroles_panel(gid):
    u=require_guild(gid);verify_csrf(u)
    return jsonify(bridge('selfroles_publish',gid=int(gid),uid=int(u['profile']['id'])))

@app.post('/api/verification-panel/<gid>')
def verification_panel(gid):
    u=require_guild(gid);verify_csrf(u)
    return jsonify(bridge('verification_publish',gid=int(gid),uid=int(u['profile']['id'])))

@app.route('/api/event-studio/<gid>',methods=['GET','POST'])
def event_studio(gid):
    u=require_guild(gid);args=dict(gid=int(gid),uid=int(u['profile']['id']))
    payload=None
    if request.method=='POST':
        verify_csrf(u);payload=request.get_json(silent=True)
        if not isinstance(payload,dict):abort(400,description='Solicitud inválida.')
    return jsonify(bridge('event_studio',**args,payload=payload))

@app.route('/api/embed-studio/<gid>',methods=['GET','POST'])
def embed_studio(gid):
    u=require_guild(gid); args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='GET': return jsonify(bridge('embed_studio',**args))
    verify_csrf(u); data=request.get_json(silent=True)
    if not isinstance(data,dict): abort(400,description='Solicitud inválida.')
    if set(data)=={'path','style'}: return jsonify(bridge('embed_save',**args,**data))
    if set(data)=={'publish'}: return jsonify(bridge('embed_publish',**args,payload=data['publish']))
    if set(data)=={'path','style','locked'}: return jsonify(bridge('embed_global',**args,**data))
    abort(400,description='Acción inválida.')

@app.route('/api/access/<gid>',methods=['GET','POST'])
def dashboard_access(gid):
    u=require_guild(gid); args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='GET':return jsonify(bridge('access_list',**args))
    verify_csrf(u)
    return jsonify(bridge('access_change',**args,payload=request.get_json(silent=True)))

@app.route('/api/moderation/<gid>',methods=['GET','POST'])
def moderation(gid):
    u=require_guild(gid); args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='GET':
        if request.args.get('mode')=='history': return jsonify(bridge('moderation_history',**args))
        return jsonify(bridge('moderation_list',**args,mode=request.args.get('mode','members'),query=request.args.get('q',''),after=request.args.get('after')))
    verify_csrf(u)
    return jsonify(bridge('moderation_action',**args,payload=request.get_json(silent=True)))

@app.get('/studio/banner/<kind>')
def studio_banner(kind):
    from nexus_embed_studio import BANNERS
    if kind not in BANNERS: abort(404)
    from pathlib import Path
    return send_from_directory(Path(__file__).resolve().parent/'assets',kind+'.gif',mimetype='image/gif')


@app.get('/commands')
def command_page(): return render_template('commands.html')

# OAuth state lives in the existing server-side Discord session; one-time, short-lived.
@app.post('/api/social-oauth/<gid>/<platform>/start')
def social_oauth_start(platform,gid):
    from nexus_social_oauth import auth_url,PROVIDERS
    u=require_guild(gid);verify_csrf(u)
    if platform not in PROVIDERS:abort(404)
    bridge('social_oauth',gid=int(gid),uid=int(u['profile']['id']),payload={'action':'authorize','platform':platform})
    state=secrets.token_urlsafe(32)
    try:target=auth_url(platform,state)
    except ValueError as e:abort(400,description=str(e))
    with _lock:
        u['social_pending']={'state':state,'platform':platform,'gid':gid,'uid':str(u['profile']['id']),'expires':time.monotonic()+600}
    return jsonify(url=target)

@app.get('/oauth/social/<platform>/callback',strict_slashes=False)
def social_oauth_callback(platform):
    from werkzeug.exceptions import HTTPException
    u=require_user();state=request.args.get('state','')
    with _lock:
        pending=u.get('social_pending')
        if not pending or pending['platform']!=platform or pending['uid']!=str(u['profile']['id']) or pending['expires']<=time.monotonic() or not secrets.compare_digest(pending['state'],state):
            abort(400,description='Autorización inválida o vencida. Vuelve a conectar desde el dashboard.')
        u.pop('social_pending',None)
    gid=pending['gid'];target='/server/'+gid+'#social-center'
    code=request.args.get('code','')
    if request.args.get('error') or not code or len(code)>4096:
        msg='Autorización cancelada / Authorization cancelled.'
    else:
        try:
            bridge('social_oauth',gid=int(gid),uid=int(u['profile']['id']),payload={'action':'connect','platform':platform,'code':code})
            msg='✓ Cuenta conectada. Selecciona tu canal y guarda el aviso. / Account connected. Select your channel and save.'
        except HTTPException as e:
            msg=e.description if e.code in (400,403,503) else 'No se pudo conectar la cuenta / Could not connect the account.'
    # Safe static redirect; do not put authorization code or provider errors in URL.
    with _lock:u['social_message']={'gid':gid,'message':msg}
    return redirect(target,code=303)

@app.post('/api/social-oauth/<gid>/disconnect')
def social_oauth_disconnect(gid):
    u=require_guild(gid);verify_csrf(u)
    data=request.get_json(silent=True)
    if not isinstance(data,dict) or set(data)!={'id'}:abort(400,description='Solicitud inválida.')
    return jsonify(bridge('social_oauth',gid=int(gid),uid=int(u['profile']['id']),payload={'action':'disconnect','id':data['id']}))

@app.route('/api/social/<gid>',methods=['GET','POST'])
def social(gid):
    u=require_guild(gid)
    if request.method=='POST':verify_csrf(u)
    payload=request.get_json(silent=True) if request.method=='POST' else {'action':'status' if request.args.get('status')=='1' else 'list'}
    return jsonify(bridge('social',gid=int(gid),uid=int(u['profile']['id']),payload=payload))

@app.route('/api/defense/<gid>',methods=['GET','POST'])
def defense(gid):
    u=require_guild(gid)
    if request.method=='POST':verify_csrf(u)
    payload=request.get_json(silent=True) if request.method=='POST' else {'action':'status'}
    return jsonify(bridge('defense',gid=int(gid),uid=int(u['profile']['id']),payload=payload))

_card_preview_slots=threading.BoundedSemaphore(3)

@app.post('/api/member-card-preview/<gid>')
def member_card_preview(gid):
    u=require_guild(gid);verify_csrf(u)
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):abort(400,description='Solicitud inválida.')
    if not _card_preview_slots.acquire(blocking=False):
        return jsonify(error='Hay otras vistas previas en curso. Intenta de nuevo.'),429
    try:return jsonify(bridge('member_card_preview',gid=int(gid),uid=int(u['profile']['id']),payload=payload))
    finally:_card_preview_slots.release()

@app.route('/api/config/<gid>',methods=['GET','POST'])
def config(gid):
    u=require_guild(gid); args=dict(gid=int(gid),uid=int(u['profile']['id']))
    if request.method=='GET': return jsonify(bridge('guild',**args))
    verify_csrf(u)
    try: patch=validate_patch(request.get_json(silent=True))
    except ValueError as e: abort(400,description=str(e))
    return jsonify(bridge('save',patch=patch,**args))

def start_dashboard(handler,loop):
    global _bridge,_loop
    _bridge=handler; _loop=loop
    server=make_server('0.0.0.0',int(os.getenv('PORT','8080')),app,threaded=True,request_handler=SafeRequestHandler)
    threading.Thread(target=server.serve_forever,daemon=True,name='nexus-dashboard').start()
    print('  🌐 NexusGuard web + dashboard activo')
    return server

@app.route('/api/v142/guard/<gid>',methods=['GET','POST'])
def v142_guard(gid):
    u=require_guild(gid)
    if request.method=='POST':verify_csrf(u)
    return jsonify(bridge('v142_guard',gid=int(gid),uid=int(u['profile']['id']),payload=request.get_json(silent=True) if request.method=='POST' else {'action':'list'}))

@app.route('/api/v142/global',methods=['GET','POST'])
def v142_global():
    u=require_user();uid=int(u['profile']['id'])
    from nexus_owner_extras import is_global_ban_operator
    if not is_global_ban_operator(uid):abort(403)
    if request.method=='POST':verify_csrf(u)
    return jsonify(bridge('v142_global',uid=uid,payload=request.get_json(silent=True) if request.method=='POST' else {'action':'list'}))

@app.get('/dashboard/global-bans')
def v142_global_page():
    u=require_user()
    from nexus_owner_extras import is_global_ban_operator
    if not is_global_ban_operator(int(u['profile']['id'])):abort(403)
    return render_template('global_bans.html')

if __name__=='__main__':
    print('Ejecuta python bot.py para activar web y bot juntos. Vista pública solamente:')
    app.run(host='127.0.0.1',port=int(os.getenv('PORT','8080')),debug=False)

