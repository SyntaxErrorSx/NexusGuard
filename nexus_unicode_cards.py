"""Measure and render Unicode with actual cmap coverage rather than tofu glyphs."""
from functools import lru_cache
from pathlib import Path
import unicodedata
from dataclasses import dataclass
from PIL import ImageFont, Image, ImageDraw
from fontTools.ttLib import TTFont

ROOT=Path(__file__).resolve().parent/'.nexus-fonts'
SYSTEM=Path('/usr/share/fonts')
FALLBACKS=(ROOT/'NotoSansSinhala.ttf',SYSTEM/'truetype/noto/NotoSansSinhala-Regular.ttf',ROOT/'NotoSans-Regular.ttf',SYSTEM/'truetype/noto/NotoSans-Regular.ttf',ROOT/'NotoSansJP-Regular.otf',ROOT/'NotoSansCJKsc-Regular.otf',SYSTEM/'opentype/noto/NotoSansCJK-Regular.ttc',ROOT/'NotoSansSymbols2-Regular.ttf',SYSTEM/'truetype/noto/NotoSansSymbols2-Regular.ttf',ROOT/'NotoSansMath-Regular.ttf',SYSTEM/'truetype/noto/NotoSansMath-Regular.ttf',ROOT/'NotoSansEgyptianHieroglyphs-Regular.ttf',SYSTEM/'truetype/noto/NotoSansEgyptianHieroglyphs-Regular.ttf',ROOT/'NotoEmoji.ttf',SYSTEM/'truetype/noto/NotoSansArabic-Regular.ttf',SYSTEM/'truetype/noto/NotoSansDevanagari-Regular.ttf')
@lru_cache(maxsize=64)
def coverage(path):
    try:
        with TTFont(path,fontNumber=0,lazy=True) as f:return frozenset(f.getBestCmap() or {})
    except Exception:return frozenset()

@lru_cache(maxsize=256)
def load(path,size):
    return ImageFont.truetype(path,size)

@dataclass(frozen=True)
class ColorEmoji:
    path: str
    size: int

@lru_cache(maxsize=512)
def emoji_bitmap(path, text, size):
    # Google's bitmap font has a 109-pixel strike; render there and resize.
    f=load(path,109)
    probe=ImageDraw.Draw(Image.new('RGBA',(1,1)))
    l,t,r,b=probe.textbbox((0,0),text,font=f,anchor='ls',embedded_color=True)
    im=Image.new('RGBA',(max(1,r-l),max(1,b-t)))
    ImageDraw.Draw(im).text((-l,-t),text,font=f,anchor='ls',embedded_color=True)
    scale=size/109
    return im.resize((max(1,round(im.width*scale)),max(1,round(im.height*scale))),Image.Resampling.LANCZOS),round(l*scale),round(t*scale),probe.textlength(text,font=f)*scale

def clusters(text):
    # Keep common emoji variation selectors, skin tones, flags and ZWJ sequences.
    items=[]
    for c in text:
        cp=ord(c)
        if items and (c in ('\ufe0e','\ufe0f','\u200d','\u20e3') or 0x1f3fb<=cp<=0x1f3ff or items[-1].endswith('\u200d') or (0x1f1e6<=cp<=0x1f1ff and len(items[-1])==1 and 0x1f1e6<=ord(items[-1])<=0x1f1ff)):
            items[-1]+=c
        else:items.append(c)
    return items

def runs(text,size,bold=False):
    from nexus_rank_card import font
    primary=font(size,bold); path=getattr(primary,'path',None)
    fonts=[(primary,coverage(str(path))) if path else (primary,frozenset(range(32,127)))]
    for p in FALLBACKS:
        if p.is_file():
            try:fonts.append((load(str(p),size),coverage(str(p))))
            except OSError:pass
    result=[]
    text=unicodedata.normalize('NFC',text)
    emoji_paths=(ROOT/'NotoColorEmoji.ttf',SYSTEM/'truetype/noto/NotoColorEmoji.ttf')
    color_path=next((str(p) for p in emoji_paths if p.is_file()),None)
    for cluster in clusters(text):
        char=cluster[0]
        is_emoji=ord(char)>=0x1f000 and ord(char)<=0x1faff or '\ufe0f' in cluster
        if is_emoji and color_path and ord(char) in coverage(color_path):
            try:
                emoji_bitmap(color_path,cluster,size)
                result.append((ColorEmoji(color_path,size),cluster));continue
            except (OSError,ValueError,TypeError):pass
        if unicodedata.category(char) in ('Cc','Cf') or char in ('\ufe0e','\ufe0f'):continue
        selected=next((f for f,c in fonts if ord(char) in c),None)
        if selected is None:
            # Compatibility characters (styled letters) can still be legible.
            normalized=unicodedata.normalize('NFKC',char)
            if normalized!=char and all(ord(x) in fonts[0][1] for x in normalized):char=normalized;selected=primary
            else:char='?';selected=primary
        if result and result[-1][0] is selected:result[-1]=(selected,result[-1][1]+char)
        else:result.append((selected,char))
    return result

def advance(draw,f,t):
    return emoji_bitmap(f.path,t,f.size)[3] if isinstance(f,ColorEmoji) else draw.textlength(t,font=f)
def box(draw,f,t):
    if isinstance(f,ColorEmoji):
        im,l,top,_=emoji_bitmap(f.path,t,f.size);return l,top,l+im.width,top+im.height
    return draw.textbbox((0,0),t,font=f,anchor='ls',stroke_width=1)
def measure(draw,segments):return sum(advance(draw,f,t) for f,t in segments)

def textfit(draw,text,xy,width,size,color,bold=False,anchor='lm'):
    text=' '.join(str(text).split())[:220]
    segments=runs(text,size,bold)
    while size>17 and measure(draw,segments)>width:
        size-=1;segments=runs(text,size,bold)
    if measure(draw,segments)>width:
        while text and measure(draw,runs(text+'…',size,bold))>width:text=text[:-1]
        segments=runs(text+'…',size,bold)
    if not segments:return
    x,y=xy;total=measure(draw,segments)
    if anchor[0]=='m':x-=total/2
    elif anchor[0]=='r':x-=total
    # Preserve the vertical centre for mixed Latin/CJK glyphs on a shared baseline.
    boxes=[box(draw,f,t) for f,t in segments]
    top=min(b[1] for b in boxes);bottom=max(b[3] for b in boxes)
    baseline=y-(top+bottom)/2 if anchor[1]=='m' else y-top if anchor[1]=='t' else y
    for f,t in segments:
        if isinstance(f,ColorEmoji):
            im,l,top,_=emoji_bitmap(f.path,t,f.size);draw._image.paste(im,(round(x+l),round(baseline+top)),im)
        else:draw.text((x,baseline),t,font=f,fill=color,anchor='ls',stroke_width=1,stroke_fill=(10,12,14))
        x+=advance(draw,f,t)
