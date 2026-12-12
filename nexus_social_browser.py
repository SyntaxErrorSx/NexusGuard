"""Read-only Chromium profile reader. No authentication or challenge bypass."""
import asyncio
import html
import os
import re
from urllib.parse import urlsplit

from nexus_social_sources import ProviderError, PublicRateLimit

PUBLIC_INTERVAL = 300
PUBLIC_RETRY = 600
PUBLIC_RATE_LIMIT_RETRY = 1800
# One browser at a time: protect RAM on small Render instances.
_browser_lock = asyncio.Lock()
_DOMAINS = {
    'instagram': ('instagram.com', 'cdninstagram.com', 'fbcdn.net', 'facebook.com'),
    'tiktok': ('tiktok.com', 'tiktokcdn.com', 'tiktokcdn-us.com', 'tiktokv.com', 'byteoversea.com', 'ibytedtos.com'),
}


def profile_url(platform, handle):
    if platform not in _DOMAINS or not re.fullmatch(r'[a-z0-9_.]{1,30}', handle) or handle in ('.', '..'):
        raise ProviderError('Perfil público inválido')
    return ('https://www.tiktok.com/@' if platform == 'tiktok' else 'https://www.instagram.com/') + handle + '/'


def same_profile(platform, handle, url):
    try:
        u = urlsplit(url)
        expected = ('@' if platform == 'tiktok' else '') + handle
        return (u.scheme == 'https' and u.hostname in (platform+'.com', 'www.'+platform+'.com')
                and not u.username and not u.password and u.port in (None, 443)
                and u.path.strip('/').casefold() == expected.casefold())
    except (ValueError, TypeError, AttributeError):
        return False


def allowed_request(platform, url, method, kind):
    try:
        u = urlsplit(url)
        h = u.hostname or ''
        return (method in ('GET', 'HEAD', 'OPTIONS') and kind not in ('media', 'font', 'image', 'websocket')
                and u.scheme == 'https' and not u.username and not u.password and u.port in (None, 443)
                and any(h == d or h.endswith('.'+d) for d in _DOMAINS[platform]))
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


async def read_profile(page, platform, handle):
    from nexus_social_public import parse_public
    from playwright.async_api import TimeoutError as BrowserTimeout
    url = profile_url(platform, handle)
    response = await page.goto(url, wait_until='domcontentloaded', timeout=12000)
    if response is None:
        raise ProviderError('Navegador: sin respuesta del perfil')
    if response.status == 429:
        raise PublicRateLimit('Navegador: HTTP 429 · límite de consultas públicas', getattr(response, 'headers', {}).get('retry-after'))
    if response.status != 200:
        raise ProviderError(f'Navegador: HTTP {response.status} · consulta pública no disponible')
    if not same_profile(platform, handle, page.url):
        raise ProviderError('Navegador: redirección a login o acceso restringido · usa OAuth')
    # The page can insert video links after its initial HTML has loaded.
    selector = ('a[href*="/@'+handle+'/video/"]' if platform == 'tiktok'
                else 'main a[href*="/reel/"]')
    try:
        await page.locator(selector).first.wait_for(state='attached', timeout=4500)
    except BrowserTimeout:
        pass  # TikTok may still contain public hydration data.
    if not same_profile(platform, handle, page.url):
        raise ProviderError('Navegador: acceso restringido o login obligatorio · usa OAuth')
    if await page.locator('input[type="password"], iframe[src*="captcha"], [id="captcha-verify-container"]').count():
        raise ProviderError('Navegador: login o verificación requerida · usa OAuth')
    if platform == 'instagram':
        # Only read the profile's main grid, not suggested posts outside it.
        # Confirm that the visible heading or canonical metadata belongs to the requested profile.
        data = await page.evaluate('''() => ({
          urls: Array.from(document.querySelectorAll('head link[rel="canonical"], head meta[property="og:url"]')).map(n => n.getAttribute('href') || n.getAttribute('content') || ''),
          headings: Array.from(document.querySelectorAll('main h1, main h2, main header h1, main header h2')).map(n => n.textContent.trim()),
          links: Array.from(document.querySelectorAll('main article a[href], main a[href*="/reel/"]')).slice(0, 200).map(n => n.getAttribute('href'))
        })''')
        confirmed = any(same_profile(platform, handle, u) for u in data['urls']) or any(h.lstrip('@').casefold() == handle for h in data['headings'])
        if not confirmed:
            raise ProviderError('Instagram: navegador no confirmó la identidad del perfil · usa OAuth')
        body = '<script type="application/json">{"username":"'+handle+'"}</script>' + ''.join('<a href="'+html.escape(link, quote=True)+'"></a>' for link in data['links'] if isinstance(link,str))
    else:
        body = await page.content()
    if len(body) > 4_000_000:
        raise ProviderError('Navegador: respuesta demasiado grande')
    return parse_public(platform, handle, body)


async def fetch_browser(platform, handle):
    profile_url(platform, handle)
    try:
        from playwright.async_api import async_playwright, Error as BrowserError
    except ImportError:
        raise ProviderError('Navegador no instalado · instala Playwright y Chromium en Render') from None
    async with _browser_lock:
        # Bound each browser lifecycle, including launch and navigation.
        try:
            async with asyncio.timeout(35):
                os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', '0')
                async with async_playwright() as pw:
                    options = {'headless': True, 'timeout': 10000,
                               'env': {k:os.environ[k] for k in ('PATH','HOME','LANG','LC_ALL','TMPDIR','LD_LIBRARY_PATH') if k in os.environ}}
                    executable = os.getenv('NEXUS_SOCIAL_CHROMIUM_PATH','').strip()
                    if executable:
                        options['executable_path'] = executable
                    browser = await pw.chromium.launch(**options)
                    try:
                        context = await browser.new_context(accept_downloads=False, service_workers='block')
                        async def route_request(route):
                            req = route.request
                            if allowed_request(platform, req.url, req.method, req.resource_type):
                                await route.continue_()
                            else:
                                await route.abort()
                        await context.route('**/*', route_request)
                        # Stop WebSockets as well; never interact with login/captcha prompts.
                        async def close_socket(ws):
                            await ws.close()
                        await context.route_web_socket('**/*', close_socket)
                        page = await context.new_page()
                        return await read_profile(page, platform, handle)
                    finally:
                        await browser.close()
        except ProviderError:
            raise
        except asyncio.TimeoutError:
            raise ProviderError('Navegador: tiempo de consulta agotado · reintento posterior') from None
        except BrowserError:
            raise ProviderError('Navegador Chromium no disponible o perfil inaccesible · revisa instalación y acceso público') from None
