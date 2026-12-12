"""Personal account verification. No provider tokens are persisted or sent to browsers."""
import os, hashlib, base64, re, time
from urllib.parse import urlencode
import requests
ORIGIN='https://crimsonguard.onrender.com'
PROVIDERS={'twitch':('TWITCH_CLIENT_ID','TWITCH_CLIENT_SECRET','https://id.twitch.tv/oauth2/authorize','https://id.twitch.tv/oauth2/token'),'kick':('KICK_CLIENT_ID','KICK_CLIENT_SECRET','https://id.kick.com/oauth/authorize','https://id.kick.com/oauth/token')}
def available(p):return p in PROVIDERS and all(os.getenv(k,'').strip() for k in PROVIDERS[p][:2])
def redirect_uri(p):return ORIGIN+'/oauth/personal/'+p+'/callback'
def credentials(p):
    if not available(p):raise ValueError('Proveedor no configurado.')
    a,b,auth,token=PROVIDERS[p];return os.environ[a],os.environ[b],auth,token
def authorization(p,state,verifier):
    cid,_,auth,_=credentials(p);q=dict(client_id=cid,response_type='code',redirect_uri=redirect_uri(p),state=state,scope='user:read' if p=='kick' else '')
    if p=='kick':q.update(code_challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('='),code_challenge_method='S256')
    return auth+'?'+urlencode(q)
def exchange(p,code,verifier):
    cid,secret,_,token_url=credentials(p);data=dict(client_id=cid,client_secret=secret,code=code,redirect_uri=redirect_uri(p),grant_type='authorization_code')
    if p=='kick':data['code_verifier']=verifier
    try:
        r=requests.post(token_url,data=data,timeout=10,allow_redirects=False);r.raise_for_status();token=r.json()['access_token']
        if p=='twitch':
            r=requests.get('https://id.twitch.tv/oauth2/validate',headers={'Authorization':'OAuth '+token},timeout=10,allow_redirects=False);r.raise_for_status();d=r.json()
            if d['client_id']!=cid:raise ValueError()
            ident,username=d['user_id'],d['login']
        else:
            r=requests.get('https://api.kick.com/public/v1/users',headers={'Authorization':'Bearer '+token},timeout=10,allow_redirects=False);r.raise_for_status();rows=r.json()['data']
            if len(rows)!=1:raise ValueError()
            ident,username=rows[0]['user_id'],rows[0].get('name') or rows[0].get('username')
        if not re.fullmatch(r'\d{1,30}',str(ident)) or not isinstance(username,str) or not 1<=len(username)<=100:raise ValueError()
        # No ongoing authorization is required for a verified identity snapshot. Discard tokens.
        return {'id':str(ident),'name':username,'verified_at':int(time.time())}
    except (requests.RequestException,KeyError,TypeError,ValueError,IndexError):raise ValueError('La plataforma no confirmó la identidad. Revisa redirect URL y permisos.') from None
