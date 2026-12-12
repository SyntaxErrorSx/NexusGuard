"""Conservative backoff for escaped Discord limits; normal buckets stay in discord.py."""
import asyncio
import math
import threading
import time
import logging
import inspect

LOG = logging.getLogger(__name__)

def retry_after(response=None, fallback=300):
    values=[]
    if response is not None:
        headers=getattr(response,'headers',{}) or {}
        for raw in (headers.get('Retry-After'), headers.get('X-RateLimit-Reset-After')):
            try:
                v=float(raw)
                if math.isfinite(v) and v>0: values.append(v)
            except (TypeError,ValueError): pass
        try:
            parser=getattr(response,'json',None)
            data=parser() if parser and not inspect.iscoroutinefunction(parser) else None
            if isinstance(data,dict):
                v=float(data.get('retry_after',0))
                if math.isfinite(v) and v>0: values.append(v)
        except (ValueError,TypeError,AttributeError): pass
    return max(values) if values else fallback

class Cooldown:
    def __init__(self): self.until=0.; self.lock=threading.Lock()
    def remaining(self):
        with self.lock: return max(0.,self.until-time.monotonic())
    def block(self,seconds):
        with self.lock:
            self.until=max(self.until,time.monotonic()+max(1.,seconds))

DISCORD_COOLDOWN=Cooldown()

def global_limit(response):
    headers=getattr(response,'headers',{}) or {}
    return str(headers.get('X-RateLimit-Global','')).lower()=='true' or str(headers.get('X-RateLimit-Scope','')).lower() not in ('user','shared')

async def wait_cooldown():
    while (delay:=DISCORD_COOLDOWN.remaining())>0:
        await asyncio.sleep(delay)

def install_http_guard(bot):
    """Only defer new REST calls after an escaped global 429. Never replay a mutation."""
    original=bot.http.request
    async def guarded(*args,**kwargs):
        await wait_cooldown()
        try:return await original(*args,**kwargs)
        except Exception as exc:
            if getattr(exc,'status',None)==429 and global_limit(getattr(exc,'response',None)):
                delay=retry_after(getattr(exc,'response',None))
                DISCORD_COOLDOWN.block(delay)
                LOG.warning('Discord global REST cooldown %.0fs',delay)
            raise
    bot.http.request=guarded


async def login_with_backoff(bot,token):
    import discord
    import aiohttp
    failures=0
    while not bot.is_closed():
        await wait_cooldown()
        try:
            await bot.login(token)
            return True
        except discord.LoginFailure:
            LOG.error('Discord rechazó BOT_TOKEN; web sigue disponible. Revisa las credenciales y redespliega.')
            return False
        except (discord.HTTPException,aiohttp.ClientError,OSError,asyncio.TimeoutError) as exc:
            status=getattr(exc,'status',None)
            if status is not None and status!=429 and status<500:
                LOG.error('Discord login HTTP %s; web sigue disponible.',status)
                return False
            failures+=1
            delay=min(1800, (300 if status==429 else 15)*2**min(failures-1,7))
            if status==429:
                delay=max(delay,retry_after(getattr(exc,'response',None),delay))
                DISCORD_COOLDOWN.block(delay)
            # static_login makes a new aiohttp session. Dispose of the failed one
            # and its owned connector before retrying (discord.py 2.7).
            await bot.http.close()
            bot.http.clear()
            if getattr(bot.http.connector,'closed',False): bot.http.connector=discord.utils.MISSING
            LOG.warning('Discord login HTTP %s; retry in %.0fs; web remains available',status or 'network',delay)
            await asyncio.sleep(delay)
    return False

async def connect_with_backoff(bot):
    """discord.py handles ordinary gateway resumes; cover initial gateway failures."""
    import discord
    import aiohttp
    failures=0
    while not bot.is_closed():
        await wait_cooldown()
        try:
            await bot.connect(reconnect=True)
            return
        except (discord.PrivilegedIntentsRequired, discord.ConnectionClosed) as exc:
            LOG.error('Discord gateway terminal error %s; web remains available',type(exc).__name__)
            return
        except (discord.HTTPException,discord.GatewayNotFound,aiohttp.ClientError,OSError,asyncio.TimeoutError,AttributeError) as exc:
            # discord.py 2.7 can attempt resume via a missing websocket after an
            # initial failed gateway request. Only recover that case during a limit.
            if isinstance(exc,AttributeError) and (getattr(bot,'ws',None) is not None or not DISCORD_COOLDOWN.remaining()):raise
            status=getattr(exc,'status',None)
            if status is not None and status!=429 and status<500:
                LOG.error('Discord gateway HTTP %s; web remains available',status);return
            if bot.is_closed():return
            failures+=1
            delay=min(1800,15*2**min(failures-1,7))
            if status==429:
                delay=max(delay,retry_after(getattr(exc,'response',None)))
                DISCORD_COOLDOWN.block(delay)
            delay=max(delay,DISCORD_COOLDOWN.remaining())
            LOG.warning('Discord gateway retry in %.0fs; web remains available',delay)
            await asyncio.sleep(delay)


class StatisticsBackoff:
    def __init__(self): self.entries={}
    def allowed(self,key): return time.monotonic()>=self.entries.get(key,(0,0))[0] and not DISCORD_COOLDOWN.remaining()
    def success(self,key): self.entries[key]=(time.monotonic()+300,0)
    def failure(self,key,status,response=None):
        failures=self.entries.get(key,(0,0))[1]+1
        delay=min(3600,300*2**min(failures-1,4))
        if status==429:
            delay=max(delay,retry_after(response,delay))
            if global_limit(response):DISCORD_COOLDOWN.block(delay)
        self.entries[key]=(time.monotonic()+delay,failures)
        return delay
    def prune(self,active):
        self.entries={k:v for k,v in self.entries.items() if k in active}
