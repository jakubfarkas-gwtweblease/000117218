"""Read-only source check. Never load Telegram credentials or print listings."""
import re
import time
from collections import Counter
from urllib.parse import urlparse, parse_qs, urljoin
from bs4 import BeautifulSoup
import requests

def sample():
    src = 'https://www.bazos.sk/search.php'
    client = requests.Session()
    client.headers.update({'User-Agent':'Mozilla/5.0', 'Accept-Language':'sk-SK,sk;q=0.9'})
    for query, upper in [('', '0'), ('', '1'), ('iphone', '0')]:
        response = client.get(src, params={'hledat':query,'rubriky':'www','hlokalita':'81105',
             'humkreis':'15','cenaod':'0','cenado':upper,'Submit':'Hľadať'}, timeout=18)
        print('variant',query or 'local',upper,'HTTP',response.status_code)
        response.raise_for_status()
        soup=BeautifulSoup(response.content,'html.parser',from_encoding='utf-8')
        cards=soup.select('.inzeraty')
        if not soup.title or 'bazo' not in soup.title.get_text().lower():
            raise ValueError('not a listing page')
        def price_kind(t):
            if re.fullmatch(r'0+([.,]0+)?\s*(€|eur)?', t): return 'zero'
            if re.match('zadarmo|zdarma|darujem|za odvoz',t): return 'free'
            if t=='':return 'empty'
            if re.search(r'[1-9]',t):return 'paid'
            return 'other'
        print('cards',len(cards),'prices',Counter(price_kind(p.get_text(' ',strip=True).lower()) for p in soup.select('.inzeraty .inzeratycena')))
        print('dates',Counter(d.get_text(' ',strip=True)[:22] for d in soup.select('.inzeraty .velikost10') if re.search(r'\d+\.\d+\.',d.get_text())).most_common(4))
        print('params',[(f.get('name'),f.get('value','')) for f in soup.select('input') if f.get('name') in ['hlokalita','humkreis','cenaod','cenado']][:5])
        print('next', [(urlparse(a.get('href','')).path,list(parse_qs(urlparse(a.get('href','')).query))) for a in soup.select('a[href]') if a.get_text(' ',strip=True)=='2'][:3])
        print('descriptions',len(soup.select('.inzeraty .popis, .inzeraty .inzeratypopis')))
        if cards:
            print('formatted',len(soup.select('.inzeraty h2 a[href*="/inzerat/"]')))
        time.sleep(2)

if __name__=='__main__':
    sample()