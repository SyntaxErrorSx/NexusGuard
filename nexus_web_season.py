"""Owner-controlled seasonal presentation; independent of commerce and Discord assets."""
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from nexus_storage import atomic_json, read_json

FILE = 'ng_web_season.json'
COLOMBIA = timezone(timedelta(hours=-5))
EFFECTS = ('off', 'auto', 'snow', 'pumpkins', 'starfall')
ICONS = ('auto', 'classic', 'christmas', 'halloween', 'custom')
DEFAULT = {'effect': 'off', 'promo_icon': 'auto', 'image_url': ''}
_LOCK = threading.RLock()


def season(now=None):
    now = datetime.now(COLOMBIA) if now is None else now.astimezone(COLOMBIA)
    md = (now.month, now.day)
    if (11, 30) <= md <= (12, 31):
        return 'christmas'
    if (10, 1) <= md <= (11, 1):
        return 'halloween'
    return 'classic'


def image_origin(value):
    # Do not fetch remotely on the server. Only the visitor's browser loads an
    # explicitly configured HTTPS image. The CSP permits just this origin.
    if not isinstance(value, str) or not value or len(value) > 2048 or any(ord(c) < 33 or ord(c) > 126 or c in '\\<>"\'' for c in value):
        raise ValueError('Introduce una URL HTTPS de imagen válida.')
    try:
        p = urlsplit(value)
        host = p.hostname or ''
        if (p.scheme != 'https' or p.username is not None or p.password is not None or
            p.port not in (None, 443) or p.fragment or not re.fullmatch(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?', host) or
            host.endswith(('.local', '.localhost', '.internal', '.test', '.invalid', '.home', '.lan'))):
            raise ValueError
    except ValueError:
        raise ValueError('Usa una URL HTTPS de un dominio público, sin credenciales ni puerto personalizado.') from None
    return 'https://' + host


def validate(data):
    if not isinstance(data, dict):
        raise ValueError('Configuración inválida.')
    effect = data.get('effect', 'off')
    icon = data.get('promo_icon', 'auto')
    url = data.get('image_url', '')
    if effect not in EFFECTS or icon not in ICONS or not isinstance(url, str):
        raise ValueError('Elige una opción válida.')
    url = url.strip()
    if url or icon == 'custom':
        image_origin(url)
    return {'effect': effect, 'promo_icon': icon, 'image_url': url}


def load():
    with _LOCK:
        try:
            return validate(read_json(FILE, DEFAULT))
        except (OSError, ValueError, TypeError):
            logging.getLogger(__name__).warning('Configuración estacional no disponible; efectos desactivados.')
            return dict(DEFAULT)


def save(data):
    clean = validate(data)
    with _LOCK:
        atomic_json(FILE, clean)
    return clean


def is_dashboard(path):
    return path in ('/dashboard', '/server') or path.startswith(('/dashboard/', '/server/'))


def presentation(settings, path, campaign=False, now=None):
    current = season(now)
    dashboard = is_dashboard(path)
    effect = settings['effect']
    if effect == 'auto':
        effect = {'christmas': 'snow', 'halloween': 'pumpkins'}.get(current, 'off')
    icon = settings['promo_icon']
    if icon == 'auto':
        icon = current
    image = settings['image_url'] if icon == 'custom' and campaign and not dashboard else ''
    return {
        'season': current,
        'favicon': '/static/season/' + current + '.svg' if current != 'classic' else '/static/favicon.png',
        'effect': effect,
        'promo_icon': icon,
        'promo_src': '' if dashboard else image or ('/static/season/' + icon + '.svg' if icon in ('christmas', 'halloween') else ''),
        'image_origin': image_origin(image) if image else '',
    }
