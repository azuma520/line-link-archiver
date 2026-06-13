#!/usr/bin/env python3
"""fb.py — 匿名抓 FB 公開貼文全文(curl + 完整瀏覽器 headers,設計文檔已驗證 n=5)
# 註：匿名抓取公開貼文，屬 FB ToS 灰色地帶，自負責任"""
import html, json, re, subprocess

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/124.0 Safari/537.36')
HEADERS = [
    'Accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language: zh-TW,zh;q=0.9,en;q=0.8',
    'Sec-Fetch-Mode: navigate',
    'Sec-Fetch-Dest: document',
    'Sec-Fetch-Site: none',
    'Upgrade-Insecure-Requests: 1',
]
MSG_RE = re.compile(r'"message":\{"text":"((?:[^"\\]|\\.)*)"')
OG_TITLE_RE = re.compile(r'<meta property="og:title" content="([^"]*)"')
CTIME_RE = re.compile(r'"creation_time":(\d+)')

def curl(url, timeout=30):
    """回傳 (body, http_code, final_url)"""
    cmd = ['curl', '-sL', '-m', str(timeout),
           '-w', r'\n===META===%{http_code}|%{url_effective}', '-A', UA]
    for h in HEADERS:
        cmd += ['-H', h]
    cmd.append(url)
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=timeout + 10)
    body, _, meta = p.stdout.rpartition('===META===')
    code, _, final = meta.partition('|')
    return body, code.strip(), final.strip()

def extract(body):
    """回傳 (全文 or None, 作者 or None, creation_time or None)"""
    m = MSG_RE.search(body)
    text = json.loads('"' + m.group(1) + '"') if m else None
    t = OG_TITLE_RE.search(body)
    author = html.unescape(t.group(1)) if t else None
    c = CTIME_RE.search(body)
    return text, author, int(c.group(1)) if c else None

def fetch_fb(url):
    """回傳 dict: ok / permalink / author / created / text / error"""
    try:
        body, code, final = curl(url)
    except Exception as e:
        return {'ok': False, 'error': f'curl: {e}', 'permalink': url}
    if code != '200':
        return {'ok': False, 'error': f'HTTP {code}', 'permalink': final or url}
    text, author, ctime = extract(body)
    if not text:
        return {'ok': False, 'error': 'no-message-text(私密/已刪/改版?)',
                'permalink': final or url}
    return {'ok': True, 'permalink': final or url, 'author': author,
            'created': ctime, 'text': text}

if __name__ == '__main__':
    import sys
    r = fetch_fb(sys.argv[1])
    print(json.dumps(r, ensure_ascii=False, indent=1)[:800])
