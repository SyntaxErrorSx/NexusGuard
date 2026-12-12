"""Stripe hosted payment, optional. Verify signed event and exact order totals."""
import hashlib,hmac,json,os,time,re
import requests
from urllib.parse import urlsplit
from nexus_commerce import load,save,complete,stripe_ready

def configured():return stripe_ready()
def origin():
    v=os.getenv('NEXUS_SHOP_ORIGIN','https://crimsonguard.onrender.com').rstrip('/')
    p=urlsplit(v)
    if p.scheme!='https' or not p.hostname or p.path or p.username or p.password or p.query or p.fragment:raise ValueError('Origen de tienda inválido.')
    return v

def create(row):
    if not configured():raise ValueError('Stripe no configurado.')
    base=origin();key=os.environ['STRIPE_SECRET_KEY']
    fields={'mode':'payment','payment_method_types[0]':'card','success_url':base+'/tienda?payment=received','cancel_url':base+'/tienda?payment=cancelled','client_reference_id':row['id'],'metadata[order_id]':row['id'],'line_items[0][price_data][currency]':'usd','line_items[0][price_data][product_data][name]':row['product']['name']+(f" · {row['months']} meses" if row['product'].get('months') else ''),'line_items[0][price_data][unit_amount]':row['amount'],'line_items[0][quantity]':1}
    try:
        r=requests.post('https://api.stripe.com/v1/checkout/sessions',data=fields,auth=(key,''),headers={'Idempotency-Key':'nexus-'+row['id']},timeout=10,allow_redirects=False)
        if r.status_code!=200:raise ValueError('Stripe no pudo abrir el pago. Contacta con soporte.')
        data=r.json();url=data['url'];p=urlsplit(url)
        if p.scheme!='https' or p.hostname!='checkout.stripe.com' or not re.fullmatch(r'cs_(test|live)_[A-Za-z0-9]+',data['id']):raise ValueError('Respuesta de Stripe inválida.')
        return {'url':url,'session':data['id']}
    except (requests.RequestException,KeyError,TypeError):raise ValueError('Stripe no disponible. Intenta nuevamente.') from None

def event(raw,signature,secret,now=None):
    now=time.time() if now is None else now
    try:
        parts=[x.split('=',1) for x in signature.split(',')];stamp=int(next(v for k,v in parts if k=='t'))
        expected=hmac.new(secret.encode(),str(stamp).encode()+b'.'+raw,hashlib.sha256).hexdigest()
        if abs(now-stamp)>300 or not any(k=='v1' and hmac.compare_digest(v,expected) for k,v in parts):raise ValueError()
        obj=json.loads(raw)
        if not isinstance(obj,dict):raise ValueError()
        return obj
    except (ValueError,StopIteration,TypeError):raise PermissionError('Firma Stripe inválida.') from None

def fulfill(ev):
    if ev.get('type') not in ('checkout.session.completed','checkout.session.async_payment_succeeded'):return {'ok':True}
    obj=ev.get('data',{}).get('object',{});oid=obj.get('metadata',{}).get('order_id');d=load();r=d['orders'].get(oid)
    if not r or r['method']!='stripe':return {'ok':True}
    if obj.get('payment_status')!='paid':return {'ok':True}
    # Metadata is created server-side. No client amount, currency, or plan is accepted.
    if obj.get('client_reference_id')!=oid or obj.get('currency')!='usd' or obj.get('amount_total')!=r['amount'] or obj.get('mode')!='payment' or obj.get('livemode')!=os.environ.get('STRIPE_SECRET_KEY','').startswith('sk_live_') or (r.get('session') and r['session']!=obj.get('id')):raise ValueError('Pago no coincide con el pedido.')
    r['session']=obj['id'];complete(d,r,'stripe');save(d);return {'ok':True}
