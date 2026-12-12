"""Fetch redistributable Noto fonts at deployment, not at card render time."""
from pathlib import Path
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parent/'.nexus-fonts'
SOURCES={
 'NotoSansSinhala.ttf':'https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssinhala/NotoSansSinhala%5Bwdth,wght%5D.ttf',
 'NotoSansJP-Regular.otf':'https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/OTF/Japanese/NotoSansCJKjp-Regular.otf',
 'NotoColorEmoji.ttf':'https://raw.githubusercontent.com/googlefonts/noto-emoji/main/fonts/NotoColorEmoji.ttf',
 'NotoSansCJKsc-Regular.otf':'https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Regular.otf',
 'NotoSansSymbols2-Regular.ttf':'https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssymbols2/NotoSansSymbols2-Regular.ttf',
 'NotoSansMath-Regular.ttf':'https://raw.githubusercontent.com/google/fonts/main/ofl/notosansmath/NotoSansMath-Regular.ttf',
 'NotoSansEgyptianHieroglyphs-Regular.ttf':'https://raw.githubusercontent.com/google/fonts/main/ofl/notosansegyptianhieroglyphs/NotoSansEgyptianHieroglyphs-Regular.ttf',
 'NotoEmoji.ttf':'https://raw.githubusercontent.com/google/fonts/main/ofl/notoemoji/NotoEmoji%5Bwght%5D.ttf',
}
def main():
    ROOT.mkdir(exist_ok=True)
    for name,url in SOURCES.items():
        path=ROOT/name
        if path.exists() and path.stat().st_size>10000:continue
        temp=path.with_suffix('.tmp')
        try:
            with urlopen(url,timeout=30) as response, temp.open('wb') as out:
                raw=response.read(32*1024*1024+1)
                if len(raw)>32*1024*1024 or raw[:4] not in (b'OTTO',b'\x00\x01\x00\x00',b'ttcf'):raise ValueError('Invalid font')
                out.write(raw)
            temp.replace(path)
            print('Font installed:',name)
        except Exception as exc:
            temp.unlink(missing_ok=True)
            print('Optional font unavailable:',name,type(exc).__name__)
if __name__=='__main__':main()
