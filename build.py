"""Fetch publicly published microCMS content and produce a static Pages artifact."""
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

BASE = 'https://haana-ichino.microcms.io/api/v1/'
ROOT = Path(__file__).resolve().parent
FIELDS = {
    'about': 'name englishName portrait affiliation introduction biography interests skills symbol links',
    'works': 'id publishedAt title englishTitle thumbnail startDate endDate ongoing categories concept overview role tools images externalUrl',
    'daily': 'id publishedAt title thumbnail date body summary',
    'settings': 'siteName credit copyright version updatedDate favicon description ogImage',
}

def get(endpoint, params=None):
    key = os.environ.get('MICROCMS_API_KEY')
    if not key:
        raise RuntimeError('MICROCMS_API_KEY が GitHub Secrets に設定されていません。')
    target = BASE + endpoint + ('?' + urlencode(params) if params else '')
    req = Request(target, headers={'X-MICROCMS-API-KEY': key, 'Accept': 'application/json'})
    try:
        with urlopen(req, timeout=30) as response:
            return json.load(response)
    except HTTPError as e:
        hint = 'GET権限とキーを確認してください。' if e.code in (401,403) else 'エンドポイント名と公開済みコンテンツを確認してください。' if e.code == 404 else 'microCMSの設定を確認し、再実行してください。'
        raise RuntimeError(f'{endpoint}: HTTP {e.code}。{hint}') from None
    except (URLError, TimeoutError, ValueError):
        raise RuntimeError(f'{endpoint}: データを取得できませんでした。再実行してください。') from None

def pick(endpoint, data):
    return {k: data[k] for k in FIELDS[endpoint].split() if k in data}

def fetch_list(endpoint):
    result = []
    seen = set()
    offset = 0
    while True:
        page = get(endpoint, {'limit':100, 'offset':offset, 'orders':'-publishedAt'})
        contents = page.get('contents')
        if not isinstance(contents,list):
            raise RuntimeError(f'{endpoint}: リスト形式のAPIにしてください。')
        for entry in contents:
            if not entry.get('id') or entry['id'] in seen:
                continue
            seen.add(entry['id'])
            result.append(pick(endpoint,entry))
        offset += len(contents)
        if offset >= page['totalCount']:
            return result
        if not contents:
            raise RuntimeError(f'{endpoint}: 取得件数が一致しません。再実行してください。')

def fetch():
    result = {}
    for endpoint in ('about','settings'):
        obj = get(endpoint)
        if not isinstance(obj,dict) or 'contents' in obj:
            raise RuntimeError(f'{endpoint}: オブジェクト形式のAPIにしてください。')
        result[endpoint] = pick(endpoint,obj)
    for endpoint in ('works','daily'):
        result[endpoint] = fetch_list(endpoint)
    return result

def build(data, destination):
    template = (ROOT / 'index.html').read_text(encoding='utf-8')
    mark = '/* CMS_DATA */ null'
    if template.count(mark)!=1:
        raise RuntimeError('index.html 内のCMSデータの挿入位置が見つかりません。')
    # Escape markup characters including closing script tags, and JS line separators.
    payload = json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
    rendered = template.replace(mark,payload,1)
    settings = data['settings']
    title = str(settings.get('siteName') or 'Haana Ichino')
    rendered = re.sub(r'<title>.*?</title>',lambda _: '<title>'+html.escape(title)+'</title>',rendered,count=1)
    meta = []
    if settings.get('description'):
        desc=html.escape(str(settings['description']),quote=True)
        meta += [f'<meta name="description" content="{desc}">',f'<meta property="og:description" content="{desc}">']
    meta.append(f'<meta property="og:title" content="{html.escape(title,quote=True)}">')
    og = settings.get('ogImage')
    if isinstance(og,dict) and isinstance(og.get('url'),str) and urlparse(og['url']).scheme=='https':
        meta.append(f'<meta property="og:image" content="{html.escape(og["url"],quote=True)}">')
    rendered = rendered.replace('</head>','\n'+'\n'.join(meta)+'\n</head>',1)
    destination.mkdir(parents=True,exist_ok=True)
    (destination/'index.html').write_text(rendered,encoding='utf-8')
    (destination/'.nojekyll').write_text('',encoding='utf-8')
    print(f"Built {len(data['works'])} works and {len(data['daily'])} daily posts.")

if __name__=='__main__':
    try:
        build(fetch(), ROOT/'dist')
    except (RuntimeError,KeyError,TypeError) as e:
        print(f'Build failed: {e}',file=sys.stderr)
        sys.exit(1)
