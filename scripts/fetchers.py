#!/usr/bin/env python3
"""fetchers.py — FB/Threads 以外的來源抓取(line-import 模式 A)

每個 fetcher 回傳 dict:
  成功: {'ok': True, 'title':…, 'author':…, 'text':…, 'permalink':…, 'meta': {…}}
  失敗: {'ok': False, 'kind': 'transient'|'terminal'|'bare', 'error': str}
kind 對應 retry policy:transient 可重試;terminal 永久 skip;
bare = 抓取手段已窮盡 → 降級裸連結留目錄(不自動重抓)。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from config import YTDLP, GIT_BASH

TERMINAL_YT = re.compile(r'private video|video unavailable|has been removed|'
                         r'account.*terminated|no longer available', re.I)


def _run(cmd, timeout=90, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout,
                          env={**os.environ, 'PYTHONUTF8': '1'}, **kw)


def fetch_yt(url):
    """yt-dlp 抓 metadata(逐字稿留到模式 B 入庫時才抓)。"""
    if '/post/' in url:  # YT 社群貼文非影片,yt-dlp 不支援 → 手段窮盡
        return {'ok': False, 'kind': 'bare', 'error': 'YT 社群貼文,無匿名抓取手段'}
    try:
        p = _run([YTDLP, '--dump-json', '--no-download', '--no-warnings', url],
                 timeout=120)
    except subprocess.TimeoutExpired:
        return {'ok': False, 'kind': 'transient', 'error': 'yt-dlp timeout'}
    if p.returncode != 0:
        err = (p.stderr or p.stdout)[-300:]
        kind = 'terminal' if TERMINAL_YT.search(err) else 'transient'
        return {'ok': False, 'kind': kind, 'error': err.strip()[-200:]}
    try:
        j = json.loads(p.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as e:
        return {'ok': False, 'kind': 'transient', 'error': f'yt-dlp JSON: {e}'}
    return {'ok': True, 'title': j.get('title'), 'author': j.get('channel') or j.get('uploader'),
            'text': j.get('description') or '', 'permalink': j.get('webpage_url') or url,
            'meta': {'video_id': j.get('id'), 'upload_date': j.get('upload_date'),
                     'duration': j.get('duration_string') or j.get('duration')}}


def fetch_github(url):
    """GitHub repo → API 拿 description + README 原文。非 repo 路徑(blob 等)走 defuddle。"""
    m = re.match(r'https?://github\.com/([^/]+)/([^/#?]+)/?$', url.split('?')[0])
    if not m:
        return fetch_web(url)  # repo 子頁面(blob/tree/issues)當一般網頁抓
    owner, repo = m.group(1), m.group(2).removesuffix('.git')
    try:
        meta = _run(['curl', '-sL', '-m', '30', f'https://api.github.com/repos/{owner}/{repo}'])
        readme = _run(['curl', '-sL', '-m', '30',
                       '-H', 'Accept: application/vnd.github.raw+json',
                       f'https://api.github.com/repos/{owner}/{repo}/readme'])
    except subprocess.TimeoutExpired:
        return {'ok': False, 'kind': 'transient', 'error': 'github api timeout'}
    try:
        j = json.loads(meta.stdout)
    except json.JSONDecodeError:
        return {'ok': False, 'kind': 'transient', 'error': 'github api 非 JSON 回應'}
    if j.get('message') == 'Not Found':
        return {'ok': False, 'kind': 'terminal', 'error': 'repo 已刪除或私有'}
    if 'rate limit' in str(j.get('message', '')).lower():
        return {'ok': False, 'kind': 'transient', 'error': 'github api rate limit'}
    body = readme.stdout if readme.returncode == 0 and not readme.stdout.startswith('{"message"') else ''
    return {'ok': True, 'title': j.get('full_name') or f'{owner}/{repo}',
            'author': owner, 'permalink': j.get('html_url') or url,
            'text': (j.get('description') or '') + ('\n\n' + body if body else ''),
            'meta': {'stars': j.get('stargazers_count'), 'language': j.get('language')}}


def fetch_web(url):
    """一般網頁:defuddle → 失敗再 crawl4ai → 都失敗降級裸連結。"""
    # defuddle 是 npm .cmd——直接 shell 跑會讓 URL 裡的 & 被 cmd 解釋,
    # 改經 Git Bash 以 "$1" 安全傳參
    try:
        p = _run([GIT_BASH, '-c', 'defuddle parse "$1" --md', '_', url], timeout=90)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        p = None
    if p and p.returncode == 0 and len(p.stdout.strip()) > 200:
        title_m = re.match(r'#\s+(.+)', p.stdout.strip())
        return {'ok': True, 'title': title_m.group(1) if title_m else None,
                'author': None, 'text': p.stdout.strip(), 'permalink': url, 'meta': {}}
    crawl = _crawl4ai(url)
    if crawl is not None:
        return crawl
    return {'ok': False, 'kind': 'bare', 'error': 'defuddle+crawl4ai 皆失敗'}


_C4A_MARK = '===CRAWL4AI-CONTENT-START==='


def _crawl4ai(url):
    # crawl4ai 會把進度 log 印到 stdout——用標記分隔,只取標記後的真實內容,
    # 否則 log 橫幅(~400 字)會混入凍結檔、還會騙過長度門檻(實際事故 2026-06-12)
    script = (
        'import asyncio,sys\n'
        'from crawl4ai import AsyncWebCrawler\n'
        'async def m():\n'
        '    async with AsyncWebCrawler() as c:\n'
        '        r = await c.arun(url=sys.argv[1])\n'
        f'        print({_C4A_MARK!r})\n'
        '        print(r.markdown if r.success else "")\n'
        'asyncio.run(m())\n')
    try:
        p = _run([sys.executable, '-c', script, url], timeout=180)
    except subprocess.TimeoutExpired:
        return None
    content = p.stdout.rpartition(_C4A_MARK)[2].strip()
    if p.returncode == 0 and len(content) > 200:
        return {'ok': True, 'title': None, 'author': None,
                'text': content, 'permalink': url, 'meta': {}}
    return None


def fetch_x(url):
    """X/Twitter:fxtwitter 公開 API 盡力而為。"""
    m = re.search(r'(?:x|twitter)\.com/([^/]+)/status/(\d+)', url)
    if not m:
        return {'ok': False, 'kind': 'bare', 'error': '非 status 連結'}
    try:
        p = _run(['curl', '-sL', '-m', '30',
                  f'https://api.fxtwitter.com/{m.group(1)}/status/{m.group(2)}'])
        j = json.loads(p.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return {'ok': False, 'kind': 'bare', 'error': 'fxtwitter 失敗'}
    if j.get('code') != 200:
        kind = 'terminal' if j.get('code') == 404 else 'bare'
        return {'ok': False, 'kind': kind, 'error': f"fxtwitter {j.get('code')}"}
    t = j.get('tweet', {})
    return {'ok': True, 'title': None, 'author': t.get('author', {}).get('screen_name'),
            'text': t.get('text') or '', 'permalink': t.get('url') or url, 'meta': {}}


LOGIN_WALL = re.compile(r'accounts/login|登入 Instagram|Log [Ii]n.{0,40}Instagram', re.I)
DATA_URI = re.compile(r'!?\[[^\]]*\]\(data:[^)]*\)|data:image/[a-z]+;base64,[A-Za-z0-9+/=]+')


def fetch_ig(url):
    """IG:無匿名可靠手段,試 defuddle/crawl4ai 一把,失敗即裸連結(盡力而為)。
    品質判定先剝掉 data-URI 圖片塊再量真實文字——base64 blob 會撐長度、
    還會把登入牆特徵擠出檢查窗(實際事故 2026-06-13)。"""
    r = fetch_web(url)
    if r['ok']:
        clean = DATA_URI.sub('', r['text']).strip()
        if len(clean) > 100 and not LOGIN_WALL.search(clean[:3000]):
            r['text'] = clean
            return r
    return {'ok': False, 'kind': 'bare', 'error': 'IG 匿名抓取不可得(登入牆)'}
