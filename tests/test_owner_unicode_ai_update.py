import asyncio,io,zipfile,os
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
import pytest
from PIL import Image
from nexus_ai import AIService,AIError,gemini_parts
from nexus_ai_context import guild_context
from nexus_ai_files import document_text,read_attachments,parse_document,image_data
from nexus_unicode_cards import runs
from nexus_member_cards import render_member_card
from nexus_rank_card import render_card
from nexus_owner_scope import resolve_owner_guild

OWNER=1550668533904572561

def test_owner_fallback(monkeypatch):
    monkeypatch.delenv('NEXUS_OWNER_GUILD_ID',raising=False)
    bot=NS(guilds=[NS(id=3,owner_id=OWNER),NS(id=1,owner_id=999),NS(id=2,owner_id=OWNER)],get_guild=lambda _:None)
    assert resolve_owner_guild(bot).id==2
    monkeypatch.setenv('NEXUS_OWNER_GUILD_ID','3');bot.get_guild=lambda i:bot.guilds[0] if i==3 else None
    assert resolve_owner_guild(bot).id==3
    monkeypatch.setenv('NEXUS_OWNER_GUILD_ID','999');assert resolve_owner_guild(bot).id==2

def test_unicode_renderers():
    text='你好 日本語 한글 𝕸𝖎𝖌𝖚𝖊𝖑 𓆩𓆪'
    joined=''.join(t for f,t in runs(text,40,True));assert '你好' in joined and '日本語' in joined and '한글' in joined
    for kind in ('welcome','goodbye','dmwelcome'):
        out=render_member_card(text,text,42,kind,cfg={kind+'_card_template':'center'})
        assert Image.open(io.BytesIO(out)).size==(1000,420)
    assert Image.open(io.BytesIO(render_card(text,text,5,1,0,300))).size==(1000,360)

def test_context_visibility():
    default,actor,me=object(),object(),object()
    pub=NS(name='general',permissions_for=lambda _:NS(view_channel=True))
    secret=NS(name='staff-private',permissions_for=lambda x:NS(view_channel=x is not default))
    guild=NS(name='test',member_count=42,default_role=default,me=me,text_channels=[pub,secret],channels=[pub,secret],roles=[])
    c=guild_context(guild,pub,actor);assert 'general' in c and 'staff-private' not in c and '42' in c

def test_extract_files():
    assert document_text('.css',b'body { color: red; }')=='body { color: red; }'
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hola</w:t></w:r></w:p></w:body></w:document>')
    assert document_text('.docx',stream.getvalue())=='Hola'
    with pytest.raises(AIError):document_text('.txt',b'api_key=abcdefgh1234')
    f=io.BytesIO();Image.new('RGB',(100,100),'red').save(f,'PNG');assert image_data(f.getvalue()).startswith('/9j/')

def test_owner_attachment_check():
    async def run():
        a=NS(size=3,filename='a.txt',read=AsyncMock(return_value=b'abc'))
        m=NS(author=NS(id=2),guild=NS(owner_id=OWNER),content='<@9> lee',attachments=[a])
        with pytest.raises(AIError):await read_attachments(m,9)
        a.read.assert_not_awaited();m.author.id=OWNER
        docs,images=await read_attachments(m,9);assert docs[0]['text']=='abc' and not images
        m.content='sin mención'
        with pytest.raises(AIError):await read_attachments(m,9)
    asyncio.run(run())

def test_provider_attachment_privacy():
    async def run():
        with patch.dict(os.environ,{'NEXUS_AI_PROVIDER':'gemini','NEXUS_API_KEY':'test','GEMINI_API_KEY':'test','NEXUS_AI_FALLBACK':'1','NEXUS_AI_MEMORY':'1'},clear=True):s=AIService()
        seen=[]
        async def fail(session,p,messages):seen.append((p.name,messages));raise AIError('fallo',retry=True)
        s.request=fail
        with pytest.raises(AIError):await s.ask((1,2,3),'lee','gemini',documents=[{'filename':'a.txt','text':'contenido'}],context='servidor')
        assert len(seen)==1 and seen[0][0]=='gemini' and 'contenido' in seen[0][1][-1]['content'] and not s.memory
        assert gemini_parts([{'type':'text','text':'hola'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,abc'}}])[1]['inlineData']['data']=='abc'
    asyncio.run(run())

def test_pdf_with_text():
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    w=PdfWriter();p=w.add_blank_page(width=300,height=300)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    p[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):w._add_object(font)})})
    s=DecodedStreamObject();s.set_data(b'BT /F1 12 Tf 20 100 Td (Nexus PDF Test) Tj ET');p[NameObject('/Contents')]=w._add_object(s)
    b=io.BytesIO();w.write(b);assert asyncio.run(parse_document('.pdf',b.getvalue()))=='Nexus PDF Test'
