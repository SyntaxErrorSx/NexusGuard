"""Owner-only attachment input; no code execution, no URL fetching, no persistent files."""
import asyncio,base64,io,json,re,sys,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from nexus_ai import AIError,SECRET

MAX_FILE=4*1024*1024
MAX_TOTAL=8*1024*1024
MAX_TEXT=14000
MAX_FILES=3
TEXT={'.txt','.md','.csv','.json','.xml','.html','.htm','.css','.js','.ts','.py','.yaml','.yml','.log','.sql','.ini','.toml','.java','.kt','.cpp','.c','.rs','.go','.sh'}
IMAGES={'.png','.jpg','.jpeg','.webp','.gif'}
SECRETS=re.compile(r'(?i)(?:sk[-_](?:proj[-_]|test[-_]|live[-_])?[\w-]{12,}|AKIA[A-Z0-9]{16}|gh[pousr]_[\w]{20,}|xox[baprs]-[\w-]+|(?:api[_ -]?key|client[_ -]?secret|password|bot[_ -]?token|authorization)\s*[:=]\s*["\']?[^\s"\',;]{8,})')

def checked_text(text):
    if SECRET.search(text) or SECRETS.search(text):raise AIError('El archivo contiene posibles credenciales. Retíralas antes de enviarlo a la IA.')
    return text

def document_text(ext,raw):
    if ext in TEXT:
        if raw.startswith((b'\xff\xfe',b'\xfe\xff')):text=raw.decode('utf-16')
        else:text=raw.decode('utf-8-sig')
    elif ext=='.docx':
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist()
            if len(infos)>1000 or sum(i.file_size for i in infos)>24*1024*1024:raise ValueError('large document')
            i=z.getinfo('word/document.xml')
            if i.file_size>6*1024*1024:raise ValueError('large XML')
            body=z.read(i)
            if re.search(br'<!\s*(?:DOCTYPE|ENTITY)',body,re.I):raise ValueError('unsafe XML')
            root=ET.fromstring(body);ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            text='\n'.join(''.join(t.text or '' for t in p.findall('.//w:t',ns)) for p in root.findall('.//w:p',ns))
    elif ext=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:raise ValueError('encrypted')
        if len(reader.pages)>15:raise ValueError('max 15 pages')
        text='\n'.join(page.extract_text() or '' for page in reader.pages)
    else:raise ValueError('unsupported')
    if not text.strip() or '\x00' in text:raise ValueError('no readable text')
    checked_text(text)
    return text[:MAX_TEXT]+ ('\n[Contenido recortado]' if len(text)>MAX_TEXT else '')

def worker(ext):
    # Bound PDF inflation and parser CPU independently of the bot event loop.
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(768*1024*1024,768*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(8,9))
    except (ImportError,OSError,ValueError):pass
    try:
        raw=sys.stdin.buffer.read(MAX_FILE+1)
        if len(raw)>MAX_FILE:raise ValueError('large')
        print(json.dumps({'text':document_text(ext,raw)},ensure_ascii=True))
    except AIError:print(json.dumps({'error':'credentials'}))
    except Exception:print(json.dumps({'error':'unreadable'}))

async def parse_document(ext,raw):
    proc=await asyncio.create_subprocess_exec(sys.executable,str(Path(__file__).resolve()),ext,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
    try:out,_=await asyncio.wait_for(proc.communicate(raw),12)
    except BaseException:
        if proc.returncode is None:proc.kill();await proc.wait()
        raise
    try:data=json.loads(out)
    except (ValueError,UnicodeError):data={}
    if data.get('error')=='credentials':raise AIError('El archivo contiene posibles credenciales. Retíralas antes de enviarlo a la IA.')
    if proc.returncode or not data.get('text'):raise AIError('No pude extraer texto. Usa UTF-8, DOCX o PDF de hasta 15 páginas con texto seleccionable (sin contraseña).')
    return data['text']

def image_data(raw):
    from PIL import Image,ImageOps
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>8_000_000:raise ValueError('large image')
        im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1200,1200));out=io.BytesIO();im.save(out,format='JPEG',quality=85)
    return base64.b64encode(out.getvalue()).decode('ascii')

async def read_attachments(message,bot_id):
    # Fail closed before download even if Discord permissions allow staff access.
    if message.author.id!=message.guild.owner_id or not re.search(rf'<@!?{bot_id}>',message.content or ''):
        raise AIError('Solo el propietario del servidor puede leer archivos mediante una mención directa de NexusGuard.')
    items=list(message.attachments)
    if len(items)>MAX_FILES or sum(a.size for a in items)>MAX_TOTAL:raise AIError('Máximo 3 archivos y 8 MB en total.')
    docs=[];images=[];remaining=MAX_TEXT
    for a in items:
        ext=Path(a.filename).suffix.lower()
        if ext not in TEXT|IMAGES|{'.pdf','.docx'} or a.size>MAX_FILE:raise AIError('Formato no admitido o archivo superior a 4 MB. Usa TXT, código, HTML/CSS, PDF, DOCX o imágenes.')
        try:raw=await asyncio.wait_for(a.read(),8)
        except Exception:raise AIError('No pude descargar el adjunto de Discord.') from None
        if len(raw)>MAX_FILE:raise AIError('Archivo superior a 4 MB.')
        name=checked_text(str(a.filename)[:100])
        try:
            if ext in IMAGES:images.append(await asyncio.to_thread(image_data,raw))
            else:
                text=await parse_document(ext,raw)
                if remaining<=0:raise AIError('Los documentos superan el límite de texto de esta consulta.')
                docs.append({'filename':name,'text':text[:remaining]});remaining-=len(text[:remaining])
        except AIError:raise
        except Exception:raise AIError('No pude leer el archivo de forma segura.') from None
    return docs,images

if __name__=='__main__':worker(sys.argv[1])
