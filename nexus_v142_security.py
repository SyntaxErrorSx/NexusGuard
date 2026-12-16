"""Local safety heuristics. No URL fetching, OCR, or inspection of private DMs between users."""
import re,unicodedata,io,hashlib,time
from collections import OrderedDict,deque
from urllib.parse import urlsplit
URL_RE=re.compile(r'https?://[^\s<>]+|\b(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s<>]*)?',re.I)
PROMISE=re.compile(r'\b(?:gratis|free|regal[ao]|regalando|giveaway|bonus|reward|premio|prize|claim|reclama|ganaste|winning|guaranteed|garantizado|earn|gana)\b|\$\s?\d{2,}',re.I)
ACTION=re.compile(r'\b(?:deposit[aoe]?|withdraw|retir[aoe]|reclama|claim|click|pulsa|ingresa|login|sign in|verify|verifica|connect wallet|promo(?:tional)? code|c[oó]digo promocional|promo code|introduce|usa el c[oó]digo)\b',re.I)
BRAND=re.compile(r'\b(?:mr\s*beast|nitro|steam|discord|paypal|binance|crypto|usdt|bitcoin|casino|robux)\b',re.I)
CREDENTIAL=re.compile(r'\b(?:password|contrase(?:ñ|n)a|seed phrase|recovery phrase|frase semilla|token|c[oó]digo de verificaci[oó]n)\b',re.I)
TRUSTED={'discord.com','discord.gg','discord.gift','steamcommunity.com','steampowered.com','paypal.com','youtube.com','youtu.be','twitch.tv','kick.com','instagram.com','tiktok.com','github.com'}
def _signal_text(value):
    """Normalize common invisible/leet obfuscation without changing stored content."""
    value=unicodedata.normalize('NFKC',value or '')
    value=''.join(ch for ch in value if unicodedata.category(ch) not in ('Cf','Cc') or ch in '\n\t')
    # Common Latin lookalikes used to evade keyword checks; deliberately conservative.
    return value.translate(str.maketrans({'0':'o','1':'i','3':'e','4':'a','5':'s','@':'a','$':'s'})).casefold()

SHORTENERS={'bit.ly','tinyurl.com','t.co','is.gd','cutt.ly','shorturl.at','rebrand.ly','rb.gy','lnkd.in','ow.ly','buff.ly','goo.gl','tiny.cc'}
BRAND_WORDS=('discord','steam','paypal','binance','roblox','instagram','tiktok','youtube','twitch','kick')
LOOKALIKE_PARTS=('disc0rd','d1scord','discordnitro','discord-gift','discordgift','steamcornmunity','steanm','paypa1','paypaI','instagrarn','tikt0k','y0utube','robIox')

def _url_host(raw):
    raw=(raw or '').strip().rstrip('.,;:!?)]}>\"\'')
    try:
        parsed=urlsplit(raw if '://' in raw else 'https://'+raw)
        host=(parsed.hostname or '').encode('idna').decode('ascii').lower().rstrip('.')
        return host, bool(parsed.username or parsed.password), parsed.port
    except (ValueError,UnicodeError):
        return '',False,None

def text_risk(body):
    original=unicodedata.normalize('NFKC',body or '')[:5000]
    signal=_signal_text(original)
    hosts=[];spoofed=[];shortened=[];ip_hosts=[];userinfo=[];punycode=[]
    for raw in URL_RE.findall(original):
        host,has_userinfo,port=_url_host(raw)
        if not host:continue
        hosts.append(host)
        if has_userinfo:userinfo.append(host)
        try:
            import ipaddress
            ipaddress.ip_address(host.strip('[]'));ip_hosts.append(host)
        except ValueError:pass
        if host.startswith('xn--') or '.xn--' in host:punycode.append(host)
        if any(part in host for part in LOOKALIKE_PARTS):spoofed.append(host)
        if host in SHORTENERS or any(host.endswith('.'+d) for d in SHORTENERS):shortened.append(host)
    external=any(not any(h==d or h.endswith('.'+d) for d in TRUSTED) for h in hosts)
    promise=bool(PROMISE.search(signal));action=bool(ACTION.search(signal));brand=bool(BRAND.search(signal));credential=bool(CREDENTIAL.search(signal))
    score=0;reasons=[]
    if external and promise and action:score+=3;reasons.append('external_promise_action')
    if external and credential and action:score+=3;reasons.append('external_credential_action')
    if external and promise and brand:score+=2;reasons.append('external_brand_reward')
    if promise and action and brand:score+=2;reasons.append('brand_urgency')
    if external and (spoofed or userinfo) and (brand or promise or credential):score+=3;reasons.append('brand_spoof')
    if shortened and promise and (brand or credential or action):score+=3;reasons.append('shortener_campaign')
    if ip_hosts and (promise or credential or action):score+=3;reasons.append('ip_link_campaign')
    if external and punycode and brand and (promise or action or credential):score+=3;reasons.append('punycode_brand')
    # A URL, shortener, unusual TLD, capitalization, or urgency alone never triggers a penalty.
    return {'es_scam':score>=3,'puntaje':score,'patrones':len(reasons),'razones':reasons}

def image_hash(raw):
    from PIL import Image,ImageOps
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>4_000_000:raise ValueError('Image too large')
        gray=ImageOps.exif_transpose(im).convert('L');a=gray.resize((9,8));b=gray.resize((8,9));aa=list(a.getdata());bb=list(b.getdata());h=sum(int(aa[y*9+x]>aa[y*9+x+1])<<(y*8+x) for y in range(8) for x in range(8));v=sum(int(bb[y*8+x]>bb[(y+1)*8+x])<<(y*8+x) for y in range(8) for x in range(8));return h,v
# Fingerprints of the three supplied scam examples, not the images themselves.
SAMPLES=[(11931624782294775224, 16580219942172032769), (12813826765846597085, 8710127699957272323), (13256583852121452786, 16207596993237810944)]
SAMPLES += [(12841058415603770082, 2305841911565332544), (12841045221430682338, 2305841911833768000), (12841056216580514530, 2305841911833505856)]
SAMPLES.append((2016127939023325689, 3746083515025095871)) # cropped user-provided example, no chat metadata
SAMPLES.append((11931624782294775224, 16580219942172032769)) # supplied bonus-code scam screenshot
def matches_image(raw,custom=()):
    try:h,v=image_hash(raw)
    except Exception:return False
    return any((h^a).bit_count()<=3 and (v^b).bit_count()<=3 for a,b in [*SAMPLES,*custom])
def image_bait(body,attachments):
    # A plain image alone or ordinary discussion of Nitro does not trigger this rule.
    return bool(any(is_image(a) for a in attachments) and re.fullmatch(r'\s*(?:[🎁✨🔥!]*\s*)?(?:nitro\s+(?:gratis|free)|(?:gratis|free)\s+nitro|regalo\s+nitro|nitro\s+regalado)[\s!.🎁✨🔥]*',body or '',re.I))
def is_image(a):
    return str(a.content_type or '').startswith('image/') or str(getattr(a,'filename','')).lower().endswith(('.png','.jpg','.jpeg','.webp','.gif'))
async def attachment_risk(message,custom=()):
    for a in list(message.attachments)[:3]:
        if not is_image(a) or a.size>8_000_000:continue
        try:
            raw=await a.read()
            if len(raw)<=8_000_000 and matches_image(raw,custom):return True
        except Exception:continue
    return False

def zalgo(body):
    # Multiple combining marks on a single base, not normal accents or non-Latin letters.
    run=0
    for c in unicodedata.normalize('NFD',body or ''):
        if unicodedata.category(c) in ('Mn','Me'):
            run+=1
            if run>=5:return True
        else:run=0
    return False

_history=OrderedDict()
def rule_match(m,s):
    body=m.content or '';norm=' '.join(body.casefold().split());letters=[c for c in body if c.isalpha()]
    if any(w in norm for w in s.get('words',[]) if w):return 'Palabras prohibidas'
    if s.get('caps') and len(letters)>=12 and sum(c.isupper() for c in letters)/len(letters)>.8:return 'Mayúsculas excesivas'
    if s.get('mentions') and (len(m.mentions)+len(m.role_mentions)>=6 or getattr(m,'mention_everyone',False)):return 'Spam de menciones'
    if s.get('url_burst') and len(re.findall(r'https?://[^\s<>]+',body,re.I))>=5:return 'Demasiados enlaces en un mensaje'
    if s.get('spoiler_spam') and body.count('||')>=16:return 'Spam de spoilers'
    if s.get('long_message') and len(body)>1800:return 'Mensaje demasiado largo'
    if s.get('char_repeat') and re.search(r'(\S)\1{24,}',body):return 'Repetición abusiva de caracteres'
    if s.get('zalgo') and zalgo(body):return 'Texto Zalgo'
    if s.get('lines') and re.search(r'\n\s*\n\s*\n\s*\n\s*\n',body):return 'Saltos de línea'
    if s.get('emoji') and len(re.findall(r'<a?:\w+:\d+>|[\U0001F300-\U0001FAFF]',body))>=12:return 'Spam de emojis'
    if s.get('polls') and getattr(m,'poll',None):return 'Encuestas'
    if s.get('attachments') and any(a.filename.lower().endswith(('.exe','.scr','.bat','.cmd','.msi','.ps1','.vbs','.com')) for a in m.attachments):return 'Archivo ejecutable'
    if s.get('stickers') or s.get('duplicate') or s.get('burst'):
        key=(m.guild.id,m.author.id);now=time.monotonic();q=_history.setdefault(key,deque(maxlen=16));_history.move_to_end(key)
        while len(_history)>8192:_history.popitem(last=False)
        while q and q[0][0]<now-12:q.popleft()
        mid=getattr(m,"id",None)
        # Editing the same message must not increment burst/duplicate counters.
        if mid is not None:
            for old in list(q):
                if len(old)==4 and old[3]==mid:q.remove(old)
        q.append((now,norm,len(m.stickers),mid))
        if s.get('burst') and sum(t>=now-6 for t,_,_,_ in q)>=7:return 'Spam de mensajes'
        if s.get('duplicate') and norm and sum(t>=now-12 and n==norm for t,n,_,_ in q)>=3:return 'Texto duplicado'
        if s.get('stickers') and sum(x for _,_,x,_ in q)>=5:return 'Spam de stickers'
    return ''


def verification_role(guild,role):
    """A verification role may grant normal member access, never moderation/admin powers."""
    import discord
    if not role or not guild.me or role.is_default() or role.managed or role>=guild.me.top_role:return False
    # Explicitly allow only ordinary access bits, not the broad general/text groups.
    safe=discord.Permissions.none()
    for n in ('view_channel','read_message_history','send_messages','send_messages_in_threads','connect','speak','stream','use_voice_activation','add_reactions','embed_links','attach_files','use_external_emojis','use_external_stickers','use_application_commands','change_nickname','use_soundboard','use_external_sounds','send_voice_messages','create_public_threads','create_private_threads','send_polls'):
        if hasattr(safe,n):setattr(safe,n,True)
    return not role.permissions.value & ~safe.value and not any(c.overwrites_for(role).pair()[0].value & ~safe.value for c in guild.channels)
